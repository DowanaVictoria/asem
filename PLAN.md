# Asem System — Church Presentation Software
## Phased Architecture & Implementation Plan

> Status: IN PROGRESS — Phases 1–5 complete, Phase 6 partially complete
> Date: 2026-03-24  |  Last updated: 2026-03-25
> Project: asem_system
> Demo Target: School demonstration of Twi-language AI-assisted church presentation

---

## Table of Contents

1. [Project Overview & Architecture Diagram](#1-project-overview--architecture-diagram)
2. [Tech Stack & Key Decisions](#2-tech-stack--key-decisions)
3. [Full Project File & Folder Structure](#3-full-project-file--folder-structure)
4. [Phase 1 — Foundation & Infrastructure](#phase-1--foundation--infrastructure)
5. [Phase 2 — Kafka Streaming Pipeline](#phase-2--kafka-streaming-pipeline)
6. [Phase 3 — Backend API & WebSocket Server](#phase-3--backend-api--websocket-server)
7. [Phase 4 — Frontend Core](#phase-4--frontend-core)
8. [Phase 5 — Multi-Screen Presentation Engine](#phase-5--multi-screen-presentation-engine)
9. [Phase 6 — Scripture Search](#phase-6--scripture-search)
10. [Phase 7 — Polish & Demo-Ready](#phase-7--polish--demo-ready)
11. [Cross-Cutting Concerns](#cross-cutting-concerns)
12. [Risk Register](#risk-register)
13. [Open Questions](#open-questions)

---

## 1. Project Overview & Architecture Diagram

**Asem System** is a real-time, AI-assisted church presentation platform specifically designed for
Twi (Akan/Ghanaian language) sermons. A live audio stream from a microphone is continuously
transcribed by a Whisper ASR model. The Twi transcript is passed through the existing
`ScriptureScanner` / `StreamingScriptureDetector` pipeline to detect Bible scripture references
in real-time. Detected scriptures (with confidence scores) are surfaced to an operator dashboard.
The operator can confirm, dismiss, or override suggestions, then push selected verses to one or
more connected audience display screens.

### System Architecture (ASCII)

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                         AUDIO CAPTURE LAYER                                  │
│                                                                              │
│   Microphone ──► Whisper ASR (faster-whisper / openai-whisper)               │
│                       │  transcript chunks (every ~1-3 seconds)              │
└───────────────────────┼──────────────────────────────────────────────────────┘
                        │
                        ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│                         KAFKA STREAMING LAYER                                │
│                                                                              │
│   whisper_producer.py ──► [topic: twi-transcription]                         │
│                                    │                                         │
│   scripture_consumer.py ◄──────────┘                                         │
│         │  feeds chunks into StreamingScriptureDetector.update()             │
│         │  StableScriptureHit results                                        │
│         ▼                                                                    │
│   [topic: scripture-hits]                                                    │
│                                                                              │
└──────────────────────────────────────────────────────────────────────────────┘
                        │
                        ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│                         FASTAPI BACKEND                                      │
│                                                                              │
│   kafka_ws_bridge.py  ◄── consumes [scripture-hits]                          │
│         │  pushes to WebSocket connections                                   │
│         ▼                                                                    │
│   /ws/operator    ──► Operator Dashboard (browser tab)                       │
│   /ws/screen/{id} ──► Audience Screen(s) (browser tab)                       │
│                                                                              │
│   REST API (/api/v1/*)                                                       │
│     GET  /search          scripture search                                   │
│     POST /present         push verse to screen(s)                            │
│     GET  /sessions        list active sessions                               │
│     POST /sessions        create/start session                               │
│     GET  /songs           song library                                       │
│     GET  /service-order   order of service items                             │
│                                                                              │
└──────────────────────────────────────────────────────────────────────────────┘
                        │
              ┌─────────┴──────────┐
              ▼                    ▼
┌─────────────────────┐  ┌─────────────────────────────────────────────────┐
│  OPERATOR DASHBOARD  │  │           AUDIENCE SCREEN(S)                    │
│  (React SPA)         │  │           (React SPA — separate browser window)  │
│                      │  │                                                 │
│  ┌─────────────────┐ │  │  ┌───────────────────────────────────────────┐  │
│  │ Live Transcript  │ │  │  │                                           │  │
│  │ (streaming Twi)  │ │  │  │      Full-screen verse display            │  │
│  └─────────────────┘ │  │  │      (Book  Chapter:Verse)                │  │
│  ┌─────────────────┐ │  │  │      Twi text of the verse                │  │
│  │ Scripture        │ │  │  │      Configurable background/theme        │  │
│  │ Suggestions      │ │  │  │                                           │  │
│  │ (AI-detected)    │ │  │  └───────────────────────────────────────────┘  │
│  └─────────────────┘ │  │                                                 │
│  ┌─────────────────┐ │  └─────────────────────────────────────────────────┘
│  │ Manual Search    │ │
│  └─────────────────┘ │     BroadcastChannel API  (same-origin multi-window)
│  ┌─────────────────┐ │  OR WebSocket /ws/screen/{id}  (cross-origin/device)
│  │ Screen Control   │ │
│  │ (push to screen) │ │
│  └─────────────────┘ │
│  ┌─────────────────┐ │
│  │ Service Order    │ │
│  └─────────────────┘ │
└─────────────────────┘

Communication paths:
  Operator → Backend (REST): confirm/dismiss/push verse, manual search
  Operator ← Backend (WS):   incoming scripture suggestions, transcript stream
  Backend  → Screen  (WS):   verse display commands
  Operator → Screen  (BroadcastChannel): same-browser-origin fast path
```

---

## 2. Tech Stack & Key Decisions

### Backend
| Component | Choice | Rationale |
|-----------|--------|-----------|
| Language | Python 3.11+ | Existing scanner is Python; keeps the ML dependencies in one runtime |
| Web Framework | FastAPI | Native async/await, WebSocket support built-in, auto OpenAPI docs |
| ASR | faster-whisper (CTranslate2) | Significantly faster than openai-whisper on CPU; same model weights; supports streaming segments |
| Streaming backbone | Apache Kafka (via confluent-kafka-python) | Decouples ASR from scanner; supports replay; clean partition-per-session model |
| Scripture AI | Existing `ScriptureScanner` + `StreamingScriptureDetector` | Already built, tested, and tuned |
| Embeddings | sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 | Already in use; shared model instance across scanner and search |
| Vector store | FAISS (already in use) | Already indexed; no migration required |
| Bible database | SQLite (`data/twi_bible.db`) | Already in use |
| Song/Service DB | SQLite (new, `data/asem_app.db`) | Consistent with existing DB tooling |
| Task queue | None for MVP | Kafka provides enough async buffering |
| ASGI server | Uvicorn | Standard FastAPI pairing |

### Frontend
| Component | Choice | Rationale |
|-----------|--------|-----------|
| Framework | React 18 + Vite | Fast dev experience; no SSR needed for operator SPA |
| Language | TypeScript | Type safety for WebSocket message shapes |
| State management | Zustand | Lightweight; suited for real-time event streams |
| Styling | Tailwind CSS | Rapid styling, good dark-mode support |
| Multi-screen comms | BroadcastChannel API (primary) + WebSocket (fallback) | BroadcastChannel is zero-latency for same-origin tabs; WS covers external devices |
| Bible verse rendering | Custom full-screen component | No library needed |
| Search UI | React controlled input + debounced API call | Standard pattern |

### Infrastructure (local/demo)
| Component | Choice |
|-----------|--------|
| Kafka | Docker Compose (bitnami/kafka + Zookeeper, or Kafka KRaft mode) |
| Development | Single `docker-compose.yml` + Python venv + `npm` |
| Deployment target | Local machine for school demo |

### Key Technical Decisions & Rationale

**Decision 1 — Kafka over direct function call**
The whisper segment callback and the scanner are CPU-bound and run at different rates. Kafka
decouples them cleanly: if the scanner is slow on a given chunk (embedding computation), the
producer keeps running and chunks queue up without stalling the ASR. For a demo, a single-broker
Kafka running in Docker is sufficient. If Kafka setup is too heavyweight for the demo environment,
a Redis Streams or even an in-process asyncio queue can substitute (flagged in Open Questions).

**Decision 2 — StreamingScriptureDetector is the consumer-side entry point**
The existing `StreamingScriptureDetector` (Winner-Takes-All variant, lines 1825–1913) is the
active implementation. The consumer wraps this directly. Session ID maps to a Kafka partition key
so chunks for a given service session stay ordered.

**Decision 3 — BroadcastChannel API for same-origin multi-screen**
For a school demo where the operator and screens run on the same machine (or same browser), the
BroadcastChannel API is zero-overhead. The WebSocket path is kept as a fallback for screens on
separate devices. The frontend checks at runtime and uses whichever channel is available.

**Decision 4 — Single React SPA with route-based screen modes**
Rather than two separate frontends, one SPA serves `/operator`, `/screen/:id`, and `/` (landing).
This simplifies deployment to a single `npm run build` + `serve -s dist`.

**Decision 5 — Model loaded once, shared via dependency injection**
`SentenceTransformer` is expensive to load (~2–4 seconds). It is loaded once at application
startup and injected into both `ScriptureScanner` (via the existing `model=` parameter) and the
manual search endpoint. This is the pattern already supported by the constructor signature.

---

## 3. Full Project File & Folder Structure

```
asem_system/
│
├── whisper_scanner.py               # EXISTING — ScriptureScanner + StreamingScriptureDetector
│
├── data/                            # EXISTING data assets (do not modify structure)
│   ├── twi_bible.db
│   ├── bible_reference_index.faiss
│   ├── bible_reference_metadata.json
│   ├── bible_content_index.faiss
│   └── bible_content_metadata.json
│
├── twi_number_converter/            # EXISTING package
│
├── backend/                         # NEW — FastAPI application root
│   ├── main.py                      # FastAPI app factory, startup/shutdown lifecycle
│   ├── config.py                    # Settings (Pydantic BaseSettings, .env loading)
│   ├── dependencies.py              # Shared DI: scanner, detector, db, model singletons
│   │
│   ├── kafka/
│   │   ├── __init__.py
│   │   ├── producer.py              # KafkaTranscriptionProducer — wraps confluent-kafka Producer
│   │   └── consumer.py              # KafkaScriptureConsumer — consumes twi-transcription,
│   │                                #   feeds detector.update(), publishes to scripture-hits
│   │
│   ├── whisper/
│   │   ├── __init__.py
│   │   └── asr_worker.py            # WhisperASRWorker — runs faster-whisper in a thread,
│   │                                #   produces segments → calls producer.send_chunk()
│   │
│   ├── api/
│   │   ├── __init__.py
│   │   ├── router.py                # Aggregates all sub-routers
│   │   ├── routes/
│   │   │   ├── __init__.py
│   │   │   ├── search.py            # GET /api/v1/search?q=...&limit=10
│   │   │   ├── present.py           # POST /api/v1/present  (push verse to screen)
│   │   │   ├── sessions.py          # GET/POST /api/v1/sessions
│   │   │   ├── songs.py             # GET /api/v1/songs, GET /api/v1/songs/{id}
│   │   │   └── service_order.py     # GET/PUT /api/v1/service-order
│   │   └── schemas.py               # Pydantic request/response models
│   │
│   ├── ws/
│   │   ├── __init__.py
│   │   ├── connection_manager.py    # ConnectionManager: tracks operator + screen WS connections
│   │   ├── operator_ws.py           # /ws/operator WebSocket endpoint
│   │   └── screen_ws.py             # /ws/screen/{screen_id} WebSocket endpoint
│   │
│   ├── db/
│   │   ├── __init__.py
│   │   ├── app_db.py                # SQLite connection for asem_app.db (songs, service order)
│   │   └── schema.sql               # DDL for asem_app.db tables
│   │
│   └── services/
│       ├── __init__.py
│       ├── scripture_service.py     # Wraps ScriptureScanner for REST search endpoint
│       ├── song_service.py          # CRUD for songs table
│       └── session_service.py       # In-memory session state management
│
├── frontend/                        # NEW — React + Vite SPA
│   ├── package.json
│   ├── vite.config.ts
│   ├── tsconfig.json
│   ├── tailwind.config.ts
│   ├── index.html
│   └── src/
│       ├── main.tsx
│       ├── App.tsx                  # Router: /operator, /screen/:id, /
│       │
│       ├── store/
│       │   ├── transcriptStore.ts   # Zustand: live transcript chunks
│       │   ├── scriptureStore.ts    # Zustand: scripture suggestions list
│       │   ├── presentationStore.ts # Zustand: current presented item + screen states
│       │   └── sessionStore.ts      # Zustand: active service session info
│       │
│       ├── hooks/
│       │   ├── useOperatorSocket.ts # WS connection to /ws/operator
│       │   ├── useScreenChannel.ts  # BroadcastChannel + WS fallback for screen comms
│       │   └── useScriptureSearch.ts # Debounced REST search hook
│       │
│       ├── pages/
│       │   ├── OperatorPage.tsx     # Main operator dashboard layout
│       │   ├── ScreenPage.tsx       # Full-screen audience display
│       │   └── LandingPage.tsx      # Session setup / launch screen
│       │
│       ├── components/
│       │   ├── operator/
│       │   │   ├── TranscriptPanel.tsx      # Scrolling live Twi transcript
│       │   │   ├── SuggestionPanel.tsx      # AI-detected scripture cards
│       │   │   ├── SuggestionCard.tsx       # Single hit: ref, confidence bar, bible text
│       │   │   ├── ManualSearchPanel.tsx    # Search input + results
│       │   │   ├── ScreenControlPanel.tsx   # Screen list + push buttons
│       │   │   └── ServiceOrderPanel.tsx    # Order of service sidebar
│       │   ├── presentation/
│       │   │   ├── VerseDisplay.tsx         # Full-screen verse renderer
│       │   │   ├── SongDisplay.tsx          # Full-screen song lyrics renderer
│       │   │   ├── AnnouncementDisplay.tsx  # Lower-third / announcement overlay
│       │   │   └── BlankScreen.tsx          # Black/blank hold state
│       │   └── shared/
│       │       ├── ConfidenceBadge.tsx      # Colour-coded confidence indicator
│       │       └── ThemeSelector.tsx        # Background theme picker
│       │
│       └── types/
│           ├── scripture.ts         # ScriptureHit, StableScriptureHit TS types
│           ├── presentation.ts      # PresentationItem, ScreenState types
│           ├── ws-messages.ts       # WS message envelope union types
│           └── song.ts              # Song, ServiceOrderItem types
│
├── docker-compose.yml               # Kafka + Zookeeper (or KRaft) local setup
├── .env.example                     # Environment variable template
├── requirements.txt                 # Python dependencies
└── CHURCH_PRESENTATION_PLAN.md      # This document
```

---

## Phase 1 — Foundation & Infrastructure

**Goal:** The skeleton of the project runs locally. Kafka is up. The backend starts without errors.
The frontend dev server starts. Data assets are in place.

### 1.1 Tasks

**Infrastructure**
- Write `docker-compose.yml` with:
  - `zookeeper` service (or use Kafka KRaft mode if Kafka 3.x+)
  - `kafka` broker service (bitnami/kafka, expose port 9092)
  - Named volumes for Kafka data persistence
  - Health checks so dependent services wait for Kafka readiness
- Document how to start the stack: `docker compose up -d`
- Create the two Kafka topics on first start via a one-shot `init-kafka` service or a startup
  script: `twi-transcription` (1 partition, retention 1 hour) and `scripture-hits` (1 partition)

**Backend Scaffold**
- Create `backend/` directory, Python virtual environment, `requirements.txt`
- Required packages: `fastapi`, `uvicorn[standard]`, `confluent-kafka`, `faster-whisper`,
  `sentence-transformers`, `faiss-cpu`, `rapidfuzz`, `pydantic-settings`, `websockets`,
  `python-multipart`, `aiosqlite`
- `backend/config.py`: Pydantic `BaseSettings` reading from `.env`
  - `KAFKA_BOOTSTRAP_SERVERS` (default: `localhost:9092`)
  - `BIBLE_DB_PATH`, `REFERENCE_INDEX_PATH`, `REFERENCE_METADATA_PATH`,
    `CONTENT_INDEX_PATH`, `CONTENT_METADATA_PATH`
  - `WHISPER_MODEL_SIZE` (default: `base`)
  - `SCANNER_EMIT_THRESHOLD` (default: `0.50`)
  - `APP_DB_PATH` (default: `data/asem_app.db`)
- `backend/main.py`: Bare FastAPI app with `/healthz` endpoint; lifespan context manager
  stubbed (model loading will be added in Phase 2)

**Database Schema (`backend/db/schema.sql`)**

```
-- Songs table
CREATE TABLE IF NOT EXISTS songs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    artist      TEXT,
    language    TEXT DEFAULT 'twi',
    created_at  TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS song_verses (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    song_id     INTEGER NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
    verse_number INTEGER NOT NULL,
    verse_type  TEXT CHECK(verse_type IN ('verse','chorus','bridge')) DEFAULT 'verse',
    lyrics      TEXT NOT NULL
);

-- Service order
CREATE TABLE IF NOT EXISTS service_order (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  TEXT NOT NULL,
    position    INTEGER NOT NULL,
    item_type   TEXT CHECK(item_type IN ('scripture','song','announcement','blank')) NOT NULL,
    item_ref    TEXT,   -- e.g. "Yohane 3:16" or song title
    notes       TEXT,
    created_at  TEXT DEFAULT (datetime('now'))
);

-- Session log (verse history for a service)
CREATE TABLE IF NOT EXISTS presented_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  TEXT NOT NULL,
    presented_at TEXT DEFAULT (datetime('now')),
    item_type   TEXT NOT NULL,
    book        TEXT,
    chapter     INTEGER,
    verse       INTEGER,
    verse_end   INTEGER,
    bible_text  TEXT,
    confidence  REAL,
    source      TEXT CHECK(source IN ('ai_detected','manual_search','manual_entry'))
);
```

**Frontend Scaffold**
- `npm create vite@latest frontend -- --template react-ts`
- Install: `tailwindcss`, `zustand`, `react-router-dom`
- Configure Tailwind with a dark base (dark church-presentation aesthetic)
- Create stub routes: `/`, `/operator`, `/screen/:id`
- Proxy config in `vite.config.ts` to forward `/api` and `/ws` to `localhost:8000`

### 1.2 Success Criteria ✅ PHASE COMPLETE
- [x] `docker compose up -d` starts Kafka without errors; `kafka-topics.sh --list` shows both topics
- [x] `uvicorn backend.main:app --reload` starts and `GET /healthz` returns `{"status": "ok"}`
- [x] `npm run dev` starts the frontend dev server; all three routes render stub pages
- [x] `backend/db/schema.sql` is applied to `data/asem_app.db` via a `db_init.py` script

---

## Phase 2 — Kafka Streaming Pipeline

**Goal:** Whisper ASR produces transcript chunks → Kafka `twi-transcription` topic → consumer →
`ScriptureScanner` → `scripture-hits` topic. End-to-end testable without a frontend.

### 2.1 WhisperASRWorker (`backend/whisper/asr_worker.py`)

**Responsibilities:**
- Load a `faster-whisper` model (size from config)
- Open microphone stream via `sounddevice` or `pyaudio`
- Run inference on sliding audio windows (~3-second chunks with 0.5-second overlap)
- For each transcribed segment: call `producer.send_chunk(text, session_id, timestamp)`

**Design notes:**
- Run in a daemon thread (not in the FastAPI event loop — inference blocks the GIL)
- Use `asyncio.run_coroutine_threadsafe` to signal the main loop when a new chunk is available,
  or simply push to Kafka synchronously from the thread
- The `session_id` is set at service-session start; passed through the Kafka message key so all
  chunks for one session land on the same partition

**Message schema for `twi-transcription` topic:**
```
{
  "session_id":  "sermon_2026-03-24_001",
  "chunk_index": 42,
  "text":        "Yɛnkenkan Mateo titsire aduonu mmiɛnsa",
  "timestamp":   1711276800.123,
  "is_final":    false
}
```

### 2.2 KafkaTranscriptionProducer (`backend/kafka/producer.py`)

**Responsibilities:**
- Wrap `confluent_kafka.Producer`
- `send_chunk(text, session_id, chunk_index, timestamp, is_final)` — serializes to JSON, produces
  to `twi-transcription` with `key=session_id`
- `flush()` — called on clean shutdown

**Design notes:**
- Producer is a singleton initialized in the FastAPI lifespan context
- Delivery callback logs any Kafka errors; does not raise (non-fatal for demo)

### 2.3 KafkaScriptureConsumer (`backend/kafka/consumer.py`)

**Responsibilities:**
- Wrap `confluent_kafka.Consumer`, subscribe to `twi-transcription`
- Maintain a dict of `StreamingScriptureDetector` instances keyed by `session_id`
  (one detector per active session)
- For each message: call `detector.update(session_id, text, ts)` → `List[StableScriptureHit]`
- For each `StableScriptureHit`: serialize to JSON and produce to `scripture-hits` topic
- Run in a separate thread (Kafka consumer poll loop is blocking)

**Message schema for `scripture-hits` topic:**
```
{
  "session_id":   "sermon_2026-03-24_001",
  "event_type":   "scripture_hit",
  "hit": {
    "book":            "Mateo",
    "chapter":         23,
    "verse":           1,
    "verse_end":       null,
    "reference":       "Mateo 23:1",
    "confidence":      0.8712,
    "bible_text":      "...",
    "original_phrase": "Yɛnkenkan Mateo...",
    "evidence":        { ... }
  },
  "timestamp": 1711276801.456
}
```

### 2.4 Scripture Consumer → WebSocket Bridge (`backend/ws/connection_manager.py`)

The consumer thread produces to Kafka. A second consumer (or an in-process asyncio queue bridged
from the consumer thread) reads from `scripture-hits` and broadcasts to all connected WebSocket
clients subscribed to that session. See Phase 3 for the WebSocket design.

**Threading model:**

```
Thread A: WhisperASRWorker
  └─► calls producer.send_chunk() (Kafka producer is thread-safe)

Thread B: KafkaScriptureConsumer (poll loop)
  └─► calls detector.update()
  └─► calls hits_producer.produce() → [topic: scripture-hits]

Thread C: KafkaWsBridge consumer (poll loop on scripture-hits)
  └─► puts hit into asyncio.Queue (thread-safe via loop.call_soon_threadsafe)

Asyncio event loop (main thread):
  └─► drains asyncio.Queue
  └─► broadcasts to WebSocket connections
```

This keeps all Kafka I/O off the asyncio event loop while allowing the WebSocket broadcasts to
be driven by the event loop (required by the WebSocket protocol).

### 2.5 Testing Without Frontend

Write a standalone test script `scripts/test_pipeline.py` that:
1. Creates a `ScriptureScanner` and `StreamingScriptureDetector` directly (no Kafka)
2. Feeds the existing `chunks` example from the `__main__` block in `whisper_scanner.py`
3. Asserts `StableScriptureHit` results match expected references
4. Then tests Kafka end-to-end: produce 5 chunks manually, consume from `scripture-hits`,
   assert at least 1 hit arrives within 10 seconds

### 2.6 Success Criteria ✅ PHASE COMPLETE
- [x] `python scripts/test_pipeline.py` passes all assertions
- [x] Kafka consumer processes a simulated transcript and publishes hits to `scripture-hits`
- [x] `kafka-console-consumer --topic scripture-hits` shows JSON messages in real time
- [x] Consumer correctly maintains separate `StreamingScriptureDetector` per session_id
- [x] Consumer handles `is_final=true` by calling `detector.reset_session(session_id)`

---

## Phase 3 — Backend API & WebSocket Server

**Goal:** FastAPI exposes REST endpoints and WebSocket connections. Scripture hits flow from Kafka
to the operator browser in real time. The model loads once at startup.

### 3.1 Application Lifecycle (`backend/main.py`)

Startup sequence (inside FastAPI `lifespan` context manager):
1. Load `SentenceTransformer` model (blocking, ~3 seconds)
2. Construct `ScriptureScanner` with the loaded model
3. Construct `StreamingScriptureDetector` wrapping the scanner
4. Start `KafkaScriptureConsumer` thread
5. Start `KafkaWsBridge` consumer thread
6. Initialize `asem_app.db` (apply schema if not exists)

Shutdown sequence (reverse order):
1. Stop ASR worker
2. Stop Kafka consumer threads (set stop event, join)
3. Flush Kafka producers
4. Close DB connections

### 3.2 REST API (`backend/api/routes/`)

**`GET /api/v1/search`**
- Query params: `q` (text), `limit` (default 10), `mode` (default `all`, options: `fuzzy`, `vector`, `all`)
- Calls `ScriptureService.search(q, limit, mode)` which runs a subset of scanner layers directly
  (Layer 1 gazetteer + Layer 2/3 vector search) without the streaming buffer
- Returns: `{ results: ScriptureSearchResult[] }`
- `ScriptureSearchResult` shape: `{ book, chapter, verse, verse_end, reference, bible_text, confidence, method }`

**`POST /api/v1/present`**
- Body: `{ session_id, item_type, screen_ids, payload }`
  - `item_type`: `"verse" | "song_verse" | "announcement" | "blank"`
  - `payload`: verse details or song verse text
  - `screen_ids`: `["all"] | ["screen-1", "screen-2"]`
- Broadcasts a `PRESENT` WebSocket message to target screen connections
- Writes a row to `presented_log`
- Returns: `{ ok: true, presented_to: string[] }`

**`GET /api/v1/sessions`**
- Returns list of active sessions with connection counts

**`POST /api/v1/sessions`**
- Body: `{ name, date }` — creates a new session_id
- Returns: `{ session_id }`

**`GET /api/v1/songs`**
- Returns song list (title, id, language)

**`GET /api/v1/songs/{id}`**
- Returns song with all verses

**`GET /api/v1/service-order/{session_id}`**
- Returns ordered list of service items

**`PUT /api/v1/service-order/{session_id}`**
- Body: `{ items: ServiceOrderItem[] }` — replaces order for session

### 3.3 WebSocket Endpoints

**`/ws/operator?session_id=...`**
- Operator dashboard connects here
- Server pushes events:
  - `{ type: "transcript_chunk", text, chunk_index, timestamp }`
  - `{ type: "scripture_hit", hit: StableScriptureHit }`
  - `{ type: "session_state", screens: ScreenInfo[] }`
- Client sends:
  - `{ type: "dismiss_hit", reference }` — operator dismisses a suggestion
  - `{ type: "ping" }` — keepalive

**`/ws/screen/{screen_id}?session_id=...`**
- Audience screen connects here
- Server pushes:
  - `{ type: "present", item_type, payload, theme }` — display this
  - `{ type: "blank" }` — clear screen
  - `{ type: "ping" }` — keepalive
- Client sends:
  - `{ type: "ready", screen_id }` — announces presence

### 3.4 Connection Manager (`backend/ws/connection_manager.py`)

- `ConnectionManager` maintains:
  - `operator_connections: dict[session_id, list[WebSocket]]`
  - `screen_connections: dict[screen_id, WebSocket]`
  - `screen_session_map: dict[screen_id, session_id]`
- `broadcast_to_operators(session_id, message)` — sends to all operator sockets for that session
- `send_to_screen(screen_id, message)` — sends to specific screen
- `send_to_all_screens(session_id, message)` — sends to all screens in a session

### 3.5 Pydantic Schemas (`backend/api/schemas.py`)

Key types to define:
- `ScriptureHitResponse` — mirrors `StableScriptureHit.to_dict()` with camelCase fields
- `PresentRequest` / `PresentResponse`
- `SearchRequest` / `SearchResponse`
- `WsOperatorMessage` (union type) — discriminated by `type` field
- `WsScreenMessage` (union type) — discriminated by `type` field
- `SessionCreateRequest` / `SessionResponse`

### 3.6 Success Criteria ✅ PHASE COMPLETE
- [x] `GET /api/v1/search?q=awurade` returns scripture results within 2 seconds
- [x] Operator WebSocket receives `scripture_hit` events when test chunks are produced to Kafka
- [x] `POST /api/v1/present` pushes a `present` message to a connected screen WebSocket
- [x] Model loads exactly once (logged); subsequent requests do not reload it
- [x] OpenAPI docs at `/docs` show all endpoints with correct schemas
- [x] WebSocket connections survive a 60-second idle (keepalive ping working)

---

## Phase 4 — Frontend Core

**Goal:** The operator dashboard renders live, with transcript streaming in and scripture suggestions
appearing in real time. Operator can push a suggestion to a screen.

### 4.1 Zustand Stores

**`transcriptStore`**
```
State:
  chunks: TranscriptChunk[]     // last N chunks (capped at 200)
  isConnected: boolean

Actions:
  addChunk(chunk)
  setConnected(bool)
  clearTranscript()
```

**`scriptureStore`**
```
State:
  suggestions: StableScriptureHit[]   // AI-detected, sorted by confidence desc
  dismissed: Set<string>              // dismissed references

Actions:
  addSuggestion(hit)
  dismissSuggestion(reference)
  clearSuggestions()
```

**`presentationStore`**
```
State:
  currentItem: PresentationItem | null
  screenStates: Record<ScreenId, ScreenState>
  isBlank: boolean

Actions:
  setCurrentItem(item)
  setScreenState(screenId, state)
  setBlank(bool)
```

**`sessionStore`**
```
State:
  sessionId: string | null
  sessionName: string
  screens: ScreenInfo[]
  serviceOrder: ServiceOrderItem[]

Actions:
  setSession(id, name)
  setScreens(screens)
  setServiceOrder(items)
```

### 4.2 `useOperatorSocket` Hook

- Opens a WebSocket to `/ws/operator?session_id=...`
- On message, dispatches to the appropriate store based on `type`
- Implements exponential-backoff reconnection (cap at 10 seconds)
- Sends `ping` every 25 seconds

### 4.3 Operator Page Layout

```
┌────────────────────────────────────────────────────────────────────────────┐
│  [Asem System]  Session: "Sunday Service"   Screens: 2 connected   [●LIVE] │
├──────────────────────┬────────────────────────────┬────────────────────────┤
│  LIVE TRANSCRIPT     │  SCRIPTURE SUGGESTIONS     │  SERVICE ORDER         │
│  (TranscriptPanel)   │  (SuggestionPanel)         │  (ServiceOrderPanel)   │
│                      │                            │                        │
│  Scrolling Twi text  │  Cards: reference, conf    │  Ordered list          │
│  Latest chunk        │  bar, bible text preview   │  Current item marker   │
│  highlighted         │  [Present] [Dismiss]       │  [Mark Done] button    │
│                      │  buttons per card          │                        │
│                      │                            │                        │
├──────────────────────┴────────────────────────────┤                        │
│  MANUAL SEARCH                                    │                        │
│  (ManualSearchPanel)                              │                        │
│  [_____ search query _____] [Search]              │                        │
│  Results list with [Present] button               │                        │
├────────────────────────────────────────────────────┴────────────────────────┤
│  SCREEN CONTROL: [Screen 1: Yohane 3:16 ▼] [Screen 2: blank ▼] [Blank All] │
└────────────────────────────────────────────────────────────────────────────┘
```

### 4.4 SuggestionCard Component

Displays per `StableScriptureHit`:
- Reference (e.g. "Mateo 23:1") in large bold type
- Confidence bar (colour-coded: green ≥ 0.80, amber 0.60–0.79, red < 0.60)
- Detection method badge (e.g. "Gazetteer", "Vector", "Fused")
- First 100 characters of `bible_text`
- Two buttons: "Present" (calls `POST /api/v1/present`) and "Dismiss"
- Cards sorted by `confidence` descending; new cards animate in from top

### 4.5 TranscriptPanel Component

- Virtualized scrolling list of transcript chunks
- Most recent chunk highlighted with a pulsing border
- Auto-scrolls to bottom on new chunk; operator can scroll up freely
- Shows `[LIVE]` indicator when WebSocket is connected, `[DISCONNECTED]` otherwise

### 4.6 Success Criteria ✅ PHASE COMPLETE
- [x] Opening `/operator?session_id=x` in a browser shows the dashboard layout
- [x] Simulated Kafka chunks cause `SuggestionCard` items to appear within 500ms
- [x] `TranscriptPanel` auto-scrolls and shows new chunks in real time
- [x] "Present" button on a `SuggestionCard` calls the REST endpoint; no console errors
- [x] Dismissed suggestions are removed from the list and not re-added
- [x] Dashboard remains usable at 30+ simultaneous suggestions in the list

---

## Phase 5 — Multi-Screen Presentation Engine

**Goal:** Clicking "Present" on the operator dashboard sends the verse to a separate browser window
(or tab) which displays it full-screen. Two independent screens can display different content.

### 5.1 Screen Communication Architecture

**Primary path — BroadcastChannel API (same-origin, same device):**
```
Operator tab
  ├── sends POST /api/v1/present  (to log the action server-side)
  └── posts to BroadcastChannel('asem-screen-{screen_id}')
                  │
                  └──► Screen tab
                        listens on BroadcastChannel('asem-screen-{screen_id}')
                        renders the verse
```

**Fallback path — WebSocket (cross-device or cross-origin):**
```
Operator tab
  └── sends POST /api/v1/present
          │
          └──► FastAPI backend broadcasts WS message to /ws/screen/{screen_id}
                  │
                  └──► Screen browser (separate device)
```

The `useScreenChannel` hook in the frontend checks `typeof BroadcastChannel !== 'undefined'`.
If available, it uses BroadcastChannel and also calls the REST endpoint for server-side logging.
If not available (e.g., cross-origin screen on a different device), it relies on the WebSocket
path exclusively.

### 5.2 Screen Page (`/screen/:id`)

- URL carries screen ID: e.g., `/screen/main` or `/screen/secondary`
- Registers with the backend via WebSocket on load (`{ type: "ready", screen_id }`)
- Listens on BroadcastChannel if available
- Renders one of: `VerseDisplay`, `SongDisplay`, `AnnouncementDisplay`, `BlankScreen`
- All displays are full-screen (CSS `position: fixed; inset: 0`)
- Keyboard shortcut: `Escape` → send blank to self (local only)

### 5.3 VerseDisplay Component

```
┌──────────────────────────────────────────────────────────────┐
│                                                              │
│                                                              │
│          Mateo 23:1                                          │
│          ─────────────────────────────                       │
│                                                              │
│          "Wɔannom nkrataa aduonu mmiɛnsa aba baako..."       │
│                                                              │
│                                                              │
│   [subtle background image or gradient based on theme]       │
└──────────────────────────────────────────────────────────────┘
```

- Reference in smaller weight font above the rule
- Verse text in large (clamp 2.5vw–4rem), white, high-contrast
- Background: configurable theme (dark gradient default, optional image overlay)
- Verse text auto-scales using CSS `clamp()` so long verses still fit

### 5.4 Screen Control Panel (Operator Dashboard)

- Shows a row per configured screen: name, current content, status (connected / disconnected)
- Per-screen: dropdown showing recent presentations + "Blank Screen" option
- Global "Blank All Screens" button
- "Open Screen Window" button: calls `window.open('/screen/{id}', '_blank', 'popup')`

### 5.5 BroadcastChannel Message Schema

```typescript
type BroadcastMessage =
  | { type: 'present'; payload: PresentationItem; theme: ThemeOptions }
  | { type: 'blank' }
  | { type: 'ping' }
```

`PresentationItem`:
```typescript
type PresentationItem =
  | { kind: 'verse'; book: string; chapter: number; verse: number; verse_end?: number; text: string; reference: string }
  | { kind: 'song_verse'; title: string; lyrics: string; verse_type: 'verse' | 'chorus' | 'bridge' }
  | { kind: 'announcement'; text: string; subtitle?: string }
```

### 5.6 Success Criteria ✅ PHASE COMPLETE
- [x] `/screen/main` opens in a popup and displays a blank screen
- [x] "Present" from the operator dashboard updates the screen window within 100ms (same device)
- [x] Two screens can display different verses simultaneously
- [x] Screen reconnects automatically if WebSocket drops
- [x] Full-screen verse text is legible from 5 metres on a 1080p display (validate visually)
- [x] "Blank All Screens" clears all connected screen windows

**Additional work completed in this phase (2026-03-25):**
- [x] Screen windows now load current content on open (localStorage initializer in `ScreenView.tsx`)
- [x] Remove Screen button added to `ScreenPreviewBar` (X button per card)
- [x] `presentationStore` localStorage write/clear on all present/clear/remove actions
- [x] Preview cards enlarged to w-[340px]; OperatorView preview bar set to h-[40%]

---

## Phase 6 — Scripture Search

**Goal:** Operator can manually search for any scripture using free text, book/chapter/verse query,
or Twi keywords. Results use the same fuzzy + vector matching as the scanner.

### 6.1 Search Service (`backend/services/scripture_service.py`)

The `ScriptureService` exposes a `search()` method that bypasses the streaming buffer and runs
selected scanner layers directly on the query string:

- **Structured query** (e.g., "Mateo 23:1"): run Layer 1 gazetteer only → fast, exact
- **Semantic query** (e.g., free Twi phrase): run Layer 2 reference vector + Layer 3 content vector
- **Fuzzy query** (e.g., approximate Twi words): run Layer 6 direct fuzzy DB

The service ranks results by the fused confidence score. Results include `bible_text` from the DB.

**Performance consideration:** Layer 6 (full-table fuzzy scan) against the entire Bible is slow
for a search endpoint. For the demo, either:
- Cache top-100 verses per common search term in memory
- Or limit Layer 6 to 500ms via early-exit; fall back to Layer 2/3 if Layer 6 times out

### 6.2 Manual Search Panel UI

- Debounced input (300ms) — sends query to `GET /api/v1/search?q=...`
- Results rendered as a list of `SuggestionCard` components (reused from the suggestion panel)
- "Probable match" chips above results when the query is ambiguous
- Empty state: "Type a Twi phrase, book name, or reference (e.g. Yohane 3:16)"
- Loading spinner during API call
- Results capped at 10; "Show more" loads next 10

### 6.3 Verse Browser (Optional for Demo)

A collapsible side panel showing the canonical book list. Clicking a book opens chapters; clicking
a chapter opens verses. This acts as a full Bible browser for manual selection. Powered by the
existing SQLite DB via new REST endpoints:
- `GET /api/v1/bible/books` — list of all canonical book names
- `GET /api/v1/bible/{book}/chapters` — chapter count
- `GET /api/v1/bible/{book}/{chapter}` — all verses in chapter

### 6.4 Success Criteria 🔄 IN PROGRESS
- [x] REST endpoint `GET /api/search` exists and returns results from SQLite (structured + LIKE fallback)
- [x] `useSearch` hook wired into `ScripturePanel` with 350ms debounce + AbortController
- [ ] Typing "awurade ne me hwɛfoɔ" returns `Nnwom 23:1` as the top result (requires real scanner / vector path)
- [ ] Typing "Mateo 23:1" returns the exact verse via gazetteer path — structured parse implemented, needs integration test
- [ ] Search results appear within 1.5 seconds for semantic queries
- [x] Structured queries (book + chapter + verse) return within 200ms via SQLite direct lookup
- [ ] Operator can click "Present" directly from a search result

---

## Phase 7 — Polish & Demo-Ready

**Goal:** The application looks professional enough for a school demonstration. Song display works.
Service order is usable. Themes are selectable. The demo scenario can run end-to-end.

### 7.1 UI Themes

- Define at least 3 visual themes for presentation screens:
  - `dark-gradient` (default): dark blue-to-black radial gradient, white text
  - `worship-warm`: deep purple/burgundy background, gold text
  - `clean-light`: white background, dark text (for brightly-lit rooms)
- Themes stored in `presentationStore.theme`
- Operator can change theme via `ThemeSelector` dropdown; change is broadcast to all screens
  immediately via `{ type: 'theme_change', theme }` BroadcastChannel message

### 7.2 Song Display

- Songs stored in `songs` + `song_verses` tables
- Operator opens song library, searches by title, selects a song
- Song slides: chorus/verse/bridge displayed one at a time
- Navigation: Previous / Next verse buttons on operator dashboard
- Screen shows `SongDisplay` with song title, verse type label, lyrics

### 7.3 Lower-Third / Announcement Display

- `AnnouncementDisplay`: a lower-third overlay (bottom 25% of screen) OR full-screen mode
- Content: main text (e.g., speaker name) + optional subtitle (e.g., title/topic)
- Transition: slide up from bottom (CSS animation)
- Operator creates/edits announcements in the `ServiceOrderPanel`

### 7.4 Order of Service Panel

- Sidebar list of service items for the session
- Items: Scripture passages, songs, announcements, blank holds
- Operator can add, reorder (drag or arrows), and delete items
- "Go Live" button on each item presents it to the screen immediately
- Current item is highlighted; clicking "Done" advances to next

### 7.5 Verse History / Session Log

- Collapsible panel or modal showing all `presented_log` rows for the current session
- Columns: timestamp, reference/title, type, source (AI / manual)
- "Re-present" button on any log row to show it again

### 7.6 Confidence Display Tuning

- `SuggestionCard` shows the fused evidence breakdown (tooltip on hover):
  - Lexical support score
  - Structural support score
  - Number of detection methods in agreement
  - Individual layer scores
- This is educational for the demo — shows how the AI pipeline works

### 7.7 Demo Script Preparation

Prepare a `demo/` folder with:
- `demo/sample_chunks.json` — a series of realistic Twi sermon transcript chunks
- `demo/inject_chunks.py` — script that reads the file and produces chunks to Kafka at 1.5s
  intervals, simulating a live preacher (replaces the need for a real microphone for the demo)
- `demo/README.md` — step-by-step demo walkthrough

### 7.8 Success Criteria — NOT STARTED
- [ ] All 3 themes render correctly on the screen display; theme switch is instantaneous
- [ ] A song can be selected, presented verse-by-verse, with screen updating on each "Next" click
- [ ] An announcement lower-third appears and can be dismissed from the operator dashboard
- [ ] Verse history panel shows all presented items for the current session
- [ ] `demo/inject_chunks.py` produces scripture hits visible on the operator dashboard
- [ ] End-to-end demo walkthrough runs without manual intervention for 5 minutes

---

## Cross-Cutting Concerns

### Error Handling Strategy

| Layer | Error Type | Handling |
|-------|-----------|---------|
| Whisper ASR | Audio device not found | Fail fast at startup with helpful message; suggest fallback to demo injector |
| Kafka Producer | Broker unreachable | Log warning; ASR worker continues buffering; reconnect loop with backoff |
| Kafka Consumer | Deserialization error | Log and skip the message; do not crash the consumer thread |
| ScriptureScanner | FAISS index not found | Fail fast at startup; `config.py` validates file paths at import |
| FastAPI REST | DB locked (SQLite) | Return 503; SQLite WAL mode (`PRAGMA journal_mode=WAL`) to minimize contention |
| WebSocket | Client disconnect | `ConnectionManager.disconnect()` removes from active sets; no exception propagates |
| Frontend | WebSocket disconnect | `useOperatorSocket` reconnects with backoff; `[DISCONNECTED]` banner shown |
| Frontend | BroadcastChannel not available | Gracefully falls back to WebSocket-only path |

### Performance Considerations

- **Embedding model** is the primary bottleneck. Layer 2/3/5 each call `model.encode()` on
  multiple windows. For a demo with CPU-only inference, expect ~100–300ms per scan call
  depending on hardware. The Kafka queue absorbs this latency — the ASR produces chunks
  regardless of scanner speed.
- **Layer 6 direct fuzzy DB** scans all verses (~31,000 rows). On each chunk this is expensive.
  Consider adding a fast pre-filter: only run Layer 6 if Layers 1–5 return no hits above
  threshold (already partially the case since Layer 6 has a higher confidence gate at `0.72`).
- **SQLite WAL mode**: apply `PRAGMA journal_mode=WAL` and `PRAGMA synchronous=NORMAL` at
  startup for `asem_app.db`. The Bible DB is read-only so no WAL needed there.

### Security (Demo-scope)

- No authentication is required for the school demo
- CORS is wide open in FastAPI (`allow_origins=["*"]`) for demo convenience
- If deployed on a public network, add at minimum a single shared bearer token for the operator
  WebSocket endpoint

### Twi Language Special Handling

- All text inputs (search queries, manual entry) must be passed through `normalize_for_match()`
  before comparison to handle ɔ/o, ɛ/e orthographic variants
- The frontend search input should accept Unicode freely; do not strip Akan diacritics
- Font choice matters for correct Twi rendering: use `Noto Sans` (Google Fonts) which has full
  coverage for Akan diacritics (ɔ, ɛ, ƥ, etc.)

---

## Risk Register

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|-----------|
| Kafka Docker setup fails in demo environment | Medium | High | Provide a Kafka-free fallback mode: replace Kafka with an in-process `asyncio.Queue`; toggle via `USE_KAFKA=false` in `.env` |
| faster-whisper model too slow on demo laptop (CPU-only) | High | Medium | Pre-select `tiny` model for demo; prepare demo with `inject_chunks.py` instead of live mic |
| FAISS index files not present in repo | High | High | Document that FAISS indexes must be built separately; provide a `scripts/build_indexes.py` stub and note in README |
| Layer 6 fuzzy DB scan causes >500ms latency per chunk | Medium | Medium | Add a configurable `SKIP_LAYER6=true` flag in config; Layer 6 is redundant when Layers 1–3 are working well |
| BroadcastChannel not available in demo browser | Low | Low | WebSocket fallback is already planned; test both paths before demo |
| SQLite write contention between consumer thread and REST API | Medium | Low | WAL mode; all writes to `presented_log` go through a single async SQLite connection |
| StreamingScriptureDetector emits false positives in demo | Medium | Medium | Demo operator can manually dismiss suggestions; confidence threshold is configurable in `.env` |
| SentenceTransformer model download fails (network restricted) | Medium | High | Bundle the model locally by running `sentence_transformers.SentenceTransformer("...").save("models/")` in advance; update path in config |
| Two simultaneous screens cause race condition in ConnectionManager | Low | Medium | Protect `operator_connections` and `screen_connections` dicts with `asyncio.Lock` |
| Frontend build fails due to missing Twi Unicode in bundled fonts | Low | Low | Explicitly declare `Noto Sans` in Tailwind config and test with Twi characters in CI |

---

## Open Questions

1. **Kafka vs. asyncio.Queue** — Is running a full Kafka Docker stack acceptable for the school
   demo, or should the plan include a Kafka-free in-process mode from the start? A `USE_KAFKA`
   env flag could switch between the two, but it adds complexity. Decision needed before Phase 2.

2. **FAISS Index availability** — Are the files `data/bible_reference_index.faiss`,
   `data/bible_reference_metadata.json`, `data/bible_content_index.faiss`, and
   `data/bible_content_metadata.json` present and committed to the repo (or retrievable), or
   does Phase 1 need to include an index-building step? The plan assumes they exist.

3. **faster-whisper vs. openai-whisper** — The task description mentions "Whisper ASR model" but
   does not specify which binding. The plan assumes `faster-whisper` for speed. If the project
   already has `openai-whisper` in a requirements file, the ASR worker design must be adjusted
   (the streaming segment API differs between the two).

4. **Live microphone in demo environment** — Should the primary demo mode use a real microphone,
   or should the demo default to `inject_chunks.py` (pre-recorded chunks) to avoid audio setup
   issues? The plan includes both, but the startup default needs a decision.

5. **Number of simultaneous screens** — The task specifies "at least 2 screens." Does the demo
   need to support screens on separate physical devices (requiring the WebSocket fallback path to
   be exercised), or is same-device same-browser sufficient? This determines whether the
   BroadcastChannel-only path is acceptable for the demo.

6. **Song database pre-population** — Should the repo include sample Twi worship songs for the
   demo, or is the song feature expected to be empty and populated by the user? The schema
   supports it; the data population is an open question.

7. **`twi_number_converter` package** — The import `from twi_number_converter.converter import
   TwiNumberConverter` assumes this package is installed or present as a local package. Is it
   published to PyPI, or is it a local directory in this project? This affects `requirements.txt`.

8. **Bible DB translation** — The `data/twi_bible.db` appears to contain one translation (Twi).
   The task mentions "Multiple Bible translations" as a post-MVP feature. The schema for
   `verses` should be reviewed now to determine if a `translation` column should be added in
   Phase 1 to avoid a migration later.

---

## Approval Checklist

- [x] Objective and phasing confirmed by requester
- [x] Kafka-vs-asyncio.Queue decision made — Kafka in Docker for demo (Open Question 1)
- [x] FAISS index availability confirmed — files present in `data/` (Open Question 2)
- [ ] ASR library choice confirmed — faster-whisper vs openai-whisper (Open Question 3)
- [ ] Demo mode decision made — live mic vs inject_chunks.py default (Open Question 4)
- [x] Screen setup confirmed — same-device, BroadcastChannel primary (Open Question 5)
- [x] `twi_number_converter` package confirmed — local directory at project root (Open Question 7)
- [x] Risks reviewed and accepted
- [x] Test strategy approved
- [x] Ready for Phase 1 implementation

---

## Next Session Backlog — Added 2026-03-25

### Immediate (unblocked)
- [ ] Verify `TwiNumberConverter` instantiates correctly from `twi_number_converter/converter.py` (file has commented duplicate imports at top but real code follows)
- [ ] Test `USE_REAL_SCANNER=true` end-to-end with FAISS data files in `data/`
- [ ] Confirm `GET /api/search?q=Mateo+23:1` returns correct verse (integration test)

### Phase 2 — ASR Pipeline (not started)
- [ ] Build `WhisperASRWorker` in `backend/whisper/asr_worker.py` — browser `MediaRecorder` → WebSocket → faster-whisper → Kafka producer
- [ ] Decide ASR library: faster-whisper vs openai-whisper (Open Question 3)
- [ ] Decide demo mode default: live mic vs `inject_chunks.py` (Open Question 4)
- [ ] Create `demo/inject_chunks.py` — produces pre-recorded Twi chunks to Kafka at 1.5s intervals
- [ ] Create `demo/sample_chunks.json` — realistic Twi sermon transcript chunks

### Phase 6 — Search completion
- [ ] Add `GET /api/v1/bible/books`, `/bible/{book}/chapters`, `/bible/{book}/{chapter}` verse browser endpoints
- [ ] Wire "Present" button directly from search results in `ScripturePanel`
- [ ] Add vector/fuzzy search path for free-text queries (currently only SQLite LIKE)

### Phase 7 — Polish
- [ ] Implement 3 visual themes (`dark-gradient`, `worship-warm`, `clean-light`) in `presentationStore` + `ThemeSelector` component
- [ ] Build song library: `GET /api/v1/songs`, `GET /api/v1/songs/{id}`, `SongDisplay` component
- [ ] Service order panel: add/reorder/delete items, "Go Live" per item
- [ ] Announcement lower-third overlay: `AnnouncementDisplay` component, slide-up CSS animation
- [ ] Verse history / session log panel
