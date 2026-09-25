"""
Generate: asem_system_current_state.pptx
Short slide deck snapshotting the Asem System's current architecture state
(embedding layers off, LLM fallback wired in with a lexical sanity check).
"""
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN

OUTPUT = "asem_system_current_state.pptx"

NAVY = RGBColor(0x18, 0x21, 0x3A)
BLUE = RGBColor(0x3C, 0x64, 0xDC)
GRAY = RGBColor(0x5A, 0x5A, 0x5A)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

SLIDES = [
    {
        "kind": "title",
        "title": "Asem System — Current State",
        "subtitle": "Real-time Twi scripture detection — architecture snapshot, 2026-07-30",
    },
    {
        "kind": "content",
        "title": "Pipeline Overview",
        "bullets": [
            "Mic audio → ASR (on-device MMS + fine-tuned Twi adapter)",
            "ASR chunks → Kafka (twi-transcription)",
            "Scripture Scanner detects verses per chunk",
            "Hits → Kafka (scripture-hits) → WebSocket → Operator + Audience Screens",
        ],
    },
    {
        "kind": "content",
        "title": "Speech Recognition (ASR)",
        "bullets": [
            "Base: facebook/mms-1b-all + local fine-tuned Twi adapter (mms-twi-finetuned-fina)",
            "Adapter auto-resizes the output head to the fine-tuned vocab (40 tokens)",
            "Falls back to the base model's stock “aka” adapter if the local one is missing or fails to load",
            "Silero VAD on; LocalAgreement-2 off",
        ],
    },
    {
        "kind": "content",
        "title": "Scripture Detection — Embedding Layers Off",
        "bullets": [
            "USE_EMBEDDING_LAYERS=false: only Layer 0 (anchor), Layer 1 (gazetteer regex), Layer 6 (direct fuzzy DB) run",
            "FAISS/embedding layers (1b, 2, 3, 4, 5) skipped entirely — zero model.encode() calls",
            "Early exit: an explicit “book chapter:verse” citation (≥ 0.85 confidence) skips everything else",
        ],
    },
    {
        "kind": "content",
        "title": "LLM Fallback",
        "bullets": [
            "Fires when the cheap layers don't clear LLM_DIRECT_THRESHOLD (0.80)",
            "Sees the same rolling buffer the embedding layers used to (tail of previous chunk + current chunk)",
            "Uses the LLM's own self-reported confidence — no longer hardcoded to 1.0",
            "New: rejects hits below 0.55 lexical similarity to the actual DB verse text — a floor against clear hallucinations, not a strict verifier",
        ],
    },
    {
        "kind": "content",
        "title": "Active Configuration",
        "bullets": [
            "USE_REAL_SCANNER=true   USE_EMBEDDING_LAYERS=false",
            "LLM_ENABLED=true   (provider=gemini, model=gemini-2.5-flash)",
            "COMPARE_SCANNERS=false   (was calling the LLM on every chunk — now off)",
            "USE_REAL_ASR=true   WHISPER_MODEL=mms-twi-finetuned-fina",
        ],
    },
    {
        "kind": "content",
        "title": "Known Gaps",
        "bullets": [
            "30-word buffer eviction can split a reference across chunks before either layer sees it whole",
            "Full reset after 3 consecutive no-hit passes can discard in-progress context",
            "Lexical sanity check is a loose floor — can't reliably distinguish “wrong verse, similar vocabulary” from “right verse”",
            "Phase 7 polish (themes / songs / announcements) not yet started",
        ],
    },
]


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

        if spec["kind"] == "title":
            box = slide.shapes.add_textbox(Inches(1), Inches(2.8), Inches(11.3), Inches(1.3))
            tf = box.text_frame
            tf.text = spec["title"]
            p = tf.paragraphs[0]
            p.font.size = Pt(44)
            p.font.bold = True
            p.font.color.rgb = NAVY
            p.alignment = PP_ALIGN.LEFT

            sub = slide.shapes.add_textbox(Inches(1), Inches(4.0), Inches(11.3), Inches(0.8))
            tf2 = sub.text_frame
            tf2.text = spec["subtitle"]
            p2 = tf2.paragraphs[0]
            p2.font.size = Pt(20)
            p2.font.color.rgb = GRAY

            rule = slide.shapes.add_shape(1, Inches(1), Inches(2.6), Inches(2.2), Pt(4))
            rule.fill.solid()
            rule.fill.fore_color.rgb = BLUE
            rule.line.fill.background()
            continue

        # content slide
        title_box = slide.shapes.add_textbox(Inches(0.7), Inches(0.5), Inches(11.9), Inches(0.9))
        tf = title_box.text_frame
        tf.text = spec["title"]
        p = tf.paragraphs[0]
        p.font.size = Pt(30)
        p.font.bold = True
        p.font.color.rgb = NAVY

        rule = slide.shapes.add_shape(1, Inches(0.7), Inches(1.25), Inches(1.6), Pt(4))
        rule.fill.solid()
        rule.fill.fore_color.rgb = BLUE
        rule.line.fill.background()

        body = slide.shapes.add_textbox(Inches(0.9), Inches(1.7), Inches(11.5), Inches(5.2))
        tf = body.text_frame
        tf.word_wrap = True
        for i, bullet in enumerate(spec["bullets"]):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.text = f"•  {bullet}"
            p.font.size = Pt(20)
            p.font.color.rgb = RGBColor(0x22, 0x22, 0x22)
            p.space_after = Pt(18)

    prs.save(OUTPUT)
    print(f"Saved {OUTPUT}")


if __name__ == "__main__":
    build()
