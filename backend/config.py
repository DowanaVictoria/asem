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

    # ASR
    use_real_asr: bool = True
    whisper_model: str = "jackiejoe45/twi_trained_whisper"
    asr_api_url: str = "https://whisper-service-public-194975005212.europe-west4.run.app/transcribe"  # URL for external API ASR model

    # LocalAgreement-2 + Silero VAD (applies to all real ASR workers)
    la_enabled:    bool  = False
    vad_enabled:   bool  = False
    vad_threshold: float = 0.5
    la_min_words:  int   = 3

    # LLM re-ranker (optional — improves scripture detection accuracy)
    llm_enabled: bool = False
    llm_provider: str = "cohere"          # cohere | anthropic | openai
    llm_api_key: str = ""
    llm_model: str = "c4ai-aya-expanse-8b"
    llm_direct_threshold: float = 0.80    # confidence >= this skips LLM (fast path)


settings = Settings()
