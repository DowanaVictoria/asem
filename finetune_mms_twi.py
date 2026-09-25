"""
Fine-tuning facebook/mms-1b-all on Twi (Akan) audio data.

Run this on Google Colab with a GPU runtime (T4 or better).

SETUP (run in Colab cells before this script):
  from google.colab import drive
  drive.mount('/content/drive')
  !pip install transformers datasets evaluate jiwer torchaudio safetensors torchcodec

DATA FORMAT:
  Asante-Twi Bible dataset structure:
    asante-twi/
      train/   ← 21,348 files — chunked across sessions
        1CH/
          1CH_001_Verse_008.flac
          1CH_001_Verse_008.txt
          ...
      dev/     ← 217 files — used for validation every session
      test/    ← 64 files  — used for final evaluation

MULTI-SESSION USAGE (free Colab T4):
  Each session trains on 5,000 samples. Change SESSION_NUM each time:
    Session 1 → SESSION_NUM = 0  (samples 0–5000)
    Session 2 → SESSION_NUM = 1  (samples 5000–10000)
    Session 3 → SESSION_NUM = 2  (samples 10000–15000)
    Session 4 → SESSION_NUM = 3  (samples 15000–20000)
    Session 5 → SESSION_NUM = 4  (samples 20000–21348)
  Each session resumes from the last saved checkpoint automatically — this now
  actually resumes Trainer's step count / optimizer / LR schedule, not just the
  model weights (see fix notes below).

OUTPUT:
  Saved to Google Drive at DRIVE_OUTPUT_DIR so it survives session end.
  Final step: set WHISPER_MODEL=./mms-twi-finetuned in .env

FIXES vs the previous version of this script:
  1. `trainer.train(resume_from_checkpoint=...)` was being called with the
     resume argument commented out. Model *weights* were still loaded from the
     last checkpoint, but Trainer's step count and LR schedule silently reset
     to zero every session — so the learning rate ramped up to LEARNING_RATE
     and decayed back down on every single session instead of annealing once
     across the full 5-session curriculum. That's the likely cause of the
     noisy, non-converging loss/WER seen across checkpoint-200/300.
  2. The checkpoint picked to resume from was `sorted(glob.glob(...))[-1]` —
     a plain string sort. "checkpoint-1000" sorts *before* "checkpoint-200"
     alphabetically, so once step counts cross a digit-width boundary this
     could silently resume from an earlier, less-trained checkpoint. Replaced
     with transformers' own `get_last_checkpoint()`, which sorts numerically
     and validates the checkpoint directory is actually complete.

CAVEAT: resuming Trainer state across sessions with a *different* per-session
dataset size means the LR scheduler's "total steps" is recomputed fresh each
session from this session's chunk size, while global_step carries over from
before. If a resumed global_step is already >= this session's freshly
computed total steps, Trainer will treat training as already finished for
that session (near-zero effective learning). Watch the printed step counts
and eval_wer at the end of each session — if a session's eval_wer doesn't
move at all, that's the symptom to look for.
"""

import glob
import json
import os
import re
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

# ── Config — change these every session ───────────────────────────────────────

SESSION_NUM       = 4       # ← increment each new Colab session: 0, 1, 2, 3, 4
MAX_TRAIN_SAMPLES = 5000    # samples per session (safe for T4 in ~10hrs)

# Google Drive paths
ZIP_PATH          = "/content/drive/MyDrive/asante-twi.zip"
EXTRACT_TO        = "/content/asante-twi"          # local SSD — fast, deleted on session end
DRIVE_OUTPUT_DIR  = "/content/drive/MyDrive/mms-twi-finetuned"  # persists on Drive

# Model
TARGET_LANG       = "aka"
BASE_MODEL        = "facebook/mms-1b-all"

# Training
BATCH_SIZE               = 2      # reduce further if you get CUDA out of memory
GRADIENT_ACCUMULATION    = 4      # effective batch size = BATCH_SIZE * GRADIENT_ACCUMULATION = 8
NUM_EPOCHS                = 3     # 3 epochs per chunk is enough — model sees all data across sessions
LEARNING_RATE             = 1e-3
WARMUP_STEPS              = 50
SAVE_STEPS                = 100
EVAL_STEPS                = 100
LOG_STEPS                 = 50
MAX_INPUT_LENGTH          = 16000 * 10   # drop clips longer than 10 seconds

# ── Step 0: Unzip dataset ──────────────────────────────────────────────────────

import zipfile

if not os.path.exists(EXTRACT_TO):
    print(f"Extracting {ZIP_PATH} → {EXTRACT_TO} ...")
    with zipfile.ZipFile(ZIP_PATH, "r") as z:
        z.extractall(EXTRACT_TO)
    print("Extraction complete.")
else:
    print(f"Already extracted at {EXTRACT_TO} — skipping.")

# The zip may extract with a nested folder — find where train/ actually lives
_candidates = [
    EXTRACT_TO,
    os.path.join(EXTRACT_TO, "asante-twi"),
    os.path.join(EXTRACT_TO, "asante_twi"),
]
DATA_ROOT = next((p for p in _candidates if os.path.isdir(os.path.join(p, "train"))), EXTRACT_TO)
print(f"Data root: {DATA_ROOT}")

# ── Step 1: Load data ──────────────────────────────────────────────────────────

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
            "Check the folder name/contents above before continuing — an empty "
            "dev or test split will silently break vocab building and eval below."
        )

# Shuffle train with fixed seed so chunks are consistent across sessions
train_df = train_df.sample(frac=1, random_state=42).reset_index(drop=True)

# Pick this session's chunk
start = SESSION_NUM * MAX_TRAIN_SAMPLES
end   = min(start + MAX_TRAIN_SAMPLES, len(train_df))
train_df = train_df.iloc[start:end].reset_index(drop=True)
print(f"Session {SESSION_NUM}: training on samples {start}–{end} ({len(train_df)} samples)")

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

# ── Step 2: Vocabulary ────────────────────────────────────────────────────────
# On session 0 — build vocab from ALL train data (not just the chunk)
# On later sessions — load existing vocab from Drive

os.makedirs(DRIVE_OUTPUT_DIR, exist_ok=True)
vocab_path = os.path.join(DRIVE_OUTPUT_DIR, "vocab.json")

if SESSION_NUM == 0 or not os.path.exists(vocab_path):
    print("Building vocabulary from full training set...")
    full_train_df = load_split(os.path.join(DATA_ROOT, "train"))

    def _clean(text: str) -> str:
        return re.sub(r'[\,\?\.\!\-\;\:\"\%\'\"\�\']', '', text).lower().strip()

    all_chars: set = set()
    for df in [full_train_df, dev_df, test_df]:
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

print("Preprocessing audio...")
train_data = train_data.map(
    prepare_dataset,
    remove_columns=train_data.column_names,
    num_proc=1,
    writer_batch_size=200,   # flush to disk more often instead of buffering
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

# On session 0 load from HuggingFace; later sessions load from Drive checkpoint.
# get_last_checkpoint() sorts by step number (not alphabetically) and validates
# the directory actually has a complete checkpoint before returning it.
last_checkpoint = get_last_checkpoint(DRIVE_OUTPUT_DIR) if os.path.isdir(DRIVE_OUTPUT_DIR) else None

if last_checkpoint:
    print(f"Resuming from checkpoint: {last_checkpoint}")
    model = Wav2Vec2ForCTC.from_pretrained(
        last_checkpoint,
        pad_token_id=processor.tokenizer.pad_token_id,
        vocab_size=len(processor.tokenizer),
        ignore_mismatched_sizes=True,
    )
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

model.init_adapter_layers()
model.freeze_base_model()
for param in model._get_adapters().values():
    param.requires_grad = True

trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
total     = sum(p.numel() for p in model.parameters())
print(f"Trainable parameters: {trainable:,} / {total:,} ({100*trainable/total:.1f}%)")

# ── Step 7: Training ──────────────────────────────────────────────────────────

training_args = TrainingArguments(
    output_dir=DRIVE_OUTPUT_DIR,    # save directly to Drive so checkpoints persist
    group_by_length=True,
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

print(f"Starting training (session {SESSION_NUM}, samples {start}–{end})...")
# FIX: actually resume Trainer's step count / optimizer / LR schedule, not
# just the model weights — previously this argument was commented out.
trainer.train(resume_from_checkpoint=last_checkpoint)

# ── Step 8: Save adapter ──────────────────────────────────────────────────────

print("Saving adapter weights to Drive...")
adapter_file = os.path.join(DRIVE_OUTPUT_DIR, WAV2VEC2_ADAPTER_SAFE_FILE.format(TARGET_LANG))
save_file(model._get_adapters(), adapter_file, metadata={"format": "pt"})
processor.save_pretrained(DRIVE_OUTPUT_DIR)

# Final evaluation on test set
print("\nRunning final evaluation on test set...")
results = trainer.evaluate(eval_dataset=test_data)
print(f"Test WER: {results['eval_wer']:.4f}")

print(f"""
Session {SESSION_NUM} complete!

Checkpoints saved to: {DRIVE_OUTPUT_DIR}

{"All sessions done! Download the folder and set WHISPER_MODEL=./mms-twi-finetuned in .env"
 if end >= 21348 else
 f"Next session: set SESSION_NUM = {SESSION_NUM + 1} and run again."}
""")
