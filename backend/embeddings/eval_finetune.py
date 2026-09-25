"""Evaluate the fine-tuned me5-base:
  1. build data/indices/me5-base-twi/  (same 31,170-verse set as the other indices)
  2. held-out translation-pair retrieval  (fine-tuned vs stock me5-base)
  3. the 6 sermon transcripts  (parable-verse rank vs stock me5-base / abena)

    python -m backend.embeddings.eval_finetune [--model me5-base-twi-finetuned]
"""
import os
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
os.environ.setdefault("OMP_NUM_THREADS", "4")
import argparse
import json
import sys
import numpy as np
import torch  # noqa  -- before faiss (macOS libomp segfault)
from sentence_transformers import SentenceTransformer
import faiss
faiss.omp_set_num_threads(1)

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PAIRS = os.path.join(_ROOT, "data", "embeddings", "me5base_twi_pairs")
REF_META = os.path.join(_ROOT, "data", "indices", "me5-large", "content_metadata.json")
Q, D = "query: ", "passage: "

SERMON = [
    ("asr-0",  "saa kasa bebree yɛɛ wɔ torɔ sɛ m yi",                          None),
    ("asr-3",  "papa bi a woo tu kwan na wɔgya a e a",                          (25, 14)),
    ("asr-4",  "wo tu kwan na wɔgyaa hwea anaa no hwɛ sofoɔ",                   (25, 14)),
    ("asr-7",  "a wo mpo sɛ wɔmfa nkɔ yɛ adwuma mo ba a wɔkɔeɛ no di ɛkan yɛ",  (25, 16)),
    ("asr-12", "ɔnyaa nan na ne yɛ maa no baako no ɔhwɛeɛ no si",              (25, 18)),
    ("asr-16", "ne te na ne ɔka kyerɛɛ wɔn nyinaa no sɛ wo a memaa wʼanum",    (25, 20)),
]
TALENTS = {("Mateo", 25, v) for v in range(14, 31)}


def build_index(model, meta, out_dir):
    texts = [D + m["text"] for m in meta]
    V = model.encode(texts, normalize_embeddings=True, batch_size=64,
                     show_progress_bar=True).astype("float32")
    idx = faiss.IndexFlatIP(V.shape[1])
    idx.add(V)
    os.makedirs(out_dir, exist_ok=True)
    faiss.write_index(idx, os.path.join(out_dir, "content_index.faiss"))
    with open(os.path.join(out_dir, "content_metadata.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False)
    return idx


def held_out(model, idx, meta):
    rows = [json.loads(l) for l in open(os.path.join(PAIRS, "test.jsonl"), encoding="utf-8")]
    # index the DB verse for each test ref; query with its Contemporary rendering
    ref_to_row = {(m["canonical_book"], m["chapter"], m["verse"]): i for i, m in enumerate(meta)}
    hit1 = hit5 = hit10 = n = 0
    for r in rows:
        b, cv = r["ref"].rsplit(" ", 1)
        c, v = map(int, cv.split(":"))
        gold = ref_to_row.get((b, c, v))
        if gold is None:
            continue
        n += 1
        q = model.encode([r["anchor"]], normalize_embeddings=True).astype("float32")
        _, ii = idx.search(q, 10)
        ii = list(ii[0])
        hit1 += gold == ii[0]
        hit5 += gold in ii[:5]
        hit10 += gold in ii
    print(f"held-out translation pairs (n={n}):  recall@1 {hit1/n:.3f}  @5 {hit5/n:.3f}  @10 {hit10/n:.3f}")


def sermon(model, idx, meta):
    ref = lambda m: f"{m['canonical_book']} {m['chapter']}:{m['verse']}"
    for cid, text, tgt in SERMON:
        q = model.encode([Q + text], normalize_embeddings=True).astype("float32")
        sc, ii = idx.search(q, idx.ntotal)
        top = [(ref(meta[i]), float(sc[0][k])) for k, i in enumerate(ii[0][:8])]
        tr = next(((k + 1, ref(meta[i]), float(sc[0][k])) for k, i in enumerate(ii[0])
                   if (meta[i]["canonical_book"], meta[i]["chapter"], meta[i]["verse"]) in TALENTS), None)
        print(f"\n[{cid}] {text!r}")
        for k, (r, s) in enumerate(top, 1):
            mk = "  <-- Talents" if r.startswith("Mateo 25:") else ""
            print(f"   {k}. {r:<20} {s:.4f}{mk}")
        if tr:
            print(f"   first Talents verse: rank {tr[0]}/{idx.ntotal}  ({tr[1]}, {tr[2]:.4f})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=os.path.join(_ROOT, "me5-base-twi-finetuned"))
    ap.add_argument("--out", default=os.path.join(_ROOT, "data", "indices", "me5-base-twi"))
    ap.add_argument("--reindex", action="store_true", help="force rebuild the index")
    args = ap.parse_args()

    meta = json.load(open(REF_META, encoding="utf-8"))
    print(f"model: {args.model}   verses: {len(meta):,}")
    model = SentenceTransformer(args.model, device="mps")

    ipath = os.path.join(args.out, "content_index.faiss")
    if args.reindex or not os.path.exists(ipath):
        print("building index ...")
        idx = build_index(model, meta, args.out)
    else:
        idx = faiss.read_index(ipath)
        meta = json.load(open(os.path.join(args.out, "content_metadata.json"), encoding="utf-8"))
    print(f"index: {idx.ntotal} verses  dim {idx.d}\n")

    held_out(model, idx, meta)
    sermon(model, idx, meta)


if __name__ == "__main__":
    main()
