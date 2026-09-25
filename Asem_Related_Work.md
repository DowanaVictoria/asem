# Related Work

The Asem system sits at the intersection of four research areas: real-time
(streaming) automatic speech recognition, automatic speech recognition for
low-resource languages, retrieval of textual content from noisy speech
transcripts, and the use of large language models to correct and re-rank that
retrieval. This chapter reviews prior work in each area, with particular
attention to the design decisions that recur across systems and to the points at
which the published solutions do not transfer cleanly to the setting Asem
targets: continuously spoken, code-switched Twi sermon speech matched against a
full Twi Bible.

> **Note on citations.** Author–year keys marked with a dagger (†) are drawn from
> paper titles and venues and should be verified against the primary source
> before final submission; the remainder are established references.

## 2.1 Real-Time and Streaming Speech Recognition

Most high-accuracy ASR models, including Whisper (Radford et al., 2023) and the
wav2vec 2.0 / MMS family (Baevski et al., 2020; Pratap et al., 2024), are trained
and evaluated as *offline* systems: they consume a complete utterance and emit a
complete transcript. Deploying such a model in a live setting requires a
*streaming policy* that decides, as audio arrives, which words are stable enough
to emit and which may still change.

**LocalAgreement.** The dominant lightweight policy is *LocalAgreement-n*
(Liu et al., 2020†), which commits a word only once *n* successive decoding passes
over a growing audio buffer agree on it. Macháček et al. (2023) apply
LocalAgreement-2 to Whisper in their *whisper-streaming* system and establish the
architecture that Asem's ASR worker follows: repeatedly re-decode an audio
buffer, confirm the longest common prefix across two consecutive passes, and emit
only confirmed words. Their reported operating point — roughly 3.3 s latency at a
word error rate within 0.2 percentage points of the offline model — is the
practical benchmark for this class of system.

**Buffer and context management.** whisper-streaming's second contribution is a
set of rules for keeping the re-decoded buffer bounded without harming quality.
The buffer is trimmed at sentence-ending punctuation so that it always begins at
a sentence boundary, since Whisper degrades sharply mid-sentence; a hard cap
(30 s) forces a trim to the last Whisper-marked segment if no sentence boundary
has appeared; and up to 200 words of previously confirmed text are fed back as a
decoder prompt so that context survives each trim. Asem's scanner-side buffer, by
contrast, is trimmed purely by word count and is reset without carrying context
forward — a simplification whose cost is analysed in Chapter [X].

**Simultaneous translation policies.** The streaming ASR problem is closely
related to simultaneous machine translation, where the *wait-k* policy (Ma et
al., 2019) has the system remain a fixed *k* tokens behind the speaker, trading a
bounded latency for a guarantee that a small confirmed buffer always exists. The
simultaneous-translation literature also formalises *commit-then-stop*: once an
output token is emitted it cannot be retracted, so any token still unconfirmed
when the system is forced to flush is lost. This is the general form of the
"dropped tail" behaviour that appears in Asem whenever a LocalAgreement segment
is force-reset before its trailing words are double-confirmed.

**Hallucination and voice activity detection.** Whisper is known to emit fluent
but entirely fabricated text on silent or low-energy audio, typically phrases
resembling its subtitle-heavy training data (Koenecke et al., 2024†). The
standard mitigation is a voice-activity-detection (VAD) gate — Silero VAD (Silero
Team, 2021) is the common choice — that suppresses decoding of non-speech chunks;
Asem uses this gate. More targeted approaches have since emerged: Calm-Whisper
(2025†) attributes the majority of non-speech hallucinations to three decoder
self-attention heads and suppresses them by fine-tuning only those heads,
reducing hallucination rates by roughly 84% without a separate VAD stage.

## 2.2 Automatic Speech Recognition for Low-Resource African Languages

Twi (Akan) is a low-resource language for ASR: transcribed speech is scarce and
no production-grade recogniser is publicly available. Two lines of work inform
Asem's ASR choices.

**Massively multilingual pre-training.** Whisper (Radford et al., 2023), XLS-R
(Babu et al., 2022), and MMS (Pratap et al., 2024) are pre-trained on hundreds to
thousands of languages and can be adapted to an unseen or under-served language
with a small amount of labelled data. A recent 13-language benchmark spanning
Akan and 1–400 hours of fine-tuning data (Benchmarking ASR for African Languages,
2025†) reports that MMS and w2v-BERT are the most data-efficient in the 1–10 hour
regime, XLS-R scales best as data grows, and Whisper is strongest at intermediate
data volumes. This finding motivates Asem's use of a fine-tuned MMS adapter
rather than a fine-tuned Whisper model for Twi.

**Error character, not just error rate.** The same benchmark observes
qualitatively that fine-tuned Whisper produces *fluent but misleading* errors —
grammatical, plausible substitutions — whereas wav2vec 2.0 / MMS produce *more
obvious but less interpretable* errors. For a pipeline whose next stage embeds
the transcript and retrieves a verse, this distinction matters: fluent-but-wrong
text still produces a confident (and wrong) embedding, whereas obvious garbage is
more likely to fall below a confidence threshold. Work on Whisper fine-tuning
strategy (Exploration of Whisper Fine-Tuning Strategies for Low-Resource ASR,
2024†) further recommends freezing lower encoder layers and avoiding
re-initialisation of upper layers when adapting to a low-resource language.

## 2.3 Retrieving Text from Noisy Speech Transcripts

Matching spoken content against a text corpus is the classical *spoken document
retrieval* (SDR) problem, studied since the TREC SDR track (Garofolo et al.,
2000). The track's central lesson — that retrieval is relatively robust to word
error once the vocabulary is in-domain — was drawn from broadcast news, a genre
with far lower error rates and far more lexical redundancy than a short spoken
query. For short, noisy queries the picture is worse.

**How much ASR error hurts.** Sidiropoulos et al. (2022†) show that for spoken
question answering, both sparse (lexical) and dense (embedding) passage retrieval
degrade substantially on ASR transcripts, with dense retrieval more robust than
sparse but neither adequate under realistic error. Studies on spoken content
retrieval reach the same conclusion (Improving Noise Robustness for Spoken
Content Retrieval, 2023†). Asem's own diagnostic experiments (Chapter [X])
reproduce this: off-the-shelf sentence embeddings — including a Twi-pre-trained
model and a large multilingual retrieval model — fail to rank the correct verse
in the top five for noisy spoken chunks, while succeeding on clean Twi text of
the same verses. The bottleneck is ASR noise, not corpus scale or a single weak
model.

**Classical mitigation: n-best lists and lattices.** The oldest and most
reliable remedy is to retrieve over multiple ASR hypotheses rather than the
single best one. Lattice- and n-best-based indexing (Saraçlar and Sproat, 2004;
Chelba et al., 2007†) exploits the fact that the correct word is frequently
present as a lower-ranked alternative. Modern work confirms the effect for
neural rankers: combining semi-supervised ASR with n-best early fusion closes
more than half of the manual-versus-ASR retrieval gap (Improving Noise Robustness
for Spoken Content Retrieval, 2023†).

**Training the retriever on noise.** A complementary approach fine-tunes the
retrieval model on deliberately corrupted or ASR-style text so that it learns to
treat recognition variants as equivalent. Interventional speech-noise injection
(2024†) is one such method; Sidiropoulos et al. (2022†) also recommend training
retrievers directly on ASR output. This is a different fine-tuning objective
from adapting an embedder for dialect or paraphrase similarity.

**Bypassing transcription entirely.** The most recent direction removes the ASR
stage from the retrieval path. SpeechRAG (Speech Retrieval-Augmented Generation
without ASR, 2025†) trains a lightweight adapter that projects a speech encoder's
(HuBERT) representations into the embedding space of a frozen text retriever,
supervised by distillation from the transcript's text embedding. It matches
ground-truth-transcript retrieval and outperforms cascaded ASR-then-retrieve
pipelines when word error rates reach 35–45%. No such system exists for Twi, and
building one would be a substantive contribution rather than an incremental
tuning step.

## 2.4 Language-Model Correction of ASR Output

Language models have long been used to *rescore* ASR n-best lists, selecting the
most linguistically probable hypothesis. Recent work reframes the task as
*generative error correction* (GER): rather than selecting among hypotheses, an
LLM is prompted or fine-tuned to *generate* the corrected transcript from the
n-best list. HyPoradise (Chen et al., 2023) introduces the benchmark and shows
large gains over rescoring; subsequent challenges and baselines extend GER to
open models and to speaker- and emotion-aware settings (Large Language
Model-Based Generative Error Correction, 2024†). Retrieval-augmented variants
(GEC-RAG, 2025†) supply the LLM with similar past corrections at inference time.

Two findings from this literature are directly relevant to Asem. First,
correction that improves *semantic* fidelity can leave word error rate unchanged
or slightly worse while still improving downstream task success — so a correction
stage feeding a retriever should be evaluated by whether the correct verse is
retrieved, not by WER. Second, stacking additional retrieval or reasoning hops on
top of noisy ASR can *amplify* rather than average out the upstream error (Better
Retrieval, Worse Robustness, 2026†), which bounds how many chained stages a
scanner pipeline should use. Asem's design — an LLM correction tier that cleans
the ASR fragment toward well-formed Twi before the embedding search — follows the
GER paradigm, and Asem's clean-text retrieval results predict that such
correction should recover much of the lost recall.

## 2.5 Large-Language-Model Re-Ranking for Retrieval

A now-standard architecture places a fast first-stage retriever (BM25 or a
bi-encoder) before an LLM re-ranker that reorders the top candidates. RankGPT
(Sun et al., 2023) demonstrated zero-shot *listwise* re-ranking, in which the LLM
receives the query and a window of candidates and emits a permutation; sliding
the window over a longer list yields a full ranking. Distilled open models such
as RankVicuna and RankZephyr (Pradeep et al., 2023) reproduce this quality
without a proprietary API, and Ma et al. (2023†) analyse the listwise formulation
in detail. The paradigms are commonly categorised as *pointwise* (score one
candidate at a time), *pairwise* (choose the better of two), and *listwise* (rank
a set jointly).

The consistent limitation is that an LLM re-ranker can only reorder the
candidates the first stage supplies: its effectiveness is capped by first-stage
recall (Sun et al., 2023). In Asem's setting, where the embedding stage fails to
place the correct verse anywhere in its candidate list for noisy input, a
re-ranker alone cannot help — it becomes useful only *after* the correction tier
of Section 2.4 restores first-stage recall.

## 2.6 Biblical Text Reuse and Quotation Detection

A separate literature addresses the detection of scriptural references in written
text. Manjavacas et al. (2019†) study automated detection of allusive biblical
text reuse, distinguishing verbatim citation from looser allusion and framing
detection as candidate generation followed by alignment. Classical pipelines
segment the source into overlapping n-grams, query a positional index of the
biblical corpus, and align candidates with morphology-aware scoring. Neural
methods have since been applied to the harder, paraphrastic cases: regression-fine-tuned
Sentence-BERT models detect parallel passages in Biblical Hebrew (MiqraBERT,
2026†). This work assumes clean written input and a well-resourced target
language; Asem's contribution is to carry the paraphrase-detection problem into a
low-resource language and a noisy spoken-input setting.

## 2.7 Automatic Scripture Presentation Systems

A small number of commercial products perform the end-to-end task Asem
implements — listen to a live sermon, detect the Bible verse being quoted or
paraphrased, and display it — including SmartVerses, Pewbeam, PrayerKey Live,
EasyVerse, QuickVerse, and Logos Proclaim. All advertise paraphrase-tolerant
detection, confirming that the FAISS-versus-LLM matching problem studied in this
thesis is the crux of the application. Only EasyVerse discloses any technical
detail, reporting the use of a commercial English recogniser (Deepgram Nova)
biased toward the 66 book names as key terms. None of these systems supports a
Ghanaian language, none publishes an evaluation, and none documents its matching
method — leaving a documented, evaluated pipeline for Twi as an open contribution.

## 2.8 Summary and Research Gap

The prior work supplies well-tested components for three of Asem's four stages: a
streaming policy and buffer-management rules for the ASR stage (Section 2.1),
multilingual pre-trained models for low-resource adaptation (Section 2.2), and an
LLM correction-and-re-ranking architecture for the matching stage (Sections
2.4–2.5). The open problems this thesis addresses are their *combination and
transfer* to a setting none of the source work targets:

1. **Streaming ASR for continuously spoken Twi sermon speech**, where the
   sentence-boundary trimming and hallucination behaviour studied for English and
   for interpreted speech have not been characterised.
2. **Verse retrieval from noisy Twi ASR output**, where Section 2.3's finding —
   that off-the-shelf embeddings fail on noisy short queries — is confirmed for
   Twi and where the classical (n-best) and modern (GER, speech-native) remedies
   have not been evaluated.
3. **An end-to-end, evaluated scripture-presentation pipeline for a low-resource
   language**, which Section 2.7 shows does not currently exist.

## References

- Babu, A., et al. (2022). *XLS-R: Self-supervised Cross-lingual Speech
  Representation Learning at Scale.* Interspeech.
- Baevski, A., Zhou, H., Mohamed, A., and Auli, M. (2020). *wav2vec 2.0: A
  Framework for Self-Supervised Learning of Speech Representations.* NeurIPS.
- *Benchmarking Automatic Speech Recognition Models for African Languages.*
  (2025). arXiv:2512.10968. †
- *Better Retrieval, Worse Robustness: How Multi-hop RAG Amplifies Upstream ASR
  Errors.* (2026). arXiv:2608.22872. †
- *Calm-Whisper: Reducing Whisper Hallucinations by Fine-Tuning Selected
  Attention Heads.* (2025). †
- Chelba, C., Silva, J., and Acero, A. (2007). *Soft Indexing of Speech Content
  for Search in Spoken Documents.* Computer Speech & Language. †
- Chen, C., et al. (2023). *HyPoradise: An Open Baseline for Generative Speech
  Recognition with Large Language Models.* NeurIPS. arXiv:2309.15701.
- *Exploration of Whisper Fine-Tuning Strategies for Low-Resource ASR.* (2024).
  EURASIP Journal on Audio, Speech, and Music Processing. †
- Garofolo, J. S., Auzanne, C. G. P., and Voorhees, E. M. (2000). *The TREC
  Spoken Document Retrieval Track: A Success Story.* RIAO.
- *GEC-RAG: Improving Generative Error Correction via Retrieval-Augmented
  Generation for ASR.* (2025). arXiv:2501.10734. †
- *Improving Noise Robustness for Spoken Content Retrieval Using Semi-Supervised
  ASR and N-best Transcripts for BERT-Based Ranking Models.* (2023).
  arXiv:2301.06056. †
- *Interventional Speech Noise Injection for ASR-Generalizable Spoken Language
  Understanding.* (2024). arXiv:2410.15609. †
- Koenecke, A., et al. (2024). *Careless Whisper: Speech-to-Text Hallucination
  Harms.* ACM FAccT. †
- *Large Language Model-Based Generative Error Correction: A Challenge and
  Baselines for Speech Recognition, Speaker Tagging, and Emotion Recognition.*
  (2024). arXiv:2409.09785. †
- Liu, D., et al. (2020). *Low-Latency Sequence-to-Sequence Speech Recognition
  and Translation by Partial Hypothesis Selection.* Interspeech. †
- Ma, M., Huang, L., et al. (2019). *STACL: Simultaneous Translation with
  Implicit Anticipation and Controllable Latency Using Prefix-to-Prefix
  Framework.* ACL.
- Ma, X., et al. (2023). *Zero-Shot Listwise Document Reranking with a Large
  Language Model.* arXiv:2305.02156. †
- Macháček, D., Dabre, R., and Bojar, O. (2023). *Turning Whisper into
  Real-Time Transcription System.* IJCNLP-AACL (System Demonstrations).
  arXiv:2307.14743.
- Manjavacas, E., Long, B., and Kestemont, M. (2019). *On the Feasibility of
  Automated Detection of Allusive Text Reuse.* arXiv:1905.02973. †
- *MiqraBERT: Regression-Based Sentence-BERT Finetuning for Biblical Hebrew
  Parallel Detection.* (2026). arXiv:2606.19638. †
- Pradeep, R., Sharifymoghaddam, S., and Lin, J. (2023). *RankZephyr: Effective
  and Robust Zero-Shot Listwise Reranking Is a Breeze!* arXiv:2312.02724.
- Pratap, V., et al. (2024). *Scaling Speech Technology to 1,000+ Languages.*
  Journal of Machine Learning Research.
- Radford, A., Kim, J. W., Xu, T., Brockman, G., McLeavey, C., and Sutskever, I.
  (2023). *Robust Speech Recognition via Large-Scale Weak Supervision.* ICML.
- Saraçlar, M., and Sproat, R. (2004). *Lattice-Based Search for Spoken Utterance
  Retrieval.* HLT-NAACL.
- Sidiropoulos, G., Vakulenko, S., and Kanoulas, E. (2022). *On the Impact of
  Speech Recognition Errors in Passage Retrieval for Spoken Question Answering.*
  CIKM. arXiv:2209.12944. †
- Silero Team. (2021). *Silero VAD: Pre-Trained Enterprise-Grade Voice Activity
  Detector.* GitHub.
- *Speech Retrieval-Augmented Generation without Automatic Speech Recognition.*
  (2025). ICASSP. arXiv:2412.16500. †
- Sun, W., et al. (2023). *Is ChatGPT Good at Search? Investigating Large Language
  Models as Re-Ranking Agents.* EMNLP. (RankGPT.)
