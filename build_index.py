# #!/usr/bin/env python3
# """
# Build FAISS scripture indices for a selected embedding model.

# Usage:
#     python build_index.py --model me5-large   # recommended
#     python build_index.py --model me5-base
#     python build_index.py --model minilm

# Output is saved to:
#     data/indices/{model_key}/content_index.faiss
#     data/indices/{model_key}/content_metadata.json
#     data/indices/{model_key}/reference_index.faiss
#     data/indices/{model_key}/reference_metadata.json

# After running, set EMBEDDING_MODEL={model_key} in your .env.
# """

# import argparse
# import json
# import logging
# import os
# import sqlite3

# import faiss
# import numpy as np
# from sentence_transformers import SentenceTransformer

# logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
# log = logging.getLogger("build_index")

# # ── Model registry (must mirror whisper_scanner_v2.py) ───────────────────────

# EMBEDDING_MODELS = {
#     "minilm": {
#         "model_id": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
#         "dim": 384,
#         "doc_prefix": None,
#     },
#     "me5-large": {
#         "model_id": "intfloat/multilingual-e5-large-instruct",
#         "dim": 1024,
#         "doc_prefix": None,  # instruct variant: no prefix for documents
#     },
#     "me5-base": {
#         "model_id": "intfloat/multilingual-e5-base",
#         "dim": 768,
#         "doc_prefix": "passage: ",
#     },
# }

# BIBLE_DB_PATH = "data/twi_bible.db"
# BATCH_SIZE = 128

# # Book name variants — used to generate reference string variations
# BOOK_VARIANTS = {
#     "Gyenesis": ["genesis", "gyenesis", "jenesis"],
#     "Eksodɔs": ["eksodɔs", "eksodos"],
#     "Lewitikos": ["levitikos"],
#     "Numeri": ["numeri"],
#     "Deuteronomium": ["deuteronomium", "deuteronomi"],
#     "Yosua": ["yosua", "josua"],
#     "Atemmufoɔ": ["atemmufoɔ", "atemmufo"],
#     "Rut": ["rut", "ruth"],
#     "1 Samuel": ["1 samuel"],
#     "2 Samuel": ["2 samuel"],
#     "1 Ahemfo": ["1 ahemfo"],
#     "2 Ahemfo": ["2 ahemfo"],
#     "1 Berɛsosɛm": ["1 berɛsosɛm"],
#     "2 Berɛsosɛm": ["2 berɛsosɛm"],
#     "Ɛsra": ["ɛsra", "esra"],
#     "Nehemia": ["nehemia"],
#     "Ɛster": ["ɛster", "ester"],
#     "Yob": ["yob", "job"],
#     "Nnwom": ["nnwom", "dawid nnwom"],
#     "Mmɛbusɛm": ["mmɛbusɛm", "mmebusem"],
#     "Ɔsɛnkafo": ["ɔsɛnkafo", "osenkafo"],
#     "Salomo Nnwom": ["salomo nnwom"],
#     "Yesaia": ["yesaia", "isaia"],
#     "Yeremia": ["yeremia", "jeremia"],
#     "Kwadwom": ["kwadwom"],
#     "Esekiel": ["esekiel", "ezekiel"],
#     "Daniel": ["daniel"],
#     "Hosea": ["hosea"],
#     "Yoel": ["yoel", "joel"],
#     "Amos": ["amos"],
#     "Obadia": ["obadia"],
#     "Yona": ["yona", "jona"],
#     "Mika": ["mika"],
#     "Nahum": ["nahum"],
#     "Habakuk": ["habakuk"],
#     "Sefania": ["sefania", "zefania"],
#     "Hagai": ["hagai"],
#     "Sakaria": ["sakaria", "zakaria"],
#     "Malaki": ["malaki"],
#     "Mateo": ["mattew", "mateo", "matthea", "mathew"],
#     "Marko": ["marko", "marku", "mark"],
#     "Luka": ["luka", "luke"],
#     "Yohane": ["yohan", "yohane", "john"],
#     "Asomafo": ["asomafoɔ", "asomafo"],
#     "Romanfo": ["romanfoɔ", "romafo"],
#     "1 Korintofoɔ": ["1 korintofoɔ"],
#     "2 Korintofoɔ": ["2 korintofoɔ"],
#     "Galatifoɔ": ["galatifoɔ", "galatifo"],
#     "Efesofoɔ": ["efesofoɔ", "efesofo"],
#     "Filipi": ["filipi", "filipifo"],
#     "Kolosefoɔ": ["kolosa", "kolosefo"],
#     "1 Tesalonikafo": ["1 tesalonika"],
#     "2 Tesalonikafo": ["2 tesalonika"],
#     "1 Timoteo": ["1 timoteo"],
#     "2 Timoteo": ["2 timoteo"],
#     "Tito": ["tito"],
#     "Filemon": ["filemon"],
#     "Hebrifoɔ": ["hebrifoɔ", "hebrifo", "hebri"],
#     "Yakobo": ["yakobo", "yakob"],
#     "1 Petro": ["1 petro"],
#     "2 Petro": ["2 petro"],
#     "1 Yohane": ["1 yohane"],
#     "2 Yohane": ["2 yohane"],
#     "3 Yohane": ["3 yohane"],
#     "Yuda": ["yuda", "juda"],
#     "Adiyisɛm": ["yohane adiyisɛm", "adiyisɛm"],
# }


# # ── Helpers ───────────────────────────────────────────────────────────────────

# def get_output_dir(model_key: str) -> str:
#     out_dir = os.path.join("data", "indices", model_key)
#     os.makedirs(out_dir, exist_ok=True)
#     return out_dir


# def load_verses(db_path: str):
#     conn = sqlite3.connect(db_path)
#     conn.row_factory = sqlite3.Row
#     rows = conn.execute(
#         "SELECT id, book, chapter, verse, text FROM verses ORDER BY id"
#     ).fetchall()
#     conn.close()
#     return [dict(r) for r in rows]


# def encode_in_batches(model, texts, prefix=None, batch_size=BATCH_SIZE):
#     """Encode a list of texts in batches, optionally prepending a prefix."""
#     if prefix:
#         texts = [prefix + t for t in texts]
#     all_vecs = []
#     total = len(texts)
#     for i in range(0, total, batch_size):
#         batch = texts[i: i + batch_size]
#         vecs = model.encode(batch, normalize_embeddings=True, show_progress_bar=False)
#         all_vecs.append(vecs)
#         log.info("  Encoded %d / %d", min(i + batch_size, total), total)
#     return np.vstack(all_vecs).astype("float32")


# # ── Index builders ────────────────────────────────────────────────────────────

# def build_content_index(model, verses, doc_prefix, out_dir):
#     log.info("Building content index (%d verses)...", len(verses))

#     texts = [v["text"] for v in verses]
#     vectors = encode_in_batches(model, texts, prefix=doc_prefix)

#     dim = vectors.shape[1]
#     index = faiss.IndexFlatIP(dim)
#     index.add(vectors)

#     faiss.write_index(index, os.path.join(out_dir, "content_index.faiss"))
#     log.info("Saved content_index.faiss (%d vectors, dim=%d)", index.ntotal, dim)

#     metadata = [
#         {
#             "id": i,
#             "canonical_book": v["book"],
#             "chapter": v["chapter"],
#             "verse": v["verse"],
#             "is_range": False,
#             "text": v["text"],
#         }
#         for i, v in enumerate(verses)
#     ]
#     with open(os.path.join(out_dir, "content_metadata.json"), "w", encoding="utf-8") as f:
#         json.dump(metadata, f, ensure_ascii=False)
#     log.info("Saved content_metadata.json (%d entries)", len(metadata))


# def build_reference_index(model, verses, doc_prefix, out_dir):
#     log.info("Building reference index...")

#     ref_texts = []
#     ref_metadata = []

#     for v in verses:
#         book = v["book"]
#         chapter = v["chapter"]
#         verse = v["verse"]

#         variants = [book] + BOOK_VARIANTS.get(book, [])

#         for variant in variants:
#             for fmt, ref_str in [
#                 ("standard",      f"{variant} {chapter}:{verse}"),
#                 ("chapter_verse", f"{variant} chapta {chapter} vɛse {verse}"),
#                 ("spaced",        f"{variant} {chapter} {verse}"),
#             ]:
#                 ref_texts.append(ref_str)
#                 ref_metadata.append({
#                     "id": len(ref_metadata),
#                     "canonical_book": book,
#                     "book_variation": variant.lower(),
#                     "chapter": chapter,
#                     "verse": verse,
#                     "verse_end": None,
#                     "is_range": False,
#                     "reference_text": ref_str.lower(),
#                     "reference_format": fmt,
#                 })

#     log.info("  Encoding %d reference strings...", len(ref_texts))
#     vectors = encode_in_batches(model, ref_texts, prefix=doc_prefix)

#     dim = vectors.shape[1]
#     index = faiss.IndexFlatIP(dim)
#     index.add(vectors)

#     faiss.write_index(index, os.path.join(out_dir, "reference_index.faiss"))
#     log.info("Saved reference_index.faiss (%d vectors, dim=%d)", index.ntotal, dim)

#     with open(os.path.join(out_dir, "reference_metadata.json"), "w", encoding="utf-8") as f:
#         json.dump(ref_metadata, f, ensure_ascii=False)
#     log.info("Saved reference_metadata.json (%d entries)", len(ref_metadata))


# # ── Entry point ───────────────────────────────────────────────────────────────

# def main():
#     parser = argparse.ArgumentParser(description="Build FAISS scripture indices for Asem System")
#     parser.add_argument(
#         "--model",
#         default="me5-large",
#         choices=list(EMBEDDING_MODELS.keys()),
#         help="Embedding model key to use (default: me5-large)",
#     )
#     parser.add_argument(
#         "--db",
#         default=BIBLE_DB_PATH,
#         help=f"Path to twi_bible.db (default: {BIBLE_DB_PATH})",
#     )
#     args = parser.parse_args()

#     model_cfg = EMBEDDING_MODELS[args.model]
#     log.info("=== Building indices for model: %s (%s) ===", args.model, model_cfg["model_id"])

#     out_dir = get_output_dir(args.model)
#     log.info("Output directory: %s", out_dir)

#     log.info("Loading embedding model (this may take a moment)...")
#     model = SentenceTransformer(model_cfg["model_id"])

#     log.info("Loading Bible verses from %s...", args.db)
#     verses = load_verses(args.db)
#     log.info("Loaded %d verses", len(verses))

#     build_content_index(model, verses, model_cfg["doc_prefix"], out_dir)
#     build_reference_index(model, verses, model_cfg["doc_prefix"], out_dir)

#     log.info("")
#     log.info("=== Done! ===")
#     log.info("Indices saved to: %s/", out_dir)
#     log.info("Add this to your .env to activate:")
#     log.info("  EMBEDDING_MODEL=%s", args.model)


# if __name__ == "__main__":
#     main()




#!/usr/bin/env python3
"""
Build FAISS scripture indices for a selected embedding model.

Usage:
    python build_index.py --model abena       # optimized for Twi
    python build_index.py --model me5-large   
    python build_index.py --model minilm

Output is saved to:
    data/indices/{model_key}/content_index.faiss
    data/indices/{model_key}/content_metadata.json
    data/indices/{model_key}/reference_index.faiss
    data/indices/{model_key}/reference_metadata.json

After running, set EMBEDDING_MODEL={model_key} in your .env.
"""

import argparse
import json
import logging
import os
import sqlite3

import faiss
import numpy as np
from sentence_transformers import SentenceTransformer

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("build_index")

# ── Model registry (Updated with Ghana NLP's ABENA BERT) ─────────────────────

EMBEDDING_MODELS = {
    "abena": {
        "model_id": "Ghana-NLP/abena-base-asante-twi-uncased",
        "dim": 768,
        "doc_prefix": None,
    },
    "minilm": {
        "model_id": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        "dim": 384,
        "doc_prefix": None,
    },
    "me5-large": {
        "model_id": "intfloat/multilingual-e5-large-instruct",
        "dim": 1024,
        "doc_prefix": None,  # instruct variant: no prefix for documents
    },
    "me5-base": {
        "model_id": "intfloat/multilingual-e5-base",
        "dim": 768,
        "doc_prefix": "passage: ",
    },
    # abena fine-tuned on Project_papers/twi_verse_pairs (ASR wording -> NRAT
    # verse text). Local dir at project root, produced by that dataset's
    # train_sbert.py then copied to abena-twi-finetuned/.
    "abena-twi": {
        "model_id": "abena-twi-finetuned",
        "dim": 768,
        "doc_prefix": None,
    },
    # same fine-tune, trained on Kaggle GPU (5 epochs + BM25 hard negatives)
    "abena-twi-kaggle": {
        "model_id": "abena-twi-finetuned-kaggle",
        "dim": 768,
        "doc_prefix": None,
    },
    # second Kaggle run of the identical recipe — run-to-run variance check
    "abena-twi-kaggle2": {
        "model_id": "abena-twi-finetuned-kaggle2",
        "dim": 768,
        "doc_prefix": None,
    },
    # another abena fine-tune, downloaded 2026-09-16 as abena-twi-finetuned2.zip
    "abena-twi-finetuned2": {
        "model_id": "abena-twi-finetuned2",
        "dim": 768,
        "doc_prefix": None,
    },
    # MiniLM fine-tuned on the same Twi verse-pairs dataset, trained on
    # Kaggle GPU (kaggle_finetune_minilm.py). Model at
    # <project_root>/minilm-twi-finetuned/.
    "minilm-twi": {
        "model_id": "minilm-twi-finetuned",
        "dim": 384,
        "doc_prefix": None,
    },
}

BIBLE_DB_PATH = "data/twi_bible.db"
BATCH_SIZE = 128

# Book name variants — used to generate reference string variations
BOOK_VARIANTS = {
    "Gyenesis": ["genesis", "gyenesis", "jenesis"],
    "Eksodɔs": ["eksodɔs", "eksodos"],
    "Lewitikos": ["levitikos"],
    "Numeri": ["numeri"],
    "Deuteronomium": ["deuteronomium", "deuteronomi"],
    "Yosua": ["yosua", "josua"],
    "Atemmufoɔ": ["atemmufoɔ", "atemmufo"],
    "Rut": ["rut", "ruth"],
    "1 Samuel": ["1 samuel"],
    "2 Samuel": ["2 samuel"],
    "1 Ahemfo": ["1 ahemfo"],
    "2 Ahemfo": ["2 ahemfo"],
    "1 Berɛsosɛm": ["1 berɛsosɛm"],
    "2 Berɛsosɛm": ["2 berɛsosɛm"],
    "Ɛsra": ["ɛsra", "esra"],
    "Nehemia": ["nehemia"],
    "Ɛster": ["ɛster", "ester"],
    "Yob": ["yob", "job"],
    "Nnwom": ["nnwom", "dawid nnwom"],
    "Mmɛbusɛm": ["mmɛbusɛm", "mmebusem"],
    "Ɔsɛnkafo": ["ɔsɛnkafo", "osenkafo"],
    "Salomo Nnwom": ["salomo nnwom"],
    "Yesaia": ["yesaia", "isaia"],
    "Yeremia": ["yeremia", "jeremia"],
    "Kwadwom": ["kwadwom"],
    "Esekiel": ["esekiel", "ezekiel"],
    "Daniel": ["daniel"],
    "Hosea": ["hosea"],
    "Yoel": ["yoel", "joel"],
    "Amos": ["amos"],
    "Obadia": ["obadia"],
    "Yona": ["yona", "jona"],
    "Mika": ["mika"],
    "Nahum": ["nahum"],
    "Habakuk": ["habakuk"],
    "Sefania": ["sefania", "zefania"],
    "Hagai": ["hagai"],
    "Sakaria": ["sakaria", "zakaria"],
    "Malaki": ["malaki"],
    "Mateo": ["mattew", "mateo", "matthea", "mathew"],
    "Marko": ["marko", "marku", "mark"],
    "Luka": ["luka", "luke"],
    "Yohane": ["yohan", "yohane", "john"],
    "Asomafo": ["asomafoɔ", "asomafo"],
    "Romanfo": ["romanfoɔ", "romafo"],
    "1 Korintofoɔ": ["1 korintofoɔ"],
    "2 Korintofoɔ": ["2 korintofoɔ"],
    "Galatifoɔ": ["galatifoɔ", "galatifo"],
    "Efesofoɔ": ["efesofoɔ", "efesofo"],
    "Filipi": ["filipi", "filipifo"],
    "Kolosefoɔ": ["kolosa", "kolosefo"],
    "1 Tesalonikafo": ["1 tesalonika"],
    "2 Tesalonikafo": ["2 tesalonika"],
    "1 Timoteo": ["1 timoteo"],
    "2 Timoteo": ["2 timoteo"],
    "Tito": ["tito"],
    "Filemon": ["filemon"],
    "Hebrifoɔ": ["hebrifoɔ", "hebrifo", "hebri"],
    "Yakobo": ["yakobo", "yakob"],
    "1 Petro": ["1 petro"],
    "2 Petro": ["2 petro"],
    "1 Yohane": ["1 yohane"],
    "2 Yohane": ["2 yohane"],
    "3 Yohane": ["3 yohane"],
    "Yuda": ["yuda", "juda"],
    "Adiyisɛm": ["yohane adiyisɛm", "adiyisɛm"],
}


# ── Helpers ───────────────────────────────────────────────────────────────────

def get_output_dir(model_key: str) -> str:
    out_dir = os.path.join("data", "indices", model_key)
    os.makedirs(out_dir, exist_ok=True)
    return out_dir


def load_verses(db_path: str):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT id, book, chapter, verse, text FROM verses ORDER BY id"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def encode_in_batches(model, texts, prefix=None, batch_size=BATCH_SIZE):
    """Encode a list of texts in batches, optionally prepending a prefix."""
    if prefix:
        texts = [prefix + t for t in texts]
    all_vecs = []
    total = len(texts)
    for i in range(0, total, batch_size):
        batch = texts[i: i + batch_size]
        vecs = model.encode(batch, normalize_embeddings=True, show_progress_bar=False)
        all_vecs.append(vecs)
        log.info("  Encoded %d / %d", min(i + batch_size, total), total)
    return np.vstack(all_vecs).astype("float32")


# ── Index builders ────────────────────────────────────────────────────────────

def build_content_index(model, verses, doc_prefix, out_dir):
    log.info("Building content index (%d verses)...", len(verses))

    texts = [v["text"] for v in verses]
    vectors = encode_in_batches(model, texts, prefix=doc_prefix)

    dim = vectors.shape[1]
    index = faiss.IndexFlatIP(dim)
    index.add(vectors)

    faiss.write_index(index, os.path.join(out_dir, "content_index.faiss"))
    log.info("Saved content_index.faiss (%d vectors, dim=%d)", index.ntotal, dim)

    metadata = [
        {
            "id": i,
            "canonical_book": v["book"],
            "chapter": v["chapter"],
            "verse": v["verse"],
            "is_range": False,
            "text": v["text"],
        }
        for i, v in enumerate(verses)
    ]
    with open(os.path.join(out_dir, "content_metadata.json"), "w", encoding="utf-8") as f:
        json.dump(metadata, f, ensure_ascii=False)
    log.info("Saved content_metadata.json (%d entries)", len(metadata))


def build_reference_index(model, verses, doc_prefix, out_dir):
    log.info("Building reference index...")

    ref_texts = []
    ref_metadata = []

    for v in verses:
        book = v["book"]
        chapter = v["chapter"]
        verse = v["verse"]

        variants = [book] + BOOK_VARIANTS.get(book, [])

        for variant in variants:
            for fmt, ref_str in [
                ("standard",      f"{variant} {chapter}:{verse}"),
                ("chapter_verse", f"{variant} chapta {chapter} vɛse {verse}"),
                ("spaced",        f"{variant} {chapter} {verse}"),
            ]:
                ref_texts.append(ref_str)
                ref_metadata.append({
                    "id": len(ref_metadata),
                    "canonical_book": book,
                    "book_variation": variant.lower(),
                    "chapter": chapter,
                    "verse": verse,
                    "verse_end": None,
                    "is_range": False,
                    "reference_text": ref_str.lower(),
                    "reference_format": fmt,
                })

    log.info("  Encoding %d reference strings...", len(ref_texts))
    vectors = encode_in_batches(model, ref_texts, prefix=doc_prefix)

    dim = vectors.shape[1]
    index = faiss.IndexFlatIP(dim)
    index.add(vectors)

    faiss.write_index(index, os.path.join(out_dir, "reference_index.faiss"))
    log.info("Saved reference_index.faiss (%d vectors, dim=%d)", index.ntotal, dim)

    with open(os.path.join(out_dir, "reference_metadata.json"), "w", encoding="utf-8") as f:
        json.dump(ref_metadata, f, ensure_ascii=False)
    log.info("Saved reference_metadata.json (%d entries)", len(ref_metadata))


# ── Entry point ───────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Build FAISS scripture indices for Asem System")
    parser.add_argument(
        "--model",
        default="abena",
        choices=list(EMBEDDING_MODELS.keys()),
        help="Embedding model key to use (default: abena)",
    )
    parser.add_argument(
        "--db",
        default=BIBLE_DB_PATH,
        help=f"Path to twi_bible.db (default: {BIBLE_DB_PATH})",
    )
    args = parser.parse_args()

    model_cfg = EMBEDDING_MODELS[args.model]
    log.info("=== Building indices for model: %s (%s) ===", args.model, model_cfg["model_id"])

    out_dir = get_output_dir(args.model)
    log.info("Output directory: %s", out_dir)

    log.info("Loading embedding model (this may take a moment)...")
    model = SentenceTransformer(model_cfg["model_id"])

    log.info("Loading Bible verses from %s...", args.db)
    verses = load_verses(args.db)
    log.info("Loaded %d verses", len(verses))

    build_content_index(model, verses, model_cfg["doc_prefix"], out_dir)
    build_reference_index(model, verses, model_cfg["doc_prefix"], out_dir)

    log.info("")
    log.info("=== Done! ===")
    log.info("Indices saved to: %s/", out_dir)
    log.info("Add this to your .env to activate:")
    log.info("  EMBEDDING_MODEL=%s", args.model)


if __name__ == "__main__":
    main()