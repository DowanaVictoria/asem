import json
import logging
from aiokafka import AIOKafkaProducer

log = logging.getLogger("kafka.producer")

TOPIC_TRANSCRIPTION = "twi-transcription"


class KafkaTranscriptionProducer:
    def __init__(self, bootstrap_servers: str):
        self._bootstrap = bootstrap_servers
        self._producer: AIOKafkaProducer | None = None

    async def start(self):
        self._producer = AIOKafkaProducer(
            bootstrap_servers=self._bootstrap,
            value_serializer=lambda v: json.dumps(v).encode("utf-8"),
        )
        await self._producer.start()
        log.info("Kafka producer started (bootstrap=%s)", self._bootstrap)

    async def stop(self):
        if self._producer:
            await self._producer.stop()
            log.info("Kafka producer stopped")

    async def send_chunk(self, chunk: dict):
        if not self._producer:
            raise RuntimeError("Producer not started")
        await self._producer.send_and_wait(TOPIC_TRANSCRIPTION, chunk)
        log.debug("Sent chunk: %s", chunk.get("chunk_id"))
