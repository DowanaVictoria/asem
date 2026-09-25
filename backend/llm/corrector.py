import logging

import requests

log = logging.getLogger("llm.corrector")

_PROMPT = """\
You are correcting live speech-to-text transcription errors from a church sermon spoken in Twi \
(Akan language), Ghana. The ASR system is imperfect and often garbles words, splits or merges \
words incorrectly, and drops sounds.

Raw transcript chunk:
"{transcript}"

Using your knowledge of Twi and common sermon/Bible phrasing, output your best-corrected version \
of what was actually said. Fix likely ASR errors (word boundaries, similar-sounding words, \
dropped/extra letters) using context. Reply with ONLY the corrected Twi text — no explanation, \
no quotes, nothing else. If you cannot improve on the input, repeat it unchanged.\
"""


class LLMTextCorrector:
    """
    Cheap LLM pass that cleans up noisy ASR text before it's re-embedded.

    Sits between the fast deterministic scanner layers and the (expensive)
    LLMReranker/LLMOnlyDetector in StreamingScriptureDetector.detect(): only
    chunks that are still ambiguous after the fast layers get a correction
    attempt, and only chunks still inconclusive after correction escalate to
    the full reranker — the aim is to keep most of the real-time load off
    the heavier reasoning call.

    Switch providers via LLM_PROVIDER/LLM_API_KEY/LLM_MODEL in .env — same
    keys as LLMReranker, since it reuses the same configured provider/model.
    """

    def __init__(self, provider: str, api_key: str, model: str):
        self.provider = provider.lower()
        self.api_key = api_key
        self.model = model
        log.info("LLMTextCorrector ready (provider=%s, model=%s)", provider, model)

    def correct(self, transcript: str) -> str:
        """
        Returns a corrected version of transcript. Falls back to the original
        text unchanged on any error — this must never break the pipeline.
        """
        prompt = _PROMPT.format(transcript=transcript)
        try:
            raw = self._call(prompt).strip()
            if not raw:
                return transcript
            log.info("[corrector] %r -> %r", transcript[:60], raw[:60])
            return raw
        except Exception as exc:
            log.warning(
                "LLM correction failed (%s: %s) — keeping original text",
                type(exc).__name__, exc,
            )
            return transcript

    # ── Internal helpers ───────────────────────────────────────────────────────

    def _call(self, prompt: str) -> str:
        if self.provider == "cohere":
            return self._call_cohere(prompt)
        if self.provider == "anthropic":
            return self._call_anthropic(prompt)
        if self.provider == "openai":
            return self._call_openai(prompt)
        if self.provider == "gemini":
            return self._call_gemini(prompt)
        raise ValueError(f"Unknown LLM provider: {self.provider!r}")

    # ── Provider implementations (mirrors LLMReranker) ─────────────────────────

    def _call_cohere(self, prompt: str) -> str:
        resp = requests.post(
            "https://api.cohere.com/v2/chat",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": self.model,
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=15,
        )
        resp.raise_for_status()
        return resp.json()["message"]["content"][0]["text"]

    def _call_anthropic(self, prompt: str) -> str:
        import anthropic  # pip install anthropic
        client = anthropic.Anthropic(api_key=self.api_key)
        msg = client.messages.create(
            model=self.model,
            max_tokens=200,
            messages=[{"role": "user", "content": prompt}],
        )
        return msg.content[0].text

    def _call_openai(self, prompt: str) -> str:
        from openai import OpenAI  # pip install openai
        client = OpenAI(api_key=self.api_key)
        resp = client.chat.completions.create(
            model=self.model,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=200,
        )
        return resp.choices[0].message.content

    def _call_gemini(self, prompt: str) -> str:
        from google import genai  # pip install google-genai
        from google.genai import types
        client = genai.Client(api_key=self.api_key)
        cfg = None
        if "2.5" in self.model:
            # See reranker._call_gemini: budget=0 is fastest but too dumb for
            # paraphrase, dynamic (default) is ~14s; 256 is the middle ground.
            cfg = types.GenerateContentConfig(
                thinking_config=types.ThinkingConfig(thinking_budget=256)
            )
        resp = client.models.generate_content(
            model=self.model, contents=prompt, config=cfg
        )
        return resp.text
