"""
Generate: asem_system_slides.pdf
Presentation slides: how the Asem System works, and the challenges currently
being worked through. Reflects verified project state as of 2026-07-09.
"""
import os
from fpdf import FPDF

OUTPUT = "asem_system_slides.pdf"

_FONT_DIR = os.path.join(
    os.path.dirname(__import__("matplotlib").__file__), "mpl-data", "fonts", "ttf"
)

NAVY   = (24, 33, 58)
BLUE   = (60, 100, 220)
GRAY   = (90, 90, 90)
LIGHT  = (235, 238, 245)
WHITE  = (255, 255, 255)
GREEN  = (40, 140, 90)
AMBER  = (190, 120, 20)

slides = [
    {
        "kind": "title",
        "title": "Asem System",
        "subtitle": "Real-Time AI-Assisted Scripture Detection for Twi-Language Church Services",
        "footer": "Project Overview & Current Challenges",
    },
    {
        "kind": "content",
        "title": "What It Does",
        "bullets": [
            "A preacher speaks in Twi during a live service.",
            "The system transcribes the sermon in real time and detects when a Bible verse is being cited or referenced.",
            "The operator reviews AI-suggested verses and pushes them to audience display screens.",
            "Manual search and type-to-scan are also available as a fallback.",
            "Built as a school demonstration project for a Twi-language church setting.",
        ],
    },
    {
        "kind": "diagram",
        "title": "Architecture Overview",
        "diagram": [
            "Microphone",
            "-> ASR Worker (fine-tuned MMS, Twi)",
            "-> Kafka: twi-transcription",
            "-> Scripture Scanner (multi-layer detection)",
            "-> Kafka: scripture-hits + WebSocket broadcast",
            "-> Operator Dashboard  +  Audience Screens",
        ],
    },
    {
        "kind": "content",
        "title": "Speech Recognition (ASR)",
        "bullets": [
            "Base model: facebook/mms-1b-all (~1B parameters, shared across ~1,100 languages).",
            "A small (~2.2M parameter, ~0.2%) fine-tuned adapter specializes it for Twi — the ~1B-parameter backbone stays frozen.",
            "LocalAgreement-2 + Silero VAD are implemented to suppress hallucination and filter silence.",
            "Currently running in direct mode; LocalAgreement is available but not yet enabled.",
        ],
    },
    {
        "kind": "content",
        "title": "Scripture Detection Pipeline",
        "bullets": [
            "A cascade of detection layers, cheapest first:",
            "Anchor phrases (exact, hardcoded) -> Gazetteer (exact + new semantic/typo-tolerant book matching) -> Reference & content vector search -> Quote-boundary detection -> Short-quote fuzzy match -> Direct fuzzy DB match.",
            "Winner-takes-all: at most one verse suggestion emitted per detection pass.",
            "Optional LLM re-ranker (Cohere / Anthropic / OpenAI / Gemini) available for ambiguous cases — currently disabled.",
        ],
    },
    {
        "kind": "section",
        "title": "Current Challenges",
    },
    {
        "kind": "content",
        "title": "Challenge 1 — ASR Accuracy",
        "tag": "IN PROGRESS",
        "bullets": [
            "Measured word error rate: ~39% on the last completed training run.",
            "Root cause found: two compounding bugs in the training script, not a data or model-capacity problem.",
            "  1) Learning rate schedule was resetting every training session instead of annealing smoothly.",
            "  2) Adapter weights were being silently re-randomized on every session, even when resuming from a trained checkpoint.",
            "Fix: rewritten as a single continuous training run over the full dataset — script is ready, next run pending.",
        ],
    },
    {
        "kind": "content",
        "title": "Challenge 2 — Training Data Quality",
        "tag": "PARTIALLY FIXED",
        "bullets": [
            "The dataset archive used for training was stale: missing the entire validation split and ~40% of the training split.",
            "223 transcript files contained leftover literal digits alongside the correctly spoken-out Twi numbers, contaminating the training labels.",
            "Digit contamination has been cleaned from the local dataset copy.",
            "Remaining step: re-package and re-upload the corrected dataset before the next training run.",
        ],
    },
    {
        "kind": "content",
        "title": "Challenge 3 — Detection Speed",
        "tag": "IDENTIFIED",
        "bullets": [
            "The reference-citation search layer accounts for roughly 65% of total scan time (~850ms of ~1.3s per scan).",
            "Root cause: it searches a brute-force index of 231,000 vectors — about 7.4x more entries than verses in the Bible, from indexing multiple spelling/format variants per verse with no approximate-search structure.",
            "Two independent options identified: reduce indexed variant density, or switch to an approximate FAISS index type.",
            "Not yet implemented — content-matching layer temporarily disabled while this is investigated.",
        ],
    },
    {
        "kind": "content",
        "title": "Challenge 4 — Detection Robustness",
        "tag": "FIXED",
        "bullets": [
            "The exact-match book-name matcher had zero tolerance for typos or unlisted spelling variants.",
            "Fix: a new semantic matching layer compares spoken text directly against known book names/variants using the embedding model — verified to correctly resolve typo'd input that previously failed entirely.",
            "While testing, found and fixed a second bug: the common Twi word for \"and\" was being misread as the digit zero, occasionally producing nonsense results like a chapter-and-verse-zero citation.",
        ],
    },
    {
        "kind": "content",
        "title": "Pipeline Reliability",
        "tag": "FIXED",
        "bullets": [
            "Previously: every transcript chunk queued its own detection pass with no upper bound — if detection ever fell behind speech, work could pile up indefinitely.",
            "Fix: detection passes now coalesce per session — at most one running plus one pending, regardless of how fast chunks arrive.",
            "Verified directly: 5 rapid chunks arriving faster than detection could keep up resulted in exactly 2 scans, not 5, with no data lost.",
        ],
    },
    {
        "kind": "content",
        "title": "What's Next",
        "bullets": [
            "Run the corrected, full-dataset ASR fine-tuning job and measure the resulting WER.",
            "Re-upload the corrected training dataset before that run.",
            "Rebuild or resize the reference FAISS index to address the detection-speed bottleneck.",
            "Re-enable and tune the content-matching layer once the speed issue is resolved.",
            "Phase 7 polish — visual themes, song display, announcements — not yet started.",
        ],
    },
]


class PDF(FPDF):
    def footer(self):
        if self.page_no() == 1:
            return
        self.set_y(-14)
        self.set_font("DejaVu", "", 8)
        self.set_text_color(150, 150, 150)
        self.cell(0, 6, f"Asem System  |  {self.page_no() - 1}", align="R")


pdf = PDF(orientation="L", unit="mm", format="A4")
pdf.add_font("DejaVu", "", os.path.join(_FONT_DIR, "DejaVuSans.ttf"))
pdf.add_font("DejaVu", "B", os.path.join(_FONT_DIR, "DejaVuSans-Bold.ttf"))
pdf.set_auto_page_break(auto=False)

PAGE_W, PAGE_H = 297, 210

for slide in slides:
    pdf.add_page()

    if slide["kind"] == "title":
        pdf.set_fill_color(*NAVY)
        pdf.rect(0, 0, PAGE_W, PAGE_H, style="F")
        pdf.set_draw_color(*BLUE)
        pdf.set_line_width(1.2)
        pdf.line(30, 95, 100, 95)

        pdf.set_font("DejaVu", "B", 40)
        pdf.set_text_color(*WHITE)
        pdf.set_xy(30, 70)
        pdf.cell(0, 18, slide["title"])

        pdf.set_font("DejaVu", "", 16)
        pdf.set_text_color(200, 210, 230)
        pdf.set_xy(30, 105)
        pdf.multi_cell(180, 8, slide["subtitle"])

        pdf.set_font("DejaVu", "", 11)
        pdf.set_text_color(140, 150, 175)
        pdf.set_xy(30, PAGE_H - 25)
        pdf.cell(0, 6, slide["footer"])
        continue

    if slide["kind"] == "section":
        pdf.set_fill_color(*BLUE)
        pdf.rect(0, 0, PAGE_W, PAGE_H, style="F")
        pdf.set_font("DejaVu", "B", 34)
        pdf.set_text_color(*WHITE)
        pdf.set_xy(30, 90)
        pdf.cell(0, 16, slide["title"])
        continue

    # content / diagram slides share a header
    pdf.set_fill_color(*LIGHT)
    pdf.rect(0, 0, PAGE_W, 30, style="F")
    pdf.set_font("DejaVu", "B", 22)
    pdf.set_text_color(*NAVY)
    pdf.set_xy(15, 8)
    pdf.cell(200, 14, slide["title"])

    tag = slide.get("tag")
    if tag:
        tag_color = {"FIXED": GREEN, "IN PROGRESS": BLUE, "PARTIALLY FIXED": AMBER, "IDENTIFIED": AMBER}.get(tag, GRAY)
        pdf.set_font("DejaVu", "B", 11)
        w = pdf.get_string_width(tag) + 10
        pdf.set_fill_color(*tag_color)
        pdf.set_text_color(*WHITE)
        pdf.set_xy(PAGE_W - w - 15, 11)
        pdf.cell(w, 8, tag, align="C", fill=True)

    pdf.set_draw_color(*BLUE)
    pdf.set_line_width(0.8)
    pdf.line(15, 30, PAGE_W - 15, 30)

    if slide["kind"] == "diagram":
        pdf.set_font("DejaVu", "", 15)
        pdf.set_text_color(*NAVY)
        y = 60
        for line in slide["diagram"]:
            is_arrow = line.strip().startswith("->")
            pdf.set_xy(30, y)
            if is_arrow:
                pdf.set_font("DejaVu", "", 13)
                pdf.set_text_color(*BLUE)
            else:
                pdf.set_font("DejaVu", "B", 16)
                pdf.set_text_color(*NAVY)
            pdf.cell(0, 12, line)
            y += 18
        continue

    # bullets
    pdf.set_xy(20, 42)
    pdf.set_text_color(40, 40, 40)
    for bullet in slide["bullets"]:
        is_sub = bullet.strip().startswith(("1)", "2)"))
        pdf.set_x(26 if is_sub else 20)
        pdf.set_font("DejaVu", "", 14 if not is_sub else 12.5)
        if not is_sub:
            pdf.set_fill_color(*BLUE)
            pdf.ellipse(pdf.get_x(), pdf.get_y() + 3.2, 2.2, 2.2, style="F")
        pdf.set_x(pdf.get_x() + 7)
        pdf.multi_cell(250, 8.5, bullet)
        pdf.ln(2)

pdf.output(OUTPUT)
print(f"Written: {OUTPUT} ({len(slides)} slides)")
