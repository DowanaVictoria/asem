"""
Generate: Asem_System_Academic_Presentation.pptx

A 15-slide academic-style presentation of the Asem System: real-time Twi ASR,
its fine-tuning; the sentence-embedding model used for scripture retrieval,
its fine-tuning; the layered detection pipeline and LLM re-ranking tier; the
engineering challenges encountered; and findings/limitations/future work.

All figures cited here (WER curve, retrieval accuracy, dataset sizes,
hyperparameters) are pulled from this repo's own training logs
(mms-twi-finetuned-fina/checkpoint-6580/trainer_state.json, eval_results.csv,
finetune_mms_twi_full.py, finetune_abena_twi.ipynb) rather than invented, so
the deck stays defensible if a reader asks "where did that number come from".
"""
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn

OUTPUT = "Asem_System_Academic_Presentation.pptx"

NAVY   = RGBColor(0x18, 0x21, 0x3A)
BLUE   = RGBColor(0x3C, 0x64, 0xDC)
GRAY   = RGBColor(0x5A, 0x5A, 0x5A)
LGRAY  = RGBColor(0x8A, 0x90, 0x9E)
WHITE  = RGBColor(0xFF, 0xFF, 0xFF)
GREEN  = RGBColor(0x28, 0x8C, 0x5A)
AMBER  = RGBColor(0xBE, 0x78, 0x14)
LIGHT  = RGBColor(0xF1, 0xF3, 0xF8)
DARK_TXT = RGBColor(0x22, 0x22, 0x22)

AUTHOR = "Victoria Dowana"
DATE_STR = "September 2026"

SLIDES = [
    {
        "kind": "title",
        "title": "The Asem System",
        "subtitle": (
            "Real-Time Speech Recognition and Semantic Retrieval for "
            "Twi-Language Scripture Detection"
        ),
        "tagline": (
            "A case study in low-resource ASR fine-tuning, contrastive "
            "sentence embeddings, and LLM-assisted retrieval"
        ),
    },
    {
        "kind": "agenda",
        "title": "Outline",
        "items": [
            "1. Introduction & Motivation",
            "2. Problem Statement & Objectives",
            "3. Background",
            "4. Literature Review: BERT and Twi Modelling",
            "5. Literature Review: BERT to Sentence Embeddings",
            "6. System Architecture",
            "7. Speech Recognition: Base Model",
            "8. Speech Recognition: Fine-Tuning",
            "9. Speech Recognition: Streaming Policy",
            "10. Scripture Detection Pipeline",
            "11. Semantic Retrieval: Base Embedding Model",
            "12. Semantic Retrieval: Fine-Tuning",
            "13. LLM Re-Ranking Layer",
            "14. Case Study: Embedding vs. + LLM",
            "15. Challenges I — Data & Infrastructure",
            "16. Challenges II — Model Behaviour & Retrieval",
            "17. Findings, Limitations & Future Work",
            "18. Conclusion",
            "19. References",
        ],
    },
    {
        "kind": "content",
        "title": "Introduction & Motivation",
        "bullets": [
            "Ghanaian church services are commonly conducted in Twi, with the preacher "
            "citing or paraphrasing Bible passages throughout a live sermon.",
            "Locating the correct verse and displaying it to the congregation is "
            "traditionally a manual task: an operator listens, guesses the reference, "
            "and searches for it by hand — a process that is slow and error-prone under "
            "the time pressure of a live service.",
            "Twi (Akan) is, in the terminology of speech and language technology, a "
            "low-resource language: existing consumer speech-recognition and text-"
            "embedding models are not tuned for it out of the box.",
            "This project's goal was to build a hands-free pipeline that listens to a "
            "live sermon, transcribes it, identifies the Bible verse being cited, and "
            "hands the operator a ready-made suggestion to display — as a school "
            "demonstration project.",
        ],
    },
    {
        "kind": "content",
        "title": "Problem Statement & Objectives",
        "bullets": [
            "The task decomposes into three coupled sub-problems, each requiring a "
            "distinct technique:",
            "\tSpeech recognition — transcribing spoken Twi accurately enough to be "
            "useful downstream, despite the language's limited training data.",
            "\tSemantic retrieval — matching a noisy, paraphrased transcript against "
            "the correct verse among 31,104 candidates in the Twi Bible, without "
            "requiring an exact quotation.",
            "\tSystem integration — moving audio to a displayed verse in real time, "
            "with a human operator kept in the loop rather than replaced by it.",
            "Objectives: (1) fine-tune an ASR model for Twi; (2) fine-tune a sentence-"
            "embedding model for verse retrieval; (3) combine both behind a layered "
            "detection pipeline; (4) diagnose and resolve the failure modes that "
            "emerge only once the system runs end-to-end.",
        ],
    },
    {
        "kind": "content",
        "title": "Background",
        "bullets": [
            "Twi (Akan) is spoken by an estimated 9–17 million people in Ghana and its "
            "diaspora, but remains a low-resource language for speech and language "
            "technology — no production-grade automatic speech recogniser or sentence-"
            "embedding model exists for it off the shelf.",
            "The task this project automates — listen to a live sermon, detect the Bible "
            "verse being quoted or paraphrased, and display it to the congregation — "
            "already has commercial attempts: SmartVerses, Pewbeam, PrayerKey Live, "
            "EasyVerse, QuickVerse, and Logos Proclaim.",
            "All of these advertise paraphrase-tolerant detection, which confirms that "
            "matching noisy spoken input against source text is the crux of the "
            "application — but only one (EasyVerse) discloses any technical detail "
            "(a commercial English recogniser biased toward the 66 Bible book names).",
            "None of these existing systems supports a Ghanaian language, publishes an "
            "evaluation, or documents its matching method — leaving a documented, "
            "evaluated pipeline for Twi as an open gap this project addresses.",
            "The project sits at the intersection of four active research areas: "
            "streaming/real-time speech recognition, ASR for low-resource African "
            "languages, retrieval of text from noisy speech transcripts, and LLM-based "
            "correction and re-ranking of that retrieval.",
        ],
    },
    {
        "kind": "content",
        "title": "Literature Review — BERT and Twi Language Modelling",
        "bullets": [
            "BERT (Devlin et al., 2019) introduced masked-language-model pre-training: "
            "a transformer learns bidirectional word representations by predicting "
            "randomly masked tokens over a large unlabelled corpus — the architecture "
            "underlying ABENA, the base embedding model this project fine-tunes.",
            "Low-resource African-language adaptation follows two competing recipes. "
            "AfriBERTa (Ogueji et al., 2021) pre-trains a small transformer from "
            "scratch on modest amounts of text across 11 African languages; AfroXLMR "
            "(Alabi et al., 2022) instead adapts an existing large multilingual model "
            "(XLM-R) to African languages via continued pre-training — multilingual "
            "adaptive fine-tuning (MAFT).",
            "\tABENA (Ghana-NLP; Azunre et al., 2021†) follows the second recipe for "
            "Twi specifically: adapting a pre-trained BERT to Asante Twi via continued "
            "masked-language-model pre-training, producing "
            "Ghana-NLP/abena-base-asante-twi-uncased — a 768-hidden, ~110M-parameter "
            "BERT — the exact base model this project builds on.",
            "This project's own model card records the base model's architecture "
            "directly: standard BERT-base dimensions (768 hidden size, 512 max "
            "position embeddings), confirming it is a masked-language model, not "
            "already a sentence encoder — the gap the next slide addresses.",
        ],
    },
    {
        "kind": "content",
        "title": "Literature Review — From BERT to Sentence Embeddings",
        "bullets": [
            "A masked-language model like ABENA is trained to predict words, not to "
            "produce sentence-level similarity — its raw, mean-pooled embeddings are "
            "anisotropic, so unrelated sentences score deceptively similar and cosine "
            "similarity carries little retrieval signal on its own.",
            "Sentence-BERT (Reimers & Gurevych, 2019) fixes exactly this: fine-tuning "
            "a BERT-family model with a siamese/contrastive objective so cosine "
            "similarity becomes a meaningful distance in embedding space — the recipe "
            "this project applies to ABENA.",
            "\tThe specific objective used is (Cached)MultipleNegativesRankingLoss "
            "(Gao et al., 2021) — an in-batch-negatives contrastive loss that scales "
            "the effective number of negative examples under limited GPU memory; this "
            "is the loss recorded in this project's own fine-tuned model card.",
            "Result, taken directly from that model's own training log: fine-tuning "
            "ABENA this way raised closed-set retrieval accuracy from near chance to "
            "cosine top-1 accuracy 0.965 (dev) / 0.953 (test) on its own held-out "
            "verse-retrieval benchmark — the fix for the anisotropy problem above.",
            "Positioning: this project is an application of an established recipe "
            "(adapt BERT → fix anisotropy via contrastive fine-tuning) to a base "
            "model and a target task — Twi scripture retrieval — neither of which "
            "the source literature evaluates directly.",
        ],
    },
    {
        "kind": "diagram",
        "title": "System Architecture",
        "nodes": [
            "Microphone / Audio File",
            "ASR Worker — fine-tuned MMS adapter (Twi)",
            "Kafka topic: twi-transcription",
            "Scripture Detection Pipeline (layered scanner + optional LLM re-ranker)",
            "Kafka topic: scripture-hits  →  WebSocket broadcast",
            "Operator Dashboard  +  Audience Display Screens",
        ],
        "note": (
            "ASR is hot-swappable at runtime between mock, on-device, and external-API "
            "backends; the detection pipeline is likewise mode-switchable for testing."
        ),
    },
    {
        "kind": "content",
        "title": "Speech Recognition — Base Model",
        "bullets": [
            "Base model: facebook/mms-1b-all — Meta's Massively Multilingual Speech "
            "(MMS) model, a Wav2Vec2-based acoustic model with roughly one billion "
            "parameters, covering approximately 1,100 languages (Pratap et al., 2024).",
            "MMS uses an adapter-based architecture: a single large backbone is shared "
            "across every language, and each language is served by a small, dedicated "
            "adapter layer stacked on top of it.",
            "The Akan/Twi adapter (\"aka\") accounts for roughly 2.2 million parameters — "
            "about 0.2% of the full model — while the ~1B-parameter backbone stays "
            "frozen.",
            "Practical consequence: the project did not need to train a speech model "
            "from scratch. Only the small, language-specific adapter needed fine-tuning "
            "for the target domain — sermon speech.",
        ],
    },
    {
        "kind": "table",
        "title": "Speech Recognition — Fine-Tuning",
        "intro": [
            "Dataset: an Asante-Twi Bible speech corpus — 21,348 training pairs, 217 "
            "held-out for validation, 64 for final test — each a short audio clip "
            "paired with its verbatim Twi transcript.",
            "Method: CTC fine-tuning of only the \"aka\" adapter (backbone frozen); "
            "effective batch size 8 (batch 2 × gradient accumulation 4), learning rate "
            "1e-3, evaluated every 200 steps against the validation split.",
            "Two methodological bugs were found and fixed during development: the "
            "learning-rate schedule was silently resetting every training session "
            "instead of annealing continuously, and the adapter's weights were being "
            "re-randomized on every resume — both fixed by moving to one continuous "
            "training run.",
        ],
        "table_title": "Validation word error rate (WER) over training",
        "headers": ["Training step", "Epoch", "Eval loss", "Eval WER"],
        "rows": [
            ["200", "0.3", "0.518", "35.0%"],
            ["1,000", "1.5", "0.437", "26.6%"],
            ["2,400", "3.7", "0.392", "22.6%"],
            ["4,000", "6.1", "0.389", "19.9%"],
            ["6,580 (final)", "20.0", "0.372", "17.0%"],
        ],
    },
    {
        "kind": "content",
        "title": "Speech Recognition — Streaming Policy: VAD vs. LocalAgreement",
        "bullets": [
            "Macháček et al. (2023) establish the standard live-transcription "
            "architecture for Whisper-family models by combining two independent "
            "mechanisms: a voice-activity-detection (VAD) gate and LocalAgreement-2.",
            "\tSilero VAD (2021) — gates out silent/non-speech audio before it ever "
            "reaches the model. Cheap: it adds no re-decoding cost and, because it "
            "only discards silence, no risk of losing real speech content.",
            "\tLocalAgreement-2 — re-decodes a growing audio buffer repeatedly and "
            "commits a word only once two consecutive passes agree on it, "
            "eliminating the hallucination and repetition artefacts an unconstrained "
            "streaming decoder is prone to.",
            "This project runs VAD on, LocalAgreement off (VAD_ENABLED=true, "
            "LA_ENABLED=false in .env) — a deliberate asymmetry, not an oversight.",
            "\tCost: this project's own LocalAgreement step re-transcribes the "
            "entire growing segment (not just the new audio) on every ~2-second "
            "pass, up to a 12-second cap — compute grows with segment length, "
            "directly working against the sub-1-second inference latency this "
            "project separately optimised for on the direct path.",
            "\tRisk: the same mechanism has a documented \"dropped tail\" failure — "
            "when a segment is force-reset (by a pause or the 12-second cap) before "
            "its trailing words are double-confirmed, those words are discarded "
            "rather than emitted, a real content-loss risk on top of the extra cost.",
            "VAD alone captures most of the practical benefit — Whisper/MMS-family "
            "hallucination is dominated by silent-audio artefacts (Koenecke et al., "
            "2024) — without LocalAgreement's added latency or its risk of silently "
            "dropping real speech.",
        ],
    },
    {
        "kind": "content",
        "title": "Scripture Detection Pipeline",
        "bullets": [
            "The transcript stream is handed to a layered, cascade-style detector: "
            "cheapest and most reliable checks run first, and the first layer to "
            "produce a confident match wins.",
            "\tLayer 0 — anchor phrases: exact, hardcoded high-confidence phrasings.",
            "\tLayer 1 — gazetteer: regex plus semantic matching of book names, "
            "tolerant of typos and unlisted spelling variants.",
            "\tLayer 3 — content-vector search: FAISS nearest-neighbour search over "
            "verse embeddings, for paraphrased or partially quoted speech.",
            "\tLayer 4/6 — quote-boundary detection and direct fuzzy database matching, "
            "for near-verbatim quotations.",
            "A rolling buffer of recent words (or, in an alternate mode, a sliding "
            "window of recent ASR chunks) is kept per session, so a citation split "
            "across two transcript chunks can still be recognised whole.",
        ],
    },
    {
        "kind": "content",
        "title": "Semantic Retrieval — Base Embedding Model",
        "bullets": [
            "Task: map a noisy, paraphrased Twi transcript onto the single correct "
            "verse among 31,104 candidates, via nearest-neighbour search over a FAISS "
            "index of pre-computed verse embeddings.",
            "Base model: Ghana-NLP/abena-base-asante-twi-uncased — a BERT-style masked-"
            "language model (~110M parameters) pre-trained for Asante Twi.",
            "Key limitation: ABENA was trained only to fill in blanked-out words, not "
            "to produce sentence-level similarity scores. Its raw pooled embeddings are "
            "anisotropic — almost any two unrelated sentences score roughly 87% "
            "similar — leaving essentially no usable signal for verse retrieval.",
            "This mirrors a well-documented property of raw BERT embeddings in the "
            "broader sentence-embedding literature (Reimers & Gurevych, 2019), and "
            "motivates fine-tuning rather than using the base model as-is.",
        ],
    },
    {
        "kind": "table",
        "title": "Semantic Retrieval — Fine-Tuning",
        "intro": [
            "Method: contrastive fine-tuning with MultipleNegativesRankingLoss — each "
            "training batch treats every other pair as a negative, pulling a matching "
            "(spoken wording, verse) pair together in embedding space while pushing "
            "mismatched pairs apart.",
            "Training data: roughly 21,000 (ASR-style wording → verse) pairs; batch "
            "size 64, 3 epochs, learning rate 2e-5, 10% warm-up.",
            "Result: top-1 retrieval accuracy on the trained task rose sharply, but the "
            "gain did not transfer evenly to every failure mode — see below.",
        ],
        "table_title": "Retrieval rank of the correct verse, base vs. fine-tuned model",
        "headers": ["Test case", "Base model rank", "Fine-tuned rank"],
        "rows": [
            ["Top-1 accuracy (closed-set eval)", "0.61 (test)", "0.84 (test)"],
            ["Clean paraphrase", "1", "1  (unchanged)"],
            ["Near-verbatim verse", "1", "1  (unchanged)"],
            ["Garbled ASR chunk (real noise)", "979", "2,429  (worse)"],
            ["Garbled ASR + paraphrase combined", "380", "921  (worse)"],
        ],
    },
    {
        "kind": "content",
        "title": "LLM Re-Ranking Layer",
        "bullets": [
            "An optional tier shown the top FAISS candidates plus recent transcript "
            "context; it either selects one of them or names its own reference.",
            "Two-stage prompting: the model is first asked to identify the passage "
            "independently, from meaning alone, before being shown the retrieved "
            "candidates to compare against — reducing anchoring on a poor candidate "
            "list.",
            "Session memory: a rolling history of prior turns' decisions, plus a "
            "separate rolling buffer of raw recent words — so the model retains sermon "
            "context even on a turn where none of the retrieved candidates are correct.",
            "Guardrails added during development: the model's own reported confidence "
            "is used (rather than a hardcoded value); self-named references receive a "
            "conservative fixed confidence; and a digit-vs-self-named-book parsing "
            "ambiguity (e.g. \"1 Samuel 20:20\" being misread as a digit choice) was "
            "identified and corrected.",
        ],
    },
    {
        "kind": "case_study_table",
        "title": "Case Study: Embedding Alone vs. + LLM",
        "caption": (
            "Live end-to-end trace, real-time LLM mode (gpt-realtime-2.1), 10 consecutive "
            "ASR chunks, one session. “Embedding alone” is the top FAISS candidate before "
            "the LLM is consulted; “+ LLM” is what the pipeline actually emitted afterward."
        ),
        "headers": ["#", "ASR chunk (Twi)", "Embedding alone (top FAISS)", "+ LLM (what was emitted)"],
        "rows": [
            ["1", "saa kasa bebree yɛɛ wɔtorɔ sem yin", "Mateo 8:30 — 8.3%", "No hit (LLM: NONE)"],
            ["2", "asekyerɛ nyinaa no sɛ papa biawo", "Hesekiel 10:10 — 34.5%", "No hit (LLM: NONE)"],
            ["3", "wotu kwan na wɔgyaa hea anaa no hwɛsofoɔ", "Hesekiel 32:19 — 21.5%", "Luka 10:35 — 90% (LLM overrode FAISS — wrong)"],
            ["4", "naa talen sɛ wɔn wia so kerɛ wɔn mpo sɛ wɔmfa nkɔyɛ", "Nnwom 73:19 — 21.2%", "No hit (LLM: NONE)"],
            ["5", "tmmbura a wɔkɔeɛ noɔdi ɛkan yɛ maane num", "Luka 24:28 — 26.4%", "Mateo 25:16 — 90% (LLM overrode FAISS — correct)"],
            ["6", "ɛbaaho nte ɔmaana 1u nɔtɔ se nʼɔmannbie bier nke aho", "1 Ahemfo 7:43 — 12.4%", "No hit (LLM: NONE)"],
            ["7", "ɔnyaanan na neyɛmaa no baako no ɔhwɛeɛ ne si", "Hiob 20:13 — 26.8%", "Mateo 25:18 — 90% (LLM overrode FAISS — correct)"],
            ["8", "kɔsie i nʼ agya ne baeɛ none sum", "Mmebusɛm 20:20 — 45.2%", "Mmebusɛm 20:20 — 45.2% (LLM said NONE; FAISS emitted anyway — wrong)"],
            ["9", "ete na neɛ ɔka kyerɛɛ wɔn nyina ne sɛ wo a bemaa wʼanum", "Luka 2:50 — 32.1%", "No hit (LLM: NONE)"],
            ["10", "nunkaah nsranka n abie ngo de bia aka ho nsranka", "Salomo Nnwom 6:7 — 35.6%", "Mateo 25:15 — 90% (LLM overrode FAISS — correct)"],
        ],
    },
    {
        "kind": "content",
        "title": "Challenges I — Data & Infrastructure",
        "tag": "RESOLVED",
        "bullets": [
            "Bible database corruption: a chapter-counter bug in the original database "
            "build had corrupted the chapter numbers of 11 books and left 5 entire "
            "books silently merged into others with no book label of their own. "
            "Diagnosed via structural verse-reset analysis and repaired verse-by-verse.",
            "Thread-count regression: loading the Silero voice-activity-detection model "
            "silently reset PyTorch's global CPU thread count as a side effect, undoing "
            "an earlier performance fix — found by instrumenting thread counts before "
            "and after model construction.",
            "Mono-audio bug: file-based transcription was reading only the left audio "
            "channel, silently discarding the right channel of stereo recordings — "
            "fixed with a proper multi-channel downmix.",
        ],
    },
    {
        "kind": "content",
        "title": "Challenges II — Model Behaviour & Retrieval",
        "tag": "PARTIALLY RESOLVED",
        "bullets": [
            "Reasoning-model token budget: several newer language models returned "
            "empty output when used for re-ranking, because a shared token budget was "
            "consumed entirely by hidden \"reasoning\" tokens before any visible answer "
            "could be produced.",
            "Statelessness: the LLM re-ranker originally judged every transcript chunk "
            "in complete isolation, with no memory of the sermon so far — identified as "
            "a major source of wrong answers and resolved with per-session history.",
            "Central empirical finding: across every embedding model tested, a clean "
            "paraphrase reliably retrieves the correct verse at rank 1. The dominant "
            "cause of retrieval failure is ASR transcription noise, not paraphrasing "
            "or the choice of embedding model — a conclusion that reframed where "
            "further effort should go.",
        ],
    },
    {
        "kind": "content",
        "title": "Findings, Limitations & Future Work",
        "bullets": [
            "Findings: adapter fine-tuning cut ASR word error rate from 35% to 17% on "
            "the target domain; contrastive fine-tuning fixed the embedding model's "
            "core retrieval signal on its trained task — but overall system accuracy is "
            "now bottlenecked by ASR quality, not by the retrieval or scanning layers.",
            "Limitations: no controlled end-to-end accuracy study has yet been run on "
            "live sermon audio; several large-language-model providers behaved "
            "inconsistently under re-ranking; there is no automated test suite, only "
            "manual and ad-hoc test scripts.",
            "Future work: upstream ASR-error correction (a lexical-correction module "
            "has been built but is not yet wired into the live pipeline); further ASR "
            "fine-tuning passes on more sermon-style audio; resolving the remaining "
            "language-model provider quirks; visual and UX polish for the audience "
            "display screens.",
        ],
    },
    {
        "kind": "content",
        "title": "Conclusion",
        "bullets": [
            "The Asem System demonstrates that a full real-time pipeline — speech "
            "recognition, semantic retrieval, and human-in-the-loop display — can be "
            "assembled for a low-resource language by fine-tuning small adapters and "
            "embedding heads on top of existing multilingual and monolingual "
            "foundation models, rather than training new models from scratch.",
            "The central methodological lesson: once a pipeline runs end-to-end, "
            "measuring where errors actually originate matters more than assuming it — "
            "here, the dominant failure mode traced back to ASR noise, not to the "
            "retrieval or ranking stages that received the most tuning attention.",
            "This places the project's contribution precisely where the literature "
            "review identified the gap: a documented, evaluated scripture-detection "
            "pipeline for a low-resource language, where none previously existed.",
        ],
    },
    {
        "kind": "references",
        "title": "References",
        "items": [
            "Alabi, J. O., et al. (2022). Adapting Pre-trained Language Models to "
            "African Languages via Multilingual Adaptive Fine-Tuning. COLING. "
            "(AfroXLMR)",
            "Azunre, P., et al. (2021†). Contextual Text Embeddings for Twi. Ghana "
            "NLP. (introduces ABENA/BAKO — verify against primary source)",
            "Baevski, A., Zhou, H., Mohamed, A., and Auli, M. (2020). wav2vec 2.0: A "
            "Framework for Self-Supervised Learning of Speech Representations. NeurIPS.",
            "Devlin, J., Chang, M.-W., Lee, K., and Toutanova, K. (2019). BERT: "
            "Pre-training of Deep Bidirectional Transformers for Language "
            "Understanding. NAACL.",
            "Gao, L., Zhang, Y., Han, J., and Callan, J. (2021). Scaling Deep "
            "Contrastive Learning Batch Size under Memory Limited Setup. arXiv.",
            "Ghana NLP. abena-base-asante-twi-uncased (pre-trained Twi BERT model card).",
            "Johnson, J., Douze, M., and Jégou, H. (2019). Billion-Scale Similarity "
            "Search with GPUs. (FAISS)",
            "Koenecke, A., et al. (2024). Careless Whisper: Speech-to-Text "
            "Hallucination Harms. ACM FAccT.",
            "Macháček, D., Dabre, R., and Bojar, O. (2023). Turning Whisper into "
            "Real-Time Transcription System. IJCNLP-AACL. (VAD + LocalAgreement-2)",
            "Ogueji, K., Zhu, Y., and Lin, J. (2021). Small Data? No Problem! "
            "Exploring the Viability of Pretrained Multilingual Language Models for "
            "Low-Resourced Languages. MRL Workshop. (AfriBERTa)",
            "Pratap, V., et al. (2024). Scaling Speech Technology to 1,000+ Languages. "
            "JMLR. (MMS)",
            "Reimers, N., and Gurevych, I. (2019). Sentence-BERT: Sentence Embeddings "
            "using Siamese BERT-Networks. EMNLP.",
            "Silero Team. (2021). Silero VAD: Pre-Trained Enterprise-Grade Voice "
            "Activity Detector.",
        ],
    },
]


def set_cell_text(cell, text, *, bold=False, size=13, color=DARK_TXT, align=PP_ALIGN.LEFT, fill=None):
    if fill is not None:
        cell.fill.solid()
        cell.fill.fore_color.rgb = fill
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    cell.margin_left = Inches(0.12)
    cell.margin_right = Inches(0.12)
    cell.margin_top = Inches(0.05)
    cell.margin_bottom = Inches(0.05)
    tf = cell.text_frame
    tf.word_wrap = True
    tf.text = text
    p = tf.paragraphs[0]
    p.alignment = align
    p.font.size = Pt(size)
    p.font.bold = bold
    p.font.color.rgb = color


def add_header(slide, title, tag=None):
    title_box = slide.shapes.add_textbox(Inches(0.6), Inches(0.4), Inches(10.5), Inches(0.9))
    tf = title_box.text_frame
    tf.word_wrap = True
    tf.text = title
    p = tf.paragraphs[0]
    p.font.size = Pt(28)
    p.font.bold = True
    p.font.color.rgb = NAVY

    if tag:
        tag_colors = {
            "RESOLVED": GREEN,
            "PARTIALLY RESOLVED": AMBER,
            "IN PROGRESS": BLUE,
        }
        tag_color = tag_colors.get(tag, GRAY)
        box = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(10.5), Inches(0.48), Inches(2.2), Inches(0.42))
        box.fill.solid()
        box.fill.fore_color.rgb = tag_color
        box.line.fill.background()
        box.shadow.inherit = False
        tf2 = box.text_frame
        tf2.word_wrap = False
        tf2.text = tag
        p2 = tf2.paragraphs[0]
        p2.alignment = PP_ALIGN.CENTER
        p2.font.size = Pt(12)
        p2.font.bold = True
        p2.font.color.rgb = WHITE

    rule = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.6), Inches(1.2), Inches(1.6), Pt(4))
    rule.fill.solid()
    rule.fill.fore_color.rgb = BLUE
    rule.line.fill.background()
    rule.shadow.inherit = False


def add_bullets(slide, bullets, top=Inches(1.55), height=Inches(5.6), font_size=17):
    body = slide.shapes.add_textbox(Inches(0.7), top, Inches(11.9), height)
    tf = body.text_frame
    tf.word_wrap = True
    first = True
    for bullet in bullets:
        is_sub = bullet.startswith("\t")
        text = bullet[1:] if is_sub else bullet
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.text = ("‣  " if is_sub else "•  ") + text
        p.level = 0
        p.font.size = Pt(font_size - 2.5 if is_sub else font_size)
        p.font.color.rgb = GRAY if is_sub else DARK_TXT
        p.space_after = Pt(8 if is_sub else 12)
        if is_sub:
            p.font.italic = False


def build():
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    for spec in SLIDES:
        slide = prs.slides.add_slide(blank)
        bg = slide.background
        bg.fill.solid()
        bg.fill.fore_color.rgb = WHITE
        kind = spec["kind"]

        # ── Title slide ──────────────────────────────────────────────────
        if kind == "title":
            band = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
            band.fill.solid()
            band.fill.fore_color.rgb = NAVY
            band.line.fill.background()
            band.shadow.inherit = False

            rule = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1), Inches(2.15), Inches(2.2), Pt(5))
            rule.fill.solid()
            rule.fill.fore_color.rgb = BLUE
            rule.line.fill.background()
            rule.shadow.inherit = False

            box = slide.shapes.add_textbox(Inches(1), Inches(2.35), Inches(11.3), Inches(1.1))
            tf = box.text_frame
            tf.word_wrap = True
            tf.text = spec["title"]
            p = tf.paragraphs[0]
            p.font.size = Pt(46)
            p.font.bold = True
            p.font.color.rgb = WHITE

            sub = slide.shapes.add_textbox(Inches(1), Inches(3.35), Inches(11.0), Inches(1.3))
            tf2 = sub.text_frame
            tf2.word_wrap = True
            tf2.text = spec["subtitle"]
            p2 = tf2.paragraphs[0]
            p2.font.size = Pt(21)
            p2.font.color.rgb = RGBColor(0xC9, 0xD3, 0xEA)

            tag = slide.shapes.add_textbox(Inches(1), Inches(4.55), Inches(11.0), Inches(0.8))
            tf3 = tag.text_frame
            tf3.word_wrap = True
            tf3.text = spec["tagline"]
            p3 = tf3.paragraphs[0]
            p3.font.size = Pt(15)
            p3.font.italic = True
            p3.font.color.rgb = LGRAY

            byline = slide.shapes.add_textbox(Inches(1), Inches(6.4), Inches(11.0), Inches(0.6))
            tf4 = byline.text_frame
            tf4.text = f"{AUTHOR}  ·  {DATE_STR}  ·  Academic project presentation"
            p4 = tf4.paragraphs[0]
            p4.font.size = Pt(13)
            p4.font.color.rgb = RGBColor(0x9A, 0xA4, 0xC0)
            continue

        # ── Agenda slide ─────────────────────────────────────────────────
        if kind == "agenda":
            add_header(slide, spec["title"])
            items = spec["items"]
            mid = (len(items) + 1) // 2
            col1, col2 = items[:mid], items[mid:]
            for col_idx, col in enumerate((col1, col2)):
                box = slide.shapes.add_textbox(
                    Inches(0.7 + col_idx * 6.0), Inches(1.7), Inches(5.6), Inches(5.4)
                )
                tf = box.text_frame
                tf.word_wrap = True
                for i, item in enumerate(col):
                    p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                    p.text = item
                    p.font.size = Pt(18)
                    p.font.color.rgb = DARK_TXT
                    p.space_after = Pt(16)
            continue

        # ── References slide: two columns like the agenda, but smaller
        # font and tighter spacing since each entry is a full citation
        # line rather than a short menu item.
        if kind == "references":
            add_header(slide, spec["title"])
            items = spec["items"]
            mid = (len(items) + 1) // 2
            col1, col2 = items[:mid], items[mid:]
            for col_idx, col in enumerate((col1, col2)):
                box = slide.shapes.add_textbox(
                    Inches(0.6 + col_idx * 6.15), Inches(1.5), Inches(5.9), Inches(5.7)
                )
                tf = box.text_frame
                tf.word_wrap = True
                for i, item in enumerate(col):
                    p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                    p.text = item
                    p.font.size = Pt(11.5)
                    p.font.color.rgb = DARK_TXT
                    p.space_after = Pt(11)
            continue

        # ── Diagram slide ────────────────────────────────────────────────
        if kind == "diagram":
            add_header(slide, spec["title"])
            nodes = spec["nodes"]
            n = len(nodes)
            box_h = Inches(0.72)
            gap = Inches(0.18)
            total_h = box_h * n + gap * (n - 1)
            start_y = Inches(1.55)
            box_w = Inches(10.2)
            left = (prs.slide_width - box_w) / 2
            y = start_y
            for i, label in enumerate(nodes):
                shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, left, y, box_w, box_h)
                shape.fill.solid()
                shape.fill.fore_color.rgb = NAVY if i in (0, n - 1) else RGBColor(0xEB, 0xEF, 0xFA)
                shape.line.color.rgb = BLUE
                shape.line.width = Pt(1.25)
                shape.shadow.inherit = False
                tf = shape.text_frame
                tf.word_wrap = True
                tf.text = label
                p = tf.paragraphs[0]
                p.alignment = PP_ALIGN.CENTER
                p.font.size = Pt(15)
                p.font.bold = i in (0, n - 1)
                p.font.color.rgb = WHITE if i in (0, n - 1) else NAVY

                if i < n - 1:
                    arrow_y = y + box_h + Emu(1)
                    arrow = slide.shapes.add_shape(
                        MSO_SHAPE.DOWN_ARROW,
                        left + box_w / 2 - Inches(0.11),
                        arrow_y,
                        Inches(0.22),
                        gap,
                    )
                    arrow.fill.solid()
                    arrow.fill.fore_color.rgb = BLUE
                    arrow.line.fill.background()
                    arrow.shadow.inherit = False
                y = y + box_h + gap

            note = slide.shapes.add_textbox(Inches(0.9), Inches(6.85), Inches(11.5), Inches(0.55))
            tf = note.text_frame
            tf.word_wrap = True
            tf.text = spec["note"]
            p = tf.paragraphs[0]
            p.font.size = Pt(12)
            p.font.italic = True
            p.font.color.rgb = GRAY
            continue

        # ── Table slide ──────────────────────────────────────────────────
        if kind == "table":
            add_header(slide, spec["title"])
            add_bullets(slide, spec["intro"], top=Inches(1.5), height=Inches(2.6), font_size=15.5)

            table_title = slide.shapes.add_textbox(Inches(0.7), Inches(4.2), Inches(11.5), Inches(0.35))
            tf = table_title.text_frame
            tf.text = spec["table_title"]
            p = tf.paragraphs[0]
            p.font.size = Pt(14)
            p.font.bold = True
            p.font.italic = True
            p.font.color.rgb = NAVY

            headers = spec["headers"]
            rows = spec["rows"]
            n_rows = len(rows) + 1
            n_cols = len(headers)
            table_top = Inches(4.6)
            table_w = Inches(11.5)
            row_h_in = min(0.5, (7.25 - 4.6) / n_rows)
            table_h = Inches(row_h_in * n_rows)
            gframe = slide.shapes.add_table(n_rows, n_cols, Inches(0.9), table_top, table_w, table_h)
            table = gframe.table
            for c in range(n_cols):
                table.columns[c].width = Inches(11.5 / n_cols)
            for c, h in enumerate(headers):
                set_cell_text(table.cell(0, c), h, bold=True, size=13, color=WHITE, align=PP_ALIGN.CENTER, fill=NAVY)
            for r, row in enumerate(rows, start=1):
                for c, val in enumerate(row):
                    fill = LIGHT if r % 2 == 0 else WHITE
                    set_cell_text(table.cell(r, c), val, size=13, align=(PP_ALIGN.CENTER if c else PP_ALIGN.LEFT), fill=fill)
            continue

        # ── Case-study table slide: full-width, no intro bullets — the ────
        # table itself (real log data) is the content, so it gets nearly the
        # whole slide instead of sharing space with a bullet block.
        if kind == "case_study_table":
            add_header(slide, spec["title"])

            caption = slide.shapes.add_textbox(Inches(0.7), Inches(1.32), Inches(11.9), Inches(0.55))
            tf = caption.text_frame
            tf.word_wrap = True
            tf.text = spec["caption"]
            p = tf.paragraphs[0]
            p.font.size = Pt(12.5)
            p.font.italic = True
            p.font.color.rgb = GRAY

            headers = spec["headers"]
            rows = spec["rows"]
            n_rows = len(rows) + 1
            table_top_in = 1.95
            bottom_bound_in = 7.3
            row_h_in = min(0.5, (bottom_bound_in - table_top_in) / n_rows)
            table_h = Inches(row_h_in * n_rows)
            table_w = Inches(11.7)
            col_widths_in = [0.45, 3.55, 2.55, 5.15]  # #, ASR chunk, embedding alone, + LLM
            gframe = slide.shapes.add_table(
                n_rows, len(headers), Inches(0.8), Inches(table_top_in), table_w, table_h
            )
            table = gframe.table
            for c, w in enumerate(col_widths_in):
                table.columns[c].width = Inches(w)
            for c, h in enumerate(headers):
                set_cell_text(table.cell(0, c), h, bold=True, size=11.5, color=WHITE, align=PP_ALIGN.CENTER, fill=NAVY)
            for r, row in enumerate(rows, start=1):
                fill = LIGHT if r % 2 == 0 else WHITE
                for c, val in enumerate(row):
                    align = PP_ALIGN.CENTER if c == 0 else PP_ALIGN.LEFT
                    set_cell_text(table.cell(r, c), val, size=9.5, align=align, fill=fill)
            continue

        # ── Standard content slide ───────────────────────────────────────
        add_header(slide, spec["title"], tag=spec.get("tag"))
        add_bullets(slide, spec["bullets"])

    prs.save(OUTPUT)
    print(f"Saved {OUTPUT} ({len(SLIDES)} slides)")


if __name__ == "__main__":
    build()
