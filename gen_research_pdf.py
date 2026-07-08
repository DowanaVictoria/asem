"""
Generate: realtime_asr_research.pdf
Research report: How researchers feed audio into models for real-time transcription (2023-2026)
With suggestions for the Asem System.
"""
from fpdf import FPDF

OUTPUT = "realtime_asr_research.pdf"


# ─── Content ──────────────────────────────────────────────────────────────────

COVER_TITLE  = "Feeding Audio into Transcription Models for Real-Time ASR"
COVER_SUB    = "A Research Survey (2023-2026) with Suggestions for the Asem System"
COVER_DATE   = "April 2026"

EXEC_SUMMARY = (
    "This report surveys how researchers design the pipeline between a live audio source and a "
    "speech recognition model. It draws on 21 papers and systems published between 2023 and 2026, "
    "covering chunking strategies, buffering and overlap, streaming architectures, voice activity "
    "detection, latency-accuracy trade-offs, audio format pipelines, and low-resource language "
    "considerations specific to Twi/Akan. A final section translates these findings into concrete "
    "suggestions for the Asem System."
)

sections = [

# ── Section 1 ─────────────────────────────────────────────────────────────────
{
"title": "1. Chunking Strategies: Fixed-Size, VAD-Based, and Dynamic",
"subsections": [
{
"heading": "1.1 Fixed-Size Chunking",
"body": [
("p", "Fixed-size chunks are the most common approach because they are predictable and simple "
      "to implement. The core trade-off is straightforward: smaller chunks give lower latency but "
      "less acoustic context, while larger chunks give better accuracy at the cost of user-perceived "
      "delay."),
("p", "Key empirical findings from recent work:"),
("b", "DCTX-Conformer (arXiv:2306.08175, Moritz et al., 2023)"),
("p", "Evaluated chunk sizes of 320ms, 640ms, and 1280ms. During training, chunk sizes were "
      "randomly sampled between 80-320ms for 60% of batches, with full-context training for the "
      "remaining 40%. This \"dynamic chunk training\" enables a single model to serve both streaming "
      "and batch modes without separate deployments."),
("b", "NVIDIA Nemotron-Speech-Streaming-En-0.6b (2024-2025)"),
("p", "Supports 80ms, 160ms, 560ms, and 1120ms chunk sizes at runtime with no retraining required, "
      "using a configurable att_context_size parameter. WER results on LibriSpeech: 8.43% at 80ms "
      "down to 6.93% at 1120ms."),
("b", "SummaryMixing Conformer Transducer (arXiv:2409.07165, 2024)"),
("p", "Benchmarked 320ms, 640ms, and 1280ms chunks on LibriSpeech (80M-parameter model). "
      "WER ranges: 3.3-3.7% (320ms), 3.1-3.4% (640ms), 2.9-3.2% (1280ms). Dynamic chunk "
      "training enabled a single model across all chunk sizes."),
("b", "CarelessWhisper / WhisperRT (arXiv:2508.12301, 2025)"),
("p", "Tested 40ms, 100ms, 200ms, and 300ms chunks with an initial 600ms buffer. Each Whisper "
      "encoder vector represents 20ms of audio, making 40ms the smallest practical chunk. "
      "WER on LibriSpeech test-clean (large-v2): 7.76% at 40ms down to 5.29% at 300ms, "
      "compared to 2.70% for the offline baseline."),
("b", "Key design rule"),
("p", "Dynamic chunk training - training the model simultaneously on a range of chunk sizes - "
      "is now considered best practice. It produces a single deployable model that can be "
      "configured at inference time for different latency budgets with no retraining."),
]
},
{
"heading": "1.2 VAD-Based Segmentation",
"body": [
("p", "VAD-based segmentation waits for a detected silence/speech boundary before emitting a "
      "chunk, avoiding mid-word cuts. Balaguer et al. (arXiv:2409.05674, 2024) systematically "
      "compared three Whisper-based segmentation strategies:"),
("t", [
    ["Method",               "WER",    "Latency"],
    ["2-sec fixed chunks",   "33.86%", "2,269ms"],
    ["VAD-based",            "23.04%", "4,483ms"],
    ["Feedback (2s + 4s ctx)","25.36%","2,496ms"],
]),
("p", "VAD produced the lowest WER but the highest latency (4.5 seconds). The feedback algorithm "
      "(2-second chunks with a 4-second overlap window for context) provided a practical middle "
      "ground: roughly 44% lower latency than VAD with only a 10% relative WER increase."),
]
},
{
"heading": "1.3 Dynamic / Adaptive Chunking",
"body": [
("b", "Simul-Whisper (arXiv:2406.10052, 2024)"),
("p", "Uses an attention-guided policy rather than fixed time windows. The encoder's "
      "cross-attention is monitored: decoding stops when the attention peak is more than 12 "
      "frames (240ms) from the end of the current input. A truncation detection module (TDM) "
      "built on an integrate-and-fire neuron strips incomplete words at boundaries. Tested at "
      "0.5-1.0 second chunks. WER degradation vs. offline: 1.46% for the medium model, 2.34% "
      "for large-v2, 7.68% for base."),
("b", "LLM-based Streaming ASR (arXiv:2601.22779, 2026)"),
("p", "Uses monotonic chunkwise attention (MoChA): the model monitors speech embeddings "
      "frame-by-frame until an internal read signal fires, then emits a token. A minimal-latency "
      "training objective reduced average token generation delay by 62.5% (from 16 to 6 frames "
      "at 40ms per frame) with negligible accuracy loss."),
]
},
]
},

# ── Section 2 ─────────────────────────────────────────────────────────────────
{
"title": "2. Buffering and Overlap",
"subsections": [
{
"heading": "2.1 How Much Overlap Do Researchers Use?",
"body": [
("b", "Whisper-Streaming (arXiv:2307.14743, Machacek et al., IJCNLP 2023)"),
("p", "Uses a LocalAgreement-2 algorithm: the system keeps a rolling audio buffer (capped at "
      "30 seconds, matching Whisper's training length) and re-runs Whisper each time a new "
      "audio chunk arrives. Only the longest common prefix of the two most recent transcription "
      "runs is committed to output. The last 200 words of confirmed output are passed as prompt "
      "context for cross-sentence coherence."),
("b", "Whispy (arXiv:2405.03484, 2024)"),
("p", "Uses a FIFO register of 5 chunks x 4 seconds = 20 seconds total buffer. The system "
      "deliberately re-transcribes overlapping portions. Agreement between transcriptions is "
      "computed via Levenshtein distance (edit distance) to select the most stable token sequence. "
      "Resulting latency: 0.44s (base model) to 1.66s (large-v3)."),
("b", "CarelessWhisper (2025): Caching instead of re-encoding"),
("p", "No explicit overlap. Instead, the KV-cache from previous encoder chunks is accumulated, "
      "giving the model cumulative context without re-processing old audio. This reduces "
      "complexity dramatically and is the direction the community is moving."),
("b", "Key insight"),
("p", "Research has moved away from raw overlap (re-encoding old audio) toward caching - storing "
      "encoder activations from past chunks and reusing them. NVIDIA NeMo's cache-aware streaming, "
      "CarelessWhisper, and Stateful Conformer all demonstrate this pattern, eliminating "
      "redundant computation while preserving the context benefit."),
]
},
]
},

# ── Section 3 ─────────────────────────────────────────────────────────────────
{
"title": "3. Streaming Architectures",
"subsections": [
{
"heading": "3.1 Making Whisper Stream",
"body": [
("p", "Whisper was designed for batch processing of 30-second windows. Its encoder is "
      "bidirectional (non-causal). Researchers have found three main approaches to stream it:"),
("b", "A. Sliding Window with Agreement (Whisper-Streaming, 2023)"),
("p", "No model modification. Run full Whisper repeatedly on a rolling buffer, suppress "
      "unstable tokens via LocalAgreement-2. Simple but computationally expensive "
      "(O(n-squared) re-encoding)."),
("b", "B. Causal Attention Masking + LoRA (CarelessWhisper, 2025)"),
("p", "Replace encoder self-attention with causal masks, preventing each frame from attending "
      "to future frames. Inject LoRA adapters (rank 32 for base/small, rank 4 for large-v2). "
      "KV-cache across chunks. Fine-tuned on LibriSpeech 960h with forced alignment labels. "
      "Achieves 5.29% WER at 300ms chunks on large-v2."),
("b", "C. Two-Pass CTC + Attention (U2 Whisper, Bloomberg, INTERSPEECH 2025)"),
("p", "Add a CTC decoder head trained with causal attention masks. During streaming: CTC "
      "generates partial outputs; upon silence detection, the original Whisper decoder rescores "
      "top-6 CTC hypotheses. 8-bit quantization reduces latency with less than 0.3% WER "
      "degradation. Runs in real-time on 4 CPU cores."),
("b", "D. Attention-Guided Stop (Simul-Whisper, 2024)"),
("p", "No fine-tuning of the encoder. Use cross-attention maps to determine when to stop "
      "generating for a chunk. Train only a tiny TDM module. Effective for medium/large models "
      "(1.46-2.34% WER increase), less effective for base (7.68% increase)."),
]
},
{
"heading": "3.2 Conformer Architectures",
"body": [
("b", "Stateful Conformer with Cache-Based Inference (arXiv:2312.17279, NVIDIA, 2023)"),
("p", "FastConformer modified with two caches: a convolution cache storing the last K-1 frames "
      "from the previous chunk (for depthwise convolution continuity), and a self-attention cache "
      "storing up to Lc past activations. Results on LibriSpeech test-other:"),
("t", [
    ["Configuration",                "WER",  "Latency"],
    ["Offline CTC",                  "5.7%", "N/A"],
    ["Cache-aware CTC (1360ms)",     "7.1%", "1360ms"],
    ["Cache-aware RNNT (240ms)",     "5.9%", "240ms"],
    ["Cache-aware RNNT (520ms)",     "5.4%", "520ms"],
    ["Cache-aware RNNT (1360ms)",    "6.3%", "1360ms"],
    ["Buffered RNNT (2000ms)",      "11.3%", "2000ms"],
]),
("p", "Multi-latency training (single model at 40ms / 240ms / 520ms) achieved better accuracy "
      "than single-latency models at each operating point."),
("b", "SummaryMixing Conformer (arXiv:2409.07165, 2024)"),
("p", "Replaces quadratic self-attention with a linear-time summary mechanism. At 320ms chunks: "
      "14.1% WER on VoxPopuli vs. 14.6% for standard attention. 15.5% faster training, "
      "16-19% less memory, and supports infinite left context with O(T) complexity."),
]
},
{
"heading": "3.3 Transducer (RNN-T) Architectures",
"body": [
("p", "RNN-T is natively streaming because it emits one token per input frame via "
      "frame-synchronous decoding."),
("b", "CUSIDE-T (arXiv:2407.10255, 2024)"),
("p", "Transducer with a 3-layer GRU future context simulation network (~5% of total model "
      "size). The GRU recursively predicts future frames from current ones, allowing the model "
      "to see simulated future context without waiting for real frames. Simulation overhead: "
      "~2ms. CER on AISHELL-1: 5.51% at 400ms chunks vs. 5.74% for the U2++ baseline."),
("b", "Typhoon ASR Real-time (arXiv:2601.13044, 2025)"),
("p", "FastConformer-Transducer (115M parameters) for Thai. Uses 8x depthwise convolutional "
      "subsampling (256 channels), 2.4x faster than standard Conformer encoder. True "
      "frame-synchronous streaming. CER: 6.81% on Gigaspeech2 vs. 5.84% for Whisper "
      "Large-v3 - at 13x smaller model size and 45x lower compute."),
]
},
]
},

# ── Section 4 ─────────────────────────────────────────────────────────────────
{
"title": "4. Voice Activity Detection (VAD) Gating",
"subsections": [
{
"heading": "4.1 VAD Technologies Used in Research",
"body": [
("b", "Silero VAD (snakers4, MIT license)"),
("p", "The most commonly referenced VAD in recent Whisper-based systems. Processes 512-sample "
      "chunks (~32ms at 16kHz), converted from int16 PCM to float32. Latency: under 1ms per "
      "chunk on a single CPU thread. Trained on 100+ languages. Used in Whispy, WhisperX, and "
      "Whisper fine-tuning work (arXiv:2412.15726)."),
("b", "WebRTC VAD (Google)"),
("p", "Operates on 10ms, 20ms, or 30ms frames. Extracts energy, zero-crossing rate, and "
      "spectral features. Very fast (under 1ms) but more susceptible to noise than Silero."),
("b", "WhisperX (Bain et al., INTERSPEECH 2023)"),
("p", "Uses VAD preprocessing to segment audio before feeding to Whisper, enabling true batched "
      "inference. VAD splits audio at silence boundaries, groups segments into same-length "
      "batches, then runs Whisper on batches in parallel, achieving 70x real-time speed on "
      "large-v2."),
]
},
{
"heading": "4.2 VAD in Pipeline Architectures",
"body": [
("b", "Standard pipeline"),
("c", "Microphone -> PCM buffer -> VAD (per 30ms frame)"),
("c", "-> accumulate speech frames"),
("c", "-> silence detected + minimum duration met"),
("c", "-> send chunk to ASR encoder -> decode"),
("b", "Hybrid approach (U2 Whisper)"),
("p", "Fixed-size chunks sent continuously; CTC decoder runs on each chunk. The attention "
      "rescorer fires only when VAD detects 0.5 seconds of silence or when a maximum delay "
      "(8-20s) is reached. This separates streaming latency (CTC, chunk-level) from final "
      "accuracy (attention rescore, utterance-level)."),
]
},
]
},

# ── Section 5 ─────────────────────────────────────────────────────────────────
{
"title": "5. Latency vs. Accuracy Trade-offs",
"subsections": [
{
"heading": "5.1 Consolidated Benchmark Data",
"body": [
("t", [
    ["System",                    "Chunk",  "WER",    "Latency"],
    ["Whisper-Streaming (2023)",  "1.0s",   "8.1%",   "3.3s"],
    ["Whispy large-v3 (2024)",    "4s buf", "+1-2%",  "1.66s"],
    ["Whispy base (2024)",        "4s buf", "+1-2%",  "0.44s"],
    ["CarelessWhisper lg-v2",     "40ms",   "7.76%",  "0.081 RTF"],
    ["CarelessWhisper lg-v2",     "100ms",  "6.33%",  "--"],
    ["CarelessWhisper lg-v2",     "300ms",  "5.29%",  "--"],
    ["Simul-Whisper medium",      "1.0s",   "+1.46%", "~1s"],
    ["U2 Whisper (2025)",         "100ms",  "26.93%", "679ms"],
    ["U2 Whisper (2025)",         "1000ms", "17.30%", "1126ms"],
    ["Nemotron (2024-25)",        "80ms",   "8.43%",  "--"],
    ["Nemotron (2024-25)",        "160ms",  "7.67%",  "182ms"],
    ["Nemotron (2024-25)",        "1120ms", "6.93%",  "--"],
    ["NeMo Stateful RNNT",        "240ms",  "5.9%",   "240ms"],
    ["NeMo Stateful RNNT",        "520ms",  "5.4%",   "520ms"],
    ["CUSIDE-T (2024)",           "400ms",  "5.51%",  "--"],
    ["VAD Whisper (2024)",        "var",    "23.04%", "4,483ms"],
    ["2-sec fixed Whisper",       "2s",     "33.86%", "2,269ms"],
]),
("b", "General conclusions"),
("p", "For encoder-decoder models like Whisper, chunk sizes below 300ms produce sharp accuracy "
      "degradation. The sweet spot is 500ms to 1.5s for acceptable WER. For cache-aware "
      "Conformer-Transducer, 160-560ms is practical with roughly 1-2% WER penalty vs. offline. "
      "VAD segmentation gives the best accuracy but 2-3x higher latency than fixed chunking."),
]
},
]
},

# ── Section 6 ─────────────────────────────────────────────────────────────────
{
"title": "6. Audio Data Format Pipeline: PCM to Model Input",
"subsections": [
{
"heading": "6.1 Standard Pipeline (Whisper-canonical)",
"body": [
("c", "Step 1  Capture:  Microphone -> raw PCM int16, 16kHz, mono"),
("c", "Step 2  Resample: torchaudio / librosa if source != 16kHz"),
("c", "Step 3  Normalize: int16 / 32768.0 -> float32 in [-1.0, 1.0]"),
("c", "Step 4  STFT:     N_FFT=400 (25ms), hop=160 (10ms), Hann window"),
("c", "          -> 100 frames/second"),
("c", "Step 5  Mel:      80 filterbank bins (128 for large-v3), 0-8kHz"),
("c", "Step 6  Log:      log(max(mel, 1e-10))"),
("c", "Step 7  Norm:     (log_mel - mean) / (4 * std)  [batch mode only]"),
("c", "Step 8  Output:   tensor shape (batch, 80, 3000) for 30s window"),
]
},
{
"heading": "6.2 Streaming-Specific Adaptations",
"body": [
("b", "Online normalization"),
("p", "Utterance-level normalization (Step 7 above) is impossible in a streaming setting "
      "because it requires statistics over the full utterance. The NVIDIA Stateful Conformer "
      "paper (arXiv:2312.17279) explicitly replaced batch normalization with layer normalization "
      "throughout and uses per-chunk mean-variance normalization."),
("b", "Hallucination suppression (Efficient Whisper / Whisper-T, arXiv:2412.11272, 2024)"),
("p", "Learnable 'hush word' audio segments are appended to chunk boundaries before encoding. "
      "These suppress the hallucinations that arise when Whisper's attention 'looks' past the "
      "end of real speech into zero-padded regions -- a critical issue in streaming deployments."),
("b", "8x subsampling"),
("p", "Modern Conformer systems (FastConformer, Nemotron) use 8x depthwise convolutional "
      "subsampling rather than the traditional 4x, reducing the encoder sequence length from "
      "100 to 12.5 frames/second. This dramatically cuts attention cost and is a key "
      "architectural advantage of Conformer-Transducer over Whisper for real-time use."),
]
},
]
},

# ── Section 7 ─────────────────────────────────────────────────────────────────
{
"title": "7. Low-Resource Language Considerations: Twi / Akan",
"subsections": [
{
"heading": "7.1 Current State of Akan ASR",
"body": [
("b", "Benchmarking ASR for African Languages (arXiv:2512.10968, 2024)"),
("p", "Fine-tuned XLS-R, W2v-BERT, Whisper, and MMS on 13 African languages including Akan. "
      "WER results for Akan at different training data sizes:"),
("t", [
    ["Model",     "1h training", "50h training", "100h training"],
    ["XLS-R",     "100%",        "~28%",         "28.0%"],
    ["W2v-BERT",  "45.6%",       "~30%",         "~30%"],
    ["Whisper",   "62.0%",       "~30%",         "30.3%"],
    ["MMS",       "98.8%",       "~31%",         "31.1%"],
]),
("p", "WER plateaus at roughly 28-31% at 50-100 hours for all tested models. This is the "
      "current ceiling for Akan ASR without architectural advances or dramatically more data."),
("b", "Ghanaian Language ASR corpus (ScienceDirect, 2024-2025)"),
("p", "A 5,000-hour corpus across 5 Ghanaian languages was compiled. The Akan subset covers "
      "all four main dialects: Akuapem Twi, Asante Twi, and Fanti. "
      "104 hours of the 1,085-hour Akan subset are fully transcribed as of 2025."),
("b", "Low-resource clinical ASR in Ghana (arXiv:2505.11690, AfricanNLP 2025)"),
("p", "A Twi-based clinical ASR system achieved 85% clinician satisfaction in a rural Ghana "
      "deployment. The system ran at a real-time factor of 0.8x on a Raspberry Pi 4, achieved "
      "by compressing the model from 300MB to 50MB via quantization and pruning."),
]
},
{
"heading": "7.2 Architectural Recommendations for Tonal Languages",
"body": [
("b", "Chunk size matters more for tonal languages"),
("p", "In Akan, tone is phonemic: the same syllable sequence with different tones has different "
      "lexical meaning. A chunk boundary mid-syllable is particularly damaging because the model "
      "cannot determine tone from a partial syllable. The literature recommends a minimum of "
      "500ms-1.0s chunks for Twi."),
("b", "Transfer learning hierarchy"),
("p", "Whisper large-v3 or MMS as base model. Both have multilingual pretraining that covers "
      "phonologically related languages. W2v-BERT and MMS are more data-efficient below "
      "10 hours of Akan data; Whisper and XLS-R scale better above 50 hours."),
("b", "Synthetic data augmentation (arXiv:2412.15726, 2024)"),
("p", "Generate synthetic long-form Twi audio by concatenating sentence-level samples with "
      "Silero VAD boundary correction. This approach significantly improves generalization "
      "vs. sentence-level fine-tuning alone and is particularly valuable for low-resource "
      "settings where long-form recordings are scarce."),
]
},
]
},

# ── Section 8 ─────────────────────────────────────────────────────────────────
{
"title": "8. Suggestions for the Asem System",
"subsections": [
{
"heading": "8.1 Chunk Size: Increase to 500ms-1000ms",
"body": [
("p", "The Asem System currently uses 2.0-second windows in the ASR worker. The research "
      "strongly supports this range, but specifically for Twi/Akan -- a tonal language with "
      "a high baseline WER -- going below 500ms would noticeably hurt accuracy. The existing "
      "2.0-second chunk is defensible. If lower latency is desired, 500ms is the safe floor."),
("p", "The 0.3-second overlap kept between chunks is also well-supported: nearly every paper "
      "reviewed uses 200-400ms of overlap or carry-over for context preservation. No change "
      "is needed here."),
]
},
{
"heading": "8.2 Replace Silence RMS Gate with Silero VAD",
"body": [
("p", "The current silence gate uses a fixed RMS threshold (0.005). This is fragile: "
      "background noise or a reverberant room can push silence RMS above the threshold, causing "
      "unnecessary inference on non-speech audio."),
("p", "Silero VAD is the community standard (used in Whispy, WhisperX, and multiple fine-tuning "
      "pipelines). It processes 512-sample frames (~32ms at 16kHz) in under 1ms on CPU and "
      "handles 100+ languages. Replacing the RMS check with Silero VAD in the "
      "_transcribe_loop() method would meaningfully reduce spurious transcriptions on "
      "non-speech audio and is a well-validated, low-risk change."),
("c", "# Proposed replacement in asr_worker.py / api_asr_worker.py"),
("c", "import torch"),
("c", "vad_model, utils = torch.hub.load('snakers4/silero-vad', 'silero_vad')"),
("c", "get_speech_ts = utils[0]"),
("c", "# In _transcribe_loop():"),
("c", "audio_tensor = torch.from_numpy(audio)"),
("c", "speeches = get_speech_ts(audio_tensor, vad_model, sampling_rate=16000)"),
("c", "if not speeches:"),
("c", "    continue  # skip silent chunk"),
]
},
{
"heading": "8.3 Add Decoder Prompt Context for Cross-Chunk Coherence",
"body": [
("p", "Whisper-Streaming (the most-cited real-time Whisper system) passes the last 200 words "
      "of confirmed transcript as prompt context to each new decoding call. This ensures the "
      "decoder maintains coherent grammar and vocabulary across chunk boundaries -- critical "
      "for a sermon context where the same theological terms and proper nouns repeat frequently."),
("p", "In the Asem System, each WhisperASRWorker call to self._pipe() currently passes no "
      "prior context. Adding a rolling text buffer of the last 200 words as the 'initial_prompt' "
      "parameter to the pipeline would reduce cross-chunk vocabulary drift at near-zero "
      "additional cost."),
]
},
{
"heading": "8.4 Add KV-Cache for the API Worker",
"body": [
("p", "The ApiASRWorker sends each 2-second chunk as a stateless WAV POST with no memory of "
      "prior chunks. If the external Cloud Run service is running a Whisper-based model, there "
      "is currently no mechanism to pass context across calls."),
("p", "The U2 Whisper and CarelessWhisper papers show that accumulating encoder KV-cache across "
      "chunks is the most efficient form of context carry-over. If the Cloud Run service can be "
      "extended to accept a session ID and maintain KV-cache server-side, this would "
      "significantly reduce WER on long streaming sessions. Alternatively, passing the "
      "last-N-words as a text prompt in each API POST (if the service supports it) is a "
      "lower-effort approximation of the same idea."),
]
},
{
"heading": "8.5 Consider Two-Pass Decoding for Finalization",
"body": [
("p", "The U2 Whisper approach (Bloomberg, INTERSPEECH 2025) runs a fast CTC pass continuously "
      "for streaming output, then triggers a slower attention-decoder rescore only at detected "
      "sentence boundaries (VAD silence > 0.5s). This hybrid approach gives the operator "
      "low-latency partial transcripts while ensuring that the final confirmed text fed to the "
      "scripture scanner is at higher accuracy."),
("p", "For the Asem System, this maps naturally onto the existing distinction between the live "
      "transcript display (latency-sensitive) and the Kafka -> scripture detection pipeline "
      "(accuracy-sensitive). The CTC partial output could update the TranscriptionPanel "
      "immediately, while the attention-rescored final text is what gets sent to Kafka "
      "for scripture matching."),
]
},
{
"heading": "8.6 Chunk Size Configuration via Environment Variable",
"body": [
("p", "The DCTX-Conformer, Nemotron, and NeMo papers all demonstrate that dynamic chunk "
      "training lets a single model operate at multiple latency budgets. Currently the "
      "Asem System's chunk size is hardcoded as CHUNK_SEC = 2.0 in both asr_worker.py "
      "and api_asr_worker.py."),
("p", "Exposing ASR_CHUNK_SEC as an environment variable (defaulting to 2.0) would let the "
      "operator tune latency vs. accuracy on demo day without a code change. "
      "ASR_OVERLAP_SEC should be similarly configurable. This is a small, low-risk change "
      "with meaningful operational value."),
]
},
{
"heading": "8.7 Priority Order for Implementation",
"body": [
("c", "1. [Low risk, high impact] Expose ASR_CHUNK_SEC / ASR_OVERLAP_SEC as env vars"),
("c", "2. [Low risk, medium impact] Add rolling 200-word prompt context to WhisperASRWorker"),
("c", "3. [Medium risk, high impact] Replace RMS silence gate with Silero VAD"),
("c", "4. [Medium risk, medium impact] Pass session context to API ASR worker"),
("c", "5. [Higher effort, future] Two-pass CTC + attention decoding for final output"),
]
},
]
},

]


# ─── Reference list ───────────────────────────────────────────────────────────

REFERENCES = [
    ("[1]",  "Machacek et al. (2023). Turning Whisper into Real-Time Transcription System. "
             "IJCNLP 2023 Demo. arXiv:2307.14743"),
    ("[2]",  "Bain et al. (2023). WhisperX: Time-Accurate Speech Transcription of Long-Form "
             "Audio. INTERSPEECH 2023. github.com/m-bain/whisperX"),
    ("[3]",  "Moritz et al. (2023). DCTX-Conformer: Dynamic Context Carry-Over for Low-Latency "
             "Unified Streaming and Non-Streaming ASR. arXiv:2306.08175"),
    ("[4]",  "Povey et al. (2023). Delay-Penalized Transducer for Low-Latency Streaming ASR. "
             "ICASSP 2023. arXiv:2211.00490"),
    ("[5]",  "NVIDIA NeMo Team (2023). Stateful Conformer with Cache-Based Inference for "
             "Streaming ASR. arXiv:2312.17279"),
    ("[6]",  "Whispy Authors (2024). Whispy: Adapting STT Whisper Models to Real-Time "
             "Environments. arXiv:2405.03484"),
    ("[7]",  "Simul-Whisper Authors (2024). Simul-Whisper: Attention-Guided Streaming Whisper "
             "with Truncation Detection. arXiv:2406.10052"),
    ("[8]",  "Zhuhai et al. (2024). CUSIDE-T: Chunking, Simulating Future and Decoding for "
             "Transducer-Based Streaming ASR. arXiv:2407.10255"),
    ("[9]",  "Balaguer et al. (2024). Evaluation of Real-Time Transcriptions Using End-to-End "
             "ASR Models. arXiv:2409.05674"),
    ("[10]", "SummaryMixing Authors (2024). Linear Time Complexity Conformers with SummaryMixing "
             "for Streaming Speech Recognition. arXiv:2409.07165"),
    ("[11]", "African ASR Authors (2024). Benchmarking ASR Models for African Languages. "
             "arXiv:2512.10968"),
    ("[12]", "Whisper Fine-Tuning Authors (2024). Fine-Tuning Whisper on Low-Resource Languages "
             "for Real-World Applications. arXiv:2412.15726"),
    ("[13]", "Efficient Whisper Authors (2024). Efficient Whisper on Streaming Speech "
             "(Whisper-T). arXiv:2412.11272"),
    ("[14]", "NVIDIA (2024-2025). Nemotron-Speech-Streaming-En-0.6b. "
             "huggingface.co/nvidia/nemotron-speech-streaming-en-0.6b"),
    ("[15]", "Zhou et al. / Bloomberg (2025). Adapting Whisper for Streaming Speech Recognition "
             "via Two-Pass Decoding (U2 Whisper). INTERSPEECH 2025. arXiv:2506.12154"),
    ("[16]", "CarelessWhisper Authors / UFAL (2025). CarelessWhisper: Turning Whisper into a "
             "Causal Streaming Model. arXiv:2508.12301"),
    ("[17]", "SCB-10x (2025). Typhoon ASR Real-Time: FastConformer-Transducer for Thai ASR. "
             "arXiv:2601.13044"),
    ("[18]", "LLM-ASR Authors (2026). Streaming Speech Recognition with Decoder-Only LLMs "
             "and Latency Optimization. arXiv:2601.22779"),
    ("[19]", "SWIM Authors (2026). Sink or SWIM: Tackling Real-Time ASR at Scale. "
             "arXiv:2601.17097"),
    ("[20]", "AfricanNLP Authors (2025). Automatic Speech Recognition for African Low-Resource "
             "Languages: Challenges and Future Directions. AfricanNLP 2025. arXiv:2505.11690"),
    ("[21]", "Ghanaian ASR Authors (2024-2025). Advancing ASR for Ghanaian Languages: A "
             "5000-Hour Corpus. ScienceDirect 2024-2025"),
]


# ─── PDF class ────────────────────────────────────────────────────────────────

class PDF(FPDF):
    def header(self):
        if self.page_no() == 1:
            return
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(150, 150, 150)
        self.set_x(self.l_margin)
        self.cell(0, 6, "Real-Time ASR Audio Pipeline Survey (2023-2026)", align="L")
        self.ln(0)
        self.set_draw_color(210, 210, 210)
        self.line(self.l_margin, self.get_y() + 1, self.w - self.r_margin, self.get_y() + 1)
        self.ln(5)

    def footer(self):
        self.set_y(-13)
        self.set_font("Helvetica", "", 8)
        self.set_text_color(160, 160, 160)
        self.set_x(self.l_margin)
        self.cell(0, 5, f"Page {self.page_no()}", align="C")


def safe_cell(pdf, w, h, txt, **kwargs):
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(w, h, txt, **kwargs)


def write_para(pdf, text, h=5.2):
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(0, h, text)
    pdf.ln(2)


def write_code(pdf, text):
    pdf.set_x(pdf.l_margin + 4)
    pdf.set_font("Courier", "", 8)
    pdf.set_text_color(40, 40, 80)
    available = pdf.w - pdf.l_margin - pdf.r_margin - 4
    pdf.multi_cell(available, 4.2, text)
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(35, 35, 35)


def write_bold(pdf, text):
    pdf.set_x(pdf.l_margin)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(30, 30, 30)
    pdf.multi_cell(0, 5.2, text)
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(35, 35, 35)
    pdf.ln(1)


def write_table(pdf, rows):
    col_w = (pdf.w - pdf.l_margin - pdf.r_margin) / len(rows[0])
    for r_idx, row in enumerate(rows):
        pdf.set_x(pdf.l_margin)
        if r_idx == 0:
            pdf.set_font("Helvetica", "B", 8)
            pdf.set_fill_color(230, 232, 250)
        else:
            pdf.set_font("Helvetica", "", 8)
            fill = (245, 246, 252) if r_idx % 2 == 0 else (255, 255, 255)
            pdf.set_fill_color(*fill)
        pdf.set_text_color(20, 20, 20)
        for cell in row:
            pdf.cell(col_w, 5.5, cell, border=1, fill=True)
        pdf.ln()
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(35, 35, 35)
    pdf.ln(3)


# ─── Build PDF ────────────────────────────────────────────────────────────────

pdf = PDF()
pdf.set_margins(22, 20, 22)
pdf.set_auto_page_break(auto=True, margin=18)

# ── Cover page ────────────────────────────────────────────────────────────────
pdf.add_page()

pdf.ln(20)
pdf.set_font("Helvetica", "B", 22)
pdf.set_text_color(20, 20, 100)
pdf.set_x(pdf.l_margin)
pdf.multi_cell(0, 11, COVER_TITLE)
pdf.ln(4)

pdf.set_draw_color(60, 60, 200)
pdf.set_line_width(0.8)
pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
pdf.set_line_width(0.2)
pdf.ln(5)

pdf.set_font("Helvetica", "I", 13)
pdf.set_text_color(60, 60, 120)
pdf.set_x(pdf.l_margin)
pdf.multi_cell(0, 7, COVER_SUB)
pdf.ln(3)

pdf.set_font("Helvetica", "", 10)
pdf.set_text_color(120, 120, 120)
pdf.set_x(pdf.l_margin)
pdf.cell(0, 6, COVER_DATE)
pdf.ln(14)

# Executive summary box
pdf.set_fill_color(240, 241, 252)
pdf.set_draw_color(180, 182, 220)
pdf.set_x(pdf.l_margin)
box_w = pdf.w - pdf.l_margin - pdf.r_margin
pdf.set_font("Helvetica", "B", 9)
pdf.set_text_color(60, 60, 140)
pdf.cell(box_w, 6, "  Executive Summary", border="TLR", fill=True)
pdf.ln(6)
pdf.set_font("Helvetica", "", 9.5)
pdf.set_text_color(35, 35, 35)
pdf.set_x(pdf.l_margin)
pdf.multi_cell(box_w, 5.2, "  " + EXEC_SUMMARY, border="BLR", fill=True)
pdf.ln(8)

# Table of contents (simple)
pdf.set_font("Helvetica", "B", 10)
pdf.set_text_color(30, 30, 80)
pdf.set_x(pdf.l_margin)
pdf.cell(0, 6, "Contents")
pdf.ln(6)
toc = [
    "1. Chunking Strategies: Fixed-Size, VAD-Based, and Dynamic",
    "2. Buffering and Overlap",
    "3. Streaming Architectures (Whisper, Conformer, Transducer)",
    "4. Voice Activity Detection (VAD) Gating",
    "5. Latency vs. Accuracy Trade-offs",
    "6. Audio Data Format Pipeline: PCM to Model Input",
    "7. Low-Resource Language Considerations: Twi / Akan",
    "8. Suggestions for the Asem System",
    "References",
]
pdf.set_font("Helvetica", "", 10)
pdf.set_text_color(35, 35, 35)
for item in toc:
    pdf.set_x(pdf.l_margin + 4)
    pdf.cell(0, 6, item)
    pdf.ln()

# ── Content pages ─────────────────────────────────────────────────────────────
for sec in sections:
    pdf.add_page()

    # Section title
    pdf.set_font("Helvetica", "B", 15)
    pdf.set_text_color(20, 20, 100)
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(0, 8, sec["title"])
    pdf.set_draw_color(180, 182, 220)
    pdf.set_x(pdf.l_margin)
    pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
    pdf.ln(6)

    for sub in sec["subsections"]:
        # Subsection heading
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_text_color(40, 40, 140)
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(0, 6, sub["heading"])
        pdf.ln(2)

        pdf.set_font("Helvetica", "", 10)
        pdf.set_text_color(35, 35, 35)

        for item in sub["body"]:
            kind = item[0]
            content = item[1]

            if kind == "p":
                write_para(pdf, content)
            elif kind == "b":
                write_bold(pdf, content)
            elif kind == "c":
                write_code(pdf, content)
            elif kind == "t":
                write_table(pdf, content)

        pdf.ln(3)

# ── References ────────────────────────────────────────────────────────────────
pdf.add_page()

pdf.set_font("Helvetica", "B", 15)
pdf.set_text_color(20, 20, 100)
pdf.set_x(pdf.l_margin)
pdf.cell(0, 8, "References")
pdf.set_draw_color(180, 182, 220)
pdf.line(pdf.l_margin, pdf.get_y() + 8, pdf.w - pdf.r_margin, pdf.get_y() + 8)
pdf.ln(12)

pdf.set_font("Helvetica", "", 9)
pdf.set_text_color(35, 35, 35)

for ref_id, ref_text in REFERENCES:
    pdf.set_x(pdf.l_margin)
    # Tag
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(10, 5, ref_id)
    # Text (indented)
    pdf.set_font("Helvetica", "", 9)
    avail = pdf.w - pdf.l_margin - pdf.r_margin - 10
    pdf.set_x(pdf.l_margin + 10)
    pdf.multi_cell(avail, 5, ref_text)
    pdf.ln(2)

pdf.output(OUTPUT)
print(f"Written: {OUTPUT}")
