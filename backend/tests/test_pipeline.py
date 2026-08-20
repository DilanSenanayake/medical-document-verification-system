"""Pipeline stage constants and ordering."""

from app.pipeline.stages import PIPELINE_STAGES


def test_pipeline_has_eight_stages():
    assert len(PIPELINE_STAGES) == 8


def test_pipeline_stage_order():
    assert PIPELINE_STAGES == [
        "parsed",
        "chunked",
        "embedded",
        "summarized",
        "key points extracted",
        "entities extracted",
        "verified",
        "done",
    ]
