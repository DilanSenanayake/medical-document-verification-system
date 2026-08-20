"""Step 4 — chunking, retrieval threshold, contradicted verification."""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock, patch

from app.models.entity import ExtractedEntity
from app.models.reference_chunk import ReferenceChunk
from app.models.verification import VerificationStatus
from app.pipeline.chunk import chunk_reference_document
from app.pipeline.parse import PageText, ParsedDocument
from app.pipeline.retrieve import (
    RETRIEVAL_RELEVANCE_THRESHOLD,
    RetrievedChunk,
    filter_by_threshold,
)
from app.pipeline.verify import verify_one_entity


def test_chunk_reference_by_monograph_headers():
    parsed = ParsedDocument(
        filename="reference.docx",
        pages=[
            PageText(
                1,
                "\n".join(
                    [
                        "WARFARIN",
                        "Usual adult dose 2 to 5 mg orally once daily.",
                        "Monitor INR closely.",
                        "METFORMIN",
                        "Typical dose 500 mg orally twice daily with meals.",
                        "AMOXICILLIN",
                        "Adult dose 250 to 500 mg every 8 hours.",
                    ]
                ),
            )
        ],
    )
    chunks = chunk_reference_document(parsed)
    labels = [c.section_label.lower() for c in chunks]
    assert len(chunks) >= 3
    assert any("warfarin" in lab for lab in labels)
    assert any("metformin" in lab for lab in labels)
    assert any(c for c in chunks if "2 to 5 mg" in c.content)


def test_relevance_threshold_filters_weak_matches():
    chunk = MagicMock()
    strong = RetrievedChunk(chunk=chunk, similarity=0.80)
    weak = RetrievedChunk(chunk=chunk, similarity=0.10)
    kept = filter_by_threshold([strong, weak], RETRIEVAL_RELEVANCE_THRESHOLD)
    assert kept == [strong]
    assert RETRIEVAL_RELEVANCE_THRESHOLD == 0.45


def test_deliberately_wrong_warfarin_marked_contradicted():
    """
    Simulates a known prescribing error (Warfarin 20 mg daily vs monograph 2–5 mg)
    and asserts verification returns contradicted with a citation.
    """
    entity = ExtractedEntity(
        id=uuid.uuid4(),
        job_id=uuid.uuid4(),
        drug_name="Warfarin",
        dose="20",
        unit="mg",
        route="oral",
        frequency="once daily",
        duration=None,
        indication="anticoagulation",
        source_page=1,
    )
    ref_chunk = ReferenceChunk(
        id=uuid.uuid4(),
        reference_document_id=uuid.uuid4(),
        content="WARFARIN\nUsual adult dose 2 to 5 mg orally once daily. Adjust per INR.",
        section_label="Warfarin",
        page_number=1,
        embedding=None,
    )
    retrieved = [RetrievedChunk(chunk=ref_chunk, similarity=0.92)]

    llm_json = """
    {
      "status": "contradicted",
      "explanation": "Prescribed dose 20 mg exceeds the monograph usual adult dose of 2 to 5 mg daily.",
      "conflicting_parameters": ["dose"],
      "cited_chunk_index": 0,
      "confidence": 0.95
    }
    """

    db = MagicMock()
    with patch("app.pipeline.verify.retrieve_chunks_for_entity", return_value=retrieved):
        with patch("app.pipeline.verify.chat_completion", return_value=llm_json):
            result = verify_one_entity(db, entity, ref_chunk.reference_document_id)

    assert result.status == VerificationStatus.contradicted
    assert result.cited_chunk_id == ref_chunk.id
    assert "dose" in result.explanation.lower()
