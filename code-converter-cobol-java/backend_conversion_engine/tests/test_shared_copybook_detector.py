"""
Unit tests for SharedCopybookDetector.

Validates: Requirements 21.1
- Single program produces no shared copybooks
- Two programs sharing a copybook produces shared detection
- Absent provenance maps result in graceful skip with empty result
"""

import logging

import pytest

from core.shared_copybook_detector import SharedCopybookDetector, SharedCopybookResult


def _make_ir(field_names: list[str]) -> dict:
    """Helper: build a minimal IR dict with the given field names."""
    return {
        "data_model": {
            "classes": [
                {
                    "name": "TestClass",
                    "fields": [{"name": fn} for fn in field_names],
                }
            ]
        }
    }


class TestSingleProgramNoSharedCopybooks:
    """A single program can never produce shared copybooks."""

    def test_single_program_returns_empty_shared(self):
        detector = SharedCopybookDetector()
        provenance = {"PROG1": {"FIELD-A": "COPY-X", "FIELD-B": "COPY-Y"}}
        irs = {"PROG1": _make_ir(["FIELD-A", "FIELD-B"])}

        result = detector.detect(provenance, irs)

        assert result.shared_copybooks == {}

    def test_single_program_fields_not_marked_shared(self):
        detector = SharedCopybookDetector()
        provenance = {"PROG1": {"FIELD-A": "COPY-X"}}
        irs = {"PROG1": _make_ir(["FIELD-A"])}

        result = detector.detect(provenance, irs)

        field = result.annotated_irs["PROG1"]["data_model"]["classes"][0]["fields"][0]
        assert field["source_copybook"] == "COPY-X"
        assert field["is_shared_copybook"] is False


class TestTwoProgramsSharedCopybook:
    """Two programs referencing the same copybook triggers shared detection."""

    def test_shared_copybook_detected(self):
        detector = SharedCopybookDetector()
        provenance = {
            "PROG1": {"FIELD-A": "COPY-SHARED"},
            "PROG2": {"FIELD-B": "COPY-SHARED"},
        }
        irs = {
            "PROG1": _make_ir(["FIELD-A"]),
            "PROG2": _make_ir(["FIELD-B"]),
        }

        result = detector.detect(provenance, irs)

        assert "COPY-SHARED" in result.shared_copybooks
        assert sorted(result.shared_copybooks["COPY-SHARED"]) == ["PROG1", "PROG2"]

    def test_shared_fields_annotated_correctly(self):
        detector = SharedCopybookDetector()
        provenance = {
            "PROG1": {"FIELD-A": "COPY-SHARED", "FIELD-B": "COPY-PRIVATE"},
            "PROG2": {"FIELD-C": "COPY-SHARED"},
        }
        irs = {
            "PROG1": _make_ir(["FIELD-A", "FIELD-B"]),
            "PROG2": _make_ir(["FIELD-C"]),
        }

        result = detector.detect(provenance, irs)

        # PROG1 FIELD-A comes from shared copybook
        p1_fields = result.annotated_irs["PROG1"]["data_model"]["classes"][0]["fields"]
        field_a = next(f for f in p1_fields if f["name"] == "FIELD-A")
        assert field_a["source_copybook"] == "COPY-SHARED"
        assert field_a["is_shared_copybook"] is True

        # PROG1 FIELD-B comes from a private copybook
        field_b = next(f for f in p1_fields if f["name"] == "FIELD-B")
        assert field_b["source_copybook"] == "COPY-PRIVATE"
        assert field_b["is_shared_copybook"] is False

        # PROG2 FIELD-C comes from shared copybook
        p2_fields = result.annotated_irs["PROG2"]["data_model"]["classes"][0]["fields"]
        field_c = next(f for f in p2_fields if f["name"] == "FIELD-C")
        assert field_c["source_copybook"] == "COPY-SHARED"
        assert field_c["is_shared_copybook"] is True


class TestAbsentProvenanceMaps:
    """Absent/empty provenance maps produce graceful skip with empty result."""

    def test_none_provenance_returns_empty_shared(self):
        detector = SharedCopybookDetector()
        irs = {"PROG1": _make_ir(["FIELD-A"])}

        result = detector.detect(None, irs)

        assert result.shared_copybooks == {}
        assert "PROG1" in result.annotated_irs

    def test_empty_dict_provenance_returns_empty_shared(self):
        detector = SharedCopybookDetector()
        irs = {"PROG1": _make_ir(["FIELD-A"])}

        result = detector.detect({}, irs)

        assert result.shared_copybooks == {}
        assert "PROG1" in result.annotated_irs

    def test_absent_provenance_logs_warning(self, caplog):
        detector = SharedCopybookDetector()
        irs = {"PROG1": _make_ir(["FIELD-A"])}

        with caplog.at_level(logging.WARNING):
            detector.detect({}, irs)

        assert any("Provenance maps absent" in msg for msg in caplog.messages)

    def test_absent_provenance_preserves_original_ir(self):
        detector = SharedCopybookDetector()
        original_ir = _make_ir(["FIELD-A"])
        irs = {"PROG1": original_ir}

        result = detector.detect({}, irs)

        # IR should be returned as-is (no annotations added)
        returned_ir = result.annotated_irs["PROG1"]
        field = returned_ir["data_model"]["classes"][0]["fields"][0]
        assert "source_copybook" not in field
        assert "is_shared_copybook" not in field
