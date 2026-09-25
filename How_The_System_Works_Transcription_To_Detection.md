# How Asem Works: From Speech to a Verse on Screen

*A plain-English walkthrough of the current system, written the way a student would explain it to another student — no assumed background, every term explained the first time it shows up.*

---

## 1. The Big Picture, First

Before the details, here's the whole trip in one sentence:

> **A preacher speaks Twi into a microphone → a computer turns that speech into written words → those words are checked against the whole Bible to guess which verse is being quoted or paraphrased → if a good guess is found, it gets pushed out instantly so an operator can put it on a screen for the congregation.**

That's it. Everything below is just "how" each of those arrows actually happens, and what can go wrong along the way.

There are two big "brains" doing the hard work:

1. **The ASR model** — ASR stands for **A**utomatic **S**peech **R**ecognition. This is the part that listens to sound and writes down what it thinks was said. Think of it as a very fast typist who's always listening.
2. **The Scripture Detector** — this is the part that reads what the typist wrote and tries to figure out *which Bible verse* that text is about, even if the preacher didn't quote it word-for-word. This part is actually a team of several smaller checkers working one after another (we'll meet all of them).

Between these two brains sits a delivery system called **Kafka**, which is just a fast, reliable pipe for passing small pieces of text and results from one part of the program to another without them needing to talk to each other directly. Think of Kafka like a conveyor belt with labeled bins: the ASR brain drops text into one bin ("twi-transcription"), and the Scripture Detector picks it up from there. When the Detector finds something, it drops the result into a different bin ("scripture-hits"), and that gets carried straight to the operator's screen and the audience display over a live connection called a **WebSocket** (a WebSocket is just a phone line that stays open the whole time, instead of hanging up and redialing for every message).

---

## 2. Step One: Turning Sound Into Words (ASR)

### 2.1 The model itself

The system uses a model called **MMS** (`facebook/mms-1b-all`), built by Meta. MMS is special because it wasn't trained on just one language — it was trained on roughly **1,100 languages at once**, including Twi (called "Akan" or the language code `aka` inside the model). It has about **1 billion** internal numbers ("parameters") that it learned during training, and almost all of those numbers are shared across every language it knows.

To make it good at any *one* specific language, MMS uses a trick called an **adapter**: a small, extra piece bolted onto the big shared model, specific to one language. The Twi adapter has only about **2.2 million** numbers in it — roughly **0.2%** of the whole model. Everyone thinks of this like: the 1-billion-number "brain" already knows a lot about how human speech sounds in general; the small 2.2-million-number "adapter" is the little dictionary that tells it "and *this* is specifically what Twi sounds like."

This project doesn't use the adapter exactly as Meta shipped it — it was **fine-tuned** (trained a bit more, on top of what it already knew) using real recordings of the Twi Bible being read aloud, paired with their correct written text. Fine-tuning only touched that small 2.2-million-number adapter; the giant 1-billion-number shared brain was **frozen** (left untouched) the whole time. That's why this project didn't need to train a speech model from scratch — it only had to teach the small, cheap part.

The fine-tuning worked: word-error-rate (a way of scoring how many words the model gets wrong out of every 100) dropped from about **35%** early in training down to about **17%** by the end. Lower is better — 17% roughly means "gets about 5 out of 6 words right."

### 2.2 How the audio actually gets chopped up

The preacher doesn't stop talking every few seconds so the computer can catch up — speech just keeps flowing. So the system has to slice the incoming audio into small pieces to process them one at a time. Right now (`asr_worker.py`), it works like this:

- Audio keeps arriving and piling up into a buffer (a temporary holding area, like a bucket catching water).
- Every time the bucket has about **4 seconds** of audio in it, the system takes that 4-second slice, hands it to MMS, and asks "what was said here?"
- The written answer for that slice is called a **chunk**. Each chunk gets a chunk number (`asr-0`, `asr-1`, `asr-2`, …) and is sent off immediately — the system does **not** wait to see if a later chunk might change its mind about an earlier one.

This is called running in **"direct" mode**, and it's the simpler of two possible modes this project supports (the other, more careful mode is explained in section 2.4, and it's currently switched **off**).

### 2.3 Not wasting time on silence (VAD)

Not every 4-second slice actually has speech in it — sometimes it's just quiet (the preacher pausing, or a song playing, or nothing at all). Feeding *silence* into MMS is a bad idea for two reasons: it wastes time, and speech models are known to sometimes **hallucinate** on silence — meaning they confidently "hear" and write down words that were never actually spoken, usually phrases that sound like whatever their training data was full of.

To stop this, the system runs a much smaller, much faster model first called **Silero VAD** (VAD = **V**oice **A**ctivity **D**etection — literally "is someone talking or not?"). VAD looks at a chunk of audio and gives it a "how likely is this actually speech" score. If the score is too low, the chunk is thrown away before MMS ever sees it — no wasted transcription, no risk of hallucinating on silence. This is currently **turned on** (`VAD_ENABLED=true` in the settings file).

### 2.4 The road not taken: LocalAgreement

There's a second safety mechanism built into this project, called **LocalAgreement-2**, and it is currently **turned off** (`LA_ENABLED=false`). It's worth understanding *why*, because it was a deliberate choice, not an oversight.

The idea behind LocalAgreement: instead of transcribing each 4-second slice once and immediately trusting it, you transcribe the *same, growing* piece of audio **twice**, a couple of seconds apart, and only accept the words that showed up **the same way both times**. If both attempts agree on the first six words but disagree on word seven, you commit words 1–6 and wait for more audio before deciding on word 7. This is a well-known technique from a paper by Macháček, Dabre, and Bojar (2023), called *"Turning Whisper into Real-Time Transcription System"* — they proved this combination (VAD + LocalAgreement-2) is a solid recipe for live, real-time speech-to-text.

So why isn't it switched on here? Two concrete reasons, both found by actually reading how it's implemented in this project (`_step_la()` in `asr_worker.py`):

1. **It's slower, and gets slower the longer you wait.** Each time LocalAgreement re-checks, it doesn't just transcribe the *new* couple of seconds — it re-transcribes the **entire growing chunk of audio from the start of the current segment**, every single time, until something forces a reset. A segment can grow up to 12 seconds before it's forced to reset. That means the model does more and more work the longer a sentence runs on — directly working against another goal of this project, which was to keep every single transcription step under about 1 second.
2. **It can quietly throw away real words.** If a segment gets forced to reset (because it hit that 12-second cap, or the preacher paused) *before* two passes had a chance to agree on the last few words, those trailing words are simply dropped — never emitted at all. That's a real risk of losing genuine speech, not just a slowdown.

Meanwhile, VAD has neither of those costs — it only ever *removes* silence, it never re-does work, and it can't accidentally delete real speech (since real speech is exactly what it's trying to let through). Since silence-triggered hallucination is the single biggest known failure mode for Whisper/MMS-style models (documented by Koenecke et al., 2024), turning on VAD alone already captures most of the benefit, without paying LocalAgreement's price. That's the actual, verified reasoning — not a guess.

### 2.5 Making it fast enough: MPS

Apple laptops have a built-in graphics chip (GPU) that can do the kind of math neural networks need much faster than the regular processor (CPU) can. Apple's software interface for using that GPU is called **MPS**. This project was tested carefully — a full 28.5-minute real sermon recording, checked for crashes — before turning MPS on, because there was a real, documented risk of it crashing under certain conditions. The test came back clean: zero crashes, and roughly **4.5× faster** than running on CPU. It is currently switched **on** (`MMS_USE_MPS=true`).

One sneaky bug was found and fixed along the way: loading the VAD model was quietly resetting an unrelated setting — the number of CPU "threads" (parallel workers) PyTorch was allowed to use — as an invisible side effect. The fix was simply to re-apply the intended thread count *after* VAD finishes loading, right before the model's warm-up run.

---

## 3. Step Two: Getting the Text From ASR to the Detector (Kafka)

Once a 4-second chunk has been transcribed into text, it's packaged up with some extra information (which session it belongs to, a timestamp, a chunk ID) and dropped into the **`twi-transcription`** Kafka topic (remember: a "topic" is just a named bin on the conveyor belt). This is deliberately a *separate step* from detection — the ASR side doesn't wait around to find out what the Detector does with the text; it just drops it off and immediately starts listening for the next 4 seconds of audio.

On the other end, a piece of code called the **Scripture Consumer** (`backend/kafka/consumer.py`) is constantly watching that bin for new chunks. The moment one arrives, three things happen, in this order:

1. It's immediately forwarded to the operator's screen as a **live transcript update** — so the operator can see the words appearing in real time, even before any verse has been detected.
2. It's handed to the detector's `ingest()` method — a cheap, instant step that just adds the new words to the detector's memory of "what's been said in this session so far." (More on what that memory actually looks like in section 4.2.)
3. It **triggers a detection pass** — but with an important safety rule, explained next.

### 3.1 Why detection can't just run once per chunk, blindly

Detection is the expensive part — it can involve searching through the whole Bible and even calling an AI model over the internet, which can take several seconds. If chunks are arriving every 5–7 seconds but a detection pass takes 10–14 seconds, a naive "one detection task per chunk" design would pile up more and more overlapping detection tasks that never finish, and things would spiral out of control.

To prevent that, the Consumer uses a rule: **at most one detection pass running, plus at most one more waiting its turn, no matter how many chunks pile up while it's busy.** If chunk 2 and chunk 3 both arrive while chunk 1's detection pass is still running, only *one* extra pass gets queued up afterward — it doesn't spawn three separate passes. This keeps the system from ever falling permanently behind, at the cost of sometimes not giving every single chunk its own dedicated, individual detection pass.

---

## 4. Step Three: The Scripture Detector — Deciding What Was Quoted

This is the biggest, most layered part of the whole system. Its job: given the words spoken so far, figure out — if possible — exactly which Bible book, chapter, and verse is being referenced.

### 4.1 It doesn't work on one chunk alone — it works on a short memory window

If the preacher says *"the one who went on a journey"* in one 4-second chunk and *"and left his servants in charge"* in the next, neither chunk alone is enough to recognize the Talents parable — you need both together. So the Detector doesn't look at each chunk in total isolation. Instead, it keeps a small rolling memory.

Right now, that memory is set to hold the **last 2 chunks** (`SCANNER_CHUNK_WINDOW_SIZE=2`), joined together into one piece of text, and it slides forward like this:

```
chunk 1 arrives  → looks at: [chunk 1]
chunk 2 arrives  → looks at: [chunk 1, chunk 2]
chunk 3 arrives  → looks at: [chunk 2, chunk 3]     (chunk 1 has now rolled off)
chunk 4 arrives  → looks at: [chunk 3, chunk 4]     (chunk 2 has now rolled off)
```

This is a genuine, honest trade-off. A window of only 2 chunks means the Detector doesn't have to re-read the whole sermon every time (fast, cheap), but it also means anything said more than 2 chunks ago is completely gone from its short-term memory — it can't "look back" further than that on its own. (There is a second, alternate memory mode built into the code that instead keeps a rolling list of the last 30 individual *words* rather than the last 2 whole *chunks* — but the chunk-based version is the one currently switched on.)

**An important honest note on a real bug found this session:** whenever the Detector actually finds and announces a verse, it wipes this short-term memory almost completely, keeping only a small 4-word "tail" for continuity — except that tail-keeping step turned out to be broken: the very next chunk that arrives immediately overwrites it before it's ever used. So in practice, right after any announced verse, the memory starts over from nothing. This was discovered by reading the actual code carefully and confirmed by watching real logs, not guessed at.

### 4.2 The layers — cheapest and most certain checks go first

Once the Detector has its current window of text, it runs that text through a series of checks, called **layers**, from cheapest to most expensive. As soon as one layer is confident enough, the system doesn't bother running the more expensive ones after it (with one exception described below).

- **Layer 0 — Anchor phrases.** A small hard-coded list of exact phrasings that are matched directly, no fuzziness at all. Fastest possible check.
- **Layer 1 — Gazetteer (exact).** Looks for an actual Bible book name typed or spoken plainly, using pattern matching (like a very smart "find and replace"), e.g. spotting "Mateo 25:14" directly in the text.
- **Layer 1b — Gazetteer (semantic).** A smarter version of Layer 1 that can recognize a book name even with typos or slightly different spelling, by comparing *meaning* rather than exact letters. This uses the embedding model (explained next).
- **Layer 3 — Content-vector search.** This is the layer that handles **paraphrasing** — when the preacher describes a verse in their own words instead of quoting it. Explained fully in section 4.3 below, since it's the most interesting one.
- **Layer 4 — Quote-boundary detection.** Looks for the shape of a direct quotation (where it starts and ends) inside the text.
- **Layer 6 — Direct fuzzy match.** A last, cheap safety net that compares the text almost letter-by-letter against the database, catching near-exact quotes that slipped past everything else.

(Two more layers — 2 and 5 — exist in the code but are currently switched off; they're commented out rather than deleted, so they can be turned back on later without rewriting them.)

If more than one layer finds something, the results get combined by a step called **fusing** — basically: agree with the layer that found the strongest, most specific evidence, and don't show the audience more than one verse guess per detection pass.

### 4.3 The heart of paraphrase-detection: embeddings and FAISS

Here's the problem Layer 3 exists to solve: a preacher almost never quotes a verse word-for-word. They say things like *"there was a man who went traveling and put his workers in charge of his money"* instead of reading Matthew 25:14 aloud exactly. A simple text search (like Ctrl+F) would never match that to the real verse, because barely any of the same words are used.

The fix is an idea called an **embedding**. Imagine you could take *any* sentence — in any wording — and turn it into a list of, say, 768 numbers, such that sentences with **similar meaning** end up with **similar numbers**, even if they don't share a single word. That list of numbers is called a vector, and the tool that creates it is called an **embedding model**. Once every verse in the whole Bible has been turned into its own vector *in advance* and stored, a new spoken sentence just needs to be turned into a vector too, and then the system asks: "which stored verse-vector is closest to this one?" That's a similarity search, and it doesn't care about exact wording at all — only meaning.

The tool used to do that closest-match search fast, even across tens of thousands of verses, is called **FAISS** (Facebook AI Similarity Search) — a library built specifically to search huge collections of vectors quickly.

The embedding model doing the "turn a sentence into meaningful numbers" job here is called **ABENA** (`Ghana-NLP/abena-base-asante-twi-uncased`) — a Twi-language model with roughly 110 million parameters. There's a subtlety worth knowing: ABENA's *original* training only taught it to fill in blanked-out words in a sentence (a common way to pre-train these models). That kind of training does **not** automatically produce good "how similar are these two sentences" numbers — in fact, tested as-is, almost any two unrelated sentences come out looking about 87% similar to it, which is close to useless for search. So this project **fine-tuned** ABENA further, specifically to fix that, using a training method that repeatedly shows it pairs of sentences that *should* be considered similar (like a rough spoken paraphrase and its matching real verse) and pairs that *shouldn't*, until it learns to spread genuinely different sentences apart in its numbers. After that extra training, tested search accuracy on its own held-out test sentences reached about **95%** getting the exact right verse ranked first.

### 4.4 Two ways to decide something is worth showing

Every layer reports a **confidence** score between 0 and 1 (think of it as "how sure am I," where 1.0 would be certain). Two settings decide what happens next:

- **`SCANNER_EMIT_THRESHOLD = 0.45`** — the bare minimum confidence needed for *anything* to ever be shown to the audience at all. Below this, a guess is considered too weak to bother with.
- **`LLM_DIRECT_THRESHOLD = 0.80`** — the confidence needed to trust the fast layers completely on their own, with no second opinion needed.

So there are really three possible outcomes for a given detection pass:

1. **Confidence ≥ 0.80** → show it immediately. No need to ask anyone else.
2. **Confidence between 0.45 and 0.80** (or nothing found at all) → this is genuinely unsure territory, so the system asks a large language model (an "LLM," explained next) for a second opinion.
3. **Confidence below 0.45, and the LLM also has nothing to add** → nothing gets shown. Silence is better than a bad guess... most of the time (see the honest exception in section 4.6).

### 4.5 The second opinion: bringing in a large language model

A large language model (**LLM**) — the same category of technology behind tools like ChatGPT or Gemini — is much slower and more expensive to run than the layers above, but it can use real understanding of context and meaning in a way the faster layers can't. This project supports **three different ways** of using an LLM as that second opinion, chosen by one setting (`LLM_MODE`). Right now, the active mode is **`realtime`**.

**The mode that's actually running right now — `realtime`:** this opens **one single, long-lived connection** (a WebSocket, same idea as the one to the browser) to OpenAI's *Realtime API*, using the model `gpt-realtime-2.1`, and keeps that same connection open for the entire session (the whole sermon). Because the connection stays open, the model effectively "remembers" everything it's been told so far in that conversation, without the program needing to resend the whole history every time.

Here's the clever part: since the connection already remembers everything, the program only needs to send the **new** words each time — not the whole growing buffer. It figures out what's "new" by comparing the previous window of text it sent against the current one and finding where they stop overlapping (like sliding two strips of paper together and finding where the printed words start matching up). Only that non-overlapping tail — the actual new speech — gets sent as the next message.

The model is given a standing instruction (paraphrased): *"You're hearing an imperfect transcript of a live Twi sermon. If the accumulated speech clearly names or paraphrases a specific verse, reply with just the reference, like `Matthew 25:14`. If nothing is identifiable yet, reply with exactly `NONE`. Never explain."* Getting exactly `NONE` back means "I don't see a citation here" — and *usually* that means nothing gets shown. (There's one exception, explained honestly below.)

A real, useful side-effect of the connection staying open the whole sermon: even though the *fast layers'* short-term memory keeps getting wiped (section 4.1), the *LLM's own memory doesn't* — it's a separate, independent memory living on OpenAI's servers for that conversation. In a real recorded test, this let the system correctly track a preacher moving verse by verse through the Talents parable (25:16, then 25:18, then 25:15) even though the fast layers' own local memory had been wiped clean after each one.

The connection does eventually get closed and reopened after 40 turns (`REALTIME_RESET_TURNS=40`), mostly to keep the conversation from growing forever and to bound cost — at that point the "memory" genuinely does restart from nothing.

**The two other modes that exist but aren't currently active:**

- **`rerank` mode** — instead of one long conversation, this makes one fresh request each time, but *shows the model the fast layers' own top candidate guesses* alongside the text, and asks it to either agree with one of them or suggest its own answer instead. It keeps its own separate, smaller memory: the last 12 decided turns (so it remembers *what was decided*, not just what was said), plus a small 2-chunk sliding window of raw recent text (mirroring the same "last 2 chunks" idea the fast layers use). This mode was worked on heavily earlier in this project and has several real bug fixes baked into it (see section 4.7).
- **`detect` mode** — the simplest and cheapest: one fresh, memory-less request per chunk, no context carried over at all, and a strict rule that rejects any answer that doesn't share enough actual words with the real verse text (an anti-hallucination safety net).

### 4.6 An honest quirk worth knowing about

There's a real behavior in the current setup that's worth calling out plainly: if the LLM replies `NONE`, but the *fast layers* still found something that happens to clear the 0.45 minimum bar on its own, that fast-layer guess gets shown anyway — the LLM saying "I don't see anything here" does **not** stop a moderately-confident-but-possibly-wrong fast-layer guess from reaching the screen. This was caught directly in a real test log: the LLM said `NONE`, but a 45.2%-confidence fast-layer guess (a wrong one, as it turned out) got broadcast regardless.

### 4.7 Real bugs found and fixed in the LLM stage this project

Worth recording honestly, since these were genuine mistakes caught and corrected, not hypothetical risks:

- **Fake certainty.** Early on, any verse the LLM suggested *on its own* (not picked from the fast layers' candidates) was shown with 100% confidence, no matter how shaky the guess actually was. Fixed: it now gets a fixed, honest, middling confidence (0.55) instead — "worth showing," not "treated as fact."
- **Digit confusion.** The code used to check whether the LLM's reply *started with* a digit to decide "did it just pick candidate #1?" — but plenty of real Bible book names also start with a digit (1 Samuel, 2 Kings, 1 Corinthians, and more — over a quarter of the whole Bible's books). So a correct answer like "1 Samuel 20:20" was sometimes wrongly read as "the LLM picked candidate number 1," silently swapping in the wrong verse. Fixed: now it only counts as "picked a numbered candidate" if the *entire* first line is just that number, nothing else.
- **One-way translation.** The system's book-name lookup table only ever translated *English* names ("Matthew") into the Twi names used in the database ("Mateo"). But the LLM, listening to an all-Twi sermon, very often answers in Twi already — and a Twi name being looked up in an English-only table simply failed, silently, every time. Fixed: every real Twi book name from the database was added to the same lookup table too, so either language now resolves correctly.
- **Special Twi letters breaking word-matching.** The pattern used to pull a book name out of the LLM's reply only recognized plain English letters (A–Z). Twi spelling uses two extra letters, **ɛ** and **ɔ**, that don't exist in English — so a real, correct answer like "Mmebusɛm 10:19" (Proverbs) would get chopped at the ɛ, leaving a meaningless single leftover letter that could never be found in the lookup table. That silently threw away a good answer and quietly replaced it with a weaker fallback guess instead — caught directly by comparing a real log line against the actual regex pattern. Fixed by teaching the pattern to recognize ɛ/ɔ (and their capital forms) as ordinary letters too.

---

## 5. Step Four: Getting the Result Onto the Screen

Once the Detector settles on a winning verse (from whichever layer or LLM mode produced it), a small package of information is built: which book, chapter, and verse; how confident the system is; the exact Twi Bible text of that verse; and — importantly — a trace of **exactly which words, in which original chunk, the guess came from** (so the interface can highlight the precise source text, not just show the answer with no explanation).

That package is dropped into the **`scripture-hits`** Kafka bin, and immediately pushed out over the live WebSocket connection to two places at once:

1. The **Operator Dashboard** — where a real person sees the suggested verse and decides whether to actually push it out further.
2. The **Audience Display Screens** — once the operator approves it, this is what the congregation actually sees on the projector/TV.

The operator is always kept in the loop on purpose — the system suggests, it doesn't publish automatically. A person makes the final call.

---

## 6. A Worked Example, Start to Finish

To make all of the above concrete, here's a real example traced end to end, exactly as it happened in a real test run:

1. **Spoken (garbled by ASR):** `"tmmbura a wɔkɔeɛ noɔdi ɛkan yɛ maane num"`
2. This becomes ASR chunk #5, dropped into the `twi-transcription` Kafka topic.
3. The Consumer picks it up, forwards it live to the operator's transcript view, and hands it to the Detector's memory.
4. The Detector's 2-chunk window now holds this chunk plus the one right before it. The fast layers run — Layer 3 (content-vector / embedding search) finds a best guess of "Luka 24:28" at only **26.4%** confidence. Too weak to trust alone (below the 0.80 direct-trust bar), but above the 0.45 emit floor, so it's kept as a backup option.
5. Because confidence wasn't high enough to trust directly, the system consults the LLM (in `realtime` mode). Only the truly new words are sent to the already-open conversation.
6. The LLM, having heard the sermon's context so far, replies: **`Matthew 25:16`**.
7. That reference gets looked up in the real Twi Bible database and resolves to **Mateo 25:16**, with the actual Twi verse text attached. Its confidence is no longer a flat guess — it's computed by checking how much that real verse text actually overlaps with what was heard (very high overlap here, since this was close to a direct paraphrase), landing at a high score close to the old fixed 90% (see section 7 for how this scoring works and why it changed).
8. This is broadcast to the operator's screen. Total time from the chunk arriving to the verse appearing: under 3 seconds in this real run.
9. The operator sees "Mateo 25:16" suggested, checks it looks right, and pushes it to the audience display.

And it was right — that really is the correct verse for that part of the Talents parable, confirmed by cross-checking the actual sermon content this test was built around.

---

## 7. Known Rough Edges (Being Honest)

A good explanation should also say clearly what *isn't* perfect yet, since all of the following are real, confirmed issues, not guesses:

- **The 2-chunk memory can lose context under lag.** If a detection pass takes longer than it takes 2 more chunks to arrive, older words can roll out of the window before they were ever actually looked at by a finished detection pass.
- **The "keep a little context after a hit" feature doesn't actually work.** It's supposed to keep 4 words of continuity after announcing a verse, but the very next chunk immediately overwrites that memory before it's used — confirmed directly in the code and in real logs.
- **A confident "NONE" from the LLM can still be overridden** by a moderately-confident (and possibly wrong) fast-layer guess, if that guess happens to clear the 0.45 emit floor on its own.
- **The fine-tuned embedding model isn't uniformly better.** It clearly helps on the exact kind of text it was trained on, but testing found it can actually do *worse* than the plain, non-fine-tuned version on heavily garbled ASR output — the single biggest cause of wrong verse guesses overall is noisy transcription, not weaknesses in the embedding model or the detection layers.
- **The "fake certainty" bug — now fixed in both LLM modes.** Section 4.7 describes fixing self-named answers showing a dishonest 100% confidence in `rerank` mode. The `realtime` mode — the one actually switched on right now — had the exact same shape of problem: every self-named answer was unconditionally stamped with a flat 90% confidence, whether the answer was obviously solid or a shaky guess. This has now been fixed too: confidence is computed from `_lexical_support` — how much the guessed verse's *real* Twi text actually overlaps with what was heard. A near-verbatim quote (support ≈ 1.0) still scores close to the old 90%; a loose, low-overlap guess now honestly scores much lower (as low as 0.5) instead of always claiming near-certainty. Checked directly against real examples: a near-verbatim quote scored 0.90, a loose paraphrase scored 0.73, and unrelated garbled text scored 0.64 — all using the exact same guessed reference, so the *only* thing changing the score is how well-supported the guess actually is.
  - This is a genuinely new, less-tested behaviour, so it's built to be reversible with a single setting: `REALTIME_DYNAMIC_CONFIDENCE=false` in `.env` restores the old flat-0.9 behaviour exactly, with no code changes needed, if the dynamic version turns out to cause problems in practice. It currently defaults to `true` (the new behaviour is live).

None of these are hidden — they're written here on purpose, because understanding a system honestly, warts and all, is more useful than a description that only shows the parts that work.

---

## 8. Quick Glossary

| Term | Plain-English meaning |
|---|---|
| ASR | Automatic Speech Recognition — turning spoken audio into written text |
| Chunk | One small slice of transcribed text (here, about 4 seconds of speech) |
| Adapter | A small, extra piece added to a big shared model to specialize it for one language |
| Fine-tuning | Training a model a bit more, on top of what it already knows, for a specific job |
| VAD | Voice Activity Detection — deciding whether a bit of audio actually contains speech |
| Kafka | A fast message-passing system used to move small pieces of data between parts of the program |
| WebSocket | A connection that stays open continuously, instead of reconnecting for every message |
| Embedding | A list of numbers representing a sentence's *meaning*, so similar meanings end up as similar numbers |
| FAISS | A tool for quickly finding the closest-matching stored vectors out of a huge collection |
| Confidence | A 0–1 score representing how sure a layer or model is about its own guess |
| LLM | Large Language Model — an AI model (like the ones behind ChatGPT) capable of reasoning over language |
| Session | One continuous sermon/stream, tracked separately from any other sermon happening at another time |
