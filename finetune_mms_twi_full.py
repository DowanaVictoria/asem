"""
Fine-tune facebook/mms-1b-all on Twi (Akan) audio data — ONE continuous run
over the full dataset, then evaluate on the held-out test split.

Run this on Google Colab with a GPU runtime.

Replaces the old session-chunked approach (finetune_mms_twi.py). That script
split training into 5 manual sessions to fit Colab's free-tier time limits,
but had two compounding bugs that meant it likely never actually accumulated
learning across sessions:
  1. resume_from_checkpoint was disabled, so the LR schedule reset to a fresh
     warmup-to-peak-and-decay cycle every session instead of annealing once.
  2. model.init_adapter_layers() was called unconditionally after loading —
     including after loading a checkpoint's already-trained adapter weights —
     which RE-RANDOMIZES those weights per its own docstring. Every session
     likely started training from a fresh random adapter, not a continued one.

This script sidesteps both: it trains on the full dataset in a single
Trainer.train() call, so there's no cross-session state to get wrong.
init_adapter_layers() is only called when starting fresh from the base model.
If THIS run gets interrupted (e.g. Colab disconnect), just re-run the script —
resuming mid-run on the SAME dataset is exactly what resume_from_checkpoint
is designed for, so that's safe here in a way it wasn't across sessions with
different data each time.

DATA FORMAT:
  Asante-Twi Bible dataset structure:
    asante-twi/
      train/   ← 21,348 files
        1CH/
          1CH_001_Verse_008.flac
          1CH_001_Verse_008.txt
          ...
      dev/     ← 217 files — used for validation during training
      test/    ← 64 files  — used for the final evaluation at the end

OUTPUT:
  Saved to Google Drive at DRIVE_OUTPUT_DIR so it survives session end.
  Final step: set WHISPER_MODEL=<DRIVE_OUTPUT_DIR> in .env
"""

import glob
import json
import os
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Union

import numpy as np
import torch
import pandas as pd
from datasets import Dataset, Audio
from evaluate import load
from safetensors.torch import save_file
from transformers import (
    Wav2Vec2CTCTokenizer,
    Wav2Vec2FeatureExtractor,
    Wav2Vec2ForCTC,
    Wav2Vec2Processor,
    TrainingArguments,
    Trainer,
)
from transformers.models.wav2vec2.modeling_wav2vec2 import WAV2VEC2_ADAPTER_SAFE_FILE
from transformers.trainer_utils import get_last_checkpoint

os.environ["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"

# ── Config ──────────────────────────────────────────────────────────────────

ZIP_PATH          = "/content/drive/MyDrive/asante-twi.zip"
EXTRACT_TO        = "/content/asante-twi"
DRIVE_OUTPUT_DIR  = "/content/drive/MyDrive/mms-twi-finetuned-full"

TARGET_LANG       = "aka"
BASE_MODEL        = "facebook/mms-1b-all"

BATCH_SIZE               = 2      # reduce further if you get CUDA out of memory
GRADIENT_ACCUMULATION    = 4      # effective batch size = BATCH_SIZE * GRADIENT_ACCUMULATION = 8
NUM_EPOCHS                = 3
LEARNING_RATE             = 1e-3
WARMUP_STEPS              = 50
SAVE_STEPS                = 200
EVAL_STEPS                = 200
LOG_STEPS                 = 50
MAX_INPUT_LENGTH          = 16000 * 10   # drop clips longer than 10 seconds

# ── Step 0: Unzip dataset ──────────────────────────────────────────────────────

if not os.path.exists(EXTRACT_TO):
    print(f"Extracting {ZIP_PATH} → {EXTRACT_TO} ...")
    with zipfile.ZipFile(ZIP_PATH, "r") as z:
        z.extractall(EXTRACT_TO)
    print("Extraction complete.")
else:
    print(f"Already extracted at {EXTRACT_TO} — skipping.")

_candidates = [
    EXTRACT_TO,
    os.path.join(EXTRACT_TO, "asante-twi"),
    os.path.join(EXTRACT_TO, "asante_twi"),
]
DATA_ROOT = next((p for p in _candidates if os.path.isdir(os.path.join(p, "train"))), EXTRACT_TO)
print(f"Data root: {DATA_ROOT}")

# ── Step 1: Load the FULL dataset — no session chunking ─────────────────────

def load_split(split_dir: str) -> pd.DataFrame:
    """Walk split folder and pair each .flac with its .txt."""
    records = []
    for txt_path in Path(split_dir).rglob("*.txt"):
        flac_path = txt_path.with_suffix(".flac")
        if not flac_path.exists():
            continue
        text = txt_path.read_text(encoding="utf-8").strip()
        if text:
            records.append({"file_path": str(flac_path), "sentence": text})
    return pd.DataFrame(records)

print("Loading dataset...")
train_df = load_split(os.path.join(DATA_ROOT, "train"))
dev_df   = load_split(os.path.join(DATA_ROOT, "dev"))
test_df  = load_split(os.path.join(DATA_ROOT, "test"))
print(f"Total — Train: {len(train_df)} | Dev: {len(dev_df)} | Test: {len(test_df)}")

for split_name, split_df in [("train", train_df), ("dev", dev_df), ("test", test_df)]:
    if len(split_df) == 0:
        import subprocess
        split_dir = os.path.join(DATA_ROOT, split_name)
        print(f"WARNING: '{split_name}' split loaded 0 .flac/.txt pairs.")
        print(f"  Directory exists: {os.path.isdir(split_dir)}")
        print(f"  Contents of {DATA_ROOT}: {os.listdir(DATA_ROOT) if os.path.isdir(DATA_ROOT) else 'DATA_ROOT missing'}")
        print(subprocess.getoutput(f"find {EXTRACT_TO} -maxdepth 4 -type d | head -30"))
        raise RuntimeError(
            f"No .flac/.txt pairs found for split '{split_name}' under {split_dir}. "
            "Check the folder name/contents above before continuing."
        )

train_df = train_df.sample(frac=1, random_state=42).reset_index(drop=True)  # shuffle only — no slicing

def df_to_dataset(df: pd.DataFrame) -> Dataset:
    ds = Dataset.from_pandas(df, preserve_index=False)
    ds = ds.cast_column("file_path", Audio(sampling_rate=16000))
    return ds.rename_column("file_path", "audio")

train_data = df_to_dataset(train_df)
dev_data   = df_to_dataset(dev_df)
test_data  = df_to_dataset(test_df)

def clean_text(batch):
    batch["sentence"] = re.sub(r'[\,\?\.\!\-\;\:\"\%\'\"\�\']', '',
                                batch["sentence"]).lower().strip()
    return batch

train_data = train_data.map(clean_text)
dev_data   = dev_data.map(clean_text)
test_data  = test_data.map(clean_text)

# ── Step 2: Vocabulary — built once, from the full dataset ─────────────────────

os.makedirs(DRIVE_OUTPUT_DIR, exist_ok=True)
vocab_path = os.path.join(DRIVE_OUTPUT_DIR, "vocab.json")

if not os.path.exists(vocab_path):
    print("Building vocabulary from full training set...")

    def _clean(text: str) -> str:
        return re.sub(r'[\,\?\.\!\-\;\:\"\%\'\"\�\']', '', text).lower().strip()

    all_chars: set = set()
    for df in [train_df, dev_df, test_df]:
        for text in df["sentence"]:
            all_chars.update(_clean(text))

    vocab_dict = {ch: idx for idx, ch in enumerate(sorted(all_chars))}
    vocab_dict["|"]     = vocab_dict[" "]
    del vocab_dict[" "]
    vocab_dict["[UNK]"] = len(vocab_dict)
    vocab_dict["[PAD]"] = len(vocab_dict)

    with open(vocab_path, "w", encoding="utf-8") as f:
        json.dump({TARGET_LANG: vocab_dict}, f, ensure_ascii=False)
    print(f"Vocabulary saved ({len(vocab_dict)} characters) → {vocab_path}")
else:
    print(f"Loading existing vocabulary from {vocab_path}")

# ── Step 3: Processor ─────────────────────────────────────────────────────────

print("Setting up processor...")

tokenizer = Wav2Vec2CTCTokenizer(
    vocab_path,
    unk_token="[UNK]",
    pad_token="[PAD]",
    word_delimiter_token="|",
    target_lang=TARGET_LANG,
)
feature_extractor = Wav2Vec2FeatureExtractor(
    feature_size=1, sampling_rate=16000,
    padding_value=0.0, do_normalize=True,
    return_attention_mask=True,
)
processor = Wav2Vec2Processor(
    feature_extractor=feature_extractor,
    tokenizer=tokenizer,
)

def prepare_dataset(batch):
    audio = batch["audio"]
    batch["input_values"] = processor(
        audio["array"], sampling_rate=audio["sampling_rate"]
    ).input_values[0]
    batch["input_length"] = len(batch["input_values"])
    batch["labels"] = processor(text=batch["sentence"]).input_ids
    return batch

print(f"Preprocessing audio — {len(train_data)} train / {len(dev_data)} dev / {len(test_data)} test "
      "examples. This covers the FULL dataset, so it will take a while.")
train_data = train_data.map(
    prepare_dataset,
    remove_columns=train_data.column_names,
    num_proc=1,
    writer_batch_size=200,
)
dev_data   = dev_data.map(prepare_dataset, remove_columns=dev_data.column_names, num_proc=1)
test_data  = test_data.map(prepare_dataset, remove_columns=test_data.column_names, num_proc=1)

train_data = train_data.filter(lambda x: x["input_length"] < MAX_INPUT_LENGTH)
dev_data   = dev_data.filter(lambda x: x["input_length"] < MAX_INPUT_LENGTH)
print(f"After length filter — Train: {len(train_data)} | Dev: {len(dev_data)}")

# ── Step 4: Data collator ─────────────────────────────────────────────────────

@dataclass
class DataCollatorCTCWithPadding:
    processor: Wav2Vec2Processor
    padding: Union[bool, str] = True

    def __call__(self, features: List[Dict[str, Union[List[int], torch.Tensor]]]) -> Dict[str, torch.Tensor]:
        input_features = [{"input_values": f["input_values"]} for f in features]
        label_features = [{"input_ids": f["labels"]} for f in features]
        batch = self.processor.pad(input_features, padding=self.padding, return_tensors="pt")
        labels_batch = self.processor.pad(labels=label_features, padding=self.padding, return_tensors="pt")
        labels = labels_batch["input_ids"].masked_fill(labels_batch.attention_mask.ne(1), -100)
        batch["labels"] = labels
        return batch

data_collator = DataCollatorCTCWithPadding(processor=processor, padding=True)

# ── Step 5: Metrics ───────────────────────────────────────────────────────────

wer_metric = load("wer")

def compute_metrics(pred):
    pred_ids = np.argmax(pred.predictions, axis=-1)
    pred.label_ids[pred.label_ids == -100] = processor.tokenizer.pad_token_id
    pred_str  = processor.batch_decode(pred_ids)
    label_str = processor.batch_decode(pred.label_ids, group_tokens=False)
    wer = wer_metric.compute(predictions=pred_str, references=label_str)
    print(f"\nSample prediction : {pred_str[0]}")
    print(f"Sample reference  : {label_str[0]}")
    return {"wer": wer}

# ── Step 6: Model ─────────────────────────────────────────────────────────────

# Only resumes if THIS run was interrupted partway (e.g. Colab disconnect) —
# safe here because it's the same dataset throughout, unlike the old
# session-chunked script where each "resume" swapped in different data.
last_checkpoint = get_last_checkpoint(DRIVE_OUTPUT_DIR) if os.path.isdir(DRIVE_OUTPUT_DIR) else None

if last_checkpoint:
    print(f"Resuming interrupted run from checkpoint: {last_checkpoint}")
    model = Wav2Vec2ForCTC.from_pretrained(
        last_checkpoint,
        pad_token_id=processor.tokenizer.pad_token_id,
        vocab_size=len(processor.tokenizer),
        ignore_mismatched_sizes=True,
    )
    # NOTE: deliberately NOT calling init_adapter_layers() here — that would
    # re-randomize the adapter weights we just loaded from the checkpoint.
else:
    print(f"Loading base model: {BASE_MODEL}")
    model = Wav2Vec2ForCTC.from_pretrained(
        BASE_MODEL,
        attention_dropout=0.0,
        hidden_dropout=0.0,
        feat_proj_dropout=0.0,
        layerdrop=0.0,
        ctc_loss_reduction="mean",
        pad_token_id=processor.tokenizer.pad_token_id,
        vocab_size=len(processor.tokenizer),
        ignore_mismatched_sizes=True,
    )
    model.init_adapter_layers()  # only needed here — base model has no adapters yet

model.freeze_base_model()
for param in model._get_adapters().values():
    param.requires_grad = True

trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
total     = sum(p.numel() for p in model.parameters())
print(f"Trainable parameters: {trainable:,} / {total:,} ({100*trainable/total:.1f}%)")

# ── Step 7: Train — ONE continuous run over the full dataset ─────────────────

training_args = TrainingArguments(
    output_dir=DRIVE_OUTPUT_DIR,
    group_by_length=True,
    length_column_name="input_length",   # matches the field name prepare_dataset actually produces
    per_device_train_batch_size=BATCH_SIZE,
    gradient_accumulation_steps=GRADIENT_ACCUMULATION,
    eval_strategy="steps",
    num_train_epochs=NUM_EPOCHS,
    gradient_checkpointing=True,
    fp16=True,
    save_steps=SAVE_STEPS,
    eval_steps=EVAL_STEPS,
    logging_steps=LOG_STEPS,
    learning_rate=LEARNING_RATE,
    warmup_steps=WARMUP_STEPS,
    save_total_limit=2,
    load_best_model_at_end=True,
    metric_for_best_model="wer",
    greater_is_better=False,
)

trainer = Trainer(
    model=model,
    data_collator=data_collator,
    args=training_args,
    compute_metrics=compute_metrics,
    train_dataset=train_data,
    eval_dataset=dev_data,
    processing_class=processor.feature_extractor,
)

print(f"Starting training — {len(train_data)} examples, {NUM_EPOCHS} epochs, single continuous run...")
trainer.train(resume_from_checkpoint=last_checkpoint)

# ── Step 8: Save adapter + final test evaluation ──────────────────────────────

print("Saving adapter weights...")
adapter_file = os.path.join(DRIVE_OUTPUT_DIR, WAV2VEC2_ADAPTER_SAFE_FILE.format(TARGET_LANG))
save_file(model._get_adapters(), adapter_file, metadata={"format": "pt"})
processor.save_pretrained(DRIVE_OUTPUT_DIR)

print("\nRunning final evaluation on test set...")
results = trainer.evaluate(eval_dataset=test_data)
print(f"Test WER: {results['eval_wer']:.4f}")

print(f"""
Training complete!

Adapter + processor saved to: {DRIVE_OUTPUT_DIR}
Final Test WER: {results['eval_wer']:.4f}

Set WHISPER_MODEL={DRIVE_OUTPUT_DIR} in .env to use it.
""")
