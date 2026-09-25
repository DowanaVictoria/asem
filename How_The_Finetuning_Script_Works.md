# How the ABENA Fine-Tuning Script Works, Step by Step

*A line-by-line walkthrough of `kaggle_finetune_abena.py` (at `~/Downloads/Project_papers/twi_verse_pairs/kaggle_finetune_abena.py`), the script that trained the production `abena-twi-finetuned2` model. Written for someone with no ML background, and pairs with `How_ABENA_Was_Trained.md`, which covers the *concepts* — this file covers the *code* and shows exactly where each concept in that doc actually appears as a line of Python.*

---

## 0. The Big Picture Before Diving In

This script does five things, in order:
1. Loads a plain Twi language model (ABENA) as something called a "SentenceTransformer."
2. Measures how bad it is at finding matching Bible verses, *before* any training (the baseline).
3. Loads 58,664 training examples — each one a (spoken-Twi phrase, correct verse, wrong verse) triple.
4. Trains for 5 passes over that data, nudging the model to score the correct pairing higher than the wrong one.
5. Measures the same "how good is it at finding matching verses" test again, and saves the improved model.

Every one of those five steps is done using a library called **SBERT** — short for **Sentence-BERT**, both the name of the original 2019 research paper and the Python package (`sentence_transformers`) built from it. Section 6 below explains what SBERT actually *is* as a toolkit; the rest of this file shows it in action, piece by piece.

---

## 1. The GPU Setup Block (lines 27–53)

```python
os.environ.setdefault("CUDA_VISIBLE_DEVICES", "0")
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
```

**What's happening:** Kaggle's free GPU tier sometimes gives you *two* GPUs ("T4 x2"). If you naively let a training library see both, it wraps the model in `nn.DataParallel` — a mode that splits work across GPUs, but which piles extra memory onto GPU 0 in a way that overflows a 15 GB card for this job. `CUDA_VISIBLE_DEVICES=0` tells PyTorch "pretend only GPU 0 exists," sidestepping that problem entirely. The second line is a memory-allocator tuning flag — unrelated to correctness, just squeezes usage down a bit.

```python
_x = torch.randn(1024, 1024, device="cuda")
print("torch", torch.__version__, "|", torch.cuda.get_device_name(0),
      "| gpu matmul ok:", float((_x @ _x).mean()))
```

**What's happening:** a cheap sanity check — make a random 1024×1024 grid of numbers, multiply it by itself on the GPU, print one number from the result. If this line crashes, the GPU driver/PyTorch build mismatch is caught in 5 seconds instead of 5 minutes into a real training run. `1024×1024 @ 1024×1024` is matrix multiplication, the single most common operation inside any neural network — this is really just "prove the GPU can do the one thing we're about to ask it to do a few million times."

---

## 2. The Config Block (lines 57–82)

This is the "knobs" section — every setting that controls *how* training happens, all in one place so they're easy to tweak. Here's what each one actually does:

| Setting | Value | Plain-English meaning |
|---|---|---|
| `BASE_MODEL` | `Ghana-NLP/abena-base-asante-twi-uncased` | The starting-point model — the one that already knows Twi grammar but not verse-matching |
| `EPOCHS` | 5 | How many full passes through all 58,664 training examples |
| `BATCH_SIZE` | 128 | How many examples get processed together before the model updates itself once |
| `MINI_BATCH` | 16 | A memory trick — see the loss-function section below |
| `LR` (learning rate) | 2e-5 (0.00002) | How big a correction the model makes after each batch — small, since we're *fine*-tuning an already-good model, not training from scratch |
| `MAX_SEQ_LEN` | 128 tokens | Cuts off any sentence longer than 128 word-pieces — Bible verses are short, so this rarely matters |
| `WARMUP_RATIO` | 0.1 | The first 10% of training uses an artificially *low* learning rate that ramps up — prevents the model from taking a wild, destabilizing first step before it's "warmed up" |
| `SCALE` | 20.0 | A temperature knob for the loss function (explained in Section 4) |
| `USE_MINED_NEGATIVES` | `True` | Use the precomputed BM25 hard negatives (the triples) instead of plain pairs — see `How_ABENA_Was_Trained.md` Section 3 |
| `SEED` | 33 | A fixed starting point for all the "random" choices (shuffling order, etc.) — makes the run reproducible instead of different every time |

---

## 3. Loading the Data (lines 84–144)

```python
def load_triplets(path: str):
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            o = json.loads(line)
            rows.append({"anchor": o["anchor"], "positive": o["positive"], "negative": o["negative"]})
    return rows
```

**What's happening:** the training data lives in a `.jsonl` file (one JSON object per line — a common format for large datasets, since you can read it line-by-line without loading the whole file into memory at once). Each line becomes a Python dictionary with three text fields: `anchor` (the rough spoken-style phrase), `positive` (the correct verse), `negative` (a wrong-but-lexically-similar verse, from the BM25 mining step covered in `How_ABENA_Was_Trained.md`).

```python
def ir_eval(rows, name):
    queries  = {f"q{i}": r["anchor"]   for i, r in enumerate(rows)}
    corpus   = {f"d{i}": r["positive"] for i, r in enumerate(rows)}
    relevant = {f"q{i}": {f"d{i}"}     for i in range(len(rows))}
    return InformationRetrievalEvaluator(
        queries=queries, corpus=corpus, relevant_docs=relevant, name=name,
        show_progress_bar=False, mrr_at_k=[10], ndcg_at_k=[10],
        accuracy_at_k=[1, 5, 10], precision_recall_at_k=[1, 10], map_at_k=[10],
    )
```

**What's happening — this is the "exam" the model gets tested on.** `InformationRetrievalEvaluator` is a ready-made SBERT tool that runs a full search test: it takes every `anchor` phrase (the "queries"), searches through every `positive` verse (the "corpus," i.e. the pool of possible answers), and checks: for query `q0`, did the model correctly rank its true match `d0` near the top? It does this for *all* queries against the *whole* corpus at once (not one at a time), which is exactly what the real production scanner has to do — search one spoken phrase against thousands of candidate verses. This one function call produces the `accuracy@1`, `accuracy@5`, `NDCG@10`, and `MRR@10` numbers reported in `How_ABENA_Was_Trained.md`.

Two separate evaluators get built — one for `dev` (Ezra), one for `test` (Colossians) — kept completely separate from the training data so the "exam" measures genuine learning, not memorization.

---

## 4. Loading the Model, and the Baseline Check (lines 146–154)

```python
model = SentenceTransformer(BASE_MODEL, device=device)
model.max_seq_length = MAX_SEQ_LEN

print("\n=== BASELINE (stock abena, before fine-tuning) ===")
print("dev :", dev_eval(model))
print("test:", test_eval(model))
```

**What's happening:** this is the exact moment ABENA stops being "just a language model" and becomes something usable for search — `SentenceTransformer(...)` wraps the raw model in the Transformer→Pooling pipeline described in `How_ABENA_Was_Trained.md` Section 2 (this is explained further in Section 6 below).

Then — importantly — **it runs the exam on the model before any training happens at all.** This is the step that directly answers "did fine-tuning erase what it knew, or build on top of it?" — the un-fine-tuned model's dev/test scores get printed right here, in the same run, using the identical evaluation method as the "after" numbers at the end of the script. If you (or whoever ran this on Kaggle) still have the console output/logs from that run, this baseline print-out is the real before/after comparison — worth digging up if that question matters for the thesis.

---

## 5. Building the Training Set (lines 156–187)

```python
train_ds = Dataset.from_dict({
    "anchor":   [r["anchor"]   for r in train_rows],
    "positive": [r["positive"] for r in train_rows],
    "negative": [r["negative"] for r in train_rows],
})
```

**What's happening:** `Dataset` is from Hugging Face's `datasets` library (a general-purpose table-of-data format, not SBERT-specific) — it just turns the list of triples into a structured table with three columns, in the exact shape the trainer expects. Because `USE_MINED_NEGATIVES=True`, this uses the precomputed hard-negative triples directly — no on-the-fly negative mining needed (that's what the `HARD_NEGS` branch below it would do instead, using SBERT's own `mine_hard_negatives` utility, but it's switched off here since the negatives were already prepared in advance).

---

## 6. The Loss Function — Where the Actual Learning Rule Lives (lines 189–196)

```python
loss = losses.CachedMultipleNegativesRankingLoss(model, scale=SCALE, mini_batch_size=MINI_BATCH)
```

**What's happening — this is the single most important line in the whole script.** A "loss function" is the formula that scores *how wrong* the model's current answer is; training is just "repeatedly nudge the model's numbers to make this score smaller." `MultipleNegativesRankingLoss` (MNRL) is SBERT's implementation of the **in-batch negatives** contrastive-training idea from `How_ABENA_Was_Trained.md` Section 3: take a batch of `(anchor, positive)` pairs, and for each anchor, treat every *other* pair's positive in that same batch as a free negative example. With `BATCH_SIZE=128`, each anchor gets up to 127 free negatives this way — on top of the one explicit hard negative already supplied per triple.

**Why "Cached"?** Normally, computing embeddings for a batch of 128 sentences and then comparing all of them to each other requires holding all 128 in GPU memory simultaneously, which can run out of room. `CachedMultipleNegativesRankingLoss` is a memory-saving trick: it processes the batch in small chunks (`mini_batch_size=16` — the earlier `MINI_BATCH` config value) one at a time, but still computes the *same* mathematical result as if the whole batch of 128 had been compared at once. This is the exact technique named in the doc you had open earlier — *"Scaling Deep Contrastive Learning Batch Size under Memory Limited Setup"* (Gao et al., 2021) — now visible here as the actual line of code implementing it.

**What is `scale=20.0`?** Internally, this loss turns similarity scores into a probability distribution using a `softmax` (the standard way to turn a list of numbers into "how confident am I in each option" percentages that add up to 100%). `scale` is a multiplier applied before that softmax — a higher scale makes the model's confidence distribution sharper/more decisive, a lower scale makes it softer. 20.0 is simply the sentence-transformers library's own default, kept as-is here.

---

## 7. The Training Loop Itself (lines 198–237)

```python
args = SentenceTransformerTrainingArguments(
    output_dir=OUT_DIR,
    num_train_epochs=EPOCHS,
    per_device_train_batch_size=BATCH_SIZE,
    learning_rate=LR,
    lr_scheduler_type="cosine",
    fp16=(device == "cuda"),
    batch_sampler=BatchSamplers.NO_DUPLICATES,
    eval_strategy="steps", eval_steps=100,
    save_strategy="steps", save_steps=100, save_total_limit=2,
    load_best_model_at_end=True,
    metric_for_best_model="twi-dev_cosine_ndcg@10",
    greater_is_better=True,
    seed=SEED,
)

trainer = SentenceTransformerTrainer(
    model=model, args=args, train_dataset=train_ds, loss=loss, evaluator=dev_eval,
)
trainer.train()
```

A few settings worth calling out that weren't in the earlier table:

- **`lr_scheduler_type="cosine"`** — instead of using the same learning rate the whole time, it follows a smooth curve shaped like one hump of a cosine wave: ramps up during warmup, then gradually decays toward zero by the end of training. This is a standard modern default — it tends to land in a better final spot than a flat learning rate.
- **`fp16=True`** — do the math using 16-bit numbers instead of the usual 32-bit. Less numerically precise, but roughly half the memory and meaningfully faster on a GPU — a very standard trade-off for this kind of training, since the imprecision rarely matters in practice.
- **`batch_sampler=BatchSamplers.NO_DUPLICATES`** — remember, every *other* pair in a batch becomes a free "negative" for each anchor. If the same verse accidentally appeared twice in one batch (e.g. as both a real positive for one row and randomly grabbed as a "negative" for another), that would be a false, misleading negative. This setting guarantees no duplicate text ends up in the same batch, keeping every in-batch negative genuinely a negative.
- **`eval_strategy="steps", eval_steps=100`** — every 100 training steps, pause and run the dev-set exam, not just once at the very end. This is what makes `load_best_model_at_end=True` possible.
- **`metric_for_best_model="twi-dev_cosine_ndcg@10"`, `load_best_model_at_end=True`** — the trainer keeps a checkpoint every time it evaluates, and at the very end, loads back whichever checkpoint scored best on dev (by NDCG@10, explained in `How_ABENA_Was_Trained.md` Section 5) — not necessarily the very last one. This guards against **overfitting**: training loss can keep dropping even after the model starts getting *worse* at generalizing to unseen data, so "best on held-out dev data" is a more trustworthy stopping point than "trained the longest."

`SentenceTransformerTrainer` itself is SBERT's wrapper around Hugging Face's general-purpose `Trainer` class — it's the piece of code that actually runs the loop: grab a batch → compute embeddings → compute the loss → compute how each weight should change to reduce that loss (`backpropagation`) → nudge every weight slightly (`optimizer step`) → repeat, thousands of times, occasionally pausing to run the dev-set exam and save a checkpoint.

---

## 8. Final Evaluation and Saving (lines 239–249)

```python
model.save(FINAL_DIR)
shutil.make_archive(FINAL_DIR, "zip", FINAL_DIR)
```

**What's happening:** `model.save(...)` writes out everything needed to reload this exact model later — the underlying transformer weights, the pooling configuration, the tokenizer, and a small `README.md`/`modules.json` describing the setup (these are the exact files checked directly in the earlier conversation to confirm provenance). It's then zipped for downloading off Kaggle, to be unpacked locally into the project as `abena-twi-finetuned2/` and pointed to via `EMBEDDING_MODEL=abena-twi-finetuned2` in `.env`.

---

## 9. How This Script "Applies SBERT" — The Bigger Picture

Everything above is written using the `sentence_transformers` Python package end to end — not "SBERT-style" code, but literally the SBERT library's own classes, at every stage:

| Task | SBERT tool used |
|---|---|
| Turn a raw language model into something that produces one fingerprint per sentence | `SentenceTransformer(...)` — wraps the base model in a `Transformer` module + a `Pooling` module (mean pooling, as covered in `How_ABENA_Was_Trained.md`) |
| Define the training objective (pull matches together, push mismatches apart) | `losses.CachedMultipleNegativesRankingLoss(...)` |
| Turn a spreadsheet of raw training data into something the trainer understands | `Dataset` (from the related `datasets` library, used alongside SBERT) |
| Run the actual training loop, with checkpointing and evaluation built in | `SentenceTransformerTrainer` + `SentenceTransformerTrainingArguments` |
| Measure "how good is this model at finding the right answer among many candidates" | `InformationRetrievalEvaluator` |
| Save the trained model in a standard, reloadable format | `model.save(...)` |

**The reason this matters for the bigger project:** the *exact same* `SentenceTransformer(...)` loading call used here to train the model is also what `build_index.py` and the production scanner (`whisper_scanner_v3.py`) use to *load* the finished model at runtime. SBERT isn't just the training framework — it's also the format the production system expects the model to already be in. That's why `model.save(...)` producing a folder with `modules.json` + `config_sentence_transformers.json` + `1_Pooling/` isn't an implementation detail — it's the exact contract that lets a model trained on a Kaggle GPU notebook get dropped into this project's `.env` and just work, with no format-conversion step in between.

**One more SBERT concept worth naming explicitly, since it's easy to miss:** the *original* 2019 Sentence-BERT paper's whole point was exactly what Section 6 above does — take a BERT-family model that's good at individual-word tasks but bad at whole-sentence comparison, and fine-tune it with a contrastive objective (originally on labeled sentence pairs — "these two sentences mean the same/different things") so its pooled output becomes meaningful for direct comparison. This script is, in miniature, a fresh re-run of that exact recipe: same idea (BERT → contrastive fine-tuning → usable sentence embeddings), same library, just applied to Twi Bible verses instead of the paper's original English data.
