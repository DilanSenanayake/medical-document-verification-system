"""Step 3 — parsing, entity schema validation, critical-point grounding."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from docx import Document as DocxDocument

from app.pipeline.critical_points import extract_critical_points
from app.pipeline.entities import extract_medications
from app.pipeline.parse import ParsedDocument, PageText, excerpt_in_source, parse_document
from app.schemas.extraction import MedicationEntity, MedicationExtractionResult


SAMPLE_PRIMARY = """
[Page 1]
Discharge Summary — Jane Doe

Medications on discharge:
1. Metformin 500 mg oral twice daily for type 2 diabetes, continue indefinitely.
2. Lisinopril 20 mg oral once daily for hypertension.
3. Amoxicillin 875 mg oral twice daily for 7 days for pneumonia.

Patient should take medications with food. Follow up in clinic in 2 weeks.
Blood pressure was 142/88 on the day of discharge.
""".strip()


@pytest.fixture
def sample_docx(tmp_path: Path) -> Path:
    path = tmp_path / "primary.docx"
    doc = DocxDocument()
    doc.add_heading("Discharge Summary", level=1)
    doc.add_paragraph("Patient: Jane Doe")
    doc.add_paragraph("Metformin 500 mg oral twice daily for type 2 diabetes.")
    doc.add_paragraph("Lisinopril 20 mg oral once daily for hypertension.")
    doc.add_paragraph("Take medications with food. Follow up in 2 weeks.")
    doc.save(path)
    return path


def test_parse_docx_extracts_text(sample_docx: Path):
    parsed = parse_document(sample_docx)
    assert isinstance(parsed, ParsedDocument)
    assert len(parsed.pages) >= 1
    assert "Metformin" in parsed.full_text
    assert "Lisinopril" in parsed.full_text


def test_excerpt_in_source_accepts_verbatim():
    source = SAMPLE_PRIMARY
    assert excerpt_in_source("Follow up in clinic in 2 weeks.", source)
    assert not excerpt_in_source("Patient should stop all medications immediately.", source)


def test_entity_extraction_validates_structured_output():
    """Known LLM JSON → Pydantic-validated MedicationEntity list with required fields."""
    fake_json = """
    {
      "medications": [
        {
          "drug_name": "Metformin",
          "dose": "500",
          "unit": "mg",
          "route": "oral",
          "frequency": "twice daily",
          "duration": "indefinitely",
          "indication": "type 2 diabetes",
          "source_page": 1
        },
        {
          "drug_name": "Lisinopril",
          "dose": "20",
          "unit": "mg",
          "route": "oral",
          "frequency": "once daily",
          "duration": null,
          "indication": "hypertension",
          "source_page": 1
        }
      ]
    }
    """
    parsed = ParsedDocument(filename="sample.txt", pages=[PageText(1, SAMPLE_PRIMARY)])

    with patch("app.pipeline.entities.chat_completion", return_value=fake_json):
        meds = extract_medications(parsed)

    assert len(meds) == 2
    assert all(isinstance(m, MedicationEntity) for m in meds)
    assert meds[0].drug_name == "Metformin"
    assert meds[0].dose == "500"
    assert meds[0].unit == "mg"
    assert meds[0].route == "oral"
    assert meds[0].frequency == "twice daily"
    assert meds[1].drug_name == "Lisinopril"
    # Round-trip through schema used by the API layer
    validated = MedicationExtractionResult(medications=meds)
    assert len(validated.medications) == 2


def test_entity_extraction_retries_then_fails_on_bad_schema():
    parsed = ParsedDocument(filename="sample.txt", pages=[PageText(1, SAMPLE_PRIMARY)])
    bad = '{"medications": [{"dose": "10"}]}'  # missing drug_name

    with patch("app.pipeline.entities.chat_completion", return_value=bad):
        with pytest.raises(Exception) as exc_info:
            extract_medications(parsed)
    assert "validation" in str(exc_info.value).lower() or "failed" in str(exc_info.value).lower()


def test_critical_points_grounded_in_source_only():
    """Points whose source_excerpt is absent from the document are dropped."""
    parsed = ParsedDocument(filename="sample.txt", pages=[PageText(1, SAMPLE_PRIMARY)])
    fake_json = """
    {
      "points": [
        {
          "text": "Follow up is scheduled in two weeks",
          "source_excerpt": "Follow up in clinic in 2 weeks"
        },
        {
          "text": "Stop insulin immediately",
          "source_excerpt": "Discontinue all insulin products at once"
        }
      ]
    }
    """
    with patch("app.pipeline.critical_points.chat_completion", return_value=fake_json):
        points = extract_critical_points(parsed)

    assert len(points) == 1
    assert "follow up" in points[0].text.lower() or "Follow up" in points[0].text
    assert all(
        excerpt_in_source(p.source_excerpt, SAMPLE_PRIMARY) for p in points
    )
