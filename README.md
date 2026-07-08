# Asem System

Real-time, AI-assisted presentation platform for Twi-language church sermons. It transcribes live speech, suggests matching Bible verses in real time, and lets an operator push verses to audience display screens.

## Architecture

```
Audio Input (Microphone/File)
    ↓
[WebSocket /ws/audio] → ASR Worker (mock | on-device Whisper/MMS | external API)
    ↓
[Kafka: twi-transcription topic] → Scripture Consumer
    ↓
Scripture Scanner (FAISS + Vector Search, or Mock Detector)
    ↓
[Kafka: scripture-hits topic] → WebSocket Broadcast Queue
    ↓
FastAPI Backend (WebSocket /ws/operator, REST /api/*)
    ↓
Operator Dashboard (React SPA /operator) + Audience Screens (/screen/:id)
```

## Prerequisites

- Docker (for Kafka + Zookeeper)
- Python 3.11+
- Node.js 18+

## Setup

1. **Environment variables**

   ```bash
   cp .env.example .env
   ```

   Adjust values as needed (see [Environment Variables](#environment-variables) below).

2. **Python dependencies**

   ```bash
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```

3. **Frontend dependencies**

   ```bash
   cd frontend
   npm install
   ```

## Running

Start each in a separate terminal, in this order:

1. **Kafka + Zookeeper**

   ```bash
   docker compose up -d
   ```

2. **Backend** (from repo root, with `venv` activated)

   ```bash
   cd backend
   uvicorn main:app --reload
   ```

   Runs on http://localhost:8000

3. **Frontend**

   ```bash
   cd frontend
   npm run dev
   ```

   Runs on http://localhost:5173

## Using it

- Operator dashboard: http://localhost:5173/operator
- Audience screen: http://localhost:5173/screen/screen-1

Open the operator dashboard first, start the live session, then open a screen URL (ideally in a second window/display) to see verses pushed live.

## Environment Variables

| Variable | Description | Default |
|---|---|---|
| `KAFKA_BOOTSTRAP` | Kafka broker address | `localhost:9092` |
| `SESSION_ID` | Session identifier | `demo-session-001` |
| `ASR_INTERVAL_S` | Seconds between mock transcript chunks | `2.2` |
| `USE_REAL_SCANNER` | Use real FAISS/embedding scripture scanner instead of mock | `false` |
| `USE_REAL_ASR` | Use real ASR (on-device or API) instead of mock | — |
| `BIBLE_DB_PATH` | Path to Twi Bible SQLite DB | `data/twi_bible.db` |
| `REFERENCE_INDEX_PATH` | FAISS index for verse references | `data/bible_reference_index.faiss` |
| `REFERENCE_METADATA_PATH` | Metadata for reference index | `data/bible_reference_metadata.json` |
| `CONTENT_INDEX_PATH` | FAISS index for verse content | `data/bible_content_index.faiss` |
| `CONTENT_METADATA_PATH` | Metadata for content index | `data/bible_content_metadata.json` |
| `SCANNER_EMIT_THRESHOLD` | Minimum match score to emit a scripture suggestion | `0.35` |
| `EMBEDDING_MODEL` | Sentence-transformers model for scanning (e.g. `me5-large`) | — |
| `WHISPER_MODEL` | On-device ASR model (e.g. `facebook/mms-1b-all`) | — |
| `ASR_API_URL` | External ASR API endpoint (when using API mode) | — |

`USE_REAL_SCANNER=false` and mock ASR mode are useful for demoing without the large FAISS index files or a GPU-capable machine.

## Stopping

```bash
docker compose down
```
