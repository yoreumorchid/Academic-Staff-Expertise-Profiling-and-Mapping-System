"""PDF rendering for UC-14 mapping reports."""
from __future__ import annotations

import asyncio
import logging
from html import escape
from io import BytesIO
from typing import Mapping
from uuid import UUID

from app.db.models import MappingReport

logger = logging.getLogger(__name__)


async def render_mapping_report_pdf(
    report: MappingReport, staff_names: Mapping[UUID, str] | None = None,
) -> bytes:
    """Render a mapping report off the event loop."""
    return await asyncio.to_thread(_build_mapping_report_pdf, report, staff_names or {})


def _build_mapping_report_pdf(report: MappingReport, staff_names: Mapping[UUID, str]) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import CondPageBreak, Flowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    spec = report.spec
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
        title=f"{spec.spec_type.value.title()} Mapping Report: {spec.title}",
        author="Expertise Insight",
    )
    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        "RT", parent=styles["Heading1"], fontSize=19, leading=24, spaceAfter=12
    )
    metadata_style = ParagraphStyle(
        "RM",
        parent=styles["Normal"],
        fontSize=10,
        leading=15,
        textColor=colors.grey,
        spaceAfter=12,
    )
    label_style = ParagraphStyle(
        "RL",
        parent=styles["Heading2"],
        fontSize=14,
        leading=18,
        textColor=colors.HexColor("#202c36"),
        spaceBefore=16,
        spaceAfter=9,
        keepWithNext=True,
    )
    body_style = ParagraphStyle(
        "RB", parent=styles["Normal"], fontSize=10, leading=15, spaceAfter=12
    )
    cell_style = ParagraphStyle("RC", parent=styles["Normal"], fontSize=10, leading=14)
    number_style = ParagraphStyle("RN", parent=cell_style, alignment=2)
    header_style = ParagraphStyle("RH", parent=cell_style, fontName="Helvetica-Bold", fontSize=9, leading=12)
    number_header_style = ParagraphStyle("RNH", parent=header_style, alignment=2)

    class MatchScore(Flowable):
        """Actual ranking score plus a bar on the shared 0-to-1 scale."""
        def __init__(self, score: float):
            super().__init__()
            self.score = score
            self.width = 80
            self.height = 28

        def draw(self):
            canvas = self.canv
            canvas.setFont("Helvetica-Bold", 10)
            canvas.setFillColor(colors.HexColor("#202c36"))
            canvas.drawRightString(self.width, 16, f"{self.score:.3f}")
            canvas.setFillColor(colors.HexColor("#e1e4ea"))
            canvas.rect(0, 3, self.width, 5, fill=1, stroke=0)
            canvas.setFillColor(colors.HexColor("#3b784b"))
            canvas.rect(0, 3, self.width * max(0, min(1, self.score)), 5, fill=1, stroke=0)

    story: list = []

    def escape_paragraph(text: str) -> str:
        return escape(text).replace("\n", "<br/>")

    story.append(
        Paragraph(f"Mapping Report: {escape_paragraph(spec.title)}", title_style)
    )
    generated_at = (
        report.created_at.strftime("%Y-%m-%d %H:%M")
        if report.created_at
        else "N/A"
    )
    story.append(
        Paragraph(
            f"Spec type: {escape_paragraph(spec.spec_type.value)}<br/>"
            f"Generated Date: {generated_at}",
            metadata_style,
        )
    )

    story.append(Paragraph("Specification Content", label_style))
    story.append(Paragraph(escape_paragraph(spec.raw_text), body_style))

    # Reserve room for the heading, column labels and one result, then let long
    # tables split here instead of moving the entire section to a new page.
    story.append(CondPageBreak(140))
    match_label_style = ParagraphStyle("RMatch", parent=label_style, keepWithNext=False)
    story.append(Paragraph("Match Results", match_label_style))
    headers = ["Rank", "Staff", "Content<br/>Match", "Expertise<br/>Connection", "Overall<br/>Match"]
    data = [[Paragraph(header, header_style if index < 2 else number_header_style) for index, header in enumerate(headers)]]
    for entry in report.entries:
        data.append(
            [
                Paragraph(str(entry.rank), cell_style),
                Paragraph(escape_paragraph(staff_names.get(entry.user_id, "Staff name unavailable")), cell_style),
                Paragraph(f"{entry.cosine_score:.3f}", number_style),
                Paragraph(f"{entry.spreading_score:.3f}", number_style),
                MatchScore(entry.combined_score),
            ]
        )

    table = Table(data, colWidths=[48, document.width - 316, 78, 90, 100], repeatRows=1, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e9eef0")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f7f8f8")]),
                ("LINEBELOW", (0, 0), (-1, -1), 0.5, colors.HexColor("#e1e4ea")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 10),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.append(table)
    story.append(Spacer(1, 16))
    story.append(Paragraph("How to Read the Scores", label_style))
    story.append(
        Paragraph(
            "Scores range from 0 to 1. Higher values indicate closer alignment with the specification; "
            "lower values indicate weaker alignment. Bars show Overall Match on this scale. "
            "These are ranking measures, not probabilities.<br/><br/>"
            "<b>Content Match:</b> cosine similarity between the specification and the staff member's "
            "most similar expertise tag.<br/>"
            "<b>Expertise Connection:</b> one-hop spreading activation through shared expertise tags, "
            "which identifies related areas beyond direct matches.<br/>"
            "<b>Overall Match:</b> 70% Content Match + 30% Expertise Connection. Staff are ranked by this value.",
            body_style,
        )
    )

    story.append(Paragraph("Analysis Summary", label_style))
    summary = (
        escape_paragraph(report.summary)
        if report.summary
        else "No analysis summary is available for this report."
    )
    story.append(Paragraph(summary, body_style))

    try:
        document.build(story)
    except Exception:
        logger.exception("Mapping report PDF build failed")
        raise
    buffer.seek(0)
    return buffer.read()
