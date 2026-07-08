import logging
import re
import sqlite3
from typing import Any, List, Optional

import requests

log = logging.getLogger("llm.reranker")

_PROMPT = """\
You are assisting with real-time Bible verse detection during a church service in Ghana. \
The preacher is speaking in Twi (Akan language).

Transcribed speech (may contain Twi words, partial sentences, or speech recognition errors):
"{transcript}"

The detection system found these possible Bible verse matches:
{candidates}

Based on the transcribed speech, which verse is most likely being referenced?
- If one of the candidates matches, reply with ONLY a single digit (1, 2, or 3).
- If none of them match, reply with the correct Bible reference in the format "Book Chapter:Verse" \
(e.g. "John 3:16"). Include the verse text in Twi on the next line if you know it.\
"""

# Mapping from English book names (and common abbreviations) to Twi book names in the DB
_BOOK_MAP = {
    "genesis": "Gyenesis", "gen": "Gyenesis",
    "exodus": "Eksodɔs", "exo": "Eksodɔs", "ex": "Eksodɔs",
    "leviticus": "Lewitikɔs", "lev": "Lewitikɔs",
    "numbers": "Numeri", "num": "Numeri",
    "deuteronomy": "Deuteronomium", "deut": "Deuteronomium", "deu": "Deuteronomium",
    "joshua": "Yosua", "josh": "Yosua",
    "ruth": "Rut",
    "1 samuel": "1 Samuel", "1samuel": "1 Samuel", "1sam": "1 Samuel",
    "2 samuel": "2 Samuel", "2samuel": "2 Samuel", "2sam": "2 Samuel",
    "1 kings": "1 Ahemfo", "1kings": "1 Ahemfo", "1kgs": "1 Ahemfo",
    "2 kings": "2 Ahemfo", "2kings": "2 Ahemfo", "2kgs": "2 Ahemfo",
    "1 chronicles": "1 Berɛsosɛm", "1chronicles": "1 Berɛsosɛm", "1chr": "1 Berɛsosɛm",
    "2 chronicles": "2 Berɛsosɛm", "2chronicles": "2 Berɛsosɛm", "2chr": "2 Berɛsosɛm",
    "ezra": "Esra",
    "nehemiah": "Nehemia", "neh": "Nehemia",
    "esther": "Ester", "est": "Ester",
    "job": "Hiob",
    "psalms": "Nnwom", "psalm": "Nnwom", "ps": "Nnwom", "psa": "Nnwom",
    "proverbs": "Mmebusɛm", "prov": "Mmebusɛm", "pro": "Mmebusɛm",
    "ecclesiastes": "Ɔsɛnkafoɔ", "eccl": "Ɔsɛnkafoɔ", "ecc": "Ɔsɛnkafoɔ",
    "isaiah": "Yesaia", "isa": "Yesaia",
    "jeremiah": "Yeremia", "jer": "Yeremia",
    "lamentations": "Kwadwom", "lam": "Kwadwom",
    "ezekiel": "Hesekiel", "ezek": "Hesekiel", "eze": "Hesekiel",
    "daniel": "Daniel", "dan": "Daniel",
    "hosea": "Hosea", "hos": "Hosea",
    "joel": "Yoel",
    "amos": "Amos",
    "obadiah": "Obadia", "obad": "Obadia",
    "jonah": "Yona", "jon": "Yona",
    "micah": "Mika", "mic": "Mika",
    "nahum": "Nahum", "nah": "Nahum",
    "habakkuk": "Habakuk", "hab": "Habakuk",
    "zephaniah": "Sefania", "zeph": "Sefania",
    "haggai": "Hagai", "hag": "Hagai",
    "zechariah": "Sakaria", "zech": "Sakaria",
    "malachi": "Malaki", "mal": "Malaki",
    "matthew": "Mateo", "matt": "Mateo", "mat": "Mateo",
    "mark": "Marko", "mrk": "Marko",
    "luke": "Luka", "luk": "Luka",
    "john": "Yohane", "jn": "Yohane", "joh": "Yohane",
    "acts": "Asomafoɔ", "act": "Asomafoɔ",
    "romans": "Romafoɔ", "rom": "Romafoɔ",
    "1 corinthians": "1 Korintofoɔ", "1corinthians": "1 Korintofoɔ", "1cor": "1 Korintofoɔ",
    "2 corinthians": "2 Korintofoɔ", "2corinthians": "2 Korintofoɔ", "2cor": "2 Korintofoɔ",
    "galatians": "Galatifoɔ", "gal": "Galatifoɔ",
    "ephesians": "Efesofoɔ", "eph": "Efesofoɔ",
    "philippians": "Filipifoɔ", "phil": "Filipifoɔ",
    "colossians": "Kolosefoɔ", "col": "Kolosefoɔ",
    "1 thessalonians": "1 Tesalonikafoɔ", "1thessalonians": "1 Tesalonikafoɔ", "1thess": "1 Tesalonikafoɔ",
    "2 thessalonians": "2 Tesalonikafoɔ", "2thessalonians": "2 Tesalonikafoɔ", "2thess": "2 Tesalonikafoɔ",
    "1 timothy": "1 Timoteo", "1timothy": "1 Timoteo", "1tim": "1 Timoteo",
    "2 timothy": "2 Timoteo", "2timothy": "2 Timoteo", "2tim": "2 Timoteo",
    "titus": "Tito", "tit": "Tito",
    "philemon": "Filemon", "phlm": "Filemon",
    "hebrews": "Hebrifoɔ", "heb": "Hebrifoɔ",
    "james": "Yakobo", "jas": "Yakobo",
    "1 peter": "1 Petro", "1peter": "1 Petro", "1pet": "1 Petro",
    "2 peter": "2 Petro", "2peter": "2 Petro", "2pet": "2 Petro",
    "1 john": "1 Yohane", "1john": "1 Yohane", "1jn": "1 Yohane",
    "2 john": "2 Yohane", "2john": "2 Yohane", "2jn": "2 Yohane",
    "3 john": "3 Yohane", "3john": "3 Yohane", "3jn": "3 Yohane",
    "jude": "Yuda",
    "revelation": "Adiyisɛm", "rev": "Adiyisɛm",
}


class LLMReranker:
    """
    Re-ranks FAISS scripture candidates using an LLM.

    Switch providers by changing LLM_PROVIDER and LLM_API_KEY in .env:
      cohere    → c4ai-aya-expanse-8b  (best Twi support)
      anthropic → claude-haiku-4-5-20251001
      openai    → gpt-4o-mini
      gemini    → gemini-2.0-flash
    """

    def __init__(self, provider: str, api_key: str, model: str, db_path: str = "data/twi_bible.db"):
        self.provider = provider.lower()
        self.api_key = api_key
        self.model = model
        self.db_path = db_path
        log.info("LLMReranker ready (provider=%s, model=%s)", provider, model)

    def rerank(self, transcript: str, candidates: List[Any]) -> Optional[Any]:
        """
        Returns the best-matching candidate. If the LLM identifies a better verse
        not in the candidates list, looks it up from the DB and returns it.
        Falls back to candidates[0] on any error.
        """
        prompt = self._build_prompt(transcript, candidates)
        try:
            raw = self._call(prompt)
            result = self._parse(raw, candidates)
            log.info(
                "[llm] rerank → %s (raw=%r, transcript=%r)",
                f"{result.book} {result.chapter}:{result.verse}" if result else "none",
                raw.strip()[:40],
                transcript[:60],
            )
            return result
        except Exception as exc:
            log.warning(
                "LLM rerank failed (%s: %s) — keeping top FAISS result",
                type(exc).__name__, exc,
            )
            return candidates[0] if candidates else None

    # ── Internal helpers ───────────────────────────────────────────────────────

    def _build_prompt(self, transcript: str, candidates: List[Any]) -> str:
        if candidates:
            lines = []
            for i, hit in enumerate(candidates, 1):
                ref = f"{hit.book} {hit.chapter}:{hit.verse}"
                if hit.verse_end and hit.verse_end != hit.verse:
                    ref += f"-{hit.verse_end}"
                lines.append(f'{i}. {ref} — "{hit.bible_text[:120]}"')
            candidates_text = "\n".join(lines)
        else:
            candidates_text = "(none — the detection system found no matches)"
        return _PROMPT.format(
            transcript=transcript,
            candidates=candidates_text,
        )

    def _parse(self, raw: str, candidates: List[Any]) -> Optional[Any]:
        text = raw.strip()

        # Check if first non-whitespace character is a digit → pick from candidates
        first_line = text.split("\n")[0].strip()
        for i, candidate in enumerate(candidates, 1):
            if first_line.startswith(str(i)):
                return candidate

        # Try to parse as a verse reference like "John 3:16"
        hit = self._parse_verse_reference(text)
        if hit:
            return hit

        # Last resort: return top candidate if any
        return candidates[0] if candidates else None

    def _parse_verse_reference(self, raw: str) -> Optional[Any]:
        """Parse 'Book Chapter:Verse' from LLM response and look it up in the DB."""
        # Match patterns like "John 3:16", "1 Corinthians 13:4", "Gen 1:1"
        match = re.search(
            r"(\d?\s*[A-Za-z]+(?:\s+[A-Za-z]+)?)\s+(\d+):(\d+)",
            raw,
        )
        if not match:
            return None

        book_raw = match.group(1).strip().lower()
        chapter  = int(match.group(2))
        verse    = int(match.group(3))

        twi_book = _BOOK_MAP.get(book_raw)
        if not twi_book:
            log.warning("[llm] unknown book name from LLM: %r", book_raw)
            return None

        return self._lookup_verse(twi_book, chapter, verse)

    def _lookup_verse(self, book: str, chapter: int, verse: int) -> Optional[Any]:
        """Fetch a verse from the Twi Bible DB and return a minimal ScriptureHit-like object."""
        try:
            conn = sqlite3.connect(self.db_path)
            cur  = conn.cursor()
            cur.execute(
                "SELECT text FROM verses WHERE book=? AND chapter=? AND verse=?",
                (book, chapter, verse),
            )
            row = cur.fetchone()
            conn.close()
        except Exception as exc:
            log.warning("[llm] DB lookup failed: %s", exc)
            return None

        if not row:
            log.warning("[llm] verse not found in DB: %s %d:%d", book, chapter, verse)
            return None

        # Build a minimal object that matches what the rest of the pipeline expects
        from types import SimpleNamespace
        hit = SimpleNamespace(
            book=book,
            chapter=chapter,
            verse=verse,
            verse_end=None,
            bible_text=row[0],
            confidence=1.0,
            original_phrase="",
            method="llm_suggested",
            evidence={},
        )
        log.info("[llm] DB lookup found: %s %d:%d — %s", book, chapter, verse, row[0][:60])
        return hit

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

    # ── Provider implementations ───────────────────────────────────────────────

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
            max_tokens=30,
            messages=[{"role": "user", "content": prompt}],
        )
        return msg.content[0].text

    def _call_openai(self, prompt: str) -> str:
        from openai import OpenAI  # pip install openai
        client = OpenAI(api_key=self.api_key)
        resp = client.chat.completions.create(
            model=self.model,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=30,
        )
        return resp.choices[0].message.content

    def _call_gemini(self, prompt: str) -> str:
        from google import genai  # pip install google-genai
        client = genai.Client(api_key=self.api_key)
        resp = client.models.generate_content(model=self.model, contents=prompt)
        return resp.text
