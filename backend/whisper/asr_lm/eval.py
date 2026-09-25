"""CER: greedy CTC decode vs n-gram-LM beam decode, on Twi Bible TTS clips
(4-second windows, matching the deployed _step_direct path).

    python -m backend.whisper.asr_lm.eval [--n 6] [--alpha 0.5] [--beta 1.5] [--beam 100]
"""
import argparse
import glob
import os
import sys
import time

import numpy as np

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, _ROOT)

from backend.scanner.lexical_snap.normalize import normalize_twi
from backend.whisper.asr_lm.ctc_lm_decoder import LMDecoder

TTS_DIR = os.path.join(_ROOT, "data", "twi_bible_tts", "worldboss___twi_bible_v2_tts",
                       "default", "0.0.0", "7f4ae09dc26c3468ea25a88a7301335af735a3a7")
MMS_BASE = "facebook/mms-1b-all"
LANG = "aka"
MODEL_DIR = os.environ.get("WHISPER_MODEL", os.path.join(_ROOT, "mms-twi-finetuned-fina"))
VOCAB = os.path.join(MODEL_DIR, "vocab.json")


def cer(ref: str, hyp: str) -> float:
    from rapidfuzz.distance import Levenshtein
    r = "".join(ch for ch in normalize_twi(ref) if ch != " ")
    h = "".join(ch for ch in normalize_twi(hyp) if ch != " ")
    return Levenshtein.distance(r, h) / max(len(r), 1)


def locate(hyp: str, ref_full: str) -> str:
    """Locate the hyp inside the full reference; return '' if the match is poor
    (e.g. the model read a chapter header not in the transcript span)."""
    from rapidfuzz import fuzz
    h = normalize_twi(hyp).replace(" ", "")
    r = normalize_twi(ref_full).replace(" ", "")
    if len(h) < 14:
        return ""
    al = fuzz.partial_ratio_alignment(h, r)
    if not al or al.score < 62 or al.dest_end - al.dest_start < 0.7 * len(h):
        return ""
    return r[al.dest_start:al.dest_end]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=6)
    ap.add_argument("--max-seconds", type=float, default=48.0)
    ap.add_argument("--alpha", type=float, default=0.5)
    ap.add_argument("--beta", type=float, default=1.5)
    ap.add_argument("--beam", type=int, default=100)
    args = ap.parse_args()

    import torch
    from transformers import Wav2Vec2ForCTC, AutoProcessor
    from datasets import Dataset

    torch.set_num_threads(min(6, os.cpu_count() or 1))
    print("loading MMS ...")
    proc = AutoProcessor.from_pretrained(MODEL_DIR if os.path.exists(VOCAB) else MMS_BASE)
    model = Wav2Vec2ForCTC.from_pretrained(MMS_BASE)
    if os.path.exists(VOCAB):
        model.config._name_or_path = MODEL_DIR
    proc.tokenizer.set_target_lang(LANG)
    model.load_adapter(LANG)
    model.eval()

    n_out = model.lm_head.out_features
    dec = LMDecoder.from_tokenizer(proc.tokenizer, n_out,
                                   alpha=args.alpha, beta=args.beta, beam_width=args.beam)

    def greedy(logits):
        ids = logits.argmax(-1)
        out, prev = [], -1
        pad = proc.tokenizer.pad_token_id
        for i in ids:
            if i != prev and i != pad:
                out.append(i)
            prev = i
        return proc.tokenizer.decode(out)

    shards = sorted(glob.glob(f"{TTS_DIR}/*.arrow"))
    win, hop = 4 * 16000, 2 * 16000
    tot_g = tot_l = k = 0
    t0 = time.perf_counter()
    for sh in shards:
        ds = Dataset.from_file(sh)
        for i in range(len(ds)):
            if k >= args.n:
                break
            row = ds[i]
            s = row["Audio"].get_all_samples()
            wav = s.data.numpy()
            wav = wav.mean(0) if wav.ndim > 1 else wav
            sr = s.sample_rate
            if sr != 16000:
                import torchaudio
                wav = torchaudio.functional.resample(torch.from_numpy(wav), sr, 16000).numpy()
            wav = wav[: int(args.max_seconds * 16000)].astype("float32")
            ref_full = row["Transcript"]
            for st in range(0, max(1, len(wav) - win + 1), hop):
                chunk = wav[st:st + win]
                if float(np.sqrt(np.mean(chunk ** 2))) < 0.02:
                    continue
                iv = proc(chunk, sampling_rate=16000, return_tensors="pt").input_values
                with torch.no_grad():
                    logits = model(iv).logits[0].cpu().numpy()
                g = greedy(logits)
                l = dec.decode(logits)
                ref = locate(g if len(g) > len(l) else l, ref_full)
                if len(ref) < 10:
                    continue
                cg, cl = cer(ref, g), cer(ref, l)
                tot_g += cg
                tot_l += cl
                k += 1
                if k <= 12:
                    print(f"  ref   : {ref[:76]}")
                    print(f"  greedy: {normalize_twi(g)[:76]:<78} CER {cg:.2f}")
                    print(f"  lm    : {normalize_twi(l)[:76]:<78} CER {cl:.2f}")
                    print()
        if k >= args.n:
            break

    print("=" * 70)
    print(f"windows: {k}   time {time.perf_counter()-t0:.0f}s   alpha={args.alpha} beta={args.beta} beam={args.beam}")
    print(f"mean CER  greedy: {tot_g / max(k,1):.3f}")
    print(f"mean CER  lm    : {tot_l / max(k,1):.3f}")


if __name__ == "__main__":
    main()
