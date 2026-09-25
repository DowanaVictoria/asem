import logging
import os
import sys

from backend.config import settings
from .mock_detector import MockStreamingDetector

log = logging.getLogger("scanner")


def _build_faiss_detector():
    """Builds the real FAISS/embedding-based StreamingScriptureDetector."""
    # Add project root to sys.path so whisper_scanner_v3.py can be imported
    project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
    sys.path.insert(0, project_root)
    from whisper_scanner_v3 import ScriptureScanner, StreamingScriptureDetector

    model_key = settings.embedding_model
    index_dir = os.path.join(project_root, "data", "indices", model_key)

    log.info("Loading real ScriptureScanner (model=%s, indices=%s)...", model_key, index_dir)
    if not settings.use_embedding_layers:
        log.warning(
            "use_embedding_layers=false — scanner will only run Layers 0/1/6 "
            "(regex + fuzzy); low-confidence results depend on LLM_ENABLED=true "
            "to fall through to the LLM detector"
        )
    scanner = ScriptureScanner(
        bible_db_path=settings.bible_db_path,
        reference_index_path=os.path.join(index_dir, "reference_index.faiss"),
        reference_metadata_path=os.path.join(index_dir, "reference_metadata.json"),
        content_index_path=os.path.join(index_dir, "content_index.faiss"),
        content_metadata_path=os.path.join(index_dir, "content_metadata.json"),
        embedding_model=model_key,
        use_embedding_layers=settings.use_embedding_layers,
    )

    llm_detector = None
    reranker = None
    if settings.llm_enabled and settings.llm_api_key:
        if settings.llm_mode == "rerank":
            reranker = _build_reranker()
        elif settings.llm_mode == "realtime":
            llm_detector = _build_realtime_detector()   # goes in the llm_detector slot
        else:
            llm_detector = _build_llm_detector()
    elif settings.llm_enabled:
        log.warning("LLM_ENABLED=true but LLM_API_KEY is not set — LLM fallback disabled")

    corrector = None
    if settings.llm_correction_enabled and settings.llm_api_key:
        corrector = _build_corrector()
    elif settings.llm_correction_enabled:
        log.warning("LLM_CORRECTION_ENABLED=true but LLM_API_KEY is not set — correction pass disabled")

    return StreamingScriptureDetector(
        scanner,
        emit_threshold=settings.scanner_emit_threshold,
        buffer_words=30,
        tail_words_after_emit=4,
        llm_detector=llm_detector,
        reranker=reranker,
        rerank_top_k=settings.llm_rerank_candidates,
        llm_direct_threshold=settings.llm_direct_threshold,
        corrector=corrector,
        chunk_window_mode=settings.scanner_chunk_window_mode,
        chunk_window_size=settings.scanner_chunk_window_size,
    )


def _build_llm_detector():
    """Builds the standalone LLM-only detector. Returns None if no API key is configured."""
    if not settings.llm_api_key:
        log.warning("LLM-only detector requested but LLM_API_KEY is not set")
        return None
    from .llm_detector import LLMOnlyDetector
    log.info("Loading LLM-only detector (provider=%s, model=%s)...",
             settings.llm_provider, settings.llm_model)
    return LLMOnlyDetector(
        provider=settings.llm_provider,
        api_key=settings.llm_api_key,
        model=settings.llm_model,
        db_path=settings.bible_db_path,
    )


def _build_realtime_detector():
    """Builds the OpenAI Realtime WebSocket detector. Returns None if no usable key."""
    key = settings.llm_api_key
    if not key or not key.startswith("sk-"):
        log.warning("realtime detector requested but LLM_API_KEY is not an OpenAI (sk-) key")
        return None
    from .realtime_detector import RealtimeLLMDetector
    log.info("Loading Realtime LLM detector (model=%s)...", settings.realtime_model)
    return RealtimeLLMDetector(
        api_key=key,
        model=settings.realtime_model,
        db_path=settings.bible_db_path,
        reset_turns=settings.realtime_reset_turns,
        response_timeout=settings.realtime_response_timeout,
        lexical_floor=settings.realtime_lexical_floor,
        dynamic_confidence=settings.realtime_dynamic_confidence,
        prewarm_reconnect=settings.realtime_prewarm_reconnect,
        prewarm_margin_turns=settings.realtime_prewarm_margin_turns,
    )


def _build_reranker():
    """Builds the LLM candidate re-ranker. Returns None if no API key is configured."""
    if not settings.llm_api_key:
        log.warning("LLM reranker requested but LLM_API_KEY is not set")
        return None
    from backend.llm.reranker import LLMReranker
    log.info("Loading LLM reranker (provider=%s, model=%s)...",
             settings.llm_provider, settings.llm_model)
    return LLMReranker(
        provider=settings.llm_provider,
        api_key=settings.llm_api_key,
        model=settings.llm_model,
        db_path=settings.bible_db_path,
    )


def _build_corrector():
    """Builds the LLM text-correction pass. Returns None if no API key is configured."""
    if not settings.llm_api_key:
        log.warning("LLM corrector requested but LLM_API_KEY is not set")
        return None
    from backend.llm.corrector import LLMTextCorrector
    log.info("Loading LLM text corrector (provider=%s, model=%s)...",
             settings.llm_provider, settings.llm_model)
    return LLMTextCorrector(
        provider=settings.llm_provider,
        api_key=settings.llm_api_key,
        model=settings.llm_model,
    )


def get_detector():
    """
    Returns the scripture detector instance that actually drives the live
    UI/broadcast. Set USE_REAL_SCANNER=true in .env to activate the real
    FAISS-based ScriptureScanner. Set USE_LLM_SCANNER=true to use the
    standalone LLM detector instead — takes priority over USE_REAL_SCANNER
    /mock when enabled.
    """
    if settings.use_llm_scanner:
        if settings.llm_scanner_kind == "realtime":
            llm_detector = _build_realtime_detector()
        else:
            llm_detector = _build_llm_detector()
        if llm_detector is not None:
            return llm_detector
        log.warning("Falling back to USE_REAL_SCANNER/mock")

    if not settings.use_real_scanner:
        return MockStreamingDetector()

    return _build_faiss_detector()


def get_comparison_detector():
    """
    Returns a second detector for side-by-side comparison logging only —
    never drives the UI. This is "the other" detector relative to whichever
    one get_detector() picked, so both can run on the same input for
    evaluation. Returns None if COMPARE_SCANNERS is off or the comparison
    detector's requirements (e.g. an LLM API key) aren't met.
    """
    if not settings.compare_scanners:
        return None

    if settings.use_llm_scanner:
        # Primary is the LLM detector — compare against the FAISS scanner.
        if not settings.use_real_scanner:
            log.warning("COMPARE_SCANNERS=true but USE_REAL_SCANNER=false — nothing to compare against")
            return None
        return _build_faiss_detector()

    # Primary is the FAISS scanner (or mock) — compare against the LLM detector.
    return _build_llm_detector()
