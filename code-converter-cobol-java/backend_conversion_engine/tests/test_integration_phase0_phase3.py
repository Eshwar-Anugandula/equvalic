"""
Integration tests: Phase 0 shared copybook detection through Phase 3 shared DTO generation.

End-to-end flow: provenance maps -> SharedCopybookDetector -> annotated IRs -> Phase 3 DTO suitability.

Validates: Requirements 14.1, 14.2, 14.3, 14.7

NOTE: Does NOT import ConversionEngine (too many dependencies). Directly uses
SharedCopybookDetector and verifies the data flow is suitable for Phase 3.
"""

import logging

import pytest

from core.shared_copybook_detector import SharedCopybookDetector, SharedCopybookResult


def _make_ir(field_names: list[str]) -> dict:
    """Build a minimal IR dict with the given field names under data_model.classes[].fields[]."""
    return {
        "data_model": {
            "classes": [
                {
                    "name": "WsRecord",
                    "fields": [{"name": fn, "type": "STRING"} for fn in field_names],
                }
            ]
        }
    }


class TestSharedCopybookDetectionAnnotatesIRs:
    """Two programs sharing COPY-ADDR copybook -> detector annotates fields ->
    shared_copybooks contains COPY-ADDR -> [PROG1, PROG2].

    Validates: Requirements 14.1, 14.2, 14.3
    """

    def setup_method(self):
        self.provenance_maps = {
            "PROG1": {
                "ADDR-LINE1": "COPY-ADDR",
                "ADDR-LINE2": "COPY-ADDR",
                "ACCT-NUM": "COPY-ACCT",
            },
            "PROG2": {
                "ADDR-LINE1": "COPY-ADDR",
                "ADDR-CITY": "COPY-ADDR",
                "BAL-AMT": "COPY-BAL",
            },
        }
        self.ir_programs = {
            "PROG1": _make_ir(["ADDR-LINE1", "ADDR-LINE2", "ACCT-NUM"]),
            "PROG2": _make_ir(["ADDR-LINE1", "ADDR-CITY", "BAL-AMT"]),
        }
        self.detector = SharedCopybookDetector()

    def test_shared_copybooks_contains_copy_addr(self):
        result = self.detector.detect(self.provenance_maps, self.ir_programs)

        assert "COPY-ADDR" in result.shared_copybooks
        assert sorted(result.shared_copybooks["COPY-ADDR"]) == ["PROG1", "PROG2"]

    def test_non_shared_copybooks_excluded(self):
        result = self.detector.detect(self.provenance_maps, self.ir_programs)

        # COPY-ACCT and COPY-BAL are each used by only one program
        assert "COPY-ACCT" not in result.shared_copybooks
        assert "COPY-BAL" not in result.shared_copybooks

    def test_annotated_irs_contain_both_programs(self):
        result = self.detector.detect(self.provenance_maps, self.ir_programs)

        assert "PROG1" in result.annotated_irs
        assert "PROG2" in result.annotated_irs

    def test_shared_fields_have_source_copybook_annotation(self):
        result = self.detector.detect(self.provenance_maps, self.ir_programs)

        prog1_fields = result.annotated_irs["PROG1"]["data_model"]["classes"][0]["fields"]
        addr_line1 = next(f for f in prog1_fields if f["name"] == "ADDR-LINE1")
        assert addr_line1["source_copybook"] == "COPY-ADDR"

    def test_shared_fields_have_is_shared_copybook_true(self):
        result = self.detector.detect(self.provenance_maps, self.ir_programs)

        prog2_fields = result.annotated_irs["PROG2"]["data_model"]["classes"][0]["fields"]
        addr_city = next(f for f in prog2_fields if f["name"] == "ADDR-CITY")
        assert addr_city["is_shared_copybook"] is True

    def test_non_shared_fields_have_is_shared_copybook_false(self):
        result = self.detector.detect(self.provenance_maps, self.ir_programs)

        prog1_fields = result.annotated_irs["PROG1"]["data_model"]["classes"][0]["fields"]
        acct_num = next(f for f in prog1_fields if f["name"] == "ACCT-NUM")
        assert acct_num["source_copybook"] == "COPY-ACCT"
        assert acct_num["is_shared_copybook"] is False


class TestAnnotatedIRsSuitableForDTOGeneration:
    """After detection, annotated IRs have is_shared_copybook=True on shared fields,
    which Phase 3 would use to generate shared DTOs.

    Validates: Requirements 14.3, 14.7
    """

    def setup_method(self):
        self.provenance_maps = {
            "PROG1": {"CUST-NAME": "COPY-CUST", "CUST-ID": "COPY-CUST", "LOCAL-VAR": "COPY-LOCAL"},
            "PROG2": {"CUST-NAME": "COPY-CUST", "CUST-ADDR": "COPY-CUST"},
            "PROG3": {"CUST-NAME": "COPY-CUST", "PROG3-ONLY": "COPY-P3"},
        }
        self.ir_programs = {
            "PROG1": _make_ir(["CUST-NAME", "CUST-ID", "LOCAL-VAR"]),
            "PROG2": _make_ir(["CUST-NAME", "CUST-ADDR"]),
            "PROG3": _make_ir(["CUST-NAME", "PROG3-ONLY"]),
        }
        self.detector = SharedCopybookDetector()
        self.result = self.detector.detect(self.provenance_maps, self.ir_programs)

    def test_all_shared_fields_marked_for_dto_generation(self):
        """Every field from COPY-CUST across all programs must be marked is_shared_copybook=True."""
        for prog_name in ["PROG1", "PROG2", "PROG3"]:
            fields = self.result.annotated_irs[prog_name]["data_model"]["classes"][0]["fields"]
            for field in fields:
                copybook = self.provenance_maps[prog_name].get(field["name"])
                if copybook == "COPY-CUST":
                    assert field.get("is_shared_copybook") is True, (
                        f"{prog_name}.{field['name']} should be marked shared"
                    )

    def test_shared_copybook_maps_to_all_referencing_programs(self):
        """Phase 3 needs to know which programs reference each shared copybook."""
        assert sorted(self.result.shared_copybooks["COPY-CUST"]) == ["PROG1", "PROG2", "PROG3"]

    def test_non_shared_fields_not_marked_for_shared_dto(self):
        """Fields from non-shared copybooks should NOT be marked for shared DTO generation."""
        prog1_fields = self.result.annotated_irs["PROG1"]["data_model"]["classes"][0]["fields"]
        local_var = next(f for f in prog1_fields if f["name"] == "LOCAL-VAR")
        assert local_var.get("is_shared_copybook") is False

    def test_annotated_ir_preserves_original_field_data(self):
        """Annotations should be additive — original field data must be preserved."""
        prog1_fields = self.result.annotated_irs["PROG1"]["data_model"]["classes"][0]["fields"]
        cust_name = next(f for f in prog1_fields if f["name"] == "CUST-NAME")
        assert cust_name["name"] == "CUST-NAME"
        assert cust_name["type"] == "STRING"


class TestNoSharedCopybooksProducesEmptyResult:
    """Single program -> no shared copybooks -> empty result.

    Validates: Requirements 14.2
    """

    def test_single_program_no_shared_copybooks(self):
        detector = SharedCopybookDetector()
        provenance = {"PROG1": {"FIELD-A": "COPY-X", "FIELD-B": "COPY-Y"}}
        irs = {"PROG1": _make_ir(["FIELD-A", "FIELD-B"])}

        result = detector.detect(provenance, irs)

        assert result.shared_copybooks == {}

    def test_single_program_annotated_ir_returned(self):
        detector = SharedCopybookDetector()
        provenance = {"PROG1": {"FIELD-A": "COPY-X"}}
        irs = {"PROG1": _make_ir(["FIELD-A"])}

        result = detector.detect(provenance, irs)

        assert "PROG1" in result.annotated_irs
        fields = result.annotated_irs["PROG1"]["data_model"]["classes"][0]["fields"]
        field_a = next(f for f in fields if f["name"] == "FIELD-A")
        assert field_a["source_copybook"] == "COPY-X"
        assert field_a["is_shared_copybook"] is False


class TestAbsentProvenanceMapsGracefulSkip:
    """None provenance maps -> empty result with no error.

    Validates: Requirements 14.6
    """

    def test_none_provenance_returns_empty_shared_copybooks(self):
        detector = SharedCopybookDetector()
        irs = {"PROG1": _make_ir(["FIELD-A"])}

        result = detector.detect(None, irs)

        assert result.shared_copybooks == {}

    def test_none_provenance_returns_original_irs_unannotated(self):
        detector = SharedCopybookDetector()
        irs = {"PROG1": _make_ir(["FIELD-A"])}

        result = detector.detect(None, irs)

        assert "PROG1" in result.annotated_irs
        field = result.annotated_irs["PROG1"]["data_model"]["classes"][0]["fields"][0]
        assert "source_copybook" not in field
        assert "is_shared_copybook" not in field

    def test_none_provenance_logs_warning(self, caplog):
        detector = SharedCopybookDetector()
        irs = {"PROG1": _make_ir(["FIELD-A"])}

        with caplog.at_level(logging.WARNING):
            detector.detect(None, irs)

        assert any("Provenance maps absent" in msg for msg in caplog.messages)

    def test_none_provenance_no_exception_raised(self):
        detector = SharedCopybookDetector()
        irs = {"PROG1": _make_ir(["FIELD-A"]), "PROG2": _make_ir(["FIELD-B"])}

        # Should not raise any exception
        result = detector.detect(None, irs)
        assert isinstance(result, SharedCopybookResult)
