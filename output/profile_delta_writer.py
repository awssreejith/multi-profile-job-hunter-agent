"""
output/profile_delta_writer.py
================================
Appends delta content (new jobs / topics / Q&A) into the correct profile block
inside the shared document.

Each profile's content sits under a profile H1 anchor:
  "PROFILE: LLMOps / AI Platform"
    "[LLMOps / AI Platform] Job Listings"      ← section A anchor
    "[LLMOps / AI Platform] Technical Study Guide"
    "[LLMOps / AI Platform] Interview Preparation"
    "PROFILE: DevOps / Platform Engineering"   ← next profile — used as end boundary

The appender finds the section anchor, locates the end of that section
(next section anchor or next profile anchor), and inserts new XML elements there.
"""

import logging
from datetime import date
from pathlib import Path

log = logging.getLogger("profile_delta_writer")

try:
    from docx import Document
    from docx.shared import Pt, RGBColor
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    DOCX_AVAILABLE = True
except ImportError:
    DOCX_AVAILABLE = False

from output.profile_writer import (
    profile_anchor, section_anchor,
    SECTION_JOBS, SECTION_GUIDE, SECTION_INTERVIEW,
)
from output.writer import (
    _fill_row, _style_table, _style_heading,
    C_MID_BLUE, C_DARK_GRAY, C_CRITICAL, C_HIGH, C_MEDIUM,
)

C_BANNER  = RGBColor(0xE6, 0x71, 0x1D)  # orange — update date banners
C_NEW_TAG = RGBColor(0x1A, 0xB3, 0x94)  # teal — "NEW" label


class ProfileDeltaWriter:

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.label = cfg["profile_label"]
        self.out_dir = Path(cfg.get("output_dir", "output"))

    def append(
        self,
        *,
        new_jobs: list[dict],
        new_topics: list[dict],
        new_qa_sections: list[dict],
        doc_path: str | Path,
    ) -> Path:
        """
        Append delta content for this profile to the existing shared document.
        Each section is handled independently.
        """
        if not DOCX_AVAILABLE:
            raise RuntimeError("python-docx not available")

        nothing_new = not new_jobs and not new_topics and not new_qa_sections
        if nothing_new:
            log.info(f"[{self.label}] No new content — document unchanged")
            return Path(doc_path)

        doc = Document(str(doc_path))
        today_str = date.today().strftime("%B %d, %Y")
        if not self._has_profile_anchor(doc):
            raise ValueError(
                f"Profile anchor not found in document for label '{self.label}'. "
                "A profile block must exist before delta append."
            )

        # Determine the end boundary for this profile's block
        # (the next profile anchor, or end of document)
        next_profile_anchor = self._find_next_profile_anchor(doc)

        if new_jobs:
            log.info(f"[{self.label}] Appending {len(new_jobs)} new jobs")
            self._append_to_section(
                doc, SECTION_JOBS, new_jobs, today_str,
                next_profile_anchor, self._render_jobs
            )

        if new_topics:
            log.info(f"[{self.label}] Appending {len(new_topics)} new study topics")
            self._append_to_section(
                doc, SECTION_GUIDE, new_topics, today_str,
                next_profile_anchor, self._render_topics
            )

        if new_qa_sections:
            log.info(f"[{self.label}] Appending {len(new_qa_sections)} new Q&A sections")
            self._append_to_section(
                doc, SECTION_INTERVIEW, new_qa_sections, today_str,
                next_profile_anchor, self._render_qa
            )

        doc.save(str(doc_path))
        log.info(f"[{self.label}] Delta appended → {doc_path}")
        return Path(doc_path)

    # ── Core insertion logic ───────────────────────────────────────────────────

    def _append_to_section(
        self,
        doc: "Document",
        section_name: str,
        items: list,
        today_str: str,
        next_profile_text: str | None,
        render_fn,
    ):
        """
        Find the end of the named section within this profile's block and
        insert new content there with a dated banner.
        """
        anchor = section_anchor(self.label, section_name)

        # Compute the next section anchor — content must stop before it
        section_order = [SECTION_JOBS, SECTION_GUIDE, SECTION_INTERVIEW]
        idx = section_order.index(section_name)
        next_section_text = (
            section_anchor(self.label, section_order[idx + 1])
            if idx + 1 < len(section_order)
            else next_profile_text  # last section ends at next profile or EOF
        )

        insertion_idx = self._find_section_end(doc, anchor, next_section_text)
        if insertion_idx is None:
            log.warning(
                f"[{self.label}] Section anchor not found: '{anchor}'. "
                "Skipping this section delta."
            )
            return

        # Insert the dated banner
        banner_text = f"Added {today_str}"
        if self._should_insert_banner(doc, insertion_idx, banner_text):
            self._insert_banner(doc, insertion_idx, banner_text)
            insertion_idx += 1

        # Insert each item
        for item in items:
            insertion_idx = render_fn(doc, insertion_idx, item, today_str)

    # ── Per-item renderers ─────────────────────────────────────────────────────

    def _render_jobs(self, doc, idx: int, job: dict, today_str: str) -> int:
        score = job.get("relevance_score", "—")

        h = self._insert_heading(doc, idx, f"{job.get('title', 'Unknown')}  ★ NEW", 3)
        _style_heading(h, C_MID_BLUE)
        idx += 1

        badge = self._insert_para(doc, idx)
        r = badge.add_run(f"  ADDED {today_str}  ")
        r.bold = True
        r.font.color.rgb = C_NEW_TAG
        idx += 1

        # Metadata table
        idx = self._insert_metadata_table(doc, idx, job, score)

        if job.get("url"):
            p = self._insert_para(doc, idx)
            p.add_run("Link: ").bold = True
            p.add_run(job["url"]).font.color.rgb = C_MID_BLUE
            idx += 1

        desc = job.get("description", "")
        if desc:
            self._insert_heading(doc, idx, "Job Description", 4)
            idx += 1
            for para_text in desc[:2000].split("\n"):
                pt = para_text.strip()
                if pt:
                    self._insert_para(doc, idx, pt)
                    idx += 1

        self._insert_para(doc, idx)
        return idx + 1

    def _render_topics(self, doc, idx: int, topic: dict, today_str: str) -> int:
        importance = topic.get("importance", "medium")
        imp_color = {"critical": C_CRITICAL, "high": C_HIGH, "medium": C_MEDIUM}.get(importance, C_MEDIUM)

        h = self._insert_heading(doc, idx, topic.get("name", ""), 3)
        _style_heading(h, C_MID_BLUE)
        idx += 1

        badge = self._insert_para(doc, idx)
        r = badge.add_run(f"  {importance.upper()} PRIORITY  ")
        r.bold = True
        r.font.color.rgb = imp_color
        badge.add_run(f"  |  {topic.get('category', '—')}  |  ").font.color.rgb = C_DARK_GRAY
        rn = badge.add_run(f"  ADDED {today_str}  ")
        rn.bold = True
        rn.font.color.rgb = C_NEW_TAG
        idx += 1

        if topic.get("overview"):
            self._insert_heading(doc, idx, "Overview", 4); idx += 1
            self._insert_para(doc, idx, topic["overview"]); idx += 1

        if topic.get("key_concepts"):
            self._insert_heading(doc, idx, "Key Concepts", 4); idx += 1
            for c in topic["key_concepts"]:
                p = self._insert_para(doc, idx)
                p.style = doc.styles["List Bullet"]
                p.add_run(c)
                idx += 1

        if topic.get("tools_deep_dive"):
            self._insert_heading(doc, idx, "Tools & Frameworks", 4); idx += 1
            for t in topic["tools_deep_dive"]:
                p = self._insert_para(doc, idx)
                p.add_run(t.get("tool", "")).bold = True
                idx += 1
                for field, label in [("what_it_does", "What it does"), ("how_it_works", "How it works"), ("when_to_use", "When to use")]:
                    if t.get(field):
                        bp = self._insert_para(doc, idx)
                        try:
                            bp.style = doc.styles["List Bullet"]
                        except Exception:
                            pass
                        bp.add_run(f"{label}: ").bold = True
                        bp.add_run(t[field])
                        idx += 1

        if topic.get("practical_tips"):
            self._insert_heading(doc, idx, "Production Tips", 4); idx += 1
            self._insert_para(doc, idx, topic["practical_tips"]); idx += 1

        if topic.get("learning_resources"):
            self._insert_heading(doc, idx, "Resources", 4); idx += 1
            for r in topic["learning_resources"]:
                p = self._insert_para(doc, idx)
                try:
                    p.style = doc.styles["List Bullet"]
                except Exception:
                    pass
                p.add_run(r)
                idx += 1

        self._insert_para(doc, idx)
        return idx + 1

    def _render_qa(self, doc, idx: int, section: dict, today_str: str) -> int:
        h = self._insert_heading(doc, idx, section.get("topic", ""), 3)
        _style_heading(h, C_MID_BLUE)
        idx += 1

        badge = self._insert_para(doc, idx)
        rn = badge.add_run(f"  ADDED {today_str}  ")
        rn.bold = True
        rn.font.color.rgb = C_NEW_TAG
        idx += 1

        type_colors = {"conceptual": C_MEDIUM, "system_design": C_MID_BLUE, "practical": C_HIGH}
        diff_prefix = {"medium": "⬤", "hard": "⬤⬤"}

        for j, q in enumerate(section.get("questions", []), 1):
            q_type = q.get("type", "conceptual")
            diff = q.get("difficulty", "medium")

            hp = self._insert_para(doc, idx)
            r = hp.add_run(f"Q{j}  [{q_type.upper()}]  {diff_prefix.get(diff,'⬤')} {diff.upper()}")
            r.bold = True
            r.font.color.rgb = type_colors.get(q_type, C_DARK_GRAY)
            idx += 1

            qp = self._insert_para(doc, idx)
            qp.add_run(q.get("question", "")).bold = True
            idx += 1

            self._insert_heading(doc, idx, "Model Answer", 4); idx += 1
            self._insert_para(doc, idx, q.get("answer", "")); idx += 1

            fus = q.get("follow_ups", [])
            if fus:
                fp = self._insert_para(doc, idx)
                fp.add_run("Follow-up questions: ").bold = True
                idx += 1
                for fu in fus:
                    fup = self._insert_para(doc, idx)
                    try:
                        fup.style = doc.styles["List Bullet"]
                    except Exception:
                        pass
                    fup.add_run(fu).italic = True
                    idx += 1

            self._insert_para(doc, idx)
            idx += 1

        return idx

    # ── XML helpers ────────────────────────────────────────────────────────────

    def _find_section_end(
        self, doc: "Document", anchor_start: str, anchor_end: str | None
    ) -> int | None:
        """Return insertion index within section, or None if start anchor missing."""
        paras = doc.paragraphs
        in_section = False
        last_idx = None

        for i, p in enumerate(paras):
            text = p.text.strip()
            if text == anchor_start:
                in_section = True
                last_idx = i + 1
                continue
            if in_section and anchor_end and text == anchor_end:
                last_idx = i
                break
            if in_section:
                last_idx = i + 1

        return last_idx

    def _has_profile_anchor(self, doc: "Document") -> bool:
        target = profile_anchor(self.label)
        return any(p.text.strip() == target for p in doc.paragraphs)

    def _should_insert_banner(self, doc: "Document", idx: int, banner_text: str) -> bool:
        if idx <= 0 or idx > len(doc.paragraphs):
            return True
        prev_text = doc.paragraphs[idx - 1].text.strip().lower()
        normalized = f"▶  {banner_text}  ◀".lower()
        return normalized not in prev_text

    def _find_next_profile_anchor(self, doc: "Document") -> str | None:
        """Return the text of the next profile H1 after THIS profile's anchor."""
        this_anchor = profile_anchor(self.label)
        found_self = False
        for p in doc.paragraphs:
            text = p.text.strip()
            if text == this_anchor:
                found_self = True
                continue
            if found_self and text.startswith("PROFILE:"):
                return text
        return None

    def _insert_para(self, doc: "Document", idx: int, text: str = ""):
        from docx.text.paragraph import Paragraph as DocxParagraph
        body = doc.element.body
        paras = doc.paragraphs
        new_p = OxmlElement("w:p")
        if text:
            r = OxmlElement("w:r")
            t = OxmlElement("w:t")
            t.text = text
            r.append(t)
            new_p.append(r)
        if idx < len(paras):
            ref_p = paras[idx]._p
            body.insert(list(body).index(ref_p), new_p)
        else:
            body.append(new_p)
        return DocxParagraph(new_p, doc)

    def _insert_heading(self, doc: "Document", idx: int, text: str, level: int):
        p = self._insert_para(doc, idx, text)
        style_name = {1: "Heading 1", 2: "Heading 2", 3: "Heading 3", 4: "Heading 4"}.get(level, "Heading 3")
        try:
            p.style = doc.styles[style_name]
        except Exception:
            pass
        return p

    def _insert_banner(self, doc: "Document", idx: int, text: str):
        p = self._insert_para(doc, idx)
        r = p.add_run(f"  ▶  {text}  ◀  ")
        r.bold = True
        r.font.size = Pt(11)
        r.font.color.rgb = C_BANNER
        pPr = p._p.get_or_add_pPr()
        pBdr = OxmlElement("w:pBdr")
        for side in ("top", "bottom"):
            b = OxmlElement(f"w:{side}")
            b.set(qn("w:val"), "single")
            b.set(qn("w:sz"), "6")
            b.set(qn("w:space"), "1")
            b.set(qn("w:color"), "E6711D")
            pBdr.append(b)
        pPr.append(pBdr)

    def _insert_metadata_table(self, doc: "Document", idx: int, job: dict, score) -> int:
        body = doc.element.body
        paras = doc.paragraphs
        table = doc.add_table(rows=4, cols=2)
        table.style = "Table Grid"
        _fill_row(table.rows[0], "Company",        job.get("company", "—"))
        _fill_row(table.rows[1], "Location",        job.get("location", "—"))
        _fill_row(table.rows[2], "Source",          job.get("source", "—"))
        _fill_row(table.rows[3], "Relevance Score", f"{score}/10")
        _style_table(table)
        tbl_el = table._tbl
        body.remove(tbl_el)
        if idx < len(paras):
            ref_p = paras[idx]._p
            body.insert(list(body).index(ref_p), tbl_el)
        else:
            body.append(tbl_el)
        return idx + 1
