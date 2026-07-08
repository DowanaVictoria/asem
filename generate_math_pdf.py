"""Generate the LocalAgreement + VAD mathematical description as a PDF."""

from fpdf import FPDF

OUTPUT = "Asem_LocalAgreement_VAD_Math.pdf"


class MathPDF(FPDF):
    def header(self):
        pass

    def footer(self):
        if self.page_no() > 1:
            self.set_y(-15)
            self.set_font("Times", "I", 9)
            self.set_text_color(120, 120, 120)
            self.cell(0, 10, f"{self.page_no() - 1}", align="C")

    def h1(self, text):
        self.ln(8)
        self.set_font("Times", "B", 14)
        self.set_text_color(0, 0, 0)
        self.multi_cell(0, 7, text)
        self.ln(2)

    def h2(self, text):
        self.ln(6)
        self.set_font("Times", "B", 12)
        self.set_text_color(0, 0, 0)
        self.multi_cell(0, 6, text)
        self.ln(1)

    def h3(self, text):
        self.ln(4)
        self.set_font("Times", "BI", 11)
        self.set_text_color(30, 30, 30)
        self.multi_cell(0, 6, text)
        self.ln(1)

    def body(self, text):
        self.set_font("Times", "", 11)
        self.set_text_color(0, 0, 0)
        self.multi_cell(0, 6, text)
        self.ln(2)

    def formula(self, text):
        """Render a formula in a shaded box with monospace font."""
        self.set_fill_color(245, 245, 245)
        self.set_draw_color(200, 200, 200)
        self.set_font("Courier", "", 10)
        self.set_text_color(20, 20, 100)
        self.multi_cell(0, 6, text, border=1, fill=True)
        self.ln(3)
        self.set_text_color(0, 0, 0)

    def note(self, text):
        """Italic note / explanation line."""
        self.set_font("Times", "I", 10)
        self.set_text_color(60, 60, 60)
        self.multi_cell(0, 5.5, text)
        self.ln(2)
        self.set_text_color(0, 0, 0)

    def divider(self):
        self.ln(4)
        self.set_draw_color(180, 180, 180)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(4)

    def definition_row(self, symbol, meaning):
        """Two-column row: symbol | meaning."""
        page_w = self.w - self.l_margin - self.r_margin
        col1_w = 56
        col2_w = page_w - col1_w
        self.set_font("Courier", "", 10)
        self.set_text_color(20, 20, 100)
        x0 = self.get_x()
        y0 = self.get_y()
        self.multi_cell(col1_w, 5.5, symbol)
        y1 = self.get_y()
        self.set_xy(x0 + col1_w, y0)
        self.set_font("Times", "", 10)
        self.set_text_color(0, 0, 0)
        self.multi_cell(col2_w, 5.5, meaning)
        y2 = self.get_y()
        self.set_xy(x0, max(y1, y2))


# ── Build document ────────────────────────────────────────────────────────────

pdf = MathPDF(orientation="P", unit="mm", format="A4")
pdf.set_margins(left=25, top=25, right=25)
pdf.set_auto_page_break(auto=True, margin=20)
pdf.add_page()

# ── Title page ────────────────────────────────────────────────────────────────
pdf.ln(30)
pdf.set_font("Times", "B", 18)
pdf.set_text_color(0, 0, 0)
pdf.multi_cell(
    0, 10,
    "Asem System\n"
    "Mathematical Specification of the\n"
    "LocalAgreement Streaming Policy\n"
    "with Voice Activity Detection",
    align="C",
)
pdf.ln(10)
pdf.set_font("Times", "I", 12)
pdf.multi_cell(
    0, 7,
    "Formal description of the streaming transcription confirmation\n"
    "and VAD-gated audio buffer pipeline",
    align="C",
)
pdf.ln(10)
pdf.set_font("Times", "", 11)
pdf.multi_cell(0, 6, "Technical Appendix  |  2026", align="C")


# ── Motivation ────────────────────────────────────────────────────────────────
pdf.add_page()
pdf.h1("1  Motivation")
pdf.divider()

pdf.body(
    "The Asem system processes a continuous microphone stream and must emit confirmed transcript "
    "words to the scripture detection engine as quickly and accurately as possible. Two problems "
    "arise in a naive chunked-Whisper design:"
)
pdf.body(
    "Problem 1 -- Hallucination and repetition.  When Whisper processes a short audio chunk in "
    "isolation it sometimes hallucinates words not spoken, repeats a phrase seen in the previous "
    "chunk, or fills silence with spurious text. These false tokens propagate to downstream "
    "detection and cause false scripture matches."
)
pdf.body(
    "Problem 2 -- Boundary artefacts.  When a word falls across a chunk boundary Whisper may "
    "transcribe it differently in each chunk -- or not at all -- introducing recognition errors "
    "that would not occur if the word were heard in full context."
)
pdf.body(
    "The solution combines two complementary ideas:"
)
pdf.body(
    "LocalAgreement-2 (Machavcek et al., 2023).  A word is emitted only after two consecutive "
    "overlapping transcription passes agree on it.  Repetition and boundary artefacts rarely "
    "survive across two independent passes, so this filter removes the majority of hallucinations "
    "while adding only one chunk interval of additional latency."
)
pdf.body(
    "Silero VAD.  A lightweight neural voice activity detector gates the audio buffer so that "
    "silence and background noise are never fed to Whisper.  This eliminates silence-triggered "
    "hallucinations and avoids wasting Whisper computation on empty chunks."
)
pdf.body(
    "The sections below give a precise mathematical description of both components and the state "
    "machine that ties them together."
)


# ── Notation ─────────────────────────────────────────────────────────────────
pdf.add_page()
pdf.h1("2  Notation and Constants")
pdf.divider()

pdf.body(
    "The following symbols are used throughout this document.  All lengths are measured in audio "
    "samples at a fixed sample rate of 16 000 Hz."
)

pdf.h2("2.1  Audio constants")
for sym, meaning in [
    ("R  =  16 000",        "Sample rate (samples per second)."),
    ("W  =  R x 3.5  =  56 000", "Window length -- the number of samples fed to Whisper in one pass."),
    ("S  =  R x 2.0  =  32 000", "Step size -- how far the window advances between passes."),
    ("O  =  W - S  =  24 000",   "Overlap between consecutive windows (1.5 seconds of shared audio)."),
]:
    pdf.definition_row(sym, meaning)
pdf.ln(3)

pdf.note(
    "The 1.5-second overlap is what makes LocalAgreement possible: both window n and window n+1 "
    "hear the same 1.5 seconds of speech, so words inside that overlap appear in both transcripts "
    "and can be compared."
)

pdf.h2("2.2  LocalAgreement constants")
for sym, meaning in [
    ("theta  =  3",   "Minimum agreement length (words).  A candidate phrase must agree on at "
                      "least 3 words before any are emitted."),
]:
    pdf.definition_row(sym, meaning)
pdf.ln(3)

pdf.h2("2.3  Symbols")
for sym, meaning in [
    ("A",             "The continuous raw audio stream, modelled as an infinite sequence of "
                      "floating-point samples in [-1, 1]."),
    ("c_t",           "The audio chunk delivered by the microphone at time t.  Each chunk "
                      "contains a fixed number of samples (e.g. 0.5 seconds at 16 kHz = 8 000 "
                      "samples)."),
    ("B_n",           "The rolling audio buffer at step n.  Holds the W most recent samples of "
                      "speech-active audio."),
    ("V( . )",        "The VAD function.  Takes an audio chunk and returns 1 (speech) or 0 "
                      "(silence/noise)."),
    ("M( w, p )",     "The Whisper model.  Takes a window w of audio samples and a prompt p "
                      "(the last few confirmed words) and returns a word sequence h."),
    ("h_n",           "The hypothesis at step n -- the raw word sequence returned by M for "
                      "window n."),
    ("phi_n",         "The confirmed prefix at step n -- the longest word-by-word agreement "
                      "between h_{n-1} and h_n."),
    ("phi_hat_{n-1}", "The last emitted prefix -- the longest phi that was actually sent to the "
                      "downstream pipeline in all steps up to n-1."),
    ("delta_n",       "A binary flag: 1 if new confirmed words are available to emit at step n, "
                      "0 otherwise."),
    ("e_n",           "The emission at step n -- the words sent to the Kafka topic."),
    ("p_n",           "The context prompt fed to Whisper at step n (last k words of phi_hat)."),
]:
    pdf.definition_row(sym, meaning)
pdf.ln(3)


# ── VAD ───────────────────────────────────────────────────────────────────────
pdf.add_page()
pdf.h1("3  Voice Activity Detection (VAD)")
pdf.divider()

pdf.h2("3.1  The VAD function")
pdf.body(
    "Silero VAD is a pretrained PyTorch model that assigns a speech-probability score to each "
    "short chunk of audio.  We threshold that score to produce a binary speech/silence decision:"
)
pdf.formula(
    "V : R^L -> {0, 1}\n"
    "\n"
    "V(c_t) = 1   if silero_prob(c_t) >= tau_vad\n"
    "V(c_t) = 0   otherwise\n"
    "\n"
    "where tau_vad = 0.5  (default Silero threshold)"
)
pdf.note(
    "R^L denotes a vector of L real numbers -- i.e. a chunk of L audio samples.  The output "
    "is 1 (speech detected) or 0 (silence/noise)."
)

pdf.h2("3.2  Buffer update rule")
pdf.body(
    "The rolling audio buffer B accumulates only speech-active chunks.  At each microphone "
    "delivery step t the buffer is updated as follows:"
)
pdf.formula(
    "B_{t+1} = concat( B_t[-( W - len(c_t) ) :], c_t )   if V(c_t) = 1\n"
    "B_{t+1} = B_t                                        if V(c_t) = 0"
)
pdf.note(
    "In plain English: if the incoming chunk contains speech, append it to the buffer and drop "
    "the oldest samples so the buffer stays exactly W samples long.  If the chunk is silent, "
    "leave the buffer unchanged -- we do not want Whisper to see silence."
)

pdf.h2("3.3  Why this matters")
pdf.body(
    "Without VAD, a quiet room during a pause in preaching causes Whisper to hallucinate text -- "
    "it tries to find words in static.  With VAD, the buffer freezes during silence and Whisper "
    "only ever processes genuine speech, eliminating an entire class of false scripture detections."
)


# ── Windowed Transcription ─────────────────────────────────────────────────────
pdf.add_page()
pdf.h1("4  Windowed Transcription")
pdf.divider()

pdf.h2("4.1  Window extraction")
pdf.body(
    "Once enough speech-active samples have accumulated, we extract a fixed-length window from "
    "the buffer to send to Whisper.  Window n covers samples from position n*S to n*S + W in "
    "the buffer:"
)
pdf.formula(
    "w_n = B_n[ n*S : n*S + W ]       (a slice of W samples)"
)
pdf.note(
    "Because S < W, consecutive windows overlap by O = W - S samples.  This is the shared "
    "audio region that LocalAgreement exploits."
)

pdf.h2("4.2  Transcription with context prompt")
pdf.body(
    "Each window is transcribed by Whisper together with a context prompt p_n.  The prompt "
    "contains the last few confirmed words from the previous emission, helping Whisper maintain "
    "vocabulary and style consistency across windows:"
)
pdf.formula(
    "h_n = M( w_n , p_n )\n"
    "\n"
    "h_n = ( h_n[1], h_n[2], ..., h_n[K] )   -- a sequence of K words"
)
pdf.note(
    "The prompt p_n is constructed from phi_hat_{n-1} (the most recently emitted confirmed "
    "prefix).  Feeding back confirmed words reduces cross-chunk inconsistency and suppresses "
    "repetition of already-emitted content."
)

pdf.h2("4.3  Advancement rule")
pdf.body(
    "After a transcription pass the window pointer advances by S samples.  For Whisper, which "
    "produces word-level timestamps, the buffer can also be advanced to the timestamp of the "
    "last confirmed word, saving slightly more computation.  For MMS (which produces no "
    "timestamps) the fixed step S is always used."
)


# ── Longest Common Prefix ──────────────────────────────────────────────────────
pdf.add_page()
pdf.h1("5  Longest Common Prefix (LCP)")
pdf.divider()

pdf.h2("5.1  Definition")
pdf.body(
    "The core operation of LocalAgreement is computing the longest common prefix of two word "
    "sequences.  Given two sequences u = (u_1, ..., u_M) and v = (v_1, ..., v_N):"
)
pdf.formula(
    "LCP(u, v) = ( u_1, u_2, ..., u_k )\n"
    "\n"
    "where  k = max{ j : for all i <= j,  lower(u_i) = lower(v_i) }\n"
    "       k = 0  if u_1 != v_1  (no common prefix)"
)
pdf.note(
    "lower() converts a word to lowercase before comparison, so 'Jesus' and 'jesus' are "
    "treated as the same word.  The result is the initial segment of words on which both "
    "hypotheses agree."
)

pdf.h2("5.2  Worked example")
pdf.body("Suppose two consecutive Whisper runs return:")
pdf.formula(
    "h_{n-1} = ( 'wofreCrist', 'wura', 'no', 'mu', 'na', 'ohuu' )\n"
    "h_n     = ( 'wofreCrist', 'wura', 'no', 'mu', 'adwuma' )"
)
pdf.body("Then:")
pdf.formula(
    "LCP( h_{n-1}, h_n ) = ( 'wofreCrist', 'wura', 'no', 'mu' )\n"
    "                      -- 4 words in common"
)
pdf.note(
    "The fifth word differs ('na' vs 'adwuma'), so the agreement stops at position 4.  The "
    "first four words are confirmed as correct; the tail is still uncertain."
)


# ── Confirmation and Emission ───────────────────────────────────────────────────
pdf.add_page()
pdf.h1("6  Confirmation and Emission")
pdf.divider()

pdf.h2("6.1  Confirmed prefix")
pdf.body(
    "At each step n we compare the current hypothesis with the previous one to obtain the "
    "confirmed prefix:"
)
pdf.formula(
    "phi_n = LCP( h_{n-1}, h_n )"
)
pdf.note(
    "phi_n is the set of words that both the previous and the current Whisper pass agree on.  "
    "These words are almost certainly correct: it would be an unusual coincidence for Whisper "
    "to make the same error in two independent overlapping passes."
)

pdf.h2("6.2  Emission decision")
pdf.body(
    "We emit new words only if the confirmed prefix has grown since the last emission and is "
    "long enough to meet the minimum agreement threshold theta:"
)
pdf.formula(
    "delta_n = 1   if  |phi_n| >= theta  AND  |phi_n| > |phi_hat_{n-1}|\n"
    "delta_n = 0   otherwise"
)
pdf.note(
    "delta_n = 1 means 'there are new confirmed words ready to send'.  The two conditions "
    "prevent emitting very short agreements (noise) and prevent re-emitting words already sent."
)

pdf.h2("6.3  Emission content")
pdf.body(
    "When delta_n = 1, we emit only the newly confirmed words -- those in phi_n but not yet "
    "in phi_hat_{n-1}.  This is the set difference of the two prefixes:"
)
pdf.formula(
    "e_n = phi_n \\ phi_hat_{n-1}        if delta_n = 1  (new confirmed words)\n"
    "e_n = h_n                            if delta_n = 0  (fallback: raw hypothesis)"
)
pdf.note(
    "The fallback path (delta_n = 0, emit h_n) is only used at end-of-session or soft-reset "
    "to flush any remaining words.  During normal streaming, only confirmed words are emitted."
)

pdf.h2("6.4  State updates")
pdf.body("After each step the tracking state is updated:")
pdf.formula(
    "phi_hat_n = phi_n          if delta_n = 1   (record the new emission frontier)\n"
    "phi_hat_n = phi_hat_{n-1}  if delta_n = 0   (frontier unchanged)\n"
    "\n"
    "p_{n+1} = last_k_words( phi_hat_n )          (update Whisper context prompt)"
)
pdf.note(
    "Tracking phi_hat ensures that on the next step we can compute the set difference "
    "(phi_{n+1} \\ phi_hat_n) correctly and never re-emit the same word twice."
)


# ── Full Recurrence ────────────────────────────────────────────────────────────
pdf.add_page()
pdf.h1("7  Full System Recurrence")
pdf.divider()

pdf.body(
    "Collecting all the pieces, the complete state of the system at step n is the tuple:"
)
pdf.formula(
    "State_n = ( B_n,  h_{n-1},  phi_hat_{n-1},  p_n )"
)
pdf.body(
    "The full one-step transition from State_n to State_{n+1}, given a new speech-active "
    "audio chunk c_t arriving from the microphone, is:"
)

pdf.h2("Step 1 -- VAD gate")
pdf.formula(
    "if V(c_t) = 0:\n"
    "    B_{n+1} = B_n                 (buffer unchanged, skip to next chunk)\n"
    "    return State_n unchanged"
)

pdf.h2("Step 2 -- Buffer update")
pdf.formula(
    "B_{n+1} = concat( B_n[-(W - len(c_t)):], c_t )"
)

pdf.h2("Step 3 -- Transcribe")
pdf.formula(
    "w_n = B_{n+1}[ -W : ]            (take the most recent W samples)\n"
    "h_n = M( w_n , p_n )             (run Whisper with context prompt)"
)

pdf.h2("Step 4 -- Confirm")
pdf.formula(
    "phi_n = LCP( h_{n-1}, h_n )\n"
    "delta_n = 1   if |phi_n| >= theta AND |phi_n| > |phi_hat_{n-1}|\n"
    "delta_n = 0   otherwise"
)

pdf.h2("Step 5 -- Emit")
pdf.formula(
    "if delta_n = 1:\n"
    "    emit  phi_n \\ phi_hat_{n-1}  --> Kafka topic\n"
    "    phi_hat_n = phi_n\n"
    "else:\n"
    "    phi_hat_n = phi_hat_{n-1}"
)

pdf.h2("Step 6 -- Advance state")
pdf.formula(
    "p_{n+1} = last_k_words( phi_hat_n )\n"
    "State_{n+1} = ( B_{n+1},  h_n,  phi_hat_n,  p_{n+1} )"
)

pdf.body(
    "This recurrence runs indefinitely for the duration of the audio session.  The initial "
    "state is State_0 = ( zeros(W), empty, empty, empty )."
)


# ── Relationship to Kafka pipeline ────────────────────────────────────────────
pdf.add_page()
pdf.h1("8  Relationship to the Kafka Pipeline")
pdf.divider()

pdf.body(
    "The recurrence described above runs entirely inside asr_worker.py, the ASR worker "
    "process.  Its output -- confirmed word sequences e_n -- is published to a Kafka topic "
    "as a JSON message.  Everything downstream (the ScriptureScanner, the WebSocket broadcast, "
    "and the operator dashboard) consumes from that topic and is unaffected by the change."
)
pdf.body(
    "This clean boundary means the LocalAgreement + VAD layer can be added, modified, or "
    "removed without touching any other component."
)

pdf.h2("8.1  Data flow")
pdf.formula(
    "Microphone\n"
    "    |\n"
    "    v  (raw PCM chunks)\n"
    "VAD filter  [asr_worker.py]\n"
    "    |\n"
    "    v  (speech-only chunks)\n"
    "Rolling buffer  B_n\n"
    "    |\n"
    "    v  (W-sample window)\n"
    "Whisper  M(w_n, p_n) --> h_n\n"
    "    |\n"
    "    v\n"
    "LocalAgreement  LCP(h_{n-1}, h_n) --> phi_n\n"
    "    |\n"
    "    v  (confirmed words only)\n"
    "Kafka topic  'transcript'\n"
    "    |\n"
    "    v\n"
    "ScriptureScanner --> WebSocket --> Display"
)

pdf.h2("8.2  Latency budget")
pdf.body(
    "The LocalAgreement policy adds exactly one window step S = 2 seconds of confirmation "
    "latency: a word spoken at time t can only be confirmed at time t + S (when the next "
    "window has been transcribed and agreement checked).  This is the fundamental latency "
    "cost of the policy.  In exchange, hallucination and repetition artefacts are eliminated, "
    "and the scripture detector receives a much cleaner input signal."
)
pdf.formula(
    "Confirmation latency per word  =  S  =  2.0 seconds\n"
    "End-to-end latency (approx)    =  ASR_time(W) + S + scanner_time + ws_latency\n"
    "                               ~= 1.2 s  +  2.0 s  +  0.3 s  +  0.1 s\n"
    "                               ~= 3.6 s  total"
)
pdf.note(
    "ASR_time(W) is the time for Whisper to process one 3.5-second window.  On a modern "
    "laptop CPU with the tiny/base model this is approximately 1.0-1.4 seconds."
)


# ── Session Reset ──────────────────────────────────────────────────────────────
pdf.add_page()
pdf.h1("9  Session Reset")
pdf.divider()

pdf.body(
    "When a session ends (user presses Stop) or a new session begins, all per-session state "
    "is cleared.  Additionally, any remaining unconfirmed words in the current hypothesis "
    "are flushed to Kafka before clearing, so nothing is lost:"
)
pdf.formula(
    "On session reset:\n"
    "    if h_{n-1} is non-empty:\n"
    "        emit  h_{n-1} \\ phi_hat_{n-1}  --> Kafka  (flush tail)\n"
    "    B_n        = zeros(W)\n"
    "    h_{n-1}    = empty\n"
    "    phi_hat_{n-1} = empty\n"
    "    p_n        = empty"
)
pdf.note(
    "The flush ensures that the last few spoken words -- which may not yet have been confirmed "
    "by a second pass -- still reach the scripture detector before the session closes."
)


# ── Summary table ──────────────────────────────────────────────────────────────
pdf.add_page()
pdf.h1("10  Summary of All Symbols")
pdf.divider()

all_symbols = [
    ("R",              "Sample rate: 16 000 Hz"),
    ("W",              "Window size: 56 000 samples (3.5 s)"),
    ("S",              "Step size: 32 000 samples (2.0 s)"),
    ("O = W - S",      "Overlap: 24 000 samples (1.5 s)"),
    ("theta",          "Min agreement length: 3 words"),
    ("tau_vad",        "VAD threshold: 0.5 speech probability"),
    ("A",              "Continuous audio stream"),
    ("c_t",            "Audio chunk at time t"),
    ("B_n",            "Rolling speech buffer (W samples)"),
    ("V( c_t )",       "VAD decision: 1=speech, 0=silence"),
    ("M( w, p )",      "Whisper model: audio + prompt -> word sequence"),
    ("w_n",            "Window n: B_n[-W:]"),
    ("h_n",            "Hypothesis n: M(w_n, p_n)"),
    ("LCP(u,v)",       "Longest common prefix of word sequences u and v"),
    ("phi_n",          "Confirmed prefix at step n: LCP(h_{n-1}, h_n)"),
    ("phi_hat_{n-1}",  "Last emitted prefix (emission frontier)"),
    ("delta_n",        "Emission flag: 1 if new confirmed words exist"),
    ("e_n",            "Emitted words at step n -> Kafka"),
    ("p_n",            "Whisper context prompt: last k words of phi_hat_{n-1}"),
    ("State_n",        "(B_n, h_{n-1}, phi_hat_{n-1}, p_n)"),
]

for sym, meaning in all_symbols:
    pdf.definition_row(sym, meaning)

pdf.ln(6)
pdf.divider()
pdf.note(
    "This document describes the planned implementation of LocalAgreement + VAD in the Asem "
    "ASR worker.  The changes are scoped entirely to asr_worker.py and do not affect any other "
    "component.  Implementation is pending explicit user approval."
)

# ── Save ──────────────────────────────────────────────────────────────────────
pdf.output(OUTPUT)
print(f"Saved: {OUTPUT}")
