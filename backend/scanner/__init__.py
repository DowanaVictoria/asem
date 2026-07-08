import logging
import os
import sys

from backend.config import settings
from .mock_detector import MockStreamingDetector

log = logging.getLogger("scanner")


def get_detector():
    """
    Returns the scripture detector instance to use.
    Set USE_REAL_SCANNER=true in .env to activate the real ScriptureScanner.
    """
    if not settings.use_real_scanner:
        return MockStreamingDetector()

    # Add project root to sys.path so whisper_scanner_v2.py can be imported
    project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
    sys.path.insert(0, project_root)
    from whisper_scanner_v2 import ScriptureScanner, StreamingScriptureDetector

    model_key = settings.embedding_model
    index_dir = os.path.join(project_root, "data", "indices", model_key)

    log.info("Loading real ScriptureScanner (model=%s, indices=%s)...", model_key, index_dir)
    scanner = ScriptureScanner(
        bible_db_path=settings.bible_db_path,
        reference_index_path=os.path.join(index_dir, "reference_index.faiss"),
        reference_metadata_path=os.path.join(index_dir, "reference_metadata.json"),
        content_index_path=os.path.join(index_dir, "content_index.faiss"),
        content_metadata_path=os.path.join(index_dir, "content_metadata.json"),
        embedding_model=model_key,
    )

    reranker = None
    if settings.llm_enabled and settings.llm_api_key:
        from backend.llm.reranker import LLMReranker
        reranker = LLMReranker(
            provider=settings.llm_provider,
            api_key=settings.llm_api_key,
            model=settings.llm_model,
            db_path=settings.bible_db_path,
        )
    elif settings.llm_enabled:
        log.warning("LLM_ENABLED=true but LLM_API_KEY is not set — reranker disabled")

    return StreamingScriptureDetector(
        scanner,
        emit_threshold=settings.scanner_emit_threshold,
        buffer_words=30,
        tail_words_after_emit=4,
        reranker=reranker,
        llm_direct_threshold=settings.llm_direct_threshold,
    )
