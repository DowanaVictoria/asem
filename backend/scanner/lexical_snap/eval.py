"""Eval: (1) show what snap() does to each ASR chunk, (2) whether retrieve()'s
word-overlap finds the right verse, (3) whether feeding snap()-cleaned text to
abena beats feeding the raw ASR text.

Baseline (raw ASR -> abena, measured earlier): target verse in top-5 for 0/7.

    python -m backend.scanner.lexical_snap.eval
"""
import json
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, _ROOT)

from backend.scanner.lexical_snap import LexicalSnapper

DICT = os.path.join(_ROOT, "data", "lexical_snap", "bible_dict.json")
COSTS = os.path.join(_ROOT, "data", "lexical_snap", "edit_costs.json")
ABENA_INDEX = os.path.join(_ROOT, "data", "indices", "abena", "content_index.faiss")
ABENA_META = os.path.join(_ROOT, "data", "indices", "abena", "content_metadata.json")

# Parable of the Talents. asr-0..2 = preacher's framing (no verse target);
# asr-3+ paraphrase Mateo 25:14-18.
CASES = [
    ("saa kasa bebree yɛɛ wɔtorɔ sem yin", None),
    ("sɛm yi asekyerɛ ninaa no sɛ", None),
    ("asekyerɛ nyinaa no sɛ papa biawo", None),
    ("pwapa bia woo tu kwan na wɔgyaa ea", (25, {14, 15})),
    ("wotu kwan na wɔgyaa hea anaa no hwɛsofoɔ", (25, {14, 15})),
    ("anaa nohwa sofoɔ anaa talen sɛ wɔnhwa so", (25, {14, 15})),
    ("naa talen sɛ wɔn wia so kerɛ wɔn mpo sɛ wɔmfa nkɔyɛ", (25, {14, 15, 16})),
]
ROLLING = " ".join(t for t, _ in CASES)


def is_target(book, chapter, verse, tgt):
    return tgt and book == "Mateo" and chapter == tgt[0] and verse in tgt[1]


def main():
    snapper = LexicalSnapper.from_paths(DICT, COSTS if os.path.exists(COSTS) else None)
    print(f"edit costs : {'learned' if snapper.costs.learned else 'uniform (plain Levenshtein)'}")
    print(f"prior_weight={snapper.prior_weight}  snap_threshold={snapper.snap_threshold}\n")

    # optional abena comparison
    abena = None
    if os.path.exists(ABENA_INDEX):
        import faiss
        from sentence_transformers import SentenceTransformer
        print("loading abena for the snap->abena comparison ...")
        model = SentenceTransformer("Ghana-NLP/abena-base-asante-twi-uncased")
        index = faiss.read_index(ABENA_INDEX)
        meta = json.load(open(ABENA_META, encoding="utf-8"))

        def abena_top5(text):
            q = model.encode([text], normalize_embeddings=True)
            sc, ix = index.search(q, 5)
            return [(meta[i]["canonical_book"], meta[i]["chapter"],
                     meta[i].get("verse", meta[i].get("verse_start")), float(s))
                    for s, i in zip(sc[0], ix[0])]
        abena = abena_top5
        print()

    ov_hit = ov_total = 0
    ab_raw_hit = ab_snap_hit = ab_total = 0

    for text, tgt in CASES + [(ROLLING, (25, {14, 15, 16}))]:
        label = "ROLLING" if text == ROLLING else "chunk"
        print("=" * 80)
        print(f"[{label}] ASR : {text!r}")
        snapped = snapper.snap(text)
        print(f"          snap: {snapped!r}")
        det = snapper.snap_detail(text)
        changed = [f"{o}->{b}" for o, b, s in det if b and b != o]
        if changed:
            print(f"          changed: {', '.join(changed)}")

        # (2) word-overlap retrieve
        if tgt is not None:
            ov_total += 1
        hits = snapper.retrieve(text, top_k=5)
        got_ov = any(is_target(h.book, h.chapter, h.verse, tgt) for h in hits)
        print("          retrieve() top-5: " + (", ".join(
            f"{h.reference}({h.confidence:.0%})" for h in hits) or "none"))
        if tgt is not None:
            ov_hit += got_ov
            print(f"          -> overlap target in top-5: {'YES' if got_ov else 'no'}")

        # (3) snap -> abena vs raw -> abena
        if abena and tgt is not None:
            ab_total += 1
            raw5 = abena(text)
            snap5 = abena(snapped)
            r = any(is_target(b, c, v, tgt) for b, c, v, _ in raw5)
            s = any(is_target(b, c, v, tgt) for b, c, v, _ in snap5)
            ab_raw_hit += r
            ab_snap_hit += s
            print(f"          abena(raw)  top-5: {[f'{b} {c}:{v}' for b,c,v,_ in raw5]}  target:{'YES' if r else 'no'}")
            print(f"          abena(snap) top-5: {[f'{b} {c}:{v}' for b,c,v,_ in snap5]}  target:{'YES' if s else 'no'}")

    print("\n" + "=" * 80)
    print(f"retrieve() word-overlap : target in top-5 for {ov_hit}/{ov_total} targeted chunks")
    if abena:
        print(f"abena on RAW asr        : {ab_raw_hit}/{ab_total}")
        print(f"abena on SNAPPED asr    : {ab_snap_hit}/{ab_total}")


if __name__ == "__main__":
    main()
