"""Learn the context-free character edit-cost table for LexicalSnapper.

Runs the deployed MMS adapter over a sample of Twi Bible TTS clips, aligns each
(hypothesis, reference) pair at the character level, tallies substitution /
insertion / deletion counts, and writes:

  data/lexical_snap/asr_pairs.jsonl   — the raw (hyp, ref) pairs (re-fit later
                                         without re-running ASR)
  data/lexical_snap/edit_costs.json   — the -log P cost table

    python -m backend.scanner.lexical_snap.learn_costs \
        [--n 25] [--max-seconds 150] [--model $WHISPER_MODEL]

Caveat: this audio is clean Bible *reading*, not spontaneous sermon speech, so
the costs capture the model's phonetic/spelling error patterns on read speech.
Re-run on transcribed sermon audio when available for a domain match.
"""
import argparse
import collections
import glob
import json
import os
import sys
import time

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, _ROOT)

from backend.scanner.lexical_snap.edit_costs import counts_to_table
from backend.scanner.lexical_snap.normalize import normalize_twi

TTS_DIR = os.path.join(
    _ROOT, "data", "twi_bible_tts", "worldboss___twi_bible_v2_tts",
    "default", "0.0.0", "7f4ae09dc26c3468ea25a88a7301335af735a3a7",
)
MMS_BASE = "facebook/mms-1b-all"
LANG = "aka"
OUT_PAIRS = os.path.join(_ROOT, "data", "lexical_snap", "asr_pairs.jsonl")
OUT_COSTS = os.path.join(_ROOT, "data", "lexical_snap", "edit_costs.json")


def load_asr(model_dir: str):
    import torch
    from transformers import pipeline
    from transformers import Wav2Vec2ForCTC, AutoProcessor

    torch.set_num_threads(min(6, os.cpu_count() or 1))
    adapter = os.path.join(model_dir, f"adapter.{LANG}.safetensors")
    if os.path.isdir(model_dir) and os.path.exists(adapter):
        print(f"loading fine-tuned adapter: {model_dir}")
        proc = AutoProcessor.from_pretrained(model_dir)
        model = Wav2Vec2ForCTC.from_pretrained(MMS_BASE)
        model.config._name_or_path = model_dir
    else:
        print(f"adapter not found at {model_dir} — using base {MMS_BASE}")
        proc = AutoProcessor.from_pretrained(MMS_BASE)
        model = Wav2Vec2ForCTC.from_pretrained(MMS_BASE)
    proc.tokenizer.set_target_lang(LANG)
    model.load_adapter(LANG)
    return pipeline(
        "automatic-speech-recognition", model=model,
        tokenizer=proc.tokenizer, feature_extractor=proc.feature_extractor,
        device="cpu", chunk_length_s=20, stride_length_s=4,
    )


def align_counts(ref: str, hyp: str, match, sub, ins, dele) -> bool:
    """Tally char ops for ref -> hyp  (P(hyp observed | ref intended)).
    The reference is usually longer than the (capped-audio) hypothesis, so
    first locate the hypothesis inside the reference and align only that span.
    Returns False if the pair looks unusable."""
    from rapidfuzz.distance import Levenshtein
    from rapidfuzz import fuzz

    import re as _re
    letters = _re.compile(r"[a-zɛɔ']")
    r_full = "".join(letters.findall(ref))
    h = "".join(letters.findall(hyp))
    if len(h) < 12 or len(r_full) < 12:
        return False
    al = fuzz.partial_ratio_alignment(h, r_full)
    r = r_full[al.dest_start:al.dest_end] if al and al.dest_end > al.dest_start else r_full
    if not r:
        return False
    ratio = len(r) / len(h)
    if not (0.6 <= ratio <= 1.7) or (al and al.score < 55):
        return False   # bad locate / bad transcription — skip
    ops = Levenshtein.editops(r, h).as_list()
    op_at_src = {}
    op_ins = collections.Counter()
    for tag, i, j in ops:
        if tag == "replace":
            op_at_src[i] = ("replace", j)
        elif tag == "delete":
            op_at_src[i] = ("delete", None)
        elif tag == "insert":
            op_ins[j] += 1
    for j, cnt in op_ins.items():
        ins[h[j]] += cnt
    for i, a in enumerate(r):
        if i in op_at_src:
            tag, j = op_at_src[i]
            if tag == "replace":
                sub[(a, h[j])] += 1
            else:
                dele[a] += 1
        else:
            match[a] += 1
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20, help="number of clips")
    ap.add_argument("--max-seconds", type=float, default=90.0, help="audio cap per clip")
    ap.add_argument("--window", type=float, default=4.0, help="ASR window seconds (matches _step_direct)")
    ap.add_argument("--hop", type=float, default=2.0, help="window hop seconds")
    ap.add_argument("--model", default=os.environ.get(
        "WHISPER_MODEL", os.path.join(_ROOT, "mms-twi-finetuned-fina")))
    ap.add_argument("--resume", action="store_true",
                    help="skip ASR, re-fit costs from an existing asr_pairs.jsonl")
    args = ap.parse_args()

    os.makedirs(os.path.dirname(OUT_COSTS), exist_ok=True)
    pairs = []

    if args.resume and os.path.exists(OUT_PAIRS):
        with open(OUT_PAIRS, encoding="utf-8") as f:
            pairs = [json.loads(l) for l in f]
        print(f"resume: {len(pairs)} pairs from {OUT_PAIRS}")
    else:
        from datasets import Dataset

        rows = []
        for shard in sorted(glob.glob(f"{TTS_DIR}/*.arrow")):
            ds = Dataset.from_file(shard)
            for i in range(len(ds)):
                rows.append((shard, i))
        # shortest-transcript-first is a decent proxy for shortest clips
        asr = load_asr(args.model)

        import numpy as np
        win = int(args.window * 16000)
        hop = int(args.hop * 16000)
        done = 0
        shard_cache = {}
        for shard, i in rows:
            if done >= args.n:
                break
            ds = shard_cache.setdefault(shard, Dataset.from_file(shard))
            row = ds[i]
            samples = row["Audio"].get_all_samples()
            wav = samples.data.numpy()
            if wav.ndim > 1:
                wav = wav.mean(axis=0)
            sr = samples.sample_rate
            if sr != 16000:
                import torchaudio, torch
                wav = torchaudio.functional.resample(torch.from_numpy(wav), sr, 16000).numpy()
                sr = 16000
            wav = wav[: int(args.max_seconds * sr)].astype("float32")
            ref_n = normalize_twi(row["Transcript"])

            # slice into windows exactly like the deployed _step_direct path
            t0 = time.perf_counter()
            nwin = 0
            for start in range(0, max(1, len(wav) - win + 1), hop):
                chunk = wav[start:start + win]
                if float(np.sqrt(np.mean(chunk ** 2))) < 0.02:
                    continue
                hyp = asr({"array": chunk, "sampling_rate": sr}).get("text", "")
                h_n = normalize_twi(hyp)
                if len(h_n) >= 8:
                    pairs.append({"ref": ref_n, "hyp": h_n})
                    nwin += 1
            done += 1
            print(f"[{done}/{args.n}] clip {len(wav)/sr:5.1f}s -> {nwin:2d} windows  "
                  f"{time.perf_counter()-t0:5.1f}s  (pairs so far {len(pairs)})")
        with open(OUT_PAIRS, "w", encoding="utf-8") as f:
            for p in pairs:
                f.write(json.dumps(p, ensure_ascii=False) + "\n")
        print(f"\nsaved {len(pairs)} pairs -> {OUT_PAIRS}")

    # ── fit costs ────────────────────────────────────────────────────────────
    match = collections.Counter()
    sub = collections.Counter()
    ins = collections.Counter()
    dele = collections.Counter()
    used = sum(align_counts(p["ref"], p["hyp"], match, sub, ins, dele) for p in pairs)
    print(f"\nusable pairs: {used}/{len(pairs)}")

    tot = sum(match.values()) + sum(sub.values()) + sum(dele.values())
    print(f"\naligned chars: {tot:,}   matches {sum(match.values()):,}   "
          f"subs {sum(sub.values()):,}   ins {sum(ins.values()):,}   dels {sum(dele.values()):,}")
    print("top substitutions (ref -> hyp):")
    for (a, b), c in sub.most_common(15):
        print(f"   {a!r} -> {b!r}   {c}")
    print("top deletions:", [f"{a!r}:{c}" for a, c in dele.most_common(8)])
    print("top insertions:", [f"{b!r}:{c}" for b, c in ins.most_common(8)])

    table = counts_to_table(match, sub, ins, dele)
    with open(OUT_COSTS, "w", encoding="utf-8") as f:
        json.dump(table, f, ensure_ascii=False, indent=1)
    print(f"\nsaved cost table -> {OUT_COSTS}  ({len(table['sub'])} sub entries)")


if __name__ == "__main__":
    main()
