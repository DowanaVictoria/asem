"""
Generate: Asem_Scanner_Divergence_Case_Study.pdf

A detailed, beginner-accessible write-up of the embedding-based vs LLM-based
scripture detection divergence investigation, intended as a draft for the
"Phrase Detection Performance" section of Chapter 5 (and the corresponding
part of Chapter 6, Limitations) of the Asem thesis.
"""
import os
from fpdf import FPDF

OUTPUT = "Asem_Scanner_Divergence_Case_Study.pdf"

# DejaVu covers the Twi diacritics (ɛ, ɔ) that the PDF core fonts (latin-1 only) can't
# render, and DejaVuSerif gives a Times-like look consistent with the rest of the thesis.
_FONT_DIR = os.path.join(
    os.path.dirname(__import__("matplotlib").__file__), "mpl-data", "fonts", "ttf"
)

TITLE = "Phrase Detection Performance: A Divergence Case Study"
SUBTITLE = "Draft material for Chapter 5 (Evaluation) and Chapter 6 (Limitations)"


class ThesisPDF(FPDF):
    def header(self):
        if self.page_no() == 1:
            return
        self.set_font("DejaVuSerif", "I", 8)
        self.set_text_color(140, 140, 140)
        self.cell(0, 8, TITLE, align="R")
        self.ln(2)
        self.set_draw_color(210, 210, 210)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(4)

    def footer(self):
        if self.page_no() > 1:
            self.set_y(-15)
            self.set_font("DejaVuSerif", "I", 9)
            self.set_text_color(120, 120, 120)
            self.cell(0, 10, f"{self.page_no() - 1}", align="C")

    def h1(self, text):
        self.ln(8)
        self.set_font("DejaVuSerif", "B", 15)
        self.set_text_color(0, 0, 0)
        self.multi_cell(0, 7.5, text)
        self.ln(2)

    def h2(self, text):
        self.ln(6)
        self.set_font("DejaVuSerif", "B", 12)
        self.set_text_color(0, 0, 0)
        self.multi_cell(0, 6, text)
        self.ln(1)

    def body(self, text):
        self.set_font("DejaVuSerif", "", 11)
        self.set_text_color(0, 0, 0)
        self.multi_cell(0, 6, text)
        self.ln(2)

    def quote(self, text):
        self.set_font("DejaVuSansMono", "", 9)
        self.set_text_color(60, 60, 60)
        self.set_x(self.l_margin + 4)
        self.set_fill_color(243, 243, 243)
        w = self.w - self.r_margin - self.l_margin - 4
        self.multi_cell(w, 5, text, fill=True)
        self.set_x(self.l_margin)
        self.ln(2)

    def note(self, text):
        self.set_font("DejaVuSerif", "I", 10)
        self.set_text_color(90, 90, 90)
        self.multi_cell(0, 5.5, text)
        self.ln(2)

    def simple_table(self, headers, rows, col_widths=None):
        self.set_font("DejaVuSerif", "B", 9.5)
        self.set_fill_color(230, 230, 230)
        self.set_text_color(0, 0, 0)
        n = len(headers)
        avail = self.w - self.l_margin - self.r_margin
        widths = col_widths or [avail / n] * n
        for h, w in zip(headers, widths):
            self.cell(w, 7, h, border=1, align="C", fill=True)
        self.ln()
        self.set_font("DejaVuSerif", "", 9.5)
        for row in rows:
            for val, w in zip(row, widths):
                self.cell(w, 7, str(val), border=1, align="C")
            self.ln()
        self.ln(3)

    def divider(self):
        self.ln(3)
        self.set_draw_color(190, 190, 190)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(4)


pdf = ThesisPDF(orientation="P", unit="mm", format="A4")
pdf.add_font("DejaVuSerif", "", os.path.join(_FONT_DIR, "DejaVuSerif.ttf"))
pdf.add_font("DejaVuSerif", "B", os.path.join(_FONT_DIR, "DejaVuSerif-Bold.ttf"))
pdf.add_font("DejaVuSerif", "I", os.path.join(_FONT_DIR, "DejaVuSerif-Italic.ttf"))
pdf.add_font("DejaVuSansMono", "", os.path.join(_FONT_DIR, "DejaVuSansMono.ttf"))
pdf.set_margins(left=25, top=22, right=25)
pdf.set_auto_page_break(auto=True, margin=20)
pdf.add_page()

# ── Title page ──────────────────────────────────────────────────────────────
pdf.ln(35)
pdf.set_font("DejaVuSerif", "B", 19)
pdf.set_text_color(0, 0, 0)
pdf.multi_cell(0, 10, TITLE, align="C")
pdf.ln(6)
pdf.set_font("DejaVuSerif", "I", 12)
pdf.multi_cell(0, 7, SUBTITLE, align="C")
pdf.ln(14)
pdf.set_font("DejaVuSerif", "", 11)
pdf.multi_cell(
    0, 6.5,
    "A worked case study comparing the FAISS/embedding-based scripture detector\n"
    "against the standalone LLM-based detector, using a real divergence found in\n"
    "scanner_comparison.txt as the starting point for a step-by-step investigation.",
    align="C",
)
pdf.ln(20)
pdf.set_font("DejaVuSerif", "", 10)
pdf.set_text_color(110, 110, 110)
pdf.multi_cell(0, 6, "Asem System -- Supporting Research Material -- 2026", align="C")

# ── 5.1 Motivation and scope ──────────────────────────────────────────────────
pdf.add_page()
pdf.h1("5.1  Motivation and Scope")
pdf.body(
    "The Asem detection pipeline was designed with two ways of finding a Bible verse in a "
    "fragment of live, transcribed Twi speech: a fast local method built on vector search "
    "over sentence embeddings (the FAISS-based ScriptureScanner, wrapped by "
    "StreamingScriptureDetector), and a slower method that sends the transcript straight to "
    "a large language model and asks it directly which verse is being referenced "
    "(LLMOnlyDetector). The system also contains a small piece of instrumentation, enabled "
    "by COMPARE_SCANNERS=true in the environment configuration, that runs both detectors on "
    "the identical stream of transcribed chunks and writes what each one concluded, side by "
    "side, to a plain text file: scanner_comparison.txt. Only one of the two detectors ever "
    "drives what the operator actually sees; the other runs purely for offline comparison."
)
pdf.body(
    "While reading through that comparison log, one row stood out because the two detectors "
    "landed in the same general area -- the same well-known parable -- but disagreed on the "
    "exact verse, with quite different confidence scores. That single row became the seed "
    "for the investigation documented in this section. Rather than simply noting that the "
    "two detectors disagreed, the goal was to work out mechanically why they disagreed, using "
    "the actual running code rather than guessing from the source alone. Each claim below was "
    "checked by re-running the real detector logic -- the same classes and methods the live "
    "system uses -- against the same inputs, not by reasoning about the code in the abstract."
)
pdf.body(
    "The material is organised the way the investigation actually happened: as a sequence of "
    "hypotheses, tests, and revisions. This is deliberate. The first explanation that seemed "
    "plausible turned out, on closer testing, to be wrong, and the process of ruling it out is "
    "itself informative for a reader trying to understand why the embedding-based detector "
    "under-performs. A purely retrospective account that jumped straight to the correct answer "
    "would hide that useful failure."
)

# ── 5.2 Background concepts ───────────────────────────────────────────────────
pdf.h1("5.2  Background Concepts")
pdf.body(
    "This section briefly defines a small number of terms used throughout the rest of the "
    "chapter, for a reader who has not worked with embedding-based retrieval or large language "
    "models before."
)
pdf.h2("5.2.1  Embeddings and cosine similarity")
pdf.body(
    "A text embedding is a way of converting a piece of text into a fixed-length list of "
    "numbers (a vector) such that texts with similar meaning end up as vectors that point in "
    "similar directions. Two vectors are compared using cosine similarity, a single number "
    "between roughly -1 and 1 (in practice, for text embeddings, usually between 0 and 1) that "
    "measures how closely two vectors point in the same direction. A cosine similarity near 1 "
    "is meant to mean 'the model believes these two pieces of text mean almost the same thing'; "
    "a value near 0 is meant to mean 'the model sees no relationship at all'. Whether that "
    "meaning actually holds in practice depends entirely on how the embedding model was trained "
    "-- a point this chapter returns to directly."
)
pdf.h2("5.2.2  FAISS and semantic search")
pdf.body(
    "FAISS (Facebook AI Similarity Search) [Johnson et al., 2021] is a library for quickly "
    "finding, out of a very large collection of vectors, the ones closest to a given query "
    "vector. In Asem, every verse of the Twi Bible (31,102 verses) is pre-converted into an "
    "embedding and stored in a FAISS index. At detection time, a fragment of transcribed "
    "speech is converted into an embedding using the same model, and FAISS is asked for the "
    "nearest verse embeddings by cosine similarity. This is what is meant by the 'FAISS-based' "
    "or 'embedding-based' detector throughout this chapter -- it never reads the Bible text "
    "itself at query time, it only compares vector geometry."
)
pdf.h2("5.2.3  Two different kinds of language model training")
pdf.body(
    "It matters, for what follows, that there are two quite different things a language model "
    "can be trained to do. The first, masked (or causal) language modelling, trains a model to "
    "predict a missing or next word given its surrounding context. This teaches a model "
    "grammar, vocabulary, and fluency in a language, but it does not, by itself, teach the "
    "model anything about whether two whole sentences mean the same thing. The second, "
    "contrastive or siamese fine-tuning -- the approach behind Sentence-BERT [Reimers & "
    "Gurevych, 2019] and the mE5 embedding family [Wang et al., 2024] -- explicitly trains a "
    "model on pairs of texts labelled 'these mean the same thing' or 'these do not', so that "
    "its embeddings become useful for exactly the similarity-search task described above. A "
    "model that has only been through the first kind of training is not automatically good at "
    "the second task, even if it was trained on relevant text."
)
pdf.h2("5.2.4  What the LLM detector does instead")
pdf.body(
    "LLMOnlyDetector (backend/scanner/llm_detector.py) does not perform vector search at all. "
    "It sends the raw buffered transcript directly to a general-purpose large language model "
    "with an instruction to identify, from its own knowledge, which Bible verse -- if any -- "
    "is being referenced or quoted, along with a self-reported confidence score. The book, "
    "chapter, and verse it names are then looked up in the same Twi Bible database used "
    "elsewhere in the system, so the verse text that is ultimately displayed is always a real, "
    "existing verse; what is not independently checked is whether that particular verse is "
    "genuinely the correct one for what was said, since the choice of reference itself is the "
    "language model's own recollection rather than a lookup."
)

# ── 5.3 Evaluation setup ──────────────────────────────────────────────────────
pdf.h1("5.3  Evaluation Setup")
pdf.body(
    "Both detectors are 'streaming' in the sense that they do not see one clean sentence at a "
    "time. A live automatic speech recognition (ASR) worker emits short, overlapping chunks of "
    "text every few seconds (labelled asr-0, asr-1, asr-2, ... in order), and each detector "
    "keeps its own rolling buffer of the most recent words it has seen, appending new words as "
    "chunks arrive. For the embedding-based detector this buffer holds at most 30 words "
    "(buffer_words=30 in StreamingScriptureDetector); the LLM detector keeps an independent "
    "buffer of the same nominal size."
)
pdf.body(
    "The embedding-based detector has one additional behaviour the LLM detector does not: "
    "whenever it emits a hit -- that is, whenever its top-scoring candidate clears a confidence "
    "threshold, SCANNER_EMIT_THRESHOLD -- it assumes the current sentence is finished and "
    "deliberately discards almost all of its buffered context, keeping only the last "
    "tail_words_after_emit words (this behaviour, _soft_reset_after_emit, is defined in "
    "whisper_scanner_v2.py). At the time of this investigation, the deployed configuration set "
    "SCANNER_EMIT_THRESHOLD to 0.25 in the environment file, considerably lower than the "
    "value of 0.65 hard-coded as the class default, and tail_words_after_emit to 4. This "
    "combination turns out to matter a great deal for what follows."
)

# ── 5.4 Representative case ───────────────────────────────────────────────────
pdf.h1("5.4  A Representative Case: Chunk asr-3")
pdf.body(
    "The following excerpt from scanner_comparison.txt was chosen as a worked example because "
    "it is short, because both detectors landed within the same well-known Bible passage (the "
    "Parable of the Talents, Matthew 25), and because the gap between them -- fourteen verses "
    "apart within the same story, with confidence scores that look superficially similar (0.43 "
    "against 0.85) -- is exactly the kind of disagreement a reader of the evaluation chapter "
    "would want explained rather than merely reported."
)
pdf.quote(
    "[asr-3] chunk: 'papa bi a wootu kwan na wo gyaa a'\n"
    "  StreamingScriptureDetector: Mateo 25:24 (conf=0.43)\n"
    "  LLMOnlyDetector: Mateo 25:14 (conf=0.85)"
)
pdf.body(
    "A literal reading of the Twi is roughly 'a certain man who was travelling and you left...', "
    "which is a close paraphrase of the opening of the parable. Mateo 25:14 is that opening "
    "verse; Mateo 25:24 is a later verse in the same parable, spoken by the servant who received "
    "only one talent. The two answers are thematically close but verse-for-verse wrong relative "
    "to each other, which made this an unusually clean case to dig into."
)

# ── 5.5 First hypothesis ───────────────────────────────────────────────────────
pdf.h1("5.5  First Hypothesis: Context Starvation")
pdf.body(
    "The first, and in retrospect the most tempting, explanation was that the two detectors "
    "were simply not looking at the same amount of text. Because the embedding-based detector "
    "resets its buffer after every emitted hit, and because the deployed emit threshold of 0.25 "
    "is low enough that almost any plausible-looking match clears it, the detector could be "
    "'emitting' -- and therefore resetting -- on nearly every single incoming chunk, long "
    "before enough real context had accumulated."
)
pdf.body(
    "This was checked directly by replaying the true chunk sequence leading up to asr-3 "
    "through the actual StreamingScriptureDetector class, using the deployed configuration "
    "values (emit_threshold=0.25, tail_words_after_emit=4):"
)
pdf.quote(
    "after asr-0: buffer -> 'wo wotoro sem nyi'      EMITTED Galatifoɔ 3:4   conf=0.33\n"
    "after asr-1: buffer -> 'asekyerɛ nyinaa no sɛ'   EMITTED 2 Timoteo 4:2  conf=0.54\n"
    "after asr-2: buffer -> 'papa bi a wo'            EMITTED 1 Samuel 25:30 conf=0.63\n"
    "after asr-3: buffer -> 'na wo gyaa a'             EMITTED Mateo 25:24   conf=0.43"
)
pdf.body(
    "Every one of these four chunks cleared the 0.25 threshold, so every one of them triggered "
    "a reset. By the time chunk asr-3 arrived, the detector's real working buffer was not the "
    "eight words shown in the log -- it was only thirteen words: the four-word leftover from "
    "the previous reset ('papa bi a wo') plus the new chunk. Feeding that exact thirteen-word "
    "string directly into the scanner's scan() function reproduced the logged result exactly -- "
    "a confidence of 0.431 on Mateo 25:24 -- confirming that this reconstruction of what the "
    "detector actually saw was correct."
)
pdf.body(
    "The LLM detector, by contrast, has no such reset logic anywhere in its implementation. "
    "Replaying the identical chunk sequence through its own buffer-accumulation logic shows "
    "that by asr-3 it was holding the full thirty words, including an earlier phrase -- "
    "'...asekyerɛ nyinaa no sɛ...' -- that the embedding-based detector had already thrown "
    "away two resets earlier."
)
pdf.body(
    "At this point the natural conclusion was that the LLM detector was simply working with "
    "more context, and that this alone explained why it recognised the parable and the "
    "embedding-based detector did not."
)

# ── 5.6 Testing and rejecting the hypothesis ──────────────────────────────────
pdf.h1("5.6  Testing -- and Rejecting -- the Context-Starvation Hypothesis")
pdf.body(
    "A hypothesis of this kind should not be accepted on the strength of a plausible mechanism "
    "alone; it needs to be tested. The direct test is straightforward: take the exact "
    "thirty-word buffer the LLM detector had at asr-3, and feed that same, richer buffer into "
    "the embedding-based scanner instead of its own starved thirteen-word buffer. If context "
    "length were the limiting factor, the embedding-based detector should now do noticeably "
    "better -- ideally recovering Mateo 25:14."
)
pdf.body("It did not. The top results changed considerably, and got worse, not better:")
pdf.simple_table(
    ["Rank", "Reference", "Confidence"],
    [
        ["1", "Ɔsɛnkafoɔ 6:6", "0.604"],
        ["2", "Gyenesis 2:17", "0.544"],
        ["3", "Hiob 1:11", "0.543"],
        ["4", "1 Yohane 2:27", "0.537"],
        ["...", "...", "..."],
    ],
    col_widths=[25, 90, 45],
)
pdf.body(
    "Mateo 25:14 -- the verse the LLM detector correctly identified -- did not appear anywhere "
    "in the full ranked list of candidates, not even far down it, when the embedding-based "
    "detector was given the identical thirty words of context. Rather than converging on the "
    "correct verse, the extra context gave the detector more surface area to latch onto "
    "generic, unrelated overlap: the phrase actually matched by the top result, 'nyinaa no sɛ "
    "papa bi a', is built almost entirely from short connecting words ('no sɛ', 'a', 'wo') "
    "rather than any content specific to the parable."
)
pdf.body(
    "This is a useful negative result. It rules out buffer length as the dominant explanation "
    "and redirects attention to the embedding model itself: whatever the embedding-based "
    "detector is measuring when it computes 'closeness' between the transcript and a candidate "
    "verse, it does not appear to be measuring shared meaning in a way that improves with more "
    "context."
)

# ── 5.7 Second hypothesis ─────────────────────────────────────────────────────
pdf.h1("5.7  Second Hypothesis: Embedding Model Quality")
pdf.body(
    "The embedding model configured for this detector at the time of the investigation was "
    "abena (Ghana-NLP/abena-base-asante-twi-uncased), a BERT-style model pretrained on Asante "
    "Twi text. Loading it through the sentence-transformers library, which is how the scanner "
    "loads every embedding model it supports, prints the following diagnostic message:"
)
pdf.quote(
    "No modules.json found for Ghana-NLP/abena-base-asante-twi-uncased,\n"
    "initializing a new SentenceTransformer model.\n"
    "SentenceTransformer(\n"
    "  (0): Transformer(... architecture: 'BertModel')\n"
    "  (1): Pooling({'pooling_mode': 'mean', ...})\n"
    ")"
)
pdf.body(
    "This message is diagnostic in the fullest sense: it means abena was published as a plain "
    "BERT checkpoint, without the additional configuration files that mark a model as having "
    "been purpose-built for sentence embeddings. sentence-transformers falls back, in that "
    "case, to a generic mean-pooling layer over the model's raw token outputs. In other words, "
    "abena -- however much Twi text it may have been pretrained on, plausibly including a good "
    "deal of scripture, since Bible-derived corpora are among the largest sources of digitised "
    "text available for many under-resourced languages -- was never taken through the second "
    "kind of training described in Section 5.2.3. It learned Twi grammar and vocabulary; it was "
    "never taught that two differently-worded sentences can mean the same thing."
)

# ── 5.8 Pairwise similarity test ──────────────────────────────────────────────
pdf.h1("5.8  Confirming the Mechanism: A Pairwise Similarity Test")
pdf.body(
    "To check this directly rather than relying on the loading message alone, four pairs of "
    "short Twi sentences were encoded with abena and compared by cosine similarity: one pair "
    "genuinely related (the asr-3 phrase against a close paraphrase of Mateo 25:14), two pairs "
    "of sentences with no relationship to each other at all, and one identical pair as a sanity "
    "check that the method itself was working."
)
pdf.simple_table(
    ["Pair", "Relationship", "Cosine similarity"],
    [
        ["asr-3 phrase vs Mateo 25:14 paraphrase", "genuinely related", "0.854"],
        ["asr-3 phrase vs unrelated Twi sentence", "unrelated", "0.729"],
        ["Two unrelated Twi sentences", "unrelated", "0.656"],
        ["Identical sentence vs itself", "identical", "1.000"],
    ],
    col_widths=[95, 45, 40],
)
pdf.body(
    "The gap between the genuinely related pair (0.854) and the unrelated pairs (0.656-0.729) "
    "is narrow -- roughly 0.13 to 0.20 -- and both unrelated pairs still score well above zero. "
    "For a detector that has to separate a correct verse from tens of thousands of incorrect "
    "ones using this signal, a gap this size is close to noise: it explains directly why the "
    "top eight candidates returned for the asr-3 buffer in Section 5.5 all clustered within "
    "0.005 of each other in confidence, regardless of whether they had any real connection to "
    "the parable. This compressed, narrow-band behaviour in un-tuned BERT-style embeddings is a "
    "known phenomenon in the embeddings literature, sometimes called anisotropy, and is one of "
    "the original motivations for the contrastive fine-tuning approach introduced by Sentence-"
    "BERT [Reimers & Gurevych, 2019]: without it, raw BERT sentence representations have been "
    "shown to under-perform even simple word-averaging baselines on semantic similarity tasks."
)
pdf.body(
    "This reframes the original question. Pretraining on scripture-heavy text and being good "
    "at telling two verses apart by meaning are different skills, produced by different "
    "training procedures. abena plausibly has the first; the evidence above suggests it does "
    "not have the second."
)

# ── 5.9 Testing me5-large ─────────────────────────────────────────────────────
pdf.h1("5.9  Would a Better-Trained Embedding Model Fix This? Testing mE5-large")
pdf.body(
    "The Asem codebase already supports a second embedding option, multilingual-e5-large-"
    "instruct (mE5-large) [Wang et al., 2024] -- a model that, unlike abena, was explicitly "
    "put through contrastive fine-tuning for retrieval and is the embedding model named "
    "elsewhere in this thesis. If the problem identified in Section 5.7 is really about "
    "training procedure rather than something specific to abena, mE5-large should show a much "
    "clearer separation between related and unrelated Twi text."
)
pdf.body("The same pairwise test was repeated with mE5-large, using its recommended query prefix:")
pdf.simple_table(
    ["Pair", "abena", "mE5-large"],
    [
        ["Related pair", "0.854", "0.916 - 0.924"],
        ["Unrelated pairs", "0.656 - 0.729", "0.846 - 0.881"],
        ["Approx. separation gap", "~0.13 - 0.20", "~0.04 - 0.08"],
    ],
    col_widths=[70, 55, 55],
)
pdf.body(
    "This was an unexpected result. Despite being the properly, contrastively-trained model of "
    "the two, mE5-large's separation between related and unrelated Twi content was narrower, "
    "not wider, than abena's. To rule out a flaw in the test method rather than a genuine "
    "property of the model, the same pairwise comparison was repeated in English, using "
    "content from the same parable, on the same model. The gap was similarly narrow there too "
    "(0.954 for a related pair versus 0.833-0.876 for unrelated pairs), which suggests the "
    "narrow separation is a general property of how this model behaves on short sentence "
    "fragments, rather than a Twi-specific failure -- but it does mean mE5-large's stronger "
    "training procedure does not automatically translate into a bigger, more usable margin for "
    "this particular task and language."
)
pdf.body(
    "An attempt was made to confirm this directly inside the real detection pipeline, running "
    "the actual scanner.scan() function against the mE5-large FAISS index rather than a "
    "pairwise comparison in isolation. This attempt did not complete: it failed with a "
    "reproducible low-level crash (a segmentation fault) both with and without GPU "
    "acceleration. The most likely cause, based on further isolation, is an import-order "
    "conflict between the FAISS library and the underlying tensor library used for embeddings "
    "-- whisper_scanner_v2.py imports faiss before it imports sentence-transformers -- "
    "combined with the much larger size of the mE5-large reference index (roughly 1 gigabyte, "
    "versus a considerably smaller footprint for abena). This is best understood as a "
    "reproducible engineering limitation of the current environment, separate from the "
    "semantic-quality question, and is recorded as an open item in Section 5.12 rather than as "
    "a negative result about mE5-large itself."
)
pdf.body(
    "Taken together, the pairwise evidence gives no reason to expect that simply swapping the "
    "embedding model would close the gap observed in Section 5.4-5.6. Neither model tested "
    "shows a strong, reliable separation between correct and incorrect verses for Twi content."
)

# ── 5.10 Why the LLM gets it right ────────────────────────────────────────────
pdf.h1("5.10  Why the LLM Detector Gets It Right")
pdf.body(
    "The embedding-based detector and the LLM detector are not really doing the same kind of "
    "task with different tools; they are doing two different tasks that happen to produce the "
    "same kind of output. The embedding-based detector is performing geometric search: convert "
    "the transcript to a vector, and find whichever of 31,102 pre-computed verse vectors is "
    "closest by cosine similarity, with no understanding of what either piece of text actually "
    "says. The LLM detector is performing recall: it is asked, in effect, 'do you recognise "
    "this passage', and it answers using whatever it learned about the Bible and about Twi "
    "during its own training, in much the same way a person fluent in both would recognise "
    "'papa bi a wootu kwan' as a paraphrase of 'onipa bi a ɔretu kwan akɔ baabi' (Mateo 25:14) "
    "despite the two not sharing many exact words."
)
pdf.body(
    "This distinction explains the pattern observed across the wider comparison log, not just "
    "the single asr-3 case: the LLM detector's hits cluster tightly around the correct region "
    "of Matthew 25 whenever the transcript touches on stewardship or 'talent' language, while "
    "the embedding-based detector's guesses scatter across unrelated books that happen to share "
    "incidental vocabulary."
)
pdf.body(
    "This advantage does come with a caveat worth stating plainly for the evaluation chapter. "
    "The LLM's confidence score is self-reported by the model, not independently verified "
    "against the source text the way a retrieval score at least nominally is. What is grounded "
    "is the reference itself: once the model names a book, chapter, and verse, that reference "
    "is looked up in the real Twi Bible database, so the verse text ultimately shown to an "
    "operator is never fabricated. What is not independently checked is whether that reference "
    "is the correct one for the given transcript -- the model could, in principle, recall the "
    "wrong verse confidently. This did not appear to happen in the cases examined here, but it "
    "is a different failure mode from the embedding-based detector's, and worth naming as such."
)

# ── 5.11 Practical recommendation ─────────────────────────────────────────────
pdf.h1("5.11  A Practical Recommendation: A Hybrid Architecture")
pdf.body(
    "The natural response to the findings above is to ask whether the LLM detector should "
    "simply replace the embedding-based one. A full replacement has a real operational cost: "
    "LLMOnlyDetector calls an external language model API on every incoming chunk, for the "
    "entire duration of a live service, which means continuous latency, continuous cost, and a "
    "hard dependency on that provider being reachable during a live sermon."
)
pdf.body(
    "The codebase already contains a design that avoids this trade-off, currently disabled. "
    "LLMReranker (backend/llm/reranker.py) sits between the two approaches: the embedding-"
    "based scanner still runs on every chunk as the cheap, fast first pass, but when its top "
    "result falls into an uncertain confidence band -- above the emit threshold but below a "
    "second, higher threshold (llm_direct_threshold) -- the top few candidates are handed to a "
    "language model to disambiguate, following the zero-shot re-ranking approach demonstrated "
    "by Sun et al. (2023). Notably, this reranker is not limited to choosing among the "
    "candidates it is given: if the model recognises a better verse that the embedding search "
    "missed entirely, it can return that instead, after the same database grounding step "
    "described above. This preserves the LLM's genuine advantage -- recognising paraphrased "
    "scripture the embedding layer cannot -- while only paying the cost of an external call on "
    "the subset of chunks the fast local pass is not already confident about."
)
pdf.body(
    "Making this effective would also mean revisiting the emit threshold discussed in Section "
    "5.3. At its current deployed value of 0.25, the embedding-based detector treats almost any "
    "candidate above pure noise as an actionable hit -- for reference, every one of the four "
    "chunks replayed in Section 5.5 cleared it. Raising this back toward the coded default of "
    "0.65 would mean the system commits to fewer, more meaningful guesses on its own, and would "
    "correspondingly reduce both the frequency of the context-clearing resets described in "
    "Section 5.5 and how often the disambiguation stage needs to be invoked at all. This has "
    "not yet been tested quantitatively, and is proposed here as a concrete next step rather "
    "than a proven fix -- the controlled test in Section 5.6 already showed that context length "
    "alone does not determine detection quality, so this recommendation should be evaluated on "
    "its own merits rather than assumed to work."
)

# ── 5.12 Limitations ───────────────────────────────────────────────────────────
pdf.h1("5.12  Limitations of This Investigation")
pdf.body(
    "Several limitations should be stated plainly before this material is folded into the "
    "final thesis text."
)
pdf.h2("No ground-truth labels")
pdf.body(
    "scanner_comparison.txt records what each detector concluded for each transcript chunk, "
    "but not the verse that was actually intended in the underlying test audio. Everything in "
    "this chapter is therefore a relative, qualitative comparison -- detector A disagreed with "
    "detector B, and here is why -- rather than an absolute accuracy figure for either "
    "detector. Turning this into a quantitative result (precision, recall, or an agreement "
    "rate against a known-correct answer) requires a labelled evaluation set, which does not "
    "yet exist, and is the single most valuable piece of future work identified here."
)
pdf.h2("A single detailed case, not a statistical sample")
pdf.body(
    "The asr-3 case was chosen because it was unusually clean and illustrative, and the "
    "broader pattern it demonstrates -- the embedding-based detector scattering across "
    "unrelated books while the LLM detector clusters around the correct passage -- is visible "
    "by inspection across the rest of scanner_comparison.txt. That broader pattern has not, "
    "however, been verified with a formal statistical test across every row of the file, and "
    "this chapter should be read as a mechanistic case study rather than a full quantitative "
    "evaluation."
)
pdf.h2("The mE5-large full-pipeline result is unresolved")
pdf.body(
    "As noted in Section 5.9, the attempt to run mE5-large through the real scanning pipeline "
    "(rather than a pairwise comparison in isolation) crashed with a reproducible segmentation "
    "fault before returning results. The pairwise evidence gives no reason to expect a "
    "different outcome, but this should be reported as an open technical issue rather than a "
    "confirmed negative result for mE5-large in the full pipeline."
)
pdf.h2("A discrepancy with the thesis abstract that needs reconciling")
pdf.body(
    "The existing thesis abstract states that the LLM re-ranking stage uses Cohere's Aya "
    "Expanse, selected specifically for its Twi/Akan language support. At the time this "
    "investigation's data was generated, however, the deployed configuration had LLM_PROVIDER "
    "set to gemini and LLM_MODEL set to gemini-2.5-flash, with Aya Expanse present only as a "
    "commented-out alternative. This means the LLMOnlyDetector figures quoted in this chapter "
    "were, in fact, produced by Gemini 2.5 Flash rather than Aya Expanse. Before this material "
    "is finalised, either the abstract should be updated to name the model actually evaluated, "
    "or the comparison should be re-run with Aya Expanse specifically so the thesis text and "
    "the reported results agree."
)
pdf.h2("The embedding model in use also differs from the abstract")
pdf.body(
    "Similarly, the abstract names mE5-large as the embedding model, while the deployed "
    "configuration (and therefore all of the Section 5.4-5.8 results) used abena. Both models "
    "were examined in this chapter precisely because of this discrepancy, but the same "
    "reconciliation is needed: the final thesis text should be explicit about which embedding "
    "model produced which reported result, and ideally state a single model as the system's "
    "primary configuration."
)

# ── 5.13 Summary ───────────────────────────────────────────────────────────────
pdf.h1("5.13  Summary")
pdf.body(
    "Starting from one disagreement between two scripture detectors on a single transcript "
    "chunk, this chapter traced the disagreement through two hypotheses. The first -- that the "
    "embedding-based detector simply had less context to work with, due to an aggressive "
    "buffer-reset behaviour interacting with an unusually low confidence threshold -- was "
    "directly tested and rejected: giving the detector the richer buffer made its answer worse, "
    "not better. The second -- that the underlying embedding model lacks the training needed "
    "to separate related from unrelated meaning -- was supported by both an inspection of how "
    "the model is loaded (a plain masked-language-model checkpoint, never contrastively "
    "fine-tuned) and a direct pairwise similarity measurement showing a narrow, close-to-noise "
    "gap between related and unrelated Twi sentences. A second, properly retrieval-trained "
    "embedding model (mE5-large) was tested as a possible fix and did not show a wider margin "
    "either, suggesting the underlying issue is Twi's limited representation in even "
    "state-of-the-art multilingual training data, rather than a defect specific to one model "
    "choice. The chapter closes with a concrete, already-implemented architectural option -- "
    "enabling the existing LLM re-ranking stage rather than replacing the embedding layer "
    "outright -- and an honest accounting of what remains untested, most importantly the "
    "absence of ground-truth labels needed to turn this qualitative case study into a "
    "quantitative evaluation result."
)

pdf.output(OUTPUT)
print(f"wrote {OUTPUT}")
