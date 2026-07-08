import asyncio
import json
import logging
import time
from aiokafka import AIOKafkaConsumer, AIOKafkaProducer

log = logging.getLogger("kafka.consumer")

TOPIC_TRANSCRIPTION = "twi-transcription"
TOPIC_HITS = "scripture-hits"


def normalize_hit(hit, source_chunk_id: str = "") -> dict:
    """Convert a hit to a JSON-serializable dict the frontend expects.

    MockStreamingDetector returns plain dicts; the real StreamingScriptureDetector
    returns StableScriptureHit dataclass instances — this handles both.
    """
    if isinstance(hit, dict):
        return {**hit, "source_chunk_id": source_chunk_id}
    return {
        "id": f"hit-{hit.book}-{hit.chapter}-{hit.verse}",
        "book": hit.book,
        "chapter": hit.chapter,
        "verse": hit.verse,
        "verse_end": hit.verse_end,
        "reference": hit.reference,
        "bible_text": hit.bible_text or "",
        "confidence": hit.confidence,
        "method": hit.evidence.get("layer", "fused"),
        "original_phrase": hit.original_phrase,
        "context_snippet": getattr(hit, "context_snippet", ""),
        "phrase_start": getattr(hit, "phrase_start", 0),
        "phrase_end": getattr(hit, "phrase_end", 0),
        "source_chunk_id": source_chunk_id,
    }


class KafkaScriptureConsumer:
    """
    Consumes transcript chunks from 'twi-transcription', runs them through
    the scripture detector, and publishes results to 'scripture-hits'.
    Also pushes transcript chunks directly to the WS broadcast queue so the
    frontend receives them without waiting for hit detection.
    """

    def __init__(self, bootstrap_servers: str, detector, ws_broadcast_queue):
        self._bootstrap = bootstrap_servers
        self._detector = detector
        self._queue = ws_broadcast_queue  # asyncio.Queue shared with WS bridge
        self._consumer: AIOKafkaConsumer | None = None
        self._producer: AIOKafkaProducer | None = None
        self._running = False
        self._detect_lock = asyncio.Lock()  # serialises detector calls — not thread-safe

    async def start(self):
        self._consumer = AIOKafkaConsumer(
            TOPIC_TRANSCRIPTION,
            bootstrap_servers=self._bootstrap,
            group_id="scripture-consumer-group",
            value_deserializer=lambda v: json.loads(v.decode("utf-8")),
            auto_offset_reset="latest",
        )
        self._producer = AIOKafkaProducer(
            bootstrap_servers=self._bootstrap,
            value_serializer=lambda v: json.dumps(v).encode("utf-8"),
        )
        await self._consumer.start()
        await self._producer.start()
        self._running = True
        log.info("Scripture consumer started")

    async def stop(self):
        self._running = False
        if self._consumer:
            await self._consumer.stop()
        if self._producer:
            await self._producer.stop()
        log.info("Scripture consumer stopped")

    async def run(self):
        """Main consume loop — call as an asyncio task."""
        log.info("Scripture consumer run loop started")
        try:
            async for msg in self._consumer:
                if not self._running:
                    break

                chunk = msg.value
                session_id = chunk.get("session_id", "default")
                text = chunk.get("text", "")
                chunk_id = chunk.get("chunk_id", "")
                asr_sent_at = chunk.get("asr_sent_at", time.time())
                kafka_received_at = time.time()

                print(f"\n[DELAY] [{chunk_id}] ASR→Kafka lag: {kafka_received_at - asr_sent_at:.3f}s | text: {text[:60]!r}")

                # Forward transcript chunk to WebSocket clients immediately —
                # do NOT wait for the detector before doing this.
                await self._queue.put({
                    "type": "transcript_chunk",
                    "data": {
                        "id": chunk_id,
                        "text": text,
                        "timestamp": chunk.get("timestamp", 0),
                        "is_final": chunk.get("is_final", False),
                    },
                })

                # Dispatch detector as a background task so the consume loop
                # moves on to the next Kafka message immediately instead of
                # blocking for 10–30 s while the sentence-transformer runs.
                asyncio.create_task(
                    self._detect_and_broadcast(chunk_id, session_id, text, asr_sent_at),
                    name=f"detect-{chunk_id}",
                )
        except Exception:
            log.exception("Scripture consumer run loop crashed — no more transcripts will reach the UI")

    async def _detect_and_broadcast(self, chunk_id: str, session_id: str, text: str, asr_sent_at: float):
        """Run scripture detection in a background task, independent of the consume loop."""
        scanner_start = time.time()
        print(f"[DELAY] [{chunk_id}] Scanner start  | lag so far: {scanner_start - asr_sent_at:.3f}s")
        try:
            async with self._detect_lock:
                if time.time() - asr_sent_at > 10:
                    log.warning("[%s] chunk stale (%.1fs) — skipping", chunk_id, time.time() - asr_sent_at)
                    return
                hits = await asyncio.to_thread(self._detector.update, session_id, text)
        except Exception:
            log.exception("Detector error on chunk %r — skipping", chunk_id)
            return
        scanner_end = time.time()
        print(f"[DELAY] [{chunk_id}] Scanner done   | scan took: {scanner_end - scanner_start:.3f}s | total lag: {scanner_end - asr_sent_at:.3f}s | hits: {len(hits)}")
        if hits:
            hits_data = [normalize_hit(h, source_chunk_id=chunk_id) for h in hits]
            hit_payload = {
                "session_id": session_id,
                "hits": hits_data,
                "timestamp": time.time(),
            }
            await self._queue.put({
                "type": "scripture_hits",
                "data": hits_data,
            })
            await self._producer.send_and_wait(TOPIC_HITS, hit_payload)
            broadcast_at = time.time()
            print(f"[DELAY] [{chunk_id}] WS broadcast   | total lag: {broadcast_at - asr_sent_at:.3f}s | refs: {[h.get('reference', '') if isinstance(h, dict) else h.reference for h in hits]}")
            log.info("Broadcast %d hit(s) for session %s", len(hits), session_id)
