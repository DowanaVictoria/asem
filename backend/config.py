from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    kafka_bootstrap: str = "localhost:9092"
    session_id: str = "demo-session-001"
    asr_interval_s: float = 2.2

    use_real_scanner: bool = False
    bible_db_path: str = "data/twi_bible.db"
    reference_index_path: str = "data/bible_reference_index.faiss"
    reference_metadata_path: str = "data/bible_reference_metadata.json"
    content_index_path: str = "data/bible_content_index.faiss"
    content_metadata_path: str = "data/bible_content_metadata.json"
    scanner_emit_threshold: float = 0.65
    embedding_model_path: str = "models/paraphrase-multilingual-MiniLM-L12-v2"

    # Embedding model selection (must match a key in whisper_scanner_v2.EMBEDDING_MODELS)
    # Run build_index.py --model <key> first to generate the indices for that model.
    embedding_model: str = "me5-large"

    # When false, ScriptureScanner skips every layer that calls the embedding
    # model (1b/3/4/5 — semantic gazetteer, content vector, quote boundaries,
    # short-quote fuzzy) and only runs the regex/fuzzy layers (0/1/6). Meant
    # to be paired with llm_enabled=true so low/no-confidence results from
    # those cheap layers fall through to the LLM reranker instead.
    use_embedding_layers: bool = True

    # StreamingScriptureDetector ingest mode.
    #  true  → chunk-level sliding window: keep the last
    #          `scanner_chunk_window_size` ASR chunks and re-scan their
    #          concatenation each time (chunk 1 → [1]; 2 → [1,2]; 3 →
    #          [1,2,3]; 4 → [2,3,4]; …).
    #  false → ORIGINAL behaviour: one rolling word-level buffer
    #          (deque(maxlen=buffer_words)) accumulating across chunks
    #          until a soft/full reset.
    scanner_chunk_window_mode: bool = True
    scanner_chunk_window_size: int = 3

    # ASR
    use_real_asr: bool = True
    whisper_model: str = "jackiejoe45/twi_trained_whisper"
    asr_api_url: str = "https://whisper-service-public-194975005212.europe-west4.run.app/transcribe"  # URL for external API ASR model

    # MMS (Wav2Vec2) inference device. Kept off MPS by default — the code's
    # long-standing assumption was "limited MPS op coverage" on this model,
    # though a full 28.5-minute real-sermon soak test (2026-09-16, real VAD +
    # adapter loading + chunking, not just isolated calls) ran clean with no
    # crashes and ~4.5x faster than real-time (0.22x ratio) vs CPU's ~1-1.7x.
    # Flip to true to use it — recommended, but soak-test again on any new
    # audio shape before trusting it unattended in front of a live service.
    mms_use_mps: bool = False

    # LocalAgreement-2 + Silero VAD (applies to all real ASR workers)
    la_enabled:    bool  = False
    vad_enabled:   bool  = False
    vad_threshold: float = 0.5
    la_min_words:  int   = 3

    # n-gram LM beam-search decoding for the MMS/CTC path (pluggable, off by
    # default). Replaces greedy CTC decode with Twi-LM-guided beam search —
    # fixes word boundaries and real-word spelling. Build the LM once with
    # `python -m backend.whisper.asr_lm.build_lm`.
    asr_lm_enabled:    bool  = False
    asr_lm_path:       str   = "data/asr_lm/twi_ngram.pkl"
    # 0.3 / 4.0 tuned on garbled sermon audio (weak CTC space tokens — a low LM
    # weight + high word bonus stops the beam gluing words together). Clean read
    # speech does better at 0.5 / 1.5.
    asr_lm_alpha:      float = 0.3    # LM weight
    asr_lm_beta:       float = 4.0    # word-insertion bonus
    asr_lm_beam_width: int   = 100

    # LLM re-ranker / fallback (optional — improves scripture detection accuracy).
    # Fires only when the FAISS layers are uncertain (top confidence between
    # scanner_emit_threshold and llm_direct_threshold, or no hit at all).
    llm_enabled: bool = False
    llm_provider: str = "cohere"          # cohere | anthropic | openai | gemini
    llm_api_key: str = ""
    llm_model: str = "c4ai-aya-expanse-8b"
    llm_direct_threshold: float = 0.80    # confidence >= this skips LLM (fast path)

    # How the LLM is used when it fires:
    #   "rerank"   — LLMReranker: hand it the top-N FAISS candidates, it picks one
    #                (or names its own if none fit). FAISS recall + LLM judgement.
    #   "detect"   — LLMOnlyDetector: ignore FAISS candidates, one stateless
    #                chat-completions call per chunk to name a verse.
    #   "realtime" — RealtimeLLMDetector: one persistent OpenAI Realtime WebSocket
    #                per session; the model keeps the whole sermon in context.
    #                Needs an OpenAI (sk-) key in llm_api_key.
    llm_mode: str = "detect"
    llm_rerank_candidates: int = 3        # how many FAISS candidates to show the reranker

    # RealtimeLLMDetector settings (used when llm_mode="realtime", or when
    # use_llm_scanner=true + llm_scanner_kind="realtime").
    realtime_model: str = "gpt-realtime-2.1"
    realtime_reset_turns: int = 40        # reconnect the socket after N turns (bounds context/cost)
    realtime_response_timeout: float = 15.0
    realtime_lexical_floor: float = 0.0   # 0 = off; >0 applies the anti-hallucination overlap check
    # true  = confidence is computed from how much the guessed verse's real
    #         text actually overlaps with what was heard (see
    #         RealtimeLLMDetector._parse) — a self-named answer backed by a
    #         near-verbatim quote scores higher than one backed by nothing.
    # false = revert to the old behaviour: every self-named answer gets a
    #         flat, hardcoded 0.9 regardless of how well-supported it is.
    realtime_dynamic_confidence: bool = True
    # true  = start connecting the NEXT socket in the background once a
    #         session is within realtime_prewarm_margin_turns of
    #         realtime_reset_turns, so the reconnect (measured ~4.4s live)
    #         doesn't block a real chunk's detection pass when the cap hits.
    # false = revert to the old behaviour: connect synchronously, in the
    #         critical path, exactly when the cap is hit.
    realtime_prewarm_reconnect: bool = True
    realtime_prewarm_margin_turns: int = 5

    # LLM text-correction pass (optional — reuses llm_provider/llm_api_key/llm_model).
    # Sits between the fast scanner layers and the LLM reranker above: on an
    # uncertain chunk, corrects likely ASR errors and re-scans before falling
    # through to the (more expensive) reranker/LLM-only detector call.
    llm_correction_enabled: bool = False

    # LLM-only scanner (separate detection branch — replaces the FAISS-based
    # ScriptureScanner entirely with a direct LLM call per detect() pass).
    # Independent of llm_enabled/reranker above, which only augments the
    # FAISS-based scanner's own candidates.
    use_llm_scanner: bool = False
    # Which LLM detector use_llm_scanner uses:
    #   "chat"     — LLMOnlyDetector (stateless chat-completions)
    #   "realtime" — RealtimeLLMDetector (persistent Realtime WebSocket)
    llm_scanner_kind: str = "chat"

    # When true, also runs whichever detector ISN'T driving the live UI
    # (see get_comparison_detector()) on the same input, and logs both
    # predictions side by side to a text file for offline comparison.
    compare_scanners: bool = False


settings = Settings()
