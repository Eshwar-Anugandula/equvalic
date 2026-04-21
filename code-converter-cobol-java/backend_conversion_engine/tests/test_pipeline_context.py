"""Pipeline run id + structured log helper."""

import logging

from core.pipeline_context import emit_pipeline_event, new_conversion_run_id


def test_new_conversion_run_id_format():
    rid = new_conversion_run_id()
    assert len(rid) == 36
    assert rid.count("-") == 4


def test_emit_pipeline_event_respects_enabled(caplog):
    caplog.set_level(logging.INFO)
    logger = logging.getLogger("test_pipeline")
    emit_pipeline_event(
        logger, "run-1", "test_event", enabled=False, phase="x",
    )
    assert not any("[pipeline]" in r.message for r in caplog.records)


def test_emit_pipeline_event_when_enabled(caplog):
    caplog.set_level(logging.INFO)
    logger = logging.getLogger("test_pipeline2")
    emit_pipeline_event(
        logger, "run-2", "test_event", enabled=True, phase="y",
    )
    assert any("[pipeline]" in r.message for r in caplog.records)
    assert any("run-2" in r.message and "test_event" in r.message for r in caplog.records)
