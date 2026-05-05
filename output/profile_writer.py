"""
output/profile_writer.py
=========================
Writes and appends profile-grouped content into the single shared document.

Document structure (multi-profile):
────────────────────────────────────
  Cover Page  (generated once, never regenerated)
  ═══════════════════════════════════
  ▶ PROFILE: LLMOps / AI Platform        ← profile H1 anchor
    Section A: Job Listings
    Section B: Technical Study Guide
    Section C: Interview Preparation
  ═══════════════════════════════════
  ▶ PROFILE: DevOps / Platform Eng.
    Section A: Job Listings
    Section B: Technical Study Guide
    Section C: Interview Preparation
  ═══════════════════════════════════
  ▶ PROFILE: Microservices / Backend
    ...

The PROFILE heading acts as the top-level anchor used by the delta appender
to find where to insert new content within that profile's section blocks.

Section anchors are always prefixed with the profile label:
  "[LLMOps / AI Platform] Job Listings"
  "[LLMOps / AI Platform] Technical Study Guide"
  "[LLMOps / AI Platform] Interview Preparation"

This makes them globally unique even when multiple profiles share the document.
"""

import logging
from datetime import datetime
from pathlib import Path

log = logging.getLogger("profile_writer")

try:
    from docx import Document
    from docx.shared import Pt, RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    DOCX_AVAILABLE = True
except ImportError:
    DOCX_AVAILABLE = False

from output.writer import (
    _fill_row, _style_table, _style_heading,
    C_DARK_BLUE, C_MID_BLUE, C_ACCENT,
    C_CRITICAL, C_HIGH, C_MEDIUM, C_DARK_GRAY, C_WHITE, C_LIGHT_GRAY,
)

# ── Anchor generation helpers (shared with delta_writer) ──────────────────────

def profile_anchor(label: str) -> str:
    """Top-level profile heading anchor text."""
    return f"PROFILE: {label}"

def section_anchor(label: str, section: str) -> str:
    """Per-section anchor text scoped to a profile."""
    return f"[{label}] {section}"

SECTION_JOBS      = "Job Listings"
SECTION_GUIDE     = "Technical Study Guide"
SECTION_INTERVIEW = "Interview Preparation"


class ProfileWriter:
    """Appends a brand-new profile block to the shared document."""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.out_dir = Path(cfg.get("output_dir", "output"))
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.label = cfg["profile_label"]

    # ── Public: write the first document (cover + first profile) ──────────────

    def create_document(self, jobs: list[dict], guide: dict, qa: dict) -> Path:
        """Called once on the very first run across ALL profiles."""
        if not DOCX_AVAILABLE:
            raise RuntimeError("python-docx not available")

        doc = Document()
        _configure_styles(doc)
        _add_cover(doc)
        self._add_profile_block(doc, jobs, guide, qa)

        out_path = self.out_dir / self.cfg.get("output_filename", "Career_Intelligence_Report.docx")
        doc.save(str(out_path))
        log.info(f"Document created: {out_path}")
        return out_path

    # ── Public: add this profile's block to an existing document ──────────────

    def append_profile_block(self, doc_path: str | Path, jobs: list[dict], guide: dict, qa: dict) -> Path:
        """Called when document exists but this profile has never been added."""
        doc = Document(str(doc_path))
        _add_page_break(doc)
        self._add_profile_block(doc, jobs, guide, qa)
        doc.save(str(doc_path))
        log.info(f"Profile block appended: {self.label} → {doc_path}")
        return Path(doc_path)

    # ── Profile block construction ─────────────────────────────────────────────

    def _add_profile_block(self, doc: "Document", jobs: list[dict], guide: dict, qa: dict):
        """Write the full profile section: anchor H1 + 3 sub-sections."""
        jobs = _safe_list_of_dicts(jobs, context=f"{self.label} jobs")
        guide = _safe_dict(guide, context=f"{self.label} guide")
        qa = _safe_dict(qa, context=f"{self.label} interview")

        # ── Profile top-level heading ─────────────────────────────────────────
        ph = doc.add_heading(profile_anchor(self.label), level=1)
        _style_heading(ph, C_DARK_BLUE)

        # Colored rule under the profile heading
        rule = doc.add_paragraph()
        _add_border(rule, C_DARK_BLUE)

        # ── Section A: Job Listings ───────────────────────────────────────────
        sh = doc.add_heading(section_anchor(self.label, SECTION_JOBS), level=2)
        _style_heading(sh, C_MID_BLUE)
        doc.add_paragraph(
            f"{len(jobs)} openings found for '{self.cfg['role_title']}' roles "
            f"(mid / senior level), ranked by relevance."
        )
        _add_jobs(doc, jobs)
        _add_page_break(doc)

        # ── Section B: Study Guide ────────────────────────────────────────────
        sh = doc.add_heading(section_anchor(self.label, SECTION_GUIDE), level=2)
        _style_heading(sh, C_MID_BLUE)
        doc.add_paragraph(
            "Technical concepts and tools extracted from the job descriptions above, "
            "ordered by how frequently they appear across all listings."
        )
        _add_study_guide(doc, guide)
        _add_page_break(doc)

        # ── Section C: Interview Prep ─────────────────────────────────────────
        sh = doc.add_heading(section_anchor(self.label, SECTION_INTERVIEW), level=2)
        _style_heading(sh, C_MID_BLUE)
        doc.add_paragraph(
            "Interview questions and model answers drawn from the skills most commonly "
            "required in this role category."
        )
        _add_interview(doc, qa)


# ── Shared section renderers (used by both ProfileWriter and ProfileDeltaWriter) ──

def _add_jobs(doc: "Document", jobs: list[dict]):
    jobs = _safe_list_of_dicts(jobs, context="jobs")
    for i, job in enumerate(jobs, 1):
        score = job.get("relevance_score", "—")
        h = doc.add_heading(f"{i}. {job.get('title', 'Unknown Title')}", level=3)
        _style_heading(h, C_MID_BLUE)

        table = doc.add_table(rows=4, cols=2)
        table.style = "Table Grid"
        _fill_row(table.rows[0], "Company",         job.get("company", "—"))
        _fill_row(table.rows[1], "Location",         job.get("location", "—"))
        _fill_row(table.rows[2], "Source",           job.get("source", "—"))
        _fill_row(table.rows[3], "Relevance Score",  f"{score}/10")
        _style_table(table)

        if job.get("url"):
            p = doc.add_paragraph()
            p.add_run("Link: ").bold = True
            p.add_run(job["url"]).font.color.rgb = C_MID_BLUE

        desc = job.get("description", "")
        if desc:
            doc.add_heading("Job Description", level=4)
            for para in desc[:2000].split("\n"):
                para = para.strip()
                if para:
                    doc.add_paragraph(para)

        doc.add_paragraph()


def _add_study_guide(doc: "Document", guide: dict):
    guide = _safe_dict(guide, context="study_guide")
    topics = _safe_list_of_dicts(guide.get("topics", []), context="study_guide.topics")
    for topic in topics:
        importance = topic.get("importance", "medium")
        imp_color = {"critical": C_CRITICAL, "high": C_HIGH, "medium": C_MEDIUM}.get(importance, C_MEDIUM)

        h = doc.add_heading(topic.get("name", ""), level=3)
        _style_heading(h, C_MID_BLUE)

        p = doc.add_paragraph()
        r = p.add_run(f"  {importance.upper()} PRIORITY  ")
        r.bold = True
        r.font.color.rgb = imp_color
        p.add_run(f"  |  {topic.get('category', '—')}").font.color.rgb = C_DARK_GRAY

        if topic.get("overview"):
            doc.add_heading("Overview", level=4)
            doc.add_paragraph(topic["overview"])

        key_concepts = _safe_string_list(topic.get("key_concepts", []))
        if key_concepts:
            doc.add_heading("Key Concepts", level=4)
            for c in key_concepts:
                doc.add_paragraph(c, style="List Bullet")

        tools = _safe_list_of_dicts(topic.get("tools_deep_dive", []), context="study_guide.tools_deep_dive")
        if tools:
            doc.add_heading("Tools & Frameworks", level=4)
            for t in tools:
                p = doc.add_paragraph()
                p.add_run(t.get("tool", "")).bold = True
                for field, label in [("what_it_does", "What it does"), ("how_it_works", "How it works"), ("when_to_use", "When to use")]:
                    if t.get(field):
                        bp = doc.add_paragraph(style="List Bullet")
                        bp.add_run(f"{label}: ").bold = True
                        bp.add_run(t[field])

        if topic.get("practical_tips"):
            doc.add_heading("Production Tips", level=4)
            doc.add_paragraph(topic["practical_tips"])

        resources = _safe_string_list(topic.get("learning_resources", []))
        if resources:
            doc.add_heading("Resources", level=4)
            for r in resources:
                doc.add_paragraph(r, style="List Bullet")

        doc.add_paragraph()


def _add_interview(doc: "Document", qa: dict):
    type_colors = {"conceptual": C_MEDIUM, "system_design": C_MID_BLUE, "practical": C_HIGH}
    diff_prefix = {"medium": "⬤", "hard": "⬤⬤"}

    qa = _safe_dict(qa, context="interview")
    sections = _safe_list_of_dicts(qa.get("sections", []), context="interview.sections")
    for section in sections:
        h = doc.add_heading(section.get("topic", ""), level=3)
        _style_heading(h, C_MID_BLUE)

        questions = _safe_list_of_dicts(section.get("questions", []), context="interview.questions")
        for j, q in enumerate(questions, 1):
            q_type = q.get("type", "conceptual")
            diff = q.get("difficulty", "medium")

            p = doc.add_paragraph()
            r = p.add_run(f"Q{j}  [{q_type.upper()}]  {diff_prefix.get(diff, '⬤')} {diff.upper()}")
            r.bold = True
            r.font.color.rgb = type_colors.get(q_type, C_DARK_GRAY)

            qp = doc.add_paragraph()
            qp.add_run(q.get("question", "")).bold = True

            doc.add_heading("Model Answer", level=4)
            doc.add_paragraph(q.get("answer", ""))

            fus = _safe_string_list(q.get("follow_ups", []))
            if fus:
                p = doc.add_paragraph()
                p.add_run("Follow-up questions: ").bold = True
                for fu in fus:
                    fp = doc.add_paragraph(style="List Bullet")
                    fp.add_run(fu).italic = True

            doc.add_paragraph()


# ── Document-level helpers ─────────────────────────────────────────────────────

def _add_cover(doc: "Document"):
    doc.add_paragraph()
    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title.add_run("Career Intelligence Report")
    run.bold = True
    run.font.size = Pt(28)
    run.font.color.rgb = C_DARK_BLUE

    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub.add_run("Multi-Profile Job Search · Study Guides · Interview Preparation").font.size = Pt(14)

    doc.add_paragraph()
    meta = doc.add_paragraph()
    meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
    meta.add_run(f"First Generated: {datetime.now().strftime('%B %d, %Y')}").font.color.rgb = C_DARK_GRAY

    doc.add_paragraph()
    rule = doc.add_paragraph()
    _add_border(rule, C_MID_BLUE)
    doc.add_paragraph()


def _configure_styles(doc: "Document"):
    s = doc.styles["Normal"]
    s.font.name = "Calibri"
    s.font.size = Pt(11)


def _add_page_break(doc: "Document"):
    from docx.enum.text import WD_BREAK
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def _add_border(paragraph, color: "RGBColor"):
    pPr = paragraph._p.get_or_add_pPr()
    pBdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "6")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), f"{color[0]:02X}{color[1]:02X}{color[2]:02X}")
    pBdr.append(bottom)
    pPr.append(pBdr)


def _safe_dict(value, *, context: str) -> dict:
    if isinstance(value, dict):
        return value
    log.warning(f"Invalid payload for {context}; expected dict, got {type(value).__name__}")
    return {}


def _safe_list_of_dicts(value, *, context: str) -> list[dict]:
    if not isinstance(value, list):
        log.warning(f"Invalid payload for {context}; expected list, got {type(value).__name__}")
        return []
    cleaned = []
    for item in value:
        if isinstance(item, dict):
            cleaned.append(item)
    dropped = len(value) - len(cleaned)
    if dropped:
        log.warning(f"Dropped {dropped} malformed item(s) from {context}")
    return cleaned


def _safe_string_list(value) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str) and item.strip()]


# Import needed for _add_cover
try:
    from docx.shared import Pt
    from docx.enum.text import WD_ALIGN_PARAGRAPH
except ImportError:
    pass
