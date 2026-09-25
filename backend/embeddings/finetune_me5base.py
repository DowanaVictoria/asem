"""Contrastive fine-tune of intfloat/multilingual-e5-base on the Twi
same-meaning/different-words pairs from build_pairs.py.

    python -m backend.embeddings.finetune_me5base [--epochs 1] [--batch 32] [--lr 1e-5]

Output: me5-base-twi-finetuned/   (load with EMBEDDING_MODEL=me5-base-twi later)

NaN-avoidance (per project_faiss_llm_divergence memo): gradient clipping on,
low LR, 1 epoch, no unscaled fp16. Watch the loss — if it prints exactly
0.000000 or nan, kill it and drop --lr to 2e-6.
"""
import argparse
import json
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PAIRS = os.path.join(_ROOT, "data", "embeddings", "me5base_twi_pairs")
OUT = os.path.join(_ROOT, "me5-base-twi-finetuned")
BASE_MODEL = "intfloat/multilingual-e5-base"


def load_jsonl(path):
    return [json.loads(l) for l in open(path, encoding="utf-8")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=float, default=1.0)
    ap.add_argument("--batch", type=int, default=32, help="in-batch negatives = batch - 1")
    ap.add_argument("--max-seq", type=int, default=128, help="token cap (verses are short)")
    ap.add_argument("--lr", type=float, default=1e-5)
    ap.add_argument("--device", default="mps")
    ap.add_argument("--resume", default=None, help="checkpoint dir to resume from")
    args = ap.parse_args()

    import torch
    from datasets import Dataset
    from sentence_transformers import SentenceTransformer, SentenceTransformerTrainer
    from sentence_transformers.training_args import SentenceTransformerTrainingArguments, BatchSamplers
    from sentence_transformers.losses import MultipleNegativesRankingLoss
    from sentence_transformers.evaluation import InformationRetrievalEvaluator

    train_rows = load_jsonl(os.path.join(PAIRS, "train.jsonl"))
    dev_rows = load_jsonl(os.path.join(PAIRS, "dev.jsonl"))
    print(f"train {len(train_rows):,}  dev {len(dev_rows):,}")

    train_ds = Dataset.from_dict({
        "anchor": [r["anchor"] for r in train_rows],
        "positive": [r["positive"] for r in train_rows],
    })

    model = SentenceTransformer(BASE_MODEL, device=args.device)
    model.max_seq_length = args.max_seq   # verses are short; 128 caps memory (default 512 OOMs on MPS)
    loss = MultipleNegativesRankingLoss(model)

    # dev retrieval eval: can the model find the paired verse among all dev verses?
    corpus = {f"c{i}": r["positive"] for i, r in enumerate(dev_rows)}
    queries = {f"q{i}": r["anchor"] for i, r in enumerate(dev_rows)}
    relevant = {f"q{i}": {f"c{i}"} for i in range(len(dev_rows))}
    dev_eval = InformationRetrievalEvaluator(
        queries, corpus, relevant, name="dev", show_progress_bar=False,
        accuracy_at_k=[1, 5, 10], precision_recall_at_k=[10], map_at_k=[10],
    )
    print("baseline dev eval:")
    dev_eval(model)

    steps = max(50, int(len(train_ds) / args.batch * args.epochs))
    targs = SentenceTransformerTrainingArguments(
        output_dir=OUT,
        num_train_epochs=args.epochs,
        per_device_train_batch_size=args.batch,
        learning_rate=args.lr,
        warmup_ratio=0.1,
        max_grad_norm=1.0,                       # gradient clipping (NaN fix)
        use_cpu=(args.device == "cpu"),          # HF Trainer otherwise grabs MPS and OOMs
        fp16=False, bf16=False,
        batch_sampler=BatchSamplers.NO_DUPLICATES,
        eval_strategy="steps", eval_steps=max(50, steps // 6),
        save_strategy="steps", save_steps=max(50, steps // 3), save_total_limit=2,
        logging_steps=20,
        dataloader_drop_last=True,
        report_to=[],
    )

    trainer = SentenceTransformerTrainer(
        model=model, args=targs, train_dataset=train_ds, loss=loss, evaluator=dev_eval,
    )
    trainer.train(resume_from_checkpoint=args.resume)

    model.save_pretrained(OUT)
    print(f"\nsaved -> {OUT}")
    print("final dev eval:")
    print(dev_eval(model))


if __name__ == "__main__":
    main()
