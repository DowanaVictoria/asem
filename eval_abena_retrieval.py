# ============================================================================
#  Evaluate a fine-tuned ABENA — FULL-CORPUS retrieval
# ============================================================================
#  Paste this whole thing into one Kaggle / Jupyter cell and run. No argparse,
#  no CLI flags — just edit the CONFIG block below.
#
#  It encodes the WHOLE Twi Bible (~31k verses) with each model, then for a set
#  of (garbled query, correct verse) pairs reports where the correct verse lands
#  in the ranking. Rank 1 = perfect; rank 900 = buried. This is the number the
#  live scanner actually faces — the training script's dev/test eval only ranks
#  among ~200 verses, which is far easier.
#
#  Needs (Kaggle: add to the dataset; local: already in the repo):
#     twi_bible.db        pairs.test.jsonl   (pairs.test.jsonl is optional)
# ============================================================================
import glob
import json
import os
import sqlite3

# ─── CONFIG — edit these ────────────────────────────────────────────────────
MODEL     = "abena-twi-finetuned"                       # local dir, /kaggle/working/... , or a HF id
BASELINE  = "Ghana-NLP/abena-base-asante-twi-uncased"   # compare against ("" to skip)
TESTSET   = "pairs.test.jsonl"                          # "" to use only the built-in probes
N_SAMPLE  = 0                                           # sample this many test pairs (0 = all)
OUT_CSV   = "eval_results.csv"                          # "" to skip writing a CSV
# ────────────────────────────────────────────────────────────────────────────

os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

import numpy as np
import torch
from sentence_transformers import SentenceTransformer

try:
    torch.backends.mps.is_available = lambda: False     # MPS segfaults on some Macs
except Exception:
    pass
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
print("device:", DEVICE)


def locate(name, extra=()):
    """Find a file by trying: as-given, cwd, /kaggle/input/**, ./data/, and `extra`."""
    for p in (name, os.path.join(os.getcwd(), name), os.path.join("data", name), *extra):
        if p and os.path.exists(p):
            return p
    hits = glob.glob(f"/kaggle/input/**/{os.path.basename(name)}", recursive=True)
    return hits[0] if hits else None


def resolve_model(m):
    """A HF id (has '/', e.g. 'org/model') is used as-is. Otherwise look for a
    local directory by that name — and if only a matching .zip is found
    (e.g. Kaggle's own abena-twi-finetuned.zip output), unzip it first."""
    if "/" in m and not os.path.isdir(m) and not os.path.exists(m + ".zip"):
        return m

    name = os.path.basename(m.rstrip("/"))
    for p in (m, os.path.join(os.getcwd(), name), os.path.join("/kaggle/working", name)):
        if os.path.isdir(p):
            return p
    dir_hits = [d for d in glob.glob(f"/kaggle/**/{name}", recursive=True) if os.path.isdir(d)]
    if dir_hits:
        return dir_hits[0]

    # not a directory anywhere — look for a .zip with this name and extract it
    import zipfile
    zip_hits = ([p for p in (m + ".zip", os.path.join(os.getcwd(), name + ".zip"),
                             os.path.join("/kaggle/working", name + ".zip")) if os.path.exists(p)]
                + glob.glob(f"/kaggle/**/{name}.zip", recursive=True))
    if zip_hits:
        extract_to = os.path.join("/kaggle/working" if os.path.isdir("/kaggle/working") else os.getcwd(),
                                  name)
        print(f"  unzipping {zip_hits[0]} -> {extract_to}")
        with zipfile.ZipFile(zip_hits[0]) as zf:
            zf.extractall(extract_to)
        # a zip made with shutil.make_archive of a directory extracts flat
        # (files directly under extract_to); if it instead has one wrapper
        # folder inside, descend into it.
        entries = os.listdir(extract_to)
        if len(entries) == 1 and os.path.isdir(os.path.join(extract_to, entries[0])):
            extract_to = os.path.join(extract_to, entries[0])
        return extract_to

    raise FileNotFoundError(
        f"Couldn't find a local model directory or .zip named {name!r}. "
        f"Checked cwd, /kaggle/working, /kaggle/input. If {m!r} was meant as a "
        f"HuggingFace model id it must contain '/', e.g. 'org/model-name'."
    )


# ─── USFM 3-letter code -> Twi book name in twi_bible.db ────────────────────
USFM2TWI = {
    "GEN": "Gyenesis", "EXO": "Eksodɔs", "LEV": "Lewitikɔs", "NUM": "Numeri",
    "DEU": "Deuteronomium", "JOS": "Yosua", "RUT": "Rut", "1SA": "1 Samuel",
    "2SA": "2 Samuel", "1KI": "1 Ahemfo", "1CH": "1 Berɛsosɛm", "2CH": "2 Berɛsosɛm",
    "EZR": "Esra", "NEH": "Nehemia", "EST": "Ester", "JOB": "Hiob", "PSA": "Nnwom",
    "PRO": "Mmebusɛm", "ECC": "Ɔsɛnkafoɔ", "ISA": "Yesaia", "JER": "Yeremia",
    "LAM": "Kwadwom", "EZK": "Hesekiel", "DAN": "Daniel", "HOS": "Hosea",
    "JOL": "Yoel", "AMO": "Amos", "OBA": "Obadia", "MIC": "Mika", "NAM": "Nahum",
    "HAB": "Habakuk", "ZEP": "Sefania", "HAG": "Hagai", "ZEC": "Sakaria",
    "MAL": "Malaki", "MAT": "Mateo", "MRK": "Marko", "LUK": "Luka", "JHN": "Yohane",
    "ACT": "Asomafoɔ", "ROM": "Romafoɔ", "1CO": "1 Korintofoɔ", "2CO": "2 Korintofoɔ",
    "GAL": "Galatifoɔ", "EPH": "Efesofoɔ", "PHP": "Filipifoɔ", "COL": "Kolosefoɔ",
    "2TH": "2 Tesalonikafoɔ", "1TI": "1 Timoteo", "2TI": "2 Timoteo", "TIT": "Tito",
    "PHM": "Filemon", "HEB": "Hebrifoɔ", "JAS": "Yakobo", "1PE": "1 Petro",
    "2PE": "2 Petro", "1JN": "1 Yohane", "2JN": "2 Yohane", "3JN": "3 Yohane",
    "JUD": "Yuda", "REV": "Adiyisɛm",
}

# ─── built-in probes:  (label, query, target) ──────────────────────────────
#  target = (book, chapter, verse)  or  (book, chapter, v_lo, v_hi) for a range
#  (a range hit = the top result lands anywhere in v_lo..v_hi — right for a
#   sermon retelling a whole parable rather than quoting one verse)
BUILTIN = [
    ("garbled ASR + paraphrase",
     "papa bi a woo tu kwan na wɔgyaa nkoa anaa no hwɛsofoɔ talen sɛ wɔnhwɛ so",
     ("Mateo", 25, 14, 30)),
    ("garbled ASR chunk",
     "na talen sɛ wɔn wira so kyerɛ wɔn mpo sɛ wɔmfa nkɔ yɛ",
     ("Mateo", 25, 14, 30)),
    ("clean paraphrase",
     "onipa bi a ɔretu kwan akɔ ɔman foforɔ so na ɔde ne nkoa hwɛso maa wɔn sika",
     ("Mateo", 25, 14)),
    ("near-verbatim verse",
     "Na ɛte sɛ onipa bi a ɔretu kwan akɔ baabi na ɔfrɛɛ ɔno ara ne nkoa na ɔde deɛ ɔwɔ hyɛɛ wɔn nsa",
     ("Mateo", 25, 14)),
    ("spoken reference",
     "Yohane ti mmiɛnsa nkyekyɛm du nsia",
     ("Yohane", 3, 16)),
    ("famous quote — Ps 23:1",
     "Awurade yɛ me hwɛfoɔ minni hia biara",
     ("Nnwom", 23, 1)),
]

RANKS_AT = (1, 5, 10, 20, 50)


# ─── load corpus ───────────────────────────────────────────────────────────
db_path = locate("twi_bible.db")
if db_path is None:
    raise FileNotFoundError("twi_bible.db not found — add it to the Kaggle dataset (or run from the repo)")
_conn = sqlite3.connect(db_path)
_rows = _conn.execute("SELECT book, chapter, verse, text FROM verses ORDER BY id").fetchall()
_conn.close()
META = [(b, c, v) for b, c, v, _ in _rows]
TEXTS = [t for *_, t in _rows]
print(f"corpus: {len(TEXTS)} verses from {db_path}")

# ─── assemble the test cases ──────────────────────────────────────────────
cases = list(BUILTIN)
if TESTSET:
    ts = locate(TESTSET)
    if ts:
        rows = [json.loads(l) for l in open(ts, encoding="utf-8")]
        if N_SAMPLE:
            import random
            random.seed(0)
            rows = random.sample(rows, min(N_SAMPLE, len(rows)))
        added = 0
        for row in rows:
            parts = row.get("ref", "").split()
            if len(parts) != 2 or ":" not in parts[1]:
                continue
            book = USFM2TWI.get(parts[0].upper())
            ch, vs = parts[1].split(":")
            if book:
                cases.append((f"testset {row['ref']}", row["anchor"], (book, int(ch), int(vs))))
                added += 1
        print(f"testset: +{added} cases from {ts}")
    else:
        print(f"testset: {TESTSET!r} not found — using built-in probes only")


def rank_of(sims, target):
    order = np.argsort(-sims)
    want = ({(target[0], target[1], v) for v in range(target[2], target[3] + 1)}
            if len(target) == 4 else {target})
    for r, i in enumerate(order, 1):
        if META[i] in want:
            return r
    return None                                   # target verse not in this (incomplete) DB


def run(model_id):
    resolved = resolve_model(model_id)
    print(f"\n=== {model_id}  ->  {resolved} ===")
    m = SentenceTransformer(resolved, device=DEVICE)
    corpus = m.encode(TEXTS, batch_size=128, normalize_embeddings=True,
                      show_progress_bar=True, convert_to_numpy=True).astype("float32")
    q = m.encode([c[1] for c in cases], batch_size=64, normalize_embeddings=True,
                 convert_to_numpy=True).astype("float32")
    out = []
    for (label, query, target), qe in zip(cases, q):
        out.append({"label": label, "query": query, "target": target,
                    "rank": rank_of(corpus @ qe, target)})
    return out


def summarize(name, results):
    ranks = [r["rank"] for r in results if r["rank"] is not None]
    n, total = len(ranks), len(results)
    print(f"\n--- {name}   ({n} answerable / {total} cases) ---")
    if not ranks:
        print("  no target verse is present in the DB")
        return
    for k in RANKS_AT:
        h = sum(1 for r in ranks if r <= k)
        print(f"  recall@{k:<3}: {h}/{n} = {h / n:.3f}")
    print(f"  MRR@10     : {sum(1.0 / r for r in ranks if r <= 10) / n:.3f}")
    print(f"  median rank: {int(np.median(ranks))}   mean rank: {np.mean(ranks):.0f}")


# ─── go ───────────────────────────────────────────────────────────────────
all_results = {MODEL: run(MODEL)}
if BASELINE:
    all_results[BASELINE] = run(BASELINE)

print("\n" + "=" * 70)
for name, res in all_results.items():
    summarize(name, res)

print("\n" + "=" * 70)
print("built-in probes — rank of the target verse (lower = better):")
hdr = f"{'case':<26}"
for name in all_results:
    hdr += f"{name.split('/')[-1][:20]:>22}"
print(hdr)
for i, (label, _, _) in enumerate(BUILTIN):
    line = f"{label:<26}"
    for name in all_results:
        r = all_results[name][i]["rank"]
        line += f"{(str(r) if r else '—'):>22}"
    print(line)

if OUT_CSV:
    import csv
    with open(OUT_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["model", "label", "rank", "query", "target"])
        for name, res in all_results.items():
            for r in res:
                w.writerow([name, r["label"], r["rank"], r["query"], r["target"]])
    print(f"\nwrote {OUT_CSV}")
