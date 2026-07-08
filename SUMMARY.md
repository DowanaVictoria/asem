# Asem System — Session History

Real-time AI-assisted church presentation software for Twi-language sermons: live Whisper ASR → Kafka → ScriptureScanner pipeline → operator dashboard → multi-screen display.
See PLAN.md for the current phased roadmap.

---

## Session — 2026-03-25

### Accomplished

- **Swapped MockStreamingDetector for real ScriptureScanner gate**
  - `backend/scanner/__init__.py`: replaced empty stub with a runtime gate — returns `MockStreamingDetector` when `USE_REAL_SCANNER=false` (default), imports `ScriptureScanner` + `StreamingScriptureDetector` from project root when `true`
  - `backend/config.py`: added 7 new settings (`use_real_scanner`, `bible_db_path`, `reference_index_path`, `reference_metadata_path`, `content_index_path`, `content_metadata_path`, `scanner_emit_threshold`)
  - `backend/kafka/consumer.py`: added `_normalize_hit()` adapter to convert `StableScriptureHit` dataclass → frontend dict shape (handles both mock dicts and real dataclass objects)
  - `.env.example`: documented all new scanner vars with defaults
  - `requirements.txt`: added `faiss-cpu>=1.7`, `sentence-transformers>=2.0`, `rapidfuzz>=3.0`

- **Cleaned `whisper_scanner.py`**
  - Removed `print_stable_hits()` helper and the entire `# EXAMPLE` / `if __name__ == "__main__":` block
  - File trimmed from ~2006 lines to 1943 lines

- **Built real Scripture search API endpoint (Phase 6)**
  - `backend/api/__init__.py`: created (empty, registers package)
  - `backend/api/search.py`: `GET /api/search?q=...&limit=20` — structured reference parse via regex → exact SQLite lookup; falls back to `text LIKE '%q%' OR book LIKE '%q%'` for free text; uses `asyncio.to_thread` for non-blocking SQLite
  - `backend/main.py`: wired `search_router`
  - `frontend/src/hooks/useSearch.ts`: new hook with 350ms debounce and AbortController for in-flight request cancellation; targets `http://localhost:8000/api/search`
  - `frontend/src/components/ScripturePanel/ScripturePanel.tsx`: swapped `useMockSearch` → `useSearch`

- **Fixed Docker Kafka startup error**
  - Root cause: `KeeperErrorCode = NodeExists` — stale ZooKeeper ephemeral node from unclean shutdown
  - Fix: `docker compose down -v && docker compose up -d` — wiped volumes and restarted; all containers (Zookeeper, Kafka, kafka-init) returned healthy and both topics were created

- **UI layout adjustments**
  - `frontend/src/views/OperatorView/OperatorView.tsx`: `ScreenPreviewBar` height set to `h-[40%]`
  - `frontend/src/components/ScreenPreviewBar/ScreenPreviewBar.tsx`: preview cards enlarged from `w-[200px]` to `w-[340px]` (~70% larger); text inside cards scaled up; added `X` (remove screen) button alongside existing clear-content button; imported `X` from lucide-react; `onRemove` prop wired through `ScreenCard`

- **Fixed screen window blank-on-open + localStorage persistence**
  - `frontend/src/stores/presentationStore.ts`: all `presentToScreen`, `clearScreen`, `presentToAll`, `clearAll`, and `removeScreen` actions now write/clear `localStorage` keyed as `asem-screen-{screenId}`; extracted `bc()` helper to avoid redefining `BroadcastChannel` inline
  - `frontend/src/views/ScreenView/ScreenView.tsx`: added `useState` initializer that reads from `localStorage` so opening a screen window immediately shows current content instead of a blank

### Files Changed

- `whisper_scanner.py` — removed example block and `print_stable_hits()`; trimmed to 1943 lines
- `requirements.txt` — added faiss-cpu, sentence-transformers, rapidfuzz
- `backend/config.py` — added 7 scanner-related settings
- `backend/scanner/__init__.py` — replaced stub with real/mock gate
- `backend/kafka/consumer.py` — added `_normalize_hit()` adapter
- `backend/main.py` — registered `search_router`
- `backend/api/__init__.py` — new empty package init
- `backend/api/search.py` — new `GET /api/search` endpoint with SQLite lookup
- `frontend/src/hooks/useSearch.ts` — new debounced search hook with AbortController
- `frontend/src/components/ScripturePanel/ScripturePanel.tsx` — swapped mock hook for real search hook
- `frontend/src/stores/presentationStore.ts` — localStorage persistence + `bc()` helper + remove action
- `frontend/src/views/ScreenView/ScreenView.tsx` — localStorage-initialized state on window open
- `frontend/src/views/OperatorView/OperatorView.tsx` — ScreenPreviewBar height set to h-[40%]
- `frontend/src/components/ScreenPreviewBar/ScreenPreviewBar.tsx` — larger preview cards, X remove button
- `.env.example` — documented all new env vars

### Decisions Made

- `USE_REAL_SCANNER` env flag gates mock vs. real scanner — no code change needed to switch modes
- Manual search uses plain SQLite LIKE queries rather than FAISS/vector search — fast enough for demo, no model warm-up required for search path
- `localStorage` persistence for screen state solves the blank-window-on-open problem without additional API calls or a dedicated state-sync endpoint
- Phase 6 search endpoint lives at `GET /api/search` (not the `v1`-prefixed path in the plan) — acceptable deviation for demo scope

### Known Issues Addressed

- Kafka `NodeExists` startup error after unclean Docker shutdown — resolved by volume wipe
- Screen windows opened blank (no content visible) — resolved via localStorage initializer in `ScreenView.tsx`

### Remaining / Deferred

- `twi_number_converter` package: the directory exists at project root with `converter.py` containing real code, but file begins with commented-out duplicate imports — needs verification that `TwiNumberConverter` instantiates correctly before enabling `USE_REAL_SCANNER=true`
- End-to-end real scanner test with `USE_REAL_SCANNER=true` and actual FAISS data files — deferred
- Microphone → Whisper ASR pipeline (Phase 2): browser `MediaRecorder` → WebSocket → faster-whisper → Kafka — not started
- Phase 7 polish: themes (3 visual themes), song display, service order, announcement lower-third — not started
- `demo/inject_chunks.py` and `demo/sample_chunks.json` for demo-day Kafka injection — not started
- `GET /api/v1/bible/books`, `/books/{book}/chapters`, `/books/{book}/{chapter}` verse browser endpoints — not started
- `GET /api/v1/songs` and song service order integration — not started
