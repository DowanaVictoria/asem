"""
Experiment: can OpenAI's Realtime API (gpt-realtime-2.1) do Twi scripture
detection where the chat-completions models failed?

Unlike reranker.py's stateless chat calls, this keeps ONE persistent
WebSocket session and feeds ASR chunks into it incrementally, so the model
accumulates the whole sermon context turn by turn.

    python test_realtime_llm.py                 # talents-sermon chunks, paraphrase prompt
    python test_realtime_llm.py --mode reference # the spoken-reference prompt from the example
    python test_realtime_llm.py --model gpt-realtime-2.1

Needs LLM_API_KEY (or OPENAI_API_KEY) in .env.
"""
import argparse
import asyncio
import json
import os
import time

import websockets
from dotenv import load_dotenv

load_dotenv()
API_KEY = os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")
if not API_KEY or not API_KEY.startswith("sk-"):
    raise RuntimeError("LLM_API_KEY / OPENAI_API_KEY missing or not an OpenAI key")

PROMPTS = {
    # broad: identify the verse a noisy Twi quote/paraphrase points to
    "paraphrase": """You detect Bible scripture from live Twi (Akan) sermon transcription.
The transcription is noisy and often garbles or splits words. Chunks arrive one
at a time and accumulate into a growing context — reason over everything so far.

When the accumulated text quotes, paraphrases, or names a specific Bible verse,
reply with ONLY the normalized English reference on one line, e.g.:
Matthew 25:14

If nothing specific is identifiable yet, reply with exactly: NONE

Never explain. Never quote scripture. One line only.""",

    # narrow: the prompt from the user's example (spoken references only)
    "reference": """You are a realtime Twi Bible scripture reference detector.
The application sends you small chunks of Twi transcription. Recognize when the
speaker SPEAKS a Bible scripture reference (e.g. "Yohane ti mmiɛnsa nkyekyɛm du
nsia" => John 3:16). When you recognize a COMPLETE reference, return ONLY the
normalized reference (e.g. "John 3:16"). If incomplete, return nothing.
Do NOT explain. Do NOT quote the Bible.""",
}

# Real garbled ASR chunks from a Talents-parable sermon (Matthew 25:14-30).
TALENTS_CHUNKS = [
    "saa kasa bebree yɛɛ wɔ torɔ sɛ m yi",
    "asekyerɛ nyinaa no sɛ papa bi a wo",
    "wo tu kwan na wɔgyaa hwea anaa no hwɛ sofoɔ",
    "na talen sɛ wɔn wira so kyerɛ wɔn mpo sɛ wɔmfa nkɔ yɛ",
    "a m o ba a wo kɔ ɛ na ɔdi ɛkan yɛ ma no num a",
    "ɔnyaa nan na ne yɛ maa no baako no ɔhwɛeɛ no si",
]

# A clean spoken reference, to sanity-check the connection.
SANITY_CHUNKS = ["Yohane ti mmiɛnsa nkyekyɛm du nsia"]


class Realtime:
    def __init__(self, model, instructions):
        self.model = model
        self.instructions = instructions
        self.ws = None

    async def connect(self):
        url = f"wss://api.openai.com/v1/realtime?model={self.model}"
        self.ws = await websockets.connect(
            url, additional_headers={"Authorization": f"Bearer {API_KEY}"}, max_size=None
        )
        await self.ws.send(json.dumps({
            "type": "session.update",
            "session": {
                "type": "realtime",
                "output_modalities": ["text"],
                "instructions": self.instructions,
            },
        }))
        # wait for the session.updated ack before sending anything
        while True:
            ev = json.loads(await asyncio.wait_for(self.ws.recv(), timeout=15))
            if ev.get("type") in ("session.updated", "session.created"):
                break
            if ev.get("type") == "error":
                raise RuntimeError(f"session error: {ev}")
        print(f"connected — model={self.model}\n")

    async def send_chunk(self, text):
        await self.ws.send(json.dumps({
            "type": "conversation.item.create",
            "item": {
                "type": "message", "role": "user",
                "content": [{"type": "input_text", "text": text}],
            },
        }))
        await self.ws.send(json.dumps({"type": "response.create"}))

    async def read_response(self, timeout=45):
        """Consume events until 'response.done' (the terminal event); return text."""
        buf, done_text = [], None
        while True:
            msg = await asyncio.wait_for(self.ws.recv(), timeout=timeout)
            ev = json.loads(msg)
            t = ev.get("type", "")
            if t == "response.output_text.delta":
                buf.append(ev.get("delta", ""))
            elif t == "response.output_text.done":
                done_text = ev.get("text", "")
            elif t == "response.done":
                # pull text out of the response payload if we didn't stream it
                if done_text is None:
                    try:
                        parts = ev["response"]["output"][0]["content"]
                        done_text = "".join(p.get("text", "") for p in parts)
                    except (KeyError, IndexError, TypeError):
                        done_text = "".join(buf)
                return (done_text or "").strip()
            elif t == "error":
                return f"[ERROR] {json.dumps(ev.get('error', ev))}"

    async def close(self):
        if self.ws:
            await self.ws.close()


async def _one_session(model, instructions, chunks, label):
    rt = Realtime(model, instructions)
    await rt.connect()
    print(f"--- {label}: {len(chunks)} chunk(s), one session ---")
    for i, c in enumerate(chunks):
        await rt.send_chunk(c)
        t0 = time.time()
        out = await rt.read_response()
        print(f"  [chunk {i}] {c!r}\n            -> {out!r}   ({time.time()-t0:.1f}s)")
    await rt.close()
    print()


async def run(model, mode):
    # sanity check in its OWN session (no history contamination)
    await _one_session(model, PROMPTS["reference"], SANITY_CHUNKS,
                       "sanity — clean spoken reference (expect John 3:16)")

    if mode == "reference":
        return
    await _one_session(model, PROMPTS["paraphrase"], TALENTS_CHUNKS,
                       "paraphrase — Talents sermon (expect Matthew 25:14)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="gpt-realtime-2.1")
    ap.add_argument("--mode", default="paraphrase", choices=["paraphrase", "reference"])
    args = ap.parse_args()
    asyncio.run(run(args.model, args.mode))
