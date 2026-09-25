# How ABENA Was Trained

*A plain-English walkthrough of how the Twi embedding model in this project was built and fine-tuned — written so someone with no machine-learning background can follow it, with every term explained the first time it comes up.*

---

## 1. What Is ABENA, and Why Does This Project Need It?

**ABENA** (`Ghana-NLP/abena-base-asante-twi-uncased`) is a language model for Twi (specifically the Asante dialect), built on an architecture called **BERT**. Its job, as originally trained by its creators, was to be very good at one specific game: given a Twi sentence with a word blanked out, guess the missing word. Do that game millions of times over a huge pile of Twi text, and the model ends up learning a lot about how Twi words relate to each other — grammar, common phrases, which words tend to appear near which other words.

This project needs something different from that: given a sentence someone *spoke* (a rough paraphrase, possibly garbled by imperfect speech recognition), find the one verse out of **31,104** verses in the whole Twi Bible that it's most likely talking about. That's a **semantic search** problem — you need to compare the *meaning* of two pieces of text and get a number back saying "these are 92% similar in meaning" or "these are basically unrelated."

Confirmed directly from the model's own configuration file (`config.json`): ABENA is a standard `BertForMaskedLM`, 768-dimensional hidden size, roughly 110 million learned numbers ("parameters") — a normal, mid-sized BERT model, not already built for the search job this project needs it for.

---

## 2. The Problem: Why You Can't Just Use ABENA As-Is

Here's the part that surprises most people the first time they hear it: **a BERT model that's good at the fill-in-the-blank game is, by default, actually bad at "how similar are these two whole sentences" — even though it feels like it should just naturally know.**

Why? BERT produces one vector (a list of numbers — think of it as a sentence's "fingerprint," positioned somewhere in a huge multi-dimensional space) *per word*, not one for the whole sentence. The usual trick to get a single sentence-level fingerprint is to average all its word-fingerprints together — this is called **mean pooling**. The problem is that a model trained only on the fill-in-the-blank game was never taught that this averaged fingerprint needs to mean anything sensible on its own. In practice, when you do this with a raw, untouched BERT model, something called **anisotropy** happens: almost *every* sentence's fingerprint ends up crammed into a narrow little cone of that space, all pointing in roughly the same direction. The practical result, checked directly in this project: two *completely unrelated* Twi sentences come out scoring around **87% similar** to each other. That's nearly useless — if everything looks 87% similar, you can't tell a matching verse from a random one.

**Analogy:** imagine you're asked to sort a huge box of photos by which ones show similar-looking rooms — but every photo in the box has been taken through the exact same slightly-foggy lens filter, so every single photo looks like it's roughly the same shade of grey-blue, no matter what room is actually in it. Technically each photo is still different if you look *really* closely, but the "obvious" similarity signal (color) is useless for sorting them, because the fog swamps it. That fog is anisotropy. Fine-tuning is wiping the fog off the lens.

---

## 3. What "Training" Actually Means Here: Contrastive Learning

The fix used throughout this project is called **contrastive fine-tuning** — and the core idea is simple, even though the name sounds technical.

You show the model *pairs* (or *triples*) of text:
- An **anchor** — the "question," e.g. a rough spoken paraphrase.
- A **positive** — the correct matching Bible verse text.
- Sometimes also a **negative** — a verse text that is *not* the right match.

The training process then nudges the model's internal numbers so that:
- The anchor's fingerprint and the positive's fingerprint get pulled **closer together** in that big multi-dimensional space.
- The anchor's fingerprint and any negative examples get pushed **further apart**.

Do this over and over, thousands of times, across many different anchor/positive/negative triples, and the model gradually learns a much more useful arrangement of that space — one where "similar meaning" reliably corresponds to "close together," which is exactly what a similarity search needs.

**A specific trick used here: in-batch negatives.** Instead of hand-picking a "wrong" verse for every single anchor, the actual method used — called **MultipleNegativesRankingLoss** (and, for the current production model, a scaled-up version called **CachedMultipleNegativesRankingLoss**) — is cleverer: it processes many anchor/positive pairs together in one batch, and for each anchor, it treats *every other pair's positive in that same batch* as an automatic negative example. If a training batch has 128 pairs, each anchor effectively gets up to 127 negative examples "for free," with no need to hand-label any of them as wrong. Bigger batches mean more negatives per anchor, which is a stronger training signal — which is exactly why the current production model's training used a large batch (128) via the "Cached" version of this method (it processes the batch in smaller memory-sized chunks internally so a big batch still fits on one GPU), a technique from a paper called *"Scaling Deep Contrastive Learning Batch Size under Memory Limited Setup"* (Gao, Zhang, Han & Callan, 2021) — this citation is pulled directly from the trained model's own saved documentation, not from memory.

On top of those free, random in-batch negatives, this project went a step further and deliberately mined **hard negatives** for each anchor — wrong verses chosen specifically because they're lexically *close* to the right answer, which teaches a sharper boundary than random negatives alone can. That process is covered in detail in Step 2 below.

---

## 4. The Project's Actual Training Journey

### Step 1 — building the training data: two real Bible translations, aligned verse by verse

The training pairs did **not** come from two spoken dialects. They came from **two different written editions of the Asante Twi Bible**, matched up verse by verse:

- **Anchor** (the "rough" side) — text pulled from `asante-twi/`, a folder of ASR transcripts: one `.txt` file per verse, produced by running speech recognition over audio readings of an **older** edition of the Asante Twi Bible. This wording is lower-case, has no punctuation, and carries the kind of wording/phrasing quirks real ASR output has.
- **Positive** (the "correct match" side) — the same verse's text taken from the ***New Revised Asante Twi Bible*** (Bible Society of Ghana, 2012), parsed out of the official PDF. This wording is properly cased and punctuated — a clean, modern re-translation of the same verse.

Because these are two genuinely independent translations of the same verse — not just two readings of identical text — they naturally differ in wording, sometimes substantially, which is exactly the kind of "same meaning, different words" signal contrastive training needs. The build script (`build_pairs.py`) matched **21,622** ASR-transcribed verses against **31,103** parsed verses from the revised Bible by their book/chapter/verse reference, producing **21,486** aligned pairs (only 1 verse reference, Exodus 20:21, had no match — a numbering gap in the source PDF).

These were split by book, matching the ASR data's own folder structure — **dev = the book of Ezra (201 pairs)**, **test = the book of Colossians (64 pairs)**, everything else (**21,221 pairs**) for training. A "clean" high-precision subset was also kept (pairs where the two wordings share at least some vocabulary, and aren't wildly different lengths) — 19,555 training pairs, 178 dev, 53 test.

### Step 2 — mining hard negatives

A "negative" example (a wrong-answer verse, used to teach the model what *not* to consider a match) can be easy or hard. A **random** wrong verse is an *easy* negative — almost any two random Bible verses are already unrelated enough that the model doesn't learn much from being told they're different. A **hard** negative is a wrong verse that's lexically similar enough to be genuinely confusable — forcing the model to learn a sharper, more precise boundary between "similar wording, different meaning" and "similar wording, same meaning."

This project built its hard negatives with `build_hard_negatives.py`, using a classic lexical-search algorithm called **BM25** (the same family of algorithm behind many search engines, scoring how well a query's words match a candidate document — no neural network involved, deliberately kept simple and independent of the model being trained). For each ASR anchor, it searched the top 200 candidate verses by BM25 score and kept **up to 3** as valid hard negatives, but only if they passed several honesty checks:

- Must be a genuinely different verse — not just a neighboring verse (excludes anything within 2 verses of the correct one in the same chapter, which are often thematically continuous).
- Must not be a near-duplicate wording of the real answer (word-overlap below a set threshold), which filters out **parallel passages** — different verses that happen to say almost the same thing (a real risk in the Bible, e.g. two Gospels describing the same event in near-identical words).
- Must have at least 4 distinct words, and not be too similar to the *other* negatives already chosen for that same anchor.
- Could only be drawn from the clean training split — never from the held-out dev/test verses, to avoid accidentally leaking test answers into training.

This produced **58,664** training rows in the format (anchor, positive, negative) — each of the 19,555 clean training pairs contributing up to 3 rows, one per valid hard negative found for it.

### Step 3 — training the current production model (`abena-twi-finetuned2`)

The model actually wired into this project right now (`EMBEDDING_MODEL=abena-twi-finetuned2` in `.env`) was trained on exactly that 58,664-row hard-negative dataset, using a training script (`kaggle_finetune_abena.py`) run on a Kaggle GPU notebook. Every setting below is confirmed two independent ways — it matches both the training script's own configuration *and* the numbers recorded in the trained model's own saved report (`abena-twi-finetuned2/README.md`), so there's no ambiguity about what actually ran.

| Setting | Value |
|---|---|
| Base model | `Ghana-NLP/abena-base-asante-twi-uncased` |
| Training data | 58,664 (anchor, positive, negative) triples — see Steps 1–2 above |
| Loss function | `CachedMultipleNegativesRankingLoss` (scale 20.0 — see glossary) |
| Batch size | 128 (train and eval); processed 16 at a time internally to fit GPU memory |
| Epochs | 5 |
| Learning rate | 2e-5, cosine schedule, 10% warm-up |
| Max sequence length | 128 tokens |
| Random seed | 33 (fixed, for a reproducible run) |
| Precision | fp16 (half-precision — faster, less memory) |
| Hardware | Kaggle GPU notebook (single NVIDIA T4) |
| Training time | 2.0 hours |
| Output | 768-dimensional sentence vectors, mean-pooled |

**How the training progressed** (a sample of the actual logged training loss — a number that should trend downward as the model learns; lower means its predictions on the training data are getting more confidently correct):

| Training step | Loss |
|---|---|
| 25 | 3.85 |
| 200 | 0.20 |
| 500 | 0.05 |
| 1,000 | 0.016 |
| 2,000 | 0.010 |
| 4,825 (final, best checkpoint) | 0.0089 |

That's a genuinely healthy curve — a big, fast drop at the start (the model quickly learning the obvious, easy patterns), then a long, slow, steady improvement (the model gradually cleaning up harder edge cases) — exactly the shape you want to see, not a warning sign.

**Final evaluation results, measured on held-out data the model never trained on:**

| Metric | Dev set | Test set |
|---|---|---|
| Top-1 accuracy (correct verse ranked #1) | 96.5% | 95.3% |
| Top-5 accuracy | 99.0% | 100% |
| NDCG@10 (ranking quality, explained below) | 0.982 | 0.983 |
| MRR@10 (explained below) | 0.977 | 0.977 |

---

## 5. How to Actually Read These Numbers

A few terms above are worth unpacking plainly, since "accuracy@1" and "NDCG@10" aren't self-explanatory:

- **Top-1 accuracy (`accuracy@1`)** — out of every test question asked, what fraction of the time was the *single best-ranked* answer the actually-correct verse? 96.5% means: give it 1,000 test sentences, and about 965 of them get the exact right verse as the #1 result.
- **Top-5 accuracy (`accuracy@5`)** — same idea, but counts it as a "win" if the correct verse shows up *anywhere* in the top 5 guesses, not just first place. This matters practically here because this project's real detection pipeline shows an operator several candidates, not just one — see `LLM_RERANK_CANDIDATES` in the config.
- **MRR (Mean Reciprocal Rank)** — a stricter version of "how close to first place was the right answer, on average?" If the correct answer is always rank 1, MRR = 1.0 (perfect). If it's usually rank 2, MRR drops to around 0.5. A score of 0.977 means the right answer is almost always landing in first or second place, very rarely further down.
- **NDCG (Normalized Discounted Cumulative Gain)** — similar spirit to MRR, but designed for cases where there could be more than one "good enough" answer and being *close* to the top still counts for something, just less than being exactly first. A score of 0.982 (out of a maximum possible 1.0) means the overall ranking quality is very close to ideal.

---

## 6. So Did This Actually Fix the Problem?

This is the honest, important part, and it's worth stating plainly rather than just celebrating a 96.5% number: **the 96.5%/95.3% figures above are measured on this model's own held-out training-style data — clean, well-formed text pairs of exactly the kind it was trained on.** That is a real and legitimate result, but it is a *different*, easier test than "how well does this do on messy, real, live, garbled sermon speech?"

Separate diagnostic testing done across this whole project (see `project_faiss_llm_divergence.md` and the sermon-retrieval diagnosis notes) found something that still holds true and matters more for real-world use:

- On a **clean paraphrase** of a Bible verse (no speech-recognition garbling at all), *every* embedding model tested — the original untouched ABENA and every fine-tuned version — already gets the right verse ranked #1. Fine-tuning doesn't need to fix this; it was never broken.
- The real, dominant cause of wrong or missed verse detections in this project isn't the embedding model at all — it's **ASR transcription noise**: the speech-to-text step mishearing or garbling words before the search even starts. A perfect search engine still can't find the right answer if the question it's given is badly mangled.
- Fine-tuning ABENA genuinely helped on the *specific* trained task and on *moderately* noisy input. But an earlier fine-tune in this same lineage — trained on the same anchor/positive pairs from Step 1, *before* the hard-negative mining in Step 2 was added — was found to make things measurably **worse** on the *heaviest* ASR noise: one specific garbled test phrase's correct verse dropped from rank 1,016 to rank 2,181 after that fine-tuning, a real, measured regression on exactly the hardest inputs. Whether hard-negative mining (used in the current `abena-twi-finetuned2`) changed that specific weakness hasn't been directly re-tested — worth checking before assuming it's fixed.

**The conclusion this project reached, stated plainly:** the embedding model's training is solid and well-executed, and its evaluation numbers are genuinely strong on the task it was trained for — but the bigger lever for real, live accuracy isn't a better-trained embedding model, it's fixing the noisy transcription *before* it ever reaches the search step (see `backend/llm/corrector.py` and `backend/scanner/lexical_snap/` in this project — an LLM correction pass and a rule-based Twi-ASR word-corrector, respectively, both aimed at that upstream problem instead).

---

## 7. Quick Glossary

| Term | Plain-English meaning |
|---|---|
| BERT | A type of language model trained by guessing blanked-out words in a sentence |
| Fine-tuning | Training a model further, starting from what it already knows, for a specific new job |
| Embedding / vector | A list of numbers representing a piece of text's meaning as a point in space |
| Anisotropy | A defect where nearly all sentence fingerprints end up crowded in one small region, making similarity scores nearly useless |
| Mean pooling | Averaging all of a sentence's word-level fingerprints into one sentence-level fingerprint |
| Contrastive learning | Training that pulls matching examples' fingerprints together and pushes mismatched ones apart |
| Anchor / positive / negative | The three roles in one training example: the question, the correct answer, and a wrong answer |
| In-batch negatives | Getting "wrong answer" training examples for free, by using other examples already in the same batch |
| Hard negative | A deliberately chosen wrong answer that's lexically close to the right one, to sharpen the model's boundary more than a random wrong answer would |
| BM25 | A decades-old, non-neural text search algorithm that scores how well a query's words match a document — used here purely to find lexically-similar candidate verses for hard-negative mining |
| Batch size | How many training examples are processed together at once before the model updates itself |
| Epoch | One full pass through the entire training dataset |
| Learning rate | How big a step the model takes when correcting itself after each batch — too big and it overshoots, too small and it learns too slowly |
| Loss | A single number scoring how wrong the model's current guesses are — training tries to make this go down |
| Top-1 / Top-5 accuracy | How often the correct answer appears in 1st place / anywhere in the top 5 guesses |
| Held-out / test set | Data the model never saw during training, used to honestly check how well it actually learned |
