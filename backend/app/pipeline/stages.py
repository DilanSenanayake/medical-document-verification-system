"""Canonical pipeline stage names — order matters."""

PIPELINE_STAGES: list[str] = [
    "parsed",
    "chunked",
    "embedded",
    "summarized",
    "key points extracted",
    "entities extracted",
    "verified",
    "done",
]
