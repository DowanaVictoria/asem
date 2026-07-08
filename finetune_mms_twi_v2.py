"""
Fine-tuning the already fine-tuned MMS Twi model on worldboss/twi_bible_v2_tts.

SETUP (run in Colab cells before this script):
  from google.colab import drive
  drive.mount('/content/drive')
  !pip install transformers datasets evaluate jiwer torchaudio safetensors torchcodec

Dataset is already on Drive at:
  /content/drive/MyDrive/worldboss___twi_bible_v2_tts/...

Base model is your existing fine-tuned checkpoint at:
  /content/drive/MyDrive/mms-twi-finetuned
"""

import glob
import json
import os
import re
import numpy as np
import torch
from dataclasses import dataclass
from typing import Dict, List, Union

from datasets import load_dataset, Audio
from evaluate import load as load_metric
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

os.environ["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"

# ── Config ────────────────────────────────────────────────────────────────────

TARGET_LANG      = "aka"
BASE_MODEL       = "/content/drive/MyDrive/mms-twi-finetuned"   # your existing checkpoint
DRIVE_OUTPUT_DIR = "/content/drive/MyDrive/mms-twi-finetuned-v2"
DATASET_CACHE    = "/content/drive/MyDrive"   # where the arrow files already live

BATCH_SIZE                = 1
GRADIENT_ACCUMULATION     = 2    # effective batch size = 2 × 4 = 8
NUM_EPOCHS                = 5
LEARNING_RATE             = 5e-4  # lower than first run — we're fine-tuning a fine-tune
WARMUP_STEPS              = 20
SAVE_STEPS                = 50
EVAL_STEPS                = 50
LOG_STEPS                 = 20
MAX_INPUT_LENGTH          = 16000 * 10   # drop clips longer than 10 seconds

# ── Step 1: Load dataset from Drive cache ─────────────────────────────────────

SESSION_NUM       = 0
MAX_TRAIN_SAMPLES = 5000

print("Loading dataset from Drive cache...")
ds = load_dataset("kojo-george/asante-twi-tts", cache_dir=DATASET_CACHE)
print(ds)

# Rename columns to match the training pipeline
ds = ds.rename_column("text", "sentence")
ds = ds.cast_column("audio", Audio(sampling_rate=16000))

# Use existing splits
train_data = ds["train"]
dev_data   = ds["validation"]
test_data  = ds["test"]
print(f"Train: {len(train_data)} | Dev: {len(dev_data)} | Test: {len(test_data)}")

# Chunk training data for free Colab T4
train_data = train_data.shuffle(seed=42)
start = SESSION_NUM * MAX_TRAIN_SAMPLES
end   = min(start + MAX_TRAIN_SAMPLES, len(train_data))
train_data = train_data.select(range(start, end))
print(f"Session {SESSION_NUM}: training on samples {start}–{end} ({len(train_data)} samples)")

# ── Step 2: Clean text ────────────────────────────────────────────────────────

def clean_text(batch):
    batch["sentence"] = re.sub(r'[\,\?\.\!\-\;\:\"\%\'\"\�\']', '',
                                batch["sentence"]).lower().strip()
    return batch

train_data = train_data.map(clean_text)
dev_data   = dev_data.map(clean_text)
test_data  = test_data.map(clean_text)

# ── Step 3: Load vocab from existing fine-tune ────────────────────────────────

vocab_path = os.path.join(BASE_MODEL, "vocab.json")
if not os.path.exists(vocab_path):
    raise FileNotFoundError(f"vocab.json not found at {BASE_MODEL} — make sure the first fine-tune completed successfully.")
print(f"Loading vocabulary from {vocab_path}")

# ── Step 4: Processor ─────────────────────────────────────────────────────────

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

# ── Step 5: Preprocess audio ──────────────────────────────────────────────────

def prepare_dataset(batch):
    audio = batch["audio"]
    batch["input_values"] = processor(
        audio["array"], sampling_rate=audio["sampling_rate"]
    ).input_values[0]
    batch["input_length"] = len(batch["input_values"])
    batch["labels"] = processor(text=batch["sentence"]).input_ids
    return batch

print("Preprocessing audio...")
train_data = train_data.map(prepare_dataset, remove_columns=train_data.column_names, num_proc=1)
dev_data   = dev_data.map(prepare_dataset, remove_columns=dev_data.column_names, num_proc=1)
test_data  = test_data.map(prepare_dataset, remove_columns=test_data.column_names, num_proc=1)

train_data = train_data.filter(lambda x: x["input_length"] < MAX_INPUT_LENGTH)
dev_data   = dev_data.filter(lambda x: x["input_length"] < MAX_INPUT_LENGTH)
print(f"After length filter — Train: {len(train_data)} | Dev: {len(dev_data)}")

# ── Step 6: Data collator ─────────────────────────────────────────────────────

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

# ── Step 7: Metrics ───────────────────────────────────────────────────────────

wer_metric = load_metric("wer")

def compute_metrics(pred):
    pred_ids = np.argmax(pred.predictions, axis=-1)
    pred.label_ids[pred.label_ids == -100] = processor.tokenizer.pad_token_id
    pred_str  = processor.batch_decode(pred_ids)
    label_str = processor.batch_decode(pred.label_ids, group_tokens=False)
    wer = wer_metric.compute(predictions=pred_str, references=label_str)
    print(f"\nSample prediction : {pred_str[0]}")
    print(f"Sample reference  : {label_str[0]}")
    return {"wer": wer}

# ── Step 8: Load existing fine-tuned model ────────────────────────────────────

checkpoints = sorted(glob.glob(os.path.join(DRIVE_OUTPUT_DIR, "checkpoint-*")))
last_checkpoint = checkpoints[-1] if checkpoints else None

load_from = last_checkpoint or BASE_MODEL
print(f"Loading model from: {load_from}")

model = Wav2Vec2ForCTC.from_pretrained(
    load_from,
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

# ── Step 9: Training ──────────────────────────────────────────────────────────

os.makedirs(DRIVE_OUTPUT_DIR, exist_ok=True)

training_args = TrainingArguments(
    output_dir=DRIVE_OUTPUT_DIR,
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

print("Starting training...")
trainer.train(resume_from_checkpoint=last_checkpoint)

# ── Step 10: Save ─────────────────────────────────────────────────────────────

print("Saving adapter weights...")
adapter_file = os.path.join(DRIVE_OUTPUT_DIR, WAV2VEC2_ADAPTER_SAFE_FILE.format(TARGET_LANG))
save_file(model._get_adapters(), adapter_file, metadata={"format": "pt"})
processor.save_pretrained(DRIVE_OUTPUT_DIR)

print("\nFinal evaluation on test set...")
results = trainer.evaluate(eval_dataset=test_data)
print(f"Test WER: {results['eval_wer']:.4f}")

print(f"""
Done! Model saved to: {DRIVE_OUTPUT_DIR}
To use it: set WHISPER_MODEL=./mms-twi-finetuned-v2 in .env
""")
