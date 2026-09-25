import logging
import re
import sqlite3
from collections import defaultdict, deque
from typing import Any, List, Optional

import requests

log = logging.getLogger("llm.reranker")

# How many prior turns of a session's history to keep and show back to the
# LLM. Each turn is one chunk's transcript + what got decided for it — this
# is what gives the reranker any sense of "where the sermon is" instead of
# judging every chunk in total isolation. Bounded so prompt size/cost don't
# grow unboundedly over a 30+ minute sermon.
MAX_HISTORY_TURNS = 12

# Raw, unfiltered transcript kept per session, on top of the compressed
# decision-history above. The history only remembers what got *decided* each
# turn — this remembers the actual words spoken, independent of any
# decision, so the LLM has real sermon wording to lean on even on a turn
# where the candidates are all weak. Always included in the prompt (not just
# when candidates fail) so this stays a single call per chunk rather than a
# conditional second call.
#
# Structured as a fixed-size sliding window of whole chunks — the same
# mechanism the embedding/scanner side uses for its own chunk window
# (session_chunk_buffers in whisper_scanner_v3.py, size SCANNER_CHUNK_
# WINDOW_SIZE): each rerank() call's transcript is kept as one "chunk"; once
# more than RAW_BUFFER_WINDOW_CHUNKS have arrived, the oldest is pushed out
# automatically, just like the embedding layer's window. Deliberately NOT
# the earlier design (unbounded, every word kept forever) — that traded
# away a bounded, predictable prompt size, and this brings the LLM's own
# buffer back in line with how the rest of the pipeline already windows
# incoming speech.
RAW_BUFFER_WINDOW_CHUNKS = 2

# Confidence given to a verse the LLM named itself (none of the FAISS
# candidates matched) rather than picked from the list. This used to be a
# hardcoded 1.0 — as if an unverified guess from a stateless call, informed
# by nothing but the transcript and recent history, deserved MORE trust than
# even a fully-corroborated FAISS+gazetteer hit ever gets. It doesn't: there's
# no independent signal backing it (no FAISS score, no lexical/structural
# support), so it gets a modest, honest middle value instead — worth
# showing (clears SCANNER_EMIT_THRESHOLD=0.45), not worth treating as fact.
SELF_NAMED_CONFIDENCE = 0.55

# _PROMPT = """\
# You are assisting with real-time Bible verse detection during a church service in Ghana. \
# The preacher is speaking in Twi (Akan language). You are hearing this sermon unfold turn \
# by turn — use what has already been said to understand where it's heading; don't judge \
# the new speech below in isolation.
# {history_block}
# New transcribed speech, just now (may contain Twi words, partial sentences, or speech \
# recognition errors):
# "{transcript}"

# The detection system found these possible Bible verse matches for this new speech:
# {candidates}

# Based on everything heard so far in this sermon, which verse is most likely being \
# referenced by the NEW speech above?
# - If one of the candidates matches, reply with ONLY a single digit (1, 2, or 3).
# - If none of them match, reply with the correct Bible reference in the format "Book Chapter:Verse" \
# (e.g. "John 3:16"). Include the verse text in Twi on the next line if you know it.\
# """

_PROMPT = """\
You are an expert Bible passage identification assistant helping detect \
Bible verses during a live church sermon in Ghana.

The preacher is speaking in Twi (Akan). The transcription may contain \
partial sentences, paraphrasing, pronunciation differences, and speech \
recognition errors.

{history_block}
{raw_buffer_block}
NEW SPEECH:
"{transcript}"

The semantic-search system independently produced these candidate verses:

{candidates}

Your task has TWO stages:

STAGE 1 — INDEPENDENT IDENTIFICATION
Ignore the candidates initially.

Based ONLY on the meaning of the NEW SPEECH, your knowledge of the Bible, \
and the sermon context, determine which Bible passage you believe the \
preacher is referring to.

STAGE 2 — COMPARE WITH RETRIEVAL
Now compare your independently identified passage against the candidates.

If one of the candidates is the passage you independently identified, \
select that candidate.

If none of the candidates matches your independently identified passage, \
you may identify a different Bible reference.

IMPORTANT:
- Do not assume the semantic-search candidates are correct.
- The candidates are suggestions, not ground truth.
- The NEW SPEECH is the primary evidence.
- Previous sermon history is supporting context only.
- The preacher may paraphrase the Bible rather than quote it exactly.
- Account for natural Twi paraphrasing and transcription errors.
- Do not invent a Bible reference merely because the candidates are poor.
- Only provide a different reference when you have a reasonable basis \
for identifying it.

OUTPUT:

If candidate 1 is correct:
1

If candidate 2 is correct:
2

If candidate 3 is correct:
3

If candidate 4 is correct:
4

If candidate 5 is correct:
5

If none of the candidates is correct and you independently identify \
another passage, output:

REFERENCE: Book Chapter:Verse

Then on the next line output:
CONFIDENCE: HIGH
or
CONFIDENCE: MEDIUM
or
CONFIDENCE: LOW

Do not provide explanations.
"""

# Mapping from English book names (and common abbreviations) to Twi book names in the DB
_BOOK_MAP = {
    "genesis": "Gyenesis", "gen": "Gyenesis",
    "exodus": "Eksodɔs", "exo": "Eksodɔs", "ex": "Eksodɔs",
    "leviticus": "Lewitikɔs", "lev": "Lewitikɔs",
    "numbers": "Numeri", "num": "Numeri",
    "deuteronomy": "Deuteronomium", "deut": "Deuteronomium", "deu": "Deuteronomium",
    "joshua": "Yosua", "josh": "Yosua",
    "judges": "Atemmufoɔ", "judg": "Atemmufoɔ", "jdg": "Atemmufoɔ",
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
    "song of solomon": "Salomo Nnwom", "song of songs": "Salomo Nnwom", "songs": "Salomo Nnwom", "sos": "Salomo Nnwom",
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
    "matthew": "Mateo", "matt": "Mateo", "mat": "mateo",
    "mark": "Marko", "mrk": "Marko",
    "luke": "Luka", "luk": "Luka",
    "john": "Yohane", "jn": "Yohane", "joh": "Yohane",
    "acts": "Asomafoɔ", "act": "Asomafoɔ",
    "romans": "Romafoɔ", "rom": "Romafoɔ",
    "1 corinthians": "1 Korintofoɔ", "1corinthians": "1 Korintofo", "1cor": "1 Korintofoɔ",
    "2 corinthians": "2 Korintofoɔ", "2corinthians": "2 Korintofo", "2cor": "2 Korintofoɔ",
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

# The map above only ever went one way — English name → Twi name — so a Twi
# book name (e.g. the LLM answering "Mateo 25:14" instead of "Matthew 25:14",
# which it does often since the whole sermon it's hearing is in Twi) would
# never match and got silently dropped ("unknown book name from LLM"). Add
# every real Twi book name as its own key too, straight from the DB's
# distinct `book` values, so either language resolves correctly.
_TWI_BOOK_NAMES = [
    "1 Ahemfo", "1 Berɛsosɛm", "1 Korintofoɔ", "1 Petro", "1 Samuel",
    "1 Tesalonikafoɔ", "1 Timoteo", "1 Yohane", "2 Ahemfo", "2 Berɛsosɛm",
    "2 Korintofoɔ", "2 Petro", "2 Samuel", "2 Tesalonikafoɔ", "2 Timoteo",
    "2 Yohane", "3 Yohane", "Adiyisɛm", "Amos", "Asomafoɔ", "Atemmufoɔ",
    "Daniel", "Deuteronomium", "Efesofoɔ", "Eksodɔs", "Esra", "Ester",
    "Filemon", "Filipifoɔ", "Galatifoɔ", "Gyenesis", "Habakuk", "Hagai",
    "Hebrifoɔ", "Hesekiel", "Hiob", "Hosea", "Kolosefoɔ", "Kwadwom",
    "Lewitikɔs", "Luka", "Malaki", "Marko", "Mateo", "Mika", "Mmebusɛm",
    "Nahum", "Nehemia", "Nnwom", "Numeri", "Obadia", "Romafoɔ", "Rut",
    "Sakaria", "Salomo Nnwom", "Sefania", "Tito", "Yakobo", "Yeremia",
    "Yesaia", "Yoel", "Yohane", "Yona", "Yosua", "Yuda", "Ɔsɛnkafoɔ",
]
_BOOK_MAP.update({name.lower(): name for name in _TWI_BOOK_NAMES})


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
        # Per-session rolling memory: each entry is one prior turn's
        # (transcript fragment, decided reference or None). Keyed by
        # session_id so concurrent sessions never see each other's sermon.
        # Bounded to MAX_HISTORY_TURNS — see its definition for why.
        self._session_history: dict[str, deque] = defaultdict(
            lambda: deque(maxlen=MAX_HISTORY_TURNS)
        )
        # Sliding window of raw transcript chunks for the session — separate
        # from the decision-history above. See RAW_BUFFER_WINDOW_CHUNKS.
        self._session_raw_chunks: dict[str, deque] = defaultdict(
            lambda: deque(maxlen=RAW_BUFFER_WINDOW_CHUNKS)
        )
        log.info("LLMReranker ready (provider=%s, model=%s)", provider, model)

    def reset_session(self, session_id: str) -> None:
        """Clear one session's remembered history — call when a sermon/session ends."""
        self._session_history.pop(session_id, None)
        self._session_raw_chunks.pop(session_id, None)

    def rerank(self, transcript: str, candidates: List[Any], session_id: str = "default") -> Optional[Any]:
        """
        Returns the best-matching candidate. If the LLM identifies a better verse
        not in the candidates list, looks it up from the DB and returns it.
        Falls back to candidates[0] on any error.

        `session_id` ties this call into that session's rolling memory of
        prior turns — without it, every call would judge its chunk in total
        isolation, with no sense of where the sermon is or what's already
        been identified.
        """
        history = self._session_history[session_id]
        raw_chunks = self._session_raw_chunks[session_id]

        # Always append this turn's own chunk BEFORE building the prompt, so
        # it's already part of the window too (matches how the scanner's own
        # chunk window includes the current chunk, not just prior ones).
        # raw_chunks has maxlen=RAW_BUFFER_WINDOW_CHUNKS, so appending here
        # automatically pushes out the oldest chunk once the window is full —
        # the same eviction the embedding/scanner side does.
        raw_chunks.append(transcript)

        prompt = self._build_prompt(transcript, candidates, history, raw_chunks)
        try:
            raw = self._call(prompt)
            result = self._parse(raw, candidates)
            log.info(
                "[llm] rerank → %s (raw=%r, transcript=%r)",
                f"{result.book} {result.chapter}:{result.verse}" if result else "none",
                raw.strip()[:40],
                transcript[:60],
            )
            ref = f"{result.book} {result.chapter}:{result.verse}" if result else None
            history.append((transcript, ref))
            return result
        except Exception as exc:
            log.warning(
                "LLM rerank failed (%s: %s) — keeping top FAISS result",
                type(exc).__name__, exc,
            )
            fallback = candidates[0] if candidates else None
            ref = f"{fallback.book} {fallback.chapter}:{fallback.verse}" if fallback else None
            history.append((transcript, ref))
            return fallback

    # ── Internal helpers ───────────────────────────────────────────────────────

    def _build_prompt(
        self, transcript: str, candidates: List[Any], history: "deque" = (), raw_chunks: "deque" = ()
    ) -> str:
        if history:
            lines = []
            for turn_transcript, turn_ref in history:
                decided = turn_ref if turn_ref else "(no verse identified)"
                lines.append(f'  "{turn_transcript[:100]}" → {decided}')
            history_block = "\nEarlier in this same sermon, in order:\n" + "\n".join(lines) + "\n"
        else:
            history_block = ""

        # Raw, unfiltered text from the last RAW_BUFFER_WINDOW_CHUNKS chunks
        # — independent of what got decided for them, and independent of the
        # (possibly fragmented) NEW SPEECH below. Always included, since
        # it's a real signal even on turns where a candidate does end up
        # matching, not just a fallback for when none of them do. A fixed-
        # size sliding window, same mechanism as the embedding/scanner side
        # — see RAW_BUFFER_WINDOW_CHUNKS.
        if raw_chunks:
            joined = " ".join(raw_chunks)
            word_count = len(joined.split())
            raw_buffer_block = (
                f"\nRecent raw transcript (last {len(raw_chunks)} chunk(s), "
                f"{word_count} words, unfiltered — may include what's in NEW "
                "SPEECH below):\n\"" + joined + "\"\n"
            )
        else:
            raw_buffer_block = ""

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
            history_block=history_block,
            raw_buffer_block=raw_buffer_block,
        )

    def _parse(self, raw: str, candidates: List[Any]) -> Optional[Any]:
        text = raw.strip()

        # A genuine digit-pick is the WHOLE first line — just the number,
        # maybe with trailing punctuation like "1." or "2)". Checking with
        # startswith() instead of this used to also match any self-named
        # book that happens to start with a number ("1 Samuel 20:20" starts
        # with "1" too) — over a quarter of this Bible's books do — silently
        # discarding a correct self-named answer and substituting whatever
        # candidate happened to sit at that position instead.
        first_line = text.split("\n")[0].strip()
        digit_only = first_line.rstrip(".):]").strip()
        for i, candidate in enumerate(candidates, 1):
            if digit_only == str(i):
                return candidate

        # Try to parse as a verse reference like "John 3:16"
        hit = self._parse_verse_reference(text)
        if hit:
            return hit

        # Last resort: return top candidate if any
        return candidates[0] if candidates else None

    def _parse_verse_reference(self, raw: str) -> Optional[Any]:
        """Parse 'Book Chapter:Verse' from LLM response and look it up in the DB."""
        # Match patterns like "John 3:16", "1 Corinthians 13:4", "Gen 1:1",
        # and Twi names like "Mmebusɛm 10:19" or "Ɔsɛnkafoɔ 3:1". Twi
        # orthography uses ɛ/ɔ (and their uppercase forms) as ordinary
        # letters — [A-Za-z] alone doesn't include them, so a name like
        # "Mmebusɛm" broke mid-word: the regex skipped over the "ɛ" and
        # matched only the trailing ASCII "m", producing a garbage
        # single-letter "book name" that could never resolve.
        match = re.search(
            r"(\d?\s*[A-Za-zɛɔƐƆ]+(?:\s+[A-Za-zɛɔƐƆ]+)?)\s+(\d+):(\d+)",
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
            confidence=SELF_NAMED_CONFIDENCE,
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
             max_completion_tokens=30,
        )
        return resp.choices[0].message.content

    def _call_gemini(self, prompt: str) -> str:
        from google import genai  # pip install google-genai
        from google.genai import types
        client = genai.Client(api_key=self.api_key)
        cfg = None
        if "2.5" in self.model:
            # 2.5 models "think" by default with a DYNAMIC budget → ~14s for a
            # one-line answer. budget=0 (off) drops to ~2s but then Flash can't
            # make the garbled-Twi-paraphrase → verse leap (answers NONE).
            # budget=256 keeps the detection AND runs in ~2.5s. Not supported
            # on 2.0 models, hence the guard.
            cfg = types.GenerateContentConfig(
                thinking_config=types.ThinkingConfig(thinking_budget=256)
            )
        resp = client.models.generate_content(
            model=self.model, contents=prompt, config=cfg
        )
        return resp.text
