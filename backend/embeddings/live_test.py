"""Replay a sermon's ASR chunks through the fine-tuned me5-base-twi as a rolling
buffer (like StreamingScriptureDetector) and show its top-5 verses at each step.

This is the FAIR test of the fine-tuned embedding on live ASR — it skips the
scanner's number-normalisation, sliding-window fragmentation, and fusion
re-scoring, all of which are calibrated for abena and degrade this model.

    python -m backend.embeddings.live_test [--model ...] [--buffer-words 30]
"""
import os
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
os.environ.setdefault("OMP_NUM_THREADS", "4")
import argparse
import json
import sys
from collections import deque

import torch  # noqa  -- before faiss
from sentence_transformers import SentenceTransformer
import faiss
faiss.omp_set_num_threads(1)

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
META = os.path.join(_ROOT, "data", "indices", "me5-base-twi", "content_metadata.json")
INDEX = os.path.join(_ROOT, "data", "indices", "me5-base-twi", "content_index.faiss")
Q = "query: "

# the ASR chunks from the 2026-08-28 13:01 run (LM decoder on) — the Talents sermon
CHUNKS = [
    "saa kasa bebree yɛɛ wɔ torɔ sɛ m yi",
    "na sɛ m yi asekyerɛ nina a no sɛ",
    "asekyerɛ nyinaa no sɛ papa bi a wo",
    "papa bi a woo tu kwan na wɔgya a e a",
    "wo tu kwan na wɔgyaa hwea anaa no hwɛ sofoɔ",
    "anaa no hwa sofoɔ anaa talen sɛ wɔnhwɛ so",
    "na talen sɛ wɔn wira so kyerɛ wɔn mpo sɛ wɔmfa nkɔ yɛ",
    "a wo mpo sɛ wɔmfa nkɔ yɛ adwuma mo ba a wɔkɔeɛ no di ɛkan yɛ",
    "a m o ba a wo kɔ ɛ na ɔdi ɛkan yɛ ma no num a",
    "a num papa a baa ɔ ho te a ma na du a ɔ tɔ so",
    "ka a ho nte ɔmaana du a ɔtɔ so na ɔman no bie bier nke a ho",
    "n o ma a no bie bi ka a ho a ɔnya a nan na na yɛ ma a no",
    "ɔnyaa nan na ne yɛ maa no baako no ɔhwɛeɛ no si",
    "n a ko no ɔhwɛeɛ no si ɔde kɔsie yi na agya",
    "kɔ sie yi na agya ne baeɛ no a ne sum",
    "a ne baeɛ no a ne sum ne kye na ne ɔka kyerɛ wo",
    "ne te na ne ɔka kyerɛɛ wɔn nyinaa no sɛ wo a memaa wʼanum",
    "no nyina no sɛ wo a bemaa wʼanum wo de anum kaa ho nhyira nka ho",
]
TALENTS = {("Mateo", 25, v) for v in range(14, 31)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=os.path.join(_ROOT, "me5-base-twi-finetuned"))
    ap.add_argument("--buffer-words", type=int, default=30)
    ap.add_argument("--tail-after-emit", type=int, default=4)
    args = ap.parse_args()

    model = SentenceTransformer(args.model, device="mps")
    idx = faiss.read_index(INDEX)
    meta = json.load(open(META, encoding="utf-8"))
    ref = lambda m: f"{m['canonical_book']} {m['chapter']}:{m['verse']}"
    print(f"model {args.model}\nindex {idx.ntotal} verses  buffer={args.buffer_words} words\n")

    buf = deque(maxlen=args.buffer_words)
    for i, chunk in enumerate(CHUNKS):
        for w in chunk.split():
            buf.append(w)
        text = " ".join(buf)
        q = model.encode([Q + text], normalize_embeddings=True).astype("float32")
        sc, ii = idx.search(q, 5)
        rank_all = idx.search(q, idx.ntotal)[1][0]
        tr = next(((r + 1, ref(meta[j])) for r, j in enumerate(rank_all)
                   if (meta[j]["canonical_book"], meta[j]["chapter"], meta[j]["verse"]) in TALENTS), None)
        top = [(ref(meta[j]), float(sc[0][k])) for k, j in enumerate(ii[0])]
        star = "  *** parable in top-5 ***" if any(r.startswith("Mateo 25:") for r, _ in top) else ""
        print(f"[chunk {i:2d}]  buffer: {text}")
        print("   top-5: " + " | ".join(f"{r} {s:.2f}" for r, s in top) + star)
        if tr:
            print(f"   first Talents verse: rank {tr[0]}  ({tr[1]})")
        print()


if __name__ == "__main__":
    main()
