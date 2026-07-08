"""Generate the Asem thesis abstract and introduction as a PDF."""

from fpdf import FPDF

OUTPUT = "Asem_Thesis_Abstract_Introduction.pdf"


class ThesisPDF(FPDF):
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

    def divider(self):
        self.ln(4)
        self.set_draw_color(180, 180, 180)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(4)


# ── Build document ────────────────────────────────────────────────────────────

pdf = ThesisPDF(orientation="P", unit="mm", format="A4")
pdf.set_margins(left=25, top=25, right=25)
pdf.set_auto_page_break(auto=True, margin=20)
pdf.add_page()

# ── Title page ────────────────────────────────────────────────────────────────
pdf.ln(30)
pdf.set_font("Times", "B", 18)
pdf.set_text_color(0, 0, 0)
pdf.multi_cell(
    0, 10,
    "Asem: A Real-Time Speech Transcription and\n"
    "Keyword Detection System for Low-Resource\n"
    "Language Contexts",
    align="C"
)

pdf.ln(10)
pdf.set_font("Times", "I", 12)
pdf.multi_cell(
    0, 7,
    "A Thesis Submitted in Partial Fulfilment of the Requirements\n"
    "for the Degree of Bachelor of Science",
    align="C"
)

pdf.ln(10)
pdf.set_font("Times", "", 11)
pdf.multi_cell(0, 6, "Department of Computer Science", align="C")

pdf.ln(20)
pdf.set_font("Times", "", 11)
pdf.multi_cell(0, 6, "2026", align="C")


# ── Abstract ──────────────────────────────────────────────────────────────────
pdf.add_page()

pdf.h1("Abstract")
pdf.divider()

pdf.body(
    "Real-time speech transcription and automated keyword or phrase detection from live audio "
    "streams represent a growing frontier in applied natural language processing, with applications "
    "spanning media accessibility, meeting intelligence, medical dictation, and live event support. "
    "While considerable progress has been made for high-resource languages such as English and "
    "Mandarin, systems capable of accurate real-time transcription and domain-specific phrase "
    "detection in low-resource languages remain largely undeveloped. This thesis addresses that gap "
    "through the design, implementation, and evaluation of Asem -- a real-time transcription and "
    "keyword detection system built for low-resource language contexts, with a specific instantiation "
    "for Twi (Akan), a Ghanaian language spoken by an estimated 9 to 11 million people."
)
pdf.body(
    "The Asem system captures live audio via a browser-based client and transcribes it using "
    "Whisper [Radford et al., 2023] and Meta's Massively Multilingual Speech (MMS) model "
    "[Pratap et al., 2024]. Transcription output is streamed through an Apache Kafka pipeline "
    "[Kreps et al., 2011] to a multi-layer phrase detection engine that combines FAISS-accelerated "
    "[Johnson et al., 2021] semantic vector search over multilingual sentence embeddings (mE5-large) "
    "[Wang et al., 2024], fuzzy string matching, and an optional large language model (LLM) "
    "re-ranking stage using Cohere's Aya Expanse [Ustun et al., 2024] -- a model explicitly trained "
    "on African languages including Twi. Detected phrases are surfaced to an operator dashboard and "
    "broadcast to multiple display screens in near real-time."
)
pdf.body(
    "The specific domain instantiation targets Twi-language church sermons, where the system "
    "automatically identifies cited Bible scripture from live speech and presents the corresponding "
    "verse text -- a task previously performed entirely by manual operator lookup. The system "
    "addresses domain-specific challenges including low-resource ASR, language-specific number word "
    "normalisation, hallucination suppression, buffer contamination in consecutive detection, and "
    "cold-start latency in cloud-hosted inference services. Systematic profiling of the full pipeline "
    "informs targeted latency optimisations. Asem demonstrates that a general-purpose real-time "
    "transcription and phrase detection architecture can be adapted effectively to low-resource "
    "language domains with domain-specific keyword vocabularies and semantic indices."
)


# ── Chapter 1 ─────────────────────────────────────────────────────────────────
pdf.add_page()

pdf.h1("Chapter 1: Introduction")
pdf.divider()

# 1.1
pdf.h2("1.1  Real-Time Speech Transcription and Phrase Detection")
pdf.body(
    "The ability to automatically transcribe spoken language and extract meaningful information "
    "from a live audio stream has broad practical significance. In media accessibility, real-time "
    "automatic captions enable deaf and hard-of-hearing audiences to follow live broadcasts and "
    "events [Romero-Fresco, 2011]. In enterprise settings, meeting transcription systems such as "
    "Otter.ai and Microsoft Teams Transcription capture spoken discussion and surface action items "
    "automatically. In healthcare, voice-driven documentation tools reduce the administrative burden "
    "on clinicians by transcribing patient consultations in real time [Quiroz et al., 2019]. In "
    "legal and parliamentary contexts, real-time transcription provides an auditable spoken record "
    "of proceedings."
)
pdf.body(
    "Beyond transcription, many practical applications require not just a text record of speech "
    "but the detection of specific keywords, phrases, or concepts within that stream as it occurs. "
    "A courtroom system might flag legally significant phrases; a medical dictation tool might "
    "extract drug names and dosages; a live broadcast monitor might detect mentions of breaking "
    "news topics. This task -- real-time keyword spotting and phrase detection over a continuous "
    "transcription stream -- introduces challenges beyond those of transcription alone. The system "
    "must match partial, paraphrased, or acoustically degraded utterances against a reference "
    "vocabulary or knowledge base, often within strict latency constraints."
)
pdf.body(
    "Recent advances in end-to-end neural ASR have substantially raised the ceiling for transcription "
    "quality. Radford et al. (2023) demonstrated that a transformer model trained on 680,000 hours "
    "of weakly supervised multilingual audio -- Whisper -- achieves near human-level transcription "
    "on English benchmarks and competitive performance across 96 languages. Baevski et al. (2020) "
    "showed that self-supervised pretraining on unlabelled speech via wav2vec 2.0 enables strong "
    "ASR with limited labelled data, a finding with direct implications for low-resource languages. "
    "For phrase detection and semantic matching, dense retrieval methods based on sentence embeddings "
    "[Reimers & Gurevych, 2019; Wang et al., 2024] and approximate nearest-neighbour search "
    "[Johnson et al., 2021] have enabled fast, semantically-aware retrieval over large knowledge "
    "bases at real-time speeds."
)

# 1.2
pdf.h2("1.2  The Challenge of Low-Resource Languages")
pdf.body(
    "Despite these advances, the majority of real-time transcription and phrase detection research "
    "focuses on a small number of high-resource languages -- primarily English, Mandarin, Spanish, "
    "and French -- for which large labelled corpora and pretrained models are readily available. "
    "Besacier et al. (2014) surveyed ASR for under-resourced languages and identified a consistent "
    "set of barriers: limited training data, morphological complexity, tonal phonology, and the "
    "absence of standardised orthographies. These barriers apply to the majority of the world's "
    "approximately 7,000 languages, many of which are spoken by millions of people."
)
pdf.body(
    "Recent large-scale multilingual efforts have begun to close this gap. Pratap et al. (2024) "
    "scaled speech recognition to over 1,100 languages through the Massively Multilingual Speech "
    "(MMS) project, leveraging New Testament Bible recordings as a parallel multilingual training "
    "corpus. Ustun et al. (2024) introduced the Aya model family via Cohere, providing instruction-"
    "following language models explicitly trained on 101 languages with strong representation of "
    "African languages. Nevertheless, practical real-time systems that integrate these models into "
    "full end-to-end pipelines for low-resource language contexts remain rare in both the research "
    "literature and deployed applications."
)
pdf.body(
    "Alongside the language challenge sits a domain challenge. Keyword and phrase detection systems "
    "trained on general-purpose corpora do not necessarily perform well on domain-specific "
    "vocabularies -- technical terminology, proper names, culturally specific expressions, or "
    "indigenous numeral systems. Effective phrase detection in specialised domains requires "
    "domain-adapted semantic indices, custom normalisation pipelines, and often a re-ranking stage "
    "capable of reasoning about domain context [Sun et al., 2023]."
)

# 1.3
pdf.h2("1.3  A Case Study: Scripture Detection in Twi-Language Church Services")
pdf.body(
    "This thesis instantiates the general problem of real-time transcription and phrase detection "
    "in a specific, underserved domain: Twi-language church services in Ghana. Twi (Akan) is spoken "
    "by an estimated 9 to 11 million people and serves as the primary language of worship across "
    "major Ghanaian Christian denominations [Ethnologue, 2023]. In these services, preachers "
    "frequently cite Bible scripture extemporaneously -- quoting verses in Twi, paraphrasing "
    "passages, or referencing chapters and verses using indigenous number words. A church media "
    "operator is responsible for locating the cited verse in a Bible database and projecting it "
    "for the congregation, a process currently performed entirely by manual search."
)
pdf.body(
    "This use case is a concrete instance of the general phrase detection problem. The 'phrase "
    "vocabulary' is the full Twi Bible corpus -- 31,102 verses across 66 books. The 'detection "
    "task' is mapping a fragment of live transcribed speech to the specific verse being referenced. "
    "The 'low-resource challenge' is Twi, with its tonal phonology, agglutinative morphology, and "
    "limited NLP tooling. The 'domain-specific vocabulary' includes Twi number words for chapter "
    "and verse notation (e.g., dunson for seventeen, nkyekye mu for 'verse division') that standard "
    "ASR systems do not normalise correctly. And the 'real-time constraint' is strict: a detection "
    "delay of more than a few seconds reduces the operational value to the operator during a live "
    "service."
)
pdf.body(
    "Commercial church presentation software -- ProPresenter, EasyWorship, OpenLP -- provides "
    "manual scripture lookup for English-language churches but offers no automated detection "
    "capability and no support for Twi. To the best of the author's knowledge, no published work "
    "addresses automated real-time phrase detection in Twi or any other Ghanaian language in any "
    "domain."
)

# 1.4
pdf.h2("1.4  Problem Statement")
pdf.body(
    "This thesis addresses the following research problem: how can a software system perform "
    "accurate, real-time keyword and phrase detection over a live low-resource language audio "
    "stream, and how can such a system be instantiated for the specific case of Twi-language "
    "scripture detection in a church setting?"
)
pdf.body("Four technical sub-problems define the scope of this work:")
pdf.body(
    "1.  Real-time transcription of low-resource speech. Standard ASR pipelines exhibit elevated "
    "error rates on Twi. Effective phrase detection is bounded above by transcription quality."
)
pdf.body(
    "2.  Semantic phrase detection over a live stream. Matching imperfect transcription fragments "
    "to a large reference corpus in real time requires a detection architecture that is both fast "
    "and robust to paraphrasing, partial matches, and ASR errors."
)
pdf.body(
    "3.  Domain-specific normalisation. Twi number words and verse notation patterns must be "
    "normalised into canonical forms before matching. This requires a language- and domain-"
    "specific preprocessing layer."
)
pdf.body(
    "4.  End-to-end latency. Each stage of the pipeline -- audio capture, transcription, Kafka "
    "transport, phrase detection, and display -- contributes to total latency. Meeting the "
    "real-time requirement demands systematic profiling and optimisation across all stages."
)

# 1.5
pdf.h2("1.5  Related Work")

pdf.h3("Real-Time Speech Transcription")
pdf.body(
    "Radford et al. (2023) introduced Whisper, a sequence-to-sequence ASR model achieving "
    "near human-level performance on English and strong multilingual coverage. Baevski et al. "
    "(2020) proposed wav2vec 2.0, a self-supervised framework enabling competitive ASR from "
    "small labelled datasets. Pratap et al. (2024) extended ASR to 1,100+ languages via the "
    "MMS project, using New Testament recordings as a multilingual training corpus -- directly "
    "relevant to this work's religious domain. Besacier et al. (2014) survey the challenges of "
    "ASR in under-resourced settings, providing the theoretical framing for low-resource "
    "transcription in this thesis."
)

pdf.h3("Keyword Spotting and Phrase Detection")
pdf.body(
    "Keyword spotting in audio streams has been studied extensively in the context of wake-word "
    "detection and spoken term detection [Szoke et al., 2005]. For semantic phrase detection "
    "over transcribed text, dense retrieval using sentence embeddings has emerged as the "
    "dominant approach. Reimers and Gurevych (2019) introduced Sentence-BERT, which produces "
    "fixed-length semantic embeddings via siamese fine-tuning. Wang et al. (2024) extended this "
    "to multilingual contexts with the mE5 model family. Johnson et al. (2021) developed FAISS, "
    "enabling sub-millisecond approximate nearest-neighbour search over large embedding corpora -- "
    "essential for real-time retrieval in this system."
)

pdf.h3("LLM-based Re-ranking")
pdf.body(
    "Sun et al. (2023) demonstrated that instruction-tuned large language models can serve as "
    "effective zero-shot re-rankers for document retrieval, outperforming traditional methods "
    "in several benchmarks. This re-ranking paradigm is adopted in the present work to resolve "
    "low-confidence phrase detections, with Cohere's Aya Expanse -- trained on 101 languages "
    "including Akan/Twi [Ustun et al., 2024] -- selected for its low-resource African language "
    "understanding."
)

pdf.h3("Streaming Architectures")
pdf.body(
    "Kreps et al. (2011) introduced Apache Kafka for high-throughput distributed message "
    "streaming. Its producer-consumer model decouples pipeline stages with different processing "
    "speeds, making it well-suited to real-time transcription pipelines where ASR and phrase "
    "detection operate at different latencies."
)

# 1.6
pdf.h2("1.6  Contributions")
pdf.body("This thesis makes the following original contributions:")
pdf.body(
    "1.  The Asem System. A complete end-to-end pipeline for real-time speech transcription and "
    "phrase detection, supporting multiple ASR backends (on-device and cloud), a Kafka-based "
    "streaming architecture, multi-layer semantic detection, and a React-based operator interface "
    "with multi-screen presentation output."
)
pdf.body(
    "2.  Multi-layer Phrase Detection Architecture. A seven-layer detection pipeline combining "
    "explicit pattern parsing, FAISS-indexed vector search over reference and content embeddings, "
    "fuzzy string matching, and confidence-weighted winner-takes-all emission -- adaptable to any "
    "domain-specific phrase vocabulary."
)
pdf.body(
    "3.  Twi-specific Language Adaptations. A custom number normalisation module and verse-word "
    "vocabulary for Twi, mapping indigenous number words and ASR output variants to canonical "
    "chapter-verse integers."
)
pdf.body(
    "4.  Provider-agnostic LLM Re-ranking. A configurable re-ranking layer routing uncertain "
    "detection candidates to a language model for disambiguation, with a clean provider-swap "
    "interface supporting Cohere, Anthropic, and OpenAI."
)
pdf.body(
    "5.  Pipeline Latency Analysis. Systematic end-to-end profiling with targeted optimisations "
    "including embedding caching, early-exit detection, short-input gating, and cloud ASR "
    "warm-up, reducing detection latency across all pipeline stages."
)

# 1.7
pdf.h2("1.7  Thesis Organisation")
pdf.body(
    "The remainder of this thesis is structured as follows. Chapter 2 provides background on "
    "real-time transcription, semantic retrieval, and the Twi language. Chapter 3 describes the "
    "Asem system architecture. Chapter 4 details the implementation of each component. Chapter 5 "
    "evaluates transcription accuracy, phrase detection performance, and end-to-end latency. "
    "Chapter 6 discusses limitations and directions for future work."
)


# ── References ────────────────────────────────────────────────────────────────
pdf.add_page()
pdf.h1("References")
pdf.divider()

refs = [
    ("Baevski, A., Zhou, Y., Mohamed, A., & Auli, M. (2020).",
     "wav2vec 2.0: A framework for self-supervised learning of speech representations. "
     "Advances in Neural Information Processing Systems (NeurIPS), 33."),

    ("Besacier, L., Barnard, E., Karpov, A., & Schultz, T. (2014).",
     "Automatic speech recognition for under-resourced languages: A survey. "
     "Speech Communication, 56, 85-100."),

    ("Ethnologue (2023).",
     "Twi. In Ethnologue: Languages of the World (26th ed.). SIL International."),

    ("Johnson, J., Douze, M., & Jegou, H. (2021).",
     "Billion-scale similarity search with GPUs. "
     "IEEE Transactions on Big Data, 7(3), 535-547."),

    ("Kreps, J., Narkhede, N., & Rao, J. (2011).",
     "Kafka: A distributed messaging system for log processing. "
     "Proceedings of the NetDB Workshop at VLDB."),

    ("Pratap, V., Tjandra, A., Shi, B., Tomasello, P., Babu, A., Kulikov, S., & Auli, M. (2024).",
     "Scaling speech technology to 1,000+ languages. "
     "Journal of Machine Learning Research, 25(97), 1-52."),

    ("Quiroz, J. C., Laranjo, L., Kocaballi, A. B., Berkovsky, S., Rezazadegan, D., & Coiera, E. (2019).",
     "Challenges of developing a digital scribe to capture patient history from clinical conversations. "
     "npj Digital Medicine, 2(1), 1-9."),

    ("Radford, A., Kim, J. W., Xu, T., Brockman, G., McLeavey, C., & Sutskever, I. (2023).",
     "Robust speech recognition via large-scale weak supervision. "
     "Proceedings of the 40th International Conference on Machine Learning (ICML)."),

    ("Reimers, N., & Gurevych, I. (2019).",
     "Sentence-BERT: Sentence embeddings using siamese BERT-networks. "
     "Proceedings of EMNLP 2019."),

    ("Romero-Fresco, P. (2011).",
     "Subtitling through speech recognition: Respeaking. Routledge."),

    ("Sun, W., Yan, L., Ma, X., Wang, S., Ren, P., Chen, Z., Yin, D., & Ren, Z. (2023).",
     "Is ChatGPT good at search? Investigating large language models as re-ranking agents. "
     "Proceedings of EMNLP 2023."),

    ("Szoke, I., Schwartz, R., Nguyen, L., & Makhoul, J. (2005).",
     "Spoken term detection -- LVCSR approach vs. acoustic approach. "
     "Proceedings of Interspeech 2005."),

    ("Ustun, A., Aryabumi, V., Yong, Z. X., Ko, W. Y., D'souza, D., Onilude, G., & Hooker, S. (2024).",
     "Aya model: An instruction finetuned open-access multilingual language model. "
     "arXiv preprint arXiv:2402.07827."),

    ("Wang, L., Yang, N., Huang, X., Yang, L., Majumder, R., & Wei, F. (2024).",
     "Multilingual E5 text embeddings: A technical report. "
     "arXiv preprint arXiv:2402.05672."),
]

for author, detail in refs:
    pdf.set_font("Times", "B", 10)
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(0, 5.5, author)
    pdf.set_font("Times", "", 10)
    pdf.set_x(pdf.l_margin + 8)
    pdf.multi_cell(0, 5.5, detail)
    pdf.ln(2)

# ── Save ──────────────────────────────────────────────────────────────────────
pdf.output(OUTPUT)
print(f"Saved: {OUTPUT}")
