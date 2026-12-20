"""Mapping PDF presentation and download regressions."""
import asyncio
from datetime import datetime, timezone
from io import BytesIO
from types import SimpleNamespace
from urllib.parse import unquote
from uuid import uuid4

import pytest
from pypdf import PdfReader

from app.api import routes_mapping
from app.db.models import SpecificationType
from app.services.mapping_export import render_mapping_report_pdf


def sample_report(count=1):
    return SimpleNamespace(
        spec=SimpleNamespace(title="Responsible AI & Software <Research>",
                             spec_type=SpecificationType.GRANT,
                             raw_text="Research focus\nSoftware safety & evaluation <methods>."),
        created_at=datetime(2026, 12, 3, 8, 30, tzinfo=timezone.utc),
        entries=[SimpleNamespace(rank=index + 1, user_id=uuid4(), cosine_score=.85,
                                 spreading_score=.25, combined_score=.67)
                 for index in range(count)],
        summary="Research & teaching <alignment>.",
    )


def test_pdf_uses_names_readable_metadata_and_score_definitions():
    report = sample_report(30)
    names = {entry.user_id: f"Dr. Researcher {entry.rank} & Collaborator" for entry in report.entries}
    pdf = PdfReader(BytesIO(asyncio.run(render_mapping_report_pdf(report, names))))
    text = "\n".join(page.extract_text() for page in pdf.pages)
    assert pdf.metadata.author == "Expertise Insight"
    assert "Responsible AI & Software <Research>" in pdf.metadata.title
    assert "Spec type: grant\nGenerated Date: 2026-12-03 08:30" in text
    assert "|" not in text
    assert "Rank" in text.splitlines()
    assert "Dr. Researcher 30 & Collaborator" in text
    assert str(report.entries[0].user_id)[:8] not in text
    assert "70% Content Match + 30% Expertise Connection" in text
    assert "not probabilities" in " ".join(text.split())
    assert "Software safety & evaluation <methods>." in text
    # Long result sets keep column labels on continuation pages.
    assert len(pdf.pages) > 1
    assert "Rank" in pdf.pages[0].extract_text()
    assert "Rank" in pdf.pages[1].extract_text()


def test_pdf_missing_name_uses_readable_fallback():
    pdf = PdfReader(BytesIO(asyncio.run(render_mapping_report_pdf(sample_report()))))
    assert "Staff name unavailable" in pdf.pages[0].extract_text()


def test_export_loads_names_and_supplies_safe_unicode_filename(monkeypatch: pytest.MonkeyPatch):
    report = sample_report()
    report.spec.title = 'AI / "Research" 研究\r\n'
    captured = {}

    class Result:
        def scalar_one_or_none(self):
            return report

        def all(self):
            return [(report.entries[0].user_id, "Dr. Example")]

    class Session:
        async def execute(self, statement):
            return Result()

    async def render(actual_report, names):
        captured.update(names)
        return b"%PDF-test"

    monkeypatch.setattr(routes_mapping, "render_mapping_report_pdf", render)
    response = asyncio.run(routes_mapping.export_report(uuid4(), Session(), object()))
    assert captured == {report.entries[0].user_id: "Dr. Example"}
    header = response.headers["content-disposition"]
    assert "filename=\"grant-mapping-report.pdf\"" in header
    assert "研究" in unquote(header)
    assert "\r" not in unquote(header) and "\n" not in unquote(header)
    assert response.body == b"%PDF-test"
