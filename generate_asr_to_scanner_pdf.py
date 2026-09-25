"""
Generate: asr_to_scanner_pipeline.pdf
Technical walkthrough: how audio becomes a scripture suggestion, from
WhisperASRWorker through to ScriptureScanner.scan().
"""
import os
from fpdf import FPDF

OUTPUT = "asr_to_scanner_pipeline.pdf"

# DejaVu covers the Twi diacritics (ɛ, ɔ) that the PDF core fonts (latin-1 only) can't render.
_FONT_DIR = os.path.join(
    os.path.dirname(__import__("matplotlib").__file__), "mpl-data", "fonts", "ttf"
)

TITLE = "Asem System - From ASR Worker to Scripture Scanner"

sections = [
    {
        "heading": "Overview",
        "body": (
            "This document traces one path through the live pipeline: raw microphone audio arriving "
            "at the backend, through the ASR worker, across Kafka, into the scripture detector, and "
            "out as a verse suggestion. It reflects the code as of 2026-07-08.\n\n"
            "  audio_ws.py -> WhisperASRWorker -> KafkaTranscriptionProducer\n"
            "    -> [Kafka: twi-transcription] -> KafkaScriptureConsumer\n"
            "    -> StreamingScriptureDetector.update() -> ScriptureScanner.scan() (7 layers)\n"
            "    -> [Kafka: scripture-hits] + WS broadcast -> frontend"
        ),
    },
    {
        "heading": "1. Audio ingestion  (audio_ws.py, asr_worker.py)",
        "body": (
            "The /ws/audio WebSocket endpoint does almost nothing itself - it accepts raw Float32 PCM "
            "binary frames from the browser and hands each one straight to "
            "WhisperASRWorker.process_audio(), read fresh from backend.main on every message so a "
            "live model swap takes effect on the next chunk with no reconnect.\n\n"
            "process_audio() does three things per incoming chunk:\n"
            "  1. Resamples to 16 kHz if the browser sent a different rate.\n"
            "  2. Runs the chunk through Silero VAD (VoiceActivityDetector, vad.py) when "
            "VAD_ENABLED=true - silent chunks are dropped before they ever reach Whisper.\n"
            "  3. Appends the surviving PCM samples to a per-worker rolling buffer (self._buffer).\n\n"
            "Backpressure: if the buffer grows past MAX_QUEUE_SAMPLES (30s of audio) because "
            "transcription can't keep up, the oldest audio is dropped rather than allowed to grow "
            "unbounded."
        ),
    },
    {
        "heading": "2. Windowing - two modes  (asr_worker.py: _transcribe_loop)",
        "body": (
            "A background loop continuously pulls windows off the buffer and transcribes them. Which "
            "strategy runs is controlled by LA_ENABLED in .env.\n\n"
            "LocalAgreement-2 mode (_step_la) - la_enabled=true:\n"
            "  Pulls a 3.5s window (WINDOW_SAMPLES) every 2.0s (STEP_SAMPLES), so windows overlap by "
            "1.5s. Each window is transcribed, then passed through LocalAgreementBuffer.process() "
            "(local_agreement.py), which only emits a word once it has been confirmed by two "
            "consecutive overlapping passes - this is what suppresses hallucinated / repeated words "
            "before they ever reach Kafka.\n\n"
            "Direct mode (_step_direct) - la_enabled=false, the current .env setting:\n"
            "  Pulls a 4.0s chunk with 2.0s overlap, applies a simple RMS silence gate (threshold "
            "0.02), transcribes it, and emits the result immediately - no cross-window confirmation. "
            "This is the original, simpler behaviour; faster to emit, more prone to isolated "
            "hallucinations than LocalAgreement mode."
        ),
    },
    {
        "heading": "3. Transcription  (_transcribe)",
        "body": (
            "Model selection happens once at worker construction, branching on whether the model "
            "name contains 'mms':\n\n"
            "  MMS/Akan path: loads facebook/mms-1b-all as the base model, then loads the local "
            "fine-tuned adapter (mms-twi-finetuned/adapter.aka.safetensors) into a resized lm_head "
            "matching the fine-tuned tokenizer's vocab size. Runs on CPU (Wav2Vec2/CTC has limited "
            "MPS op coverage).\n\n"
            "  Whisper path: loads the given Whisper checkpoint directly via the HF pipeline. Uses "
            "MPS (Apple GPU) when available, 3-5x faster than CPU.\n\n"
            "For Whisper, generation is constrained with repetition_penalty=1.3 and "
            "no_repeat_ngram_size=3 to actively fight the repeated-word hallucination pattern this "
            "model is prone to on short/ambiguous audio. return_timestamps=True exposes a "
            "no_speech_prob per segment; if every segment in a chunk exceeds NO_SPEECH_THRESHOLD "
            "(0.6), the whole chunk is dropped as silence/noise rather than emitted as garbage text.\n\n"
            "Finally, _strip_repetitions() collapses any run of 3+ identical consecutive words down "
            "to one (a signature of leftover hallucination loops), and discards the chunk entirely if "
            "fewer than 2 words survive."
        ),
    },
    {
        "heading": "4. Emit to Kafka  (_emit, kafka/producer.py)",
        "body": (
            "Whatever text survives - joined LocalAgreement words or a direct-mode chunk - is sent "
            "as-is, with no further normalization or number conversion, to "
            "KafkaTranscriptionProducer.send_chunk(). This blocks on send_and_wait() until Kafka "
            "acknowledges the write, then publishes to the 'twi-transcription' topic as:\n\n"
            "  { session_id, chunk_id: 'asr-<n>', text, timestamp, is_final: false }\n\n"
            "This is the exact text the scanner will see downstream - there is no intermediate "
            "cleanup step between ASR output and scripture detection."
        ),
    },
    {
        "heading": "5. Kafka consumer  (kafka/consumer.py)",
        "body": (
            "KafkaScriptureConsumer.run() reads every message on 'twi-transcription' and does two "
            "things per chunk:\n\n"
            "  1. Immediately pushes the raw transcript to the WebSocket broadcast queue, so the "
            "frontend transcript panel updates without waiting for scripture detection.\n"
            "  2. Spawns a background asyncio task, _detect_and_broadcast(), to run detection - the "
            "consume loop itself never blocks on detection.\n\n"
            "Inside that background task: it acquires a session-wide asyncio.Lock (_detect_lock) "
            "before calling the detector, because the underlying SentenceTransformer model is not "
            "thread-safe and can only serve one call at a time. If a chunk has been waiting more than "
            "10 seconds by the time it reaches the front of that lock, it is skipped as stale rather "
            "than producing a late, irrelevant hit."
        ),
    },
    {
        "heading": "6. Buffering the transcript  (StreamingScriptureDetector.update)",
        "body": (
            "whisper_scanner_v2.StreamingScriptureDetector holds a per-session rolling word buffer "
            "(deque, maxlen=30 words, configured via buffer_words in backend/scanner/__init__.py). "
            "Every incoming chunk's words are appended to this buffer, and the *entire* current "
            "buffer - not just the new words - is re-scanned on every single call:\n\n"
            "  current_text = ' '.join(session_buffers[session_id])\n"
            "  results = scanner.scan(current_text)\n\n"
            "This means detection latency scales with how often chunks arrive, not with how much new "
            "text each one contains - a real pile-up risk if the scanner ever falls behind the ASR "
            "emit rate, since each chunk still queues its own detection task behind the lock."
        ),
    },
    {
        "heading": "7. The scanner - 7 layers  (ScriptureScanner.scan, whisper_scanner_v2.py)",
        "body": (
            "Before any layer runs, scan() calls normalize_numbers() (line 2689), which uses a real "
            "TwiNumberConverter instance (twi_number_converter/converter.py, instantiated in "
            "__init__) to find spoken Twi number words in the transcript - e.g. 'mmiɛnsa' -> '3', "
            "'dunsia' -> '16' - and replace them with digit strings in place. Every layer below "
            "operates on this already-normalized text, not the raw transcript.\n\n"
            "Layer 0 - Anchor phrases: a small hard-coded dict of exact well-known phrases (e.g. "
            "'onyankopɔn dɔɔ wiase yi' -> John 3:16) matched by simple substring check. No model "
            "inference, near-instant, confidence 0.99 when it hits.\n\n"
            "Layer 1 - Gazetteer: regex-matches a book name (via BOOK_VARIANTS, curated spellings per "
            "book) then looks for digit numbers in the following text to infer chapter:verse. Because "
            "normalize_numbers() already converted spoken number words to digits before this layer "
            "runs, a reference spoken entirely in words (e.g. 'Yohane mmiɛnsa dunsia') is caught here "
            "too, not just literal digit references.\n\n"
            "Layers 2 & 3 - Reference / content vector search: generate sliding windows of the "
            "buffer text (7 window sizes, ~3-30 words), embed them with a sentence-transformer "
            "(currently 'abena', Ghana-NLP's Asante-Twi model) and search the reference/content FAISS "
            "indices. All window texts across both layers are now batch-encoded in one model.encode() "
            "call and cached (_encode_cache) so an identical window phrase is never re-embedded "
            "twice in the same scan.\n\n"
            "Layer 4 - Quote boundaries: looks for explicit quoting language (QUOTE_INTRO_WORDS / "
            "QUOTE_END_WORDS, e.g. 'ka sɛ ... nti') to isolate a quoted span and match it directly.\n\n"
            "Layer 5 - Short quote fuzzy: 3-5 word windows matched with fuzzy string similarity "
            "(rapidfuzz) against verse content, for short spoken quotes that don't embed well.\n\n"
            "Layer 6 - Direct fuzzy DB: fuzzy match against the full ~31K-verse Bible table directly, "
            "as a last-resort catch-all.\n\n"
            "Fusion: all layer hits are merged, keeping the best-scoring match per verse."
        ),
    },
    {
        "heading": "8. Picking a winner  (StreamingScriptureDetector.update, continued)",
        "body": (
            "Results are sorted by confidence. Anything at or above emit_threshold (0.35 in .env's "
            "SCANNER_EMIT_THRESHOLD) is a candidate:\n\n"
            "  - If the top candidate's confidence >= LLM_DIRECT_THRESHOLD (0.80), it's emitted "
            "directly - no LLM call needed.\n"
            "  - Otherwise, if an LLM reranker is configured and enabled (LLM_ENABLED=true; currently "
            "false), the top 3 candidates are handed to LLMReranker.rerank() (backend/llm/reranker.py) "
            "which asks an LLM - cohere, anthropic, openai, or gemini, selected by LLM_PROVIDER - "
            "which one actually matches the transcript, or proposes a different verse entirely, "
            "looked up straight from the Bible DB.\n"
            "  - Otherwise, the top-scoring candidate wins by default (winner-takes-all: at most one "
            "hit is ever emitted per scan, even if several verses scored above threshold).\n\n"
            "Emitting a hit triggers a soft reset: the buffer is trimmed down to its last "
            "tail_words_after_emit words (4) so the next scan starts mostly fresh instead of "
            "re-matching the same verse again. After 3 consecutive chunks with no hit, a full reset "
            "clears the buffer entirely."
        ),
    },
    {
        "heading": "9. Out to the frontend",
        "body": (
            "An emitted hit is normalized (normalize_hit() in kafka/consumer.py) into a plain dict, "
            "pushed onto the WebSocket broadcast queue for the operator dashboard, and also published "
            "to the 'scripture-hits' Kafka topic for anything else consuming that stream. The "
            "operator can then push the suggested verse to the audience screens over "
            "BroadcastChannel / localStorage."
        ),
    },
    {
        "heading": "Known gaps in this path",
        "body": (
            "  - Detection is serialized per session behind a single asyncio.Lock with no coalescing: "
            "if scanning falls behind the rate chunks arrive, tasks queue up rather than being merged "
            "or dropped, and only the 10s staleness check provides any relief."
        ),
    },
]


class PDF(FPDF):
    def header(self):
        self.set_font("DejaVu", "B", 9)
        self.set_text_color(120, 120, 120)
        self.cell(0, 8, TITLE, align="R")
        self.ln(2)
        self.set_draw_color(200, 200, 200)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(4)

    def footer(self):
        self.set_y(-14)
        self.set_font("DejaVu", "", 8)
        self.set_text_color(160, 160, 160)
        self.cell(0, 6, f"Page {self.page_no()}", align="C")


pdf = PDF()
pdf.add_font("DejaVu", "", os.path.join(_FONT_DIR, "DejaVuSans.ttf"))
pdf.add_font("DejaVu", "B", os.path.join(_FONT_DIR, "DejaVuSans-Bold.ttf"))
pdf.add_font("DejaVuMono", "", os.path.join(_FONT_DIR, "DejaVuSansMono.ttf"))
pdf.set_margins(20, 18, 20)
pdf.set_auto_page_break(auto=True, margin=18)
pdf.add_page()

# ── Cover title ───────────────────────────────────────────────────────────────
pdf.set_font("DejaVu", "B", 20)
pdf.set_text_color(30, 30, 30)
pdf.multi_cell(0, 10, TITLE, align="L")
pdf.ln(2)

pdf.set_font("DejaVu", "", 10)
pdf.set_text_color(100, 100, 100)
pdf.cell(0, 6, "Asem System  |  Technical Reference  |  2026-07-08", align="L")
pdf.ln(10)

pdf.set_draw_color(80, 80, 200)
pdf.set_line_width(0.6)
pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
pdf.set_line_width(0.2)
pdf.ln(8)

# ── Sections ──────────────────────────────────────────────────────────────────
for sec in sections:
    pdf.set_font("DejaVu", "B", 12)
    pdf.set_text_color(40, 40, 160)
    pdf.multi_cell(0, 7, sec["heading"])
    pdf.ln(1)

    pdf.set_font("DejaVu", "", 10)
    pdf.set_text_color(40, 40, 40)

    for line in sec["body"].split("\n"):
        if line.strip() == "":
            pdf.ln(3)
            continue
        is_code = line.startswith("  ") or line.startswith("    ") or "->" in line
        pdf.set_x(pdf.l_margin)
        if is_code:
            pdf.set_font("DejaVuMono", "", 8)
            pdf.set_text_color(50, 50, 50)
            pdf.multi_cell(0, 4.5, line.rstrip())
            pdf.set_font("DejaVu", "", 10)
            pdf.set_text_color(40, 40, 40)
        else:
            pdf.multi_cell(0, 5.5, line)

    pdf.ln(6)

pdf.output(OUTPUT)
print(f"Written: {OUTPUT}")
