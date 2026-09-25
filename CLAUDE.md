# Asem System

Real-time, AI-assisted presentation platform for **Twi-language church sermons**, built as a school demonstration project. It transcribes live speech, suggests matching Bible verses in real time, and lets an operator push verses to audience display screens.

## Architecture

```
Audio Input (Microphone/File)
    ↓
[WebSocket /ws/audio] → ASR Worker (mock | on-device MMS/Whisper | external API)
    ↓ (LocalAgreement-2 + Silero VAD, optional)
[Kafka: twi-transcription topic] → Scripture Consumer
    ↓
Scripture Scanner (FAISS + Vector Search, or Mock Detector) → optional LLM re-ranker
    ↓
[Kafka: scripture-hits topic] → WebSocket Broadcast Queue
    ↓
FastAPI Backend (WebSocket /ws/operator, REST /api/*)
    ↓
Operator Dashboard (React SPA /operator) + Audience Screens (/screen/:id)
```

ASR is hot-swappable at runtime via `switch_asr_worker()` in `backend/main.py`. Modes: `mock`, `mms`, `whisper`, `api`.

## Key Backend Files
- `backend/main.py` — entry point, lifespan hooks, `switch_asr_worker()`
- `backend/config.py` — Pydantic settings loaded from `.env`
- `backend/kafka/producer.py`, `backend/kafka/consumer.py` — Kafka producer/consumer
- `backend/scanner/__init__.py` — runtime gate (mock vs real scanner), wires up `LLMReranker` if `LLM_ENABLED=true`
- `backend/scanner/mock_detector.py` — hardcoded Twi keyword hits for demo
- `backend/whisper/asr_worker.py` — on-device ASR (MMS / Whisper), LocalAgreement-2 + repetition suppression
- `backend/whisper/local_agreement.py` — LocalAgreement-2 buffer (confirms words across overlapping passes)
- `backend/whisper/vad.py` — Silero VAD gate for silent chunks
- `backend/whisper/api_asr_worker.py` — external HTTP API ASR (Cloud Run endpoint)
- `backend/whisper/mock_asr.py` — replays fixed Twi transcript for demo mode
- `backend/llm/reranker.py` — optional LLM re-ranker over FAISS candidates (cohere / anthropic / openai / gemini); wired for `LLMOnlyDetector`, not yet as a true candidate re-ranker in v3
- `backend/llm/corrector.py` — LLM text-correction pass over the buffer, runs before any scanner layer
- `backend/scanner/llm_detector.py` — `LLMOnlyDetector`, the low-confidence fallback
- `backend/ws/` — `/ws/operator`, `/ws/audio` WebSocket routers + connection manager
- `backend/api/search.py` — `GET /api/search` (SQLite Bible search)
- `backend/api/type_scan.py` — `POST /api/type-scan` (typing scanner)
- `whisper_scanner_v3.py` — **current** scripture detection engine (layered: anchor / gazetteer / content-vector / quote / fuzzy → fuse; `StreamingScriptureDetector` wrapper with buffer + hit provenance). `whisper_scanner.py` / `whisper_scanner_v2.py` are prior versions, no longer wired in.
- `build_index.py` — builds FAISS indices for different embedding models
- `finetune_mms_twi.py` / `finetune_mms_twi_v2.py` — MMS fine-tuning scripts (produced `mms-twi-finetuned/`)

## Key Frontend Files
- `frontend/src/App.tsx` — router (`/`, `/operator`, `/screen/:screenId`)
- `frontend/src/stores/sessionStore.ts` — live status, transcript, scripture hits, service order
- `frontend/src/stores/presentationStore.ts` — screen state, BroadcastChannel + localStorage persistence
- `frontend/src/views/OperatorView/`, `ScreenView/`, `LandingView/` — main views
- `frontend/src/hooks/useOperatorSocket.ts`, `useAudioCapture.ts`, `useTypingScanner.ts`, `useSearch.ts`

## Data & Models (gitignored — not in the repo)
- `data/` — Twi Bible SQLite DB, FAISS indices, TTS/training datasets (~4.7 GB)
- `models/` — cached sentence-transformers models
- `mms-twi-finetuned/checkpoint-*/` — training checkpoints (adapter itself, `adapter.aka.safetensors`, is tracked)
- `model-001.safetensors`, `model-002.safetensors` — large raw model weights at repo root
- These need to be regenerated or copied in separately on a fresh checkout — see `build_index.py`, `finetune_mms_twi*.py`

## Run Instructions
```bash
docker compose up -d                         # Kafka + Zookeeper
cd backend && uvicorn main:app --reload      # Backend on :8000
cd frontend && npm run dev                   # Frontend on :5173
```
- Operator: http://localhost:5173/operator
- Screen: http://localhost:5173/screen/screen-1

## Tech Stack
| Layer | Tech |
|---|---|
| Backend | Python 3.11+, FastAPI, Uvicorn |
| Message Queue | Apache Kafka (Docker), aiokafka |
| ASR | MMS (facebook/mms-1b-all or local fine-tuned adapter), Twi Whisper, LocalAgreement-2, Silero VAD |
| Detection | sentence-transformers (me5-large / MiniLM), FAISS, rapidfuzz, optional LLM re-ranker |
| Database | SQLite |
| Frontend | React 19, TypeScript, Vite, Zustand, Tailwind CSS 4, React Router 7 |
| Infra | Docker Compose (Zookeeper + Kafka) |

## Config (`.env`, not committed)
Real values live only in the local `.env` — `.env.example` documents the keys. Notable ones:
- `USE_REAL_SCANNER`, `USE_REAL_ASR` — toggle mock vs real pipeline stages
- `EMBEDDING_MODEL`, `WHISPER_MODEL` — model selection (currently pointed at the local fine-tuned MMS adapter)
- `LA_ENABLED`, `VAD_ENABLED`, `LA_MIN_WORDS`, `VAD_THRESHOLD` — LocalAgreement-2 / Silero VAD tuning
- `LLM_ENABLED`, `LLM_PROVIDER`, `LLM_API_KEY`, `LLM_MODEL` — optional re-ranker (cohere/anthropic/openai/gemini)
- `.env` contains live API keys for multiple LLM providers — never commit it, never print its contents back verbatim

## Current Status (updated 2026-08-28)
- Core pipeline (ASR → Kafka → scanner → WebSocket → frontend) is working end-to-end
- **Scanner engine is now `whisper_scanner_v3.py`** (not v2) — wired in via `backend/scanner/__init__.py` → `_build_faiss_detector()`. `StreamingScriptureDetector` runs a layered pipeline: Layer 0 anchor phrases, 1/1b gazetteer (regex + semantic book-name match), 3 content-vector (FAISS), 4 quote-boundary, 6 direct-fuzzy-DB, then `_layer5_fuse()`. Optional LLM text-correction pass (`backend/llm/corrector.py`) runs on the buffer *before* scanning; low-confidence results fall through to `LLMOnlyDetector` (`backend/scanner/llm_detector.py`).
- Recent scanner changes (2026-08):
  - Layer 1b (semantic gazetteer) 10-word cap removed — now windows the whole buffer.
  - Layer 5 (short-quote fuzzy) commented out in `scan()`.
  - **Hit provenance (Phase 1 done):** the session buffer stores `BufferWord(text, chunk_id, char offsets)` instead of bare strings; every layer reports `match_word_start/end`; `scan()._finalize()` translates those ranges back through number-normalization (SequenceMatcher alignment); `detect()` emits `provenance_spans` = exact `{chunk_id, char_start, char_end, text}` per source chunk (Layer 6 uses `rapidfuzz.partial_ratio_alignment` for its sub-span). Frontend (`TranscriptionPanel`, `SuggestionCard`) highlights exact source text, multi-chunk aware, no more `indexOf`. LLM-corrected buffers fall back to an approximate whole-buffer span. Phase 2 (number-map exactness) / Phase 3 (LLM-correction alignment) not started.
  - **Ingest mode toggle (2026-09-03, test):** `StreamingScriptureDetector` now supports a chunk-level sliding window — keep the last `SCANNER_CHUNK_WINDOW_SIZE` (default 3) ASR chunks and re-scan their concatenation each `detect()` (chunk 1 → [1]; 2 → [1,2]; 3 → [1,2,3]; 4 → [2,3,4]; …). Controlled by `SCANNER_CHUNK_WINDOW_MODE` / `SCANNER_CHUNK_WINDOW_SIZE` in `.env` (wired via `config.py` → `scanner/__init__.py`). Set `SCANNER_CHUNK_WINDOW_MODE=false` to revert to the original rolling word-level `deque(maxlen=buffer_words)` buffer — that code path is untouched, just gated behind the flag in `ingest()`.
  - Known scanner gaps documented but not fixed: 30-word buffer drops words silently; full-reset after 3 no-hit chunks unlogged; Layer 3/4 min-length gates inconsistent (6 vs 5 words).
- ASR: fine-tuned MMS-Twi adapter (`mms-twi-finetuned/`) in active use, trained via `finetune_mms_twi_v2.py`. LocalAgreement-2 + Silero VAD in `asr_worker.py` / `local_agreement.py` / `vad.py`; VAD on by default, LA off (`LA_ENABLED=false`). ASR worker emits only `{text, chunk-level timestamp}` — no per-word timestamps or ASR confidence yet.
- **LLM tier — three modes, `LLM_MODE` in `.env`** (fires when v3's fast layers are below `LLM_DIRECT_THRESHOLD` or find nothing; needs `LLM_ENABLED=true`):
  - `detect` — `LLMOnlyDetector` (`backend/scanner/llm_detector.py`), stateless chat call per chunk, `MIN_LEXICAL_SUPPORT=0.55` anti-hallucination floor.
  - `rerank` — `LLMReranker` (`backend/llm/reranker.py`) now **wired into v3** (`reranker=` param + `_build_reranker()`); shows the LLM the top `LLM_RERANK_CANDIDATES` FAISS candidates, it picks one or names its own. No lexical floor.
  - `realtime` — **`RealtimeLLMDetector` (`backend/scanner/realtime_detector.py`, 2026-09-09)**: one persistent **OpenAI Realtime API WebSocket per session**, model keeps the whole sermon in context. A private asyncio loop on a daemon thread bridges the sync `detect_text(text, session_id)` / `ingest`/`detect` calls. Sends only the new words each turn (`_delta`). Reconnects after `REALTIME_RESET_TURNS`. Also usable standalone via `USE_LLM_SCANNER=true` + `LLM_SCANNER_KIND=realtime`. Settings: `REALTIME_MODEL` (`gpt-realtime-2.1`), `REALTIME_RESET_TURNS`, `REALTIME_RESPONSE_TIMEOUT`, `REALTIME_LEXICAL_FLOOR`. Needs an OpenAI `sk-` key in `LLM_API_KEY`.
  - **Model findings on the Talents-parable paraphrase:** `gpt-4o-mini` (chat) — always wrong (guesses Proverbs/John/James). `gemini-2.5-flash` with `thinking_budget=256` (in `_call_gemini`) — correct (`Mateo 25:14`), ~2.5s/call. `gpt-realtime-2.1` via WebSocket — lands in the right parable (`25:14`/`25:15`/`25:16`), ~1-3s/turn, but which verse varies run to run. Prototype: `test_realtime_llm.py`.
  - Known: `_BOOK_MAP` in `reranker.py` misses short forms ("roman", "mika"); `data/twi_bible.db` stores all of Proverbs (`Mmebusɛm`) under a bogus `chapter=150`, so any "Proverbs X:Y" fails `_lookup_verse`. `_scan_lock` in the consumer still serializes all sessions — a slow LLM call blocks every session.
- **Fine-tuned embedding model `abena-twi` (2026-09-07):** stock `Ghana-NLP/abena` contrastively fine-tuned (MNRL, 2 epochs) on `~/Downloads/Project_papers/twi_verse_pairs` (21k ASR-wording→NRAT-verse pairs). Training code = that folder's `train_sbert.py` (+ `train_abena_cpu.py` CPU wrapper — MPS segfaults). Model at `abena-twi-finetuned/`, content-only FAISS index at `data/indices/abena-twi/` (no reference index — Layer 2 is off anyway). Wired: `EMBEDDING_MODELS["abena-twi"]` in `whisper_scanner_v3.py` + `build_index.py`; `EMBEDDING_MODEL=abena-twi` in `.env` (revert with `=abena`). `content_threshold` 0.55 is a **test value**, not calibrated. Results: big gain on the trained task (dev retrieval acc@1 0.69→0.95, test 0.61→0.84) and on moderate ASR noise; **neutral on clean paraphrase, slightly worse on heavy ASR garble** (MAT 25:14 rank 1016→2181 on `papa bi a woo tu kwan…`). Conclusion: the dominant retrieval failure is ASR garble, not paraphrase (a *clean* paraphrase retrieves at rank 1 on every model) — best fixed upstream via `backend/scanner/lexical_snap/` (built, not wired) or `backend/llm/corrector.py` (`LLM_CORRECTION_ENABLED=false`), not in the embedding model.
- FAISS-vs-LLM divergence research: ASR noise (not corpus scale or embedding-model choice) is the dominant cause of retrieval misses — see `memory/project_faiss_llm_divergence.md`. Related-work lit review drafted in `Asem_Related_Work.md`.
- Phase 7 polish (themes, songs, announcements) still mostly not started; `ServiceOrder` component is done
- Thesis/research writeup in progress (`Asem_Thesis_Abstract_Introduction.pdf`, `Asem_LocalAgreement_VAD_Math.pdf`, `realtime_asr_research.pdf`, `Asem_Related_Work.md`, and their generator scripts)
- No automated test suite; `test_scanner.py` / `test_api_endpoint.py` exist as manual/ad-hoc scripts, not a CI suite
- **Keep this section updated** as work progresses — it's what a fresh session reads first to get oriented, faster than digging through git history or asking again.
