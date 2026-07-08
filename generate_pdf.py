from fpdf import FPDF

OUTPUT = "audio_pipeline.pdf"

TITLE = "Asem System - Audio to Transcription Pipeline"

sections = [
    {
        "heading": "Overview",
        "body": (
            "The pipeline moves audio from the browser to a transcription model in four stages: "
            "capture, WebSocket transport, buffering, and inference. Both microphone and file sources "
            "produce identical Float32 PCM data at 16 kHz, so the backend sees no difference between them."
        ),
    },
    {
        "heading": "1. Browser Audio Capture  (useAudioCapture.ts)",
        "body": (
            "Two input modes are supported, both producing the same output format.\n\n"
            "Mic mode: The Web Audio API opens an AudioContext at 16 kHz. A ScriptProcessorNode "
            "with a buffer size of 8 192 samples (~512 ms) fires onaudioprocess on every buffer. "
            "Each callback sends the raw Float32Array as a binary WebSocket frame to "
            "ws://localhost:8000/ws/audio.\n\n"
            "File mode: The selected audio file is decoded via AudioContext.decodeAudioData(). "
            "The resulting Float32 PCM array is sliced into 8 192-sample chunks and sent at "
            "real-time pace using a setTimeout loop (interval = BUFFER_SIZE / 16000 * 1000 ms). "
            "A second AudioContext plays the file through the speakers in sync with the send loop.\n\n"
            "In both cases the wire format is raw Float32 PCM, mono, 16 kHz - no headers or framing."
        ),
    },
    {
        "heading": "2. Backend WebSocket Receiver  (audio_ws.py)",
        "body": (
            "The /ws/audio endpoint is intentionally minimal. It accepts the connection, then loops "
            "on await ws.receive_bytes() and immediately calls asr_worker.process_audio(data). "
            "The worker reference is read from backend.main on every iteration, so a hot model swap "
            "via switch_asr_worker() takes effect with the very next audio chunk - no reconnect needed."
        ),
    },
    {
        "heading": "3. ASR Worker - Buffering Logic  (shared by all worker types)",
        "body": (
            "process_audio() appends incoming bytes to a numpy float32 ring buffer. This call is "
            "fast and never blocks the WebSocket receive loop.\n\n"
            "A background asyncio task (_transcribe_loop) runs concurrently and applies the "
            "following rules on each iteration:\n\n"
            "  Wait: loop sleeps 100 ms if the buffer has fewer than 32 000 samples (2 seconds).\n\n"
            "  Overlap: each 2-second window retains the last 0.3 seconds from the previous window "
            "to preserve word context across chunk boundaries.\n\n"
            "  Silence gate: chunks with RMS below 0.005 are discarded without inference.\n\n"
            "  Backpressure: if the buffer grows beyond 30 seconds, the oldest audio is dropped to "
            "keep the system near real-time rather than accumulating an unbounded backlog."
        ),
    },
    {
        "heading": "4a. On-Device Inference  (WhisperASRWorker - asr_worker.py)",
        "body": (
            "Supports two model variants selected at startup:\n\n"
            "MMS (facebook/mms-1b-all): loaded as a Wav2Vec2ForCTC model. The processor tokenizer "
            "target language is set to 'aka' (Akan, the language family that includes Asante Twi), "
            "and the Akan adapter weights are loaded. Inference runs through a Hugging Face "
            "automatic-speech-recognition pipeline.\n\n"
            "Whisper (jackiejoe45/twi_trained_whisper): loaded directly via the same pipeline "
            "abstraction without MMS-specific adapter loading.\n\n"
            "In both cases inference is dispatched with asyncio.to_thread(self._transcribe, audio) "
            "so the event loop is never stalled by CPU-bound model execution. The internal call is "
            "self._pipe({'array': audio, 'sampling_rate': 16000})."
        ),
    },
    {
        "heading": "4b. External API Inference  (ApiASRWorker - api_asr_worker.py)",
        "body": (
            "The float32 chunk is first converted to 16-bit mono WAV bytes in memory using the "
            "wave standard library. The WAV bytes are then POSTed to the configured Cloud Run "
            "endpoint as multipart form data with two fields: file (audio.wav, content-type "
            "audio/wav) and language (tw for Twi).\n\n"
            "The request uses aiohttp with a 10-second timeout. A successful response is expected "
            "to return JSON of the form {\"text\": \"transcription result\"}. HTTP errors or JSON "
            "parse failures are logged and return an empty string (the chunk is silently skipped)."
        ),
    },
    {
        "heading": "5. Transcript Published to Kafka",
        "body": (
            "After a non-empty transcription is produced (by either worker type), it is forwarded "
            "to the Kafka producer:\n\n"
            "    producer.send_chunk({\n"
            "        'session_id': ...,\n"
            "        'chunk_id':   'asr-N' or 'api-asr-N',\n"
            "        'text':       transcription text,\n"
            "        'timestamp':  seconds since session start,\n"
            "        'is_final':   False,\n"
            "    })\n\n"
            "The message lands on the twi-transcription Kafka topic. The scripture consumer picks "
            "it up and feeds the text into the StreamingScriptureDetector for real-time Bible "
            "reference detection."
        ),
    },
    {
        "heading": "End-to-End Summary",
        "body": (
            "Browser mic or file\n"
            "  -> Float32 PCM chunks over WebSocket (/ws/audio)\n"
            "  -> asr_worker.process_audio() appends to numpy buffer\n"
            "  -> _transcribe_loop() waits for 2s, gates silence, runs inference\n"
            "  -> On-device: HF pipeline (MMS/Whisper) via asyncio.to_thread\n"
            "     API mode:  WAV bytes POSTed to Cloud Run, JSON response parsed\n"
            "  -> producer.send_chunk() -> Kafka twi-transcription topic\n"
            "  -> Scripture consumer -> StreamingScriptureDetector"
        ),
    },
]


class PDF(FPDF):
    def header(self):
        self.set_font("Helvetica", "B", 9)
        self.set_text_color(120, 120, 120)
        self.cell(0, 8, TITLE, align="R")
        self.ln(2)
        self.set_draw_color(200, 200, 200)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(4)

    def footer(self):
        self.set_y(-14)
        self.set_font("Helvetica", "", 8)
        self.set_text_color(160, 160, 160)
        self.cell(0, 6, f"Page {self.page_no()}", align="C")


pdf = PDF()
pdf.set_margins(20, 18, 20)
pdf.set_auto_page_break(auto=True, margin=18)
pdf.add_page()

# ── Cover title ───────────────────────────────────────────────────────────────
pdf.set_font("Helvetica", "B", 20)
pdf.set_text_color(30, 30, 30)
pdf.multi_cell(0, 10, TITLE, align="L")
pdf.ln(2)

pdf.set_font("Helvetica", "", 10)
pdf.set_text_color(100, 100, 100)
pdf.cell(0, 6, "Asem System  |  Technical Reference  |  2026-04-16", align="L")
pdf.ln(10)

pdf.set_draw_color(80, 80, 200)
pdf.set_line_width(0.6)
pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
pdf.set_line_width(0.2)
pdf.ln(8)

# ── Sections ──────────────────────────────────────────────────────────────────
for sec in sections:
    # Section heading
    pdf.set_font("Helvetica", "B", 12)
    pdf.set_text_color(40, 40, 160)
    pdf.multi_cell(0, 7, sec["heading"])
    pdf.ln(1)

    # Body text
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(40, 40, 40)

    # Render lines: indent lines starting with spaces/arrows as monospaced
    for line in sec["body"].split("\n"):
        if line.strip() == "":
            pdf.ln(3)
            continue
        is_code = line.startswith("  ") or line.startswith("    ") or "->" in line
        pdf.set_x(pdf.l_margin)
        if is_code:
            pdf.set_font("Courier", "", 8)
            pdf.set_text_color(50, 50, 50)
            pdf.multi_cell(0, 4.5, line.rstrip())
            pdf.set_font("Helvetica", "", 10)
            pdf.set_text_color(40, 40, 40)
        else:
            pdf.multi_cell(0, 5.5, line)

    pdf.ln(6)

pdf.output(OUTPUT)
print(f"Written: {OUTPUT}")
