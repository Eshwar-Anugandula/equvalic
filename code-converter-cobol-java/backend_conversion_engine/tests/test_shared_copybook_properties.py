"""
Property-based tests for shared copybook detection.

CP-16: Shared Detection Threshold — shared iff >= 2 programs.
CP-17: Annotation Completeness — all shared fields annotated.

Validates: Requirements 14.1, 14.2, 14.3
"""

import hypothesis.strategies as st
from hypothesis import given, settings, assume, HealthCheck

from core.shared_copybook_detector import SharedCopybookDetector


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

_copybook_name = st.from_regex(r'CPY[A-Z]{2,5}', fullmatch=True)
_program_name = st.from_regex(r'PGM[A-Z]{2,5}', fullmatch=True)
_field_name = st.from_regex(r'FLD[A-Z]{2,5}', fullmatch=True)


@st.composite
def provenance_maps_strategy(draw):
    """Generate random provenance maps: program -> {field -> copybook}."""
    num_programs = draw(st.integers(min_value=1, max_value=5))
    num_copybooks = draw(st.integers(min_value=1, max_value=4))

    copybooks = [draw(_copybook_name) for _ in range(num_copybooks)]
    programs = [draw(_program_name) for _ in range(num_programs)]
    # Ensure unique program names
    programs = list(dict.fromkeys(programs))
    if not programs:
        programs = ["PGM_A"]

    provenance = {}
    ir_programs = {}
    for prog in programs:
        num_fields = draw(st.integers(min_value=1, max_value=4))
        field_map = {}
        fields = []
        for _ in range(num_fields):
            fname = draw(_field_name)
            cpy = draw(st.sampled_from(copybooks))
            field_map[fname] = cpy
            fields.append({"name": fname})
        provenance[prog] = field_map
        ir_programs[prog] = {"data_model": {"classes": [{"fields": fields}]}}

    return provenance, ir_programs, copybooks, programs


# ---------------------------------------------------------------------------
# CP-16: Shared Detection Threshold
# ---------------------------------------------------------------------------

class TestCP16SharedDetectionThreshold:
    """Generate random provenance maps; assert shared iff >= 2 programs."""

    @given(data=provenance_maps_strategy())
    @settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    def test_shared_iff_two_or_more_programs(self, data):
        provenance, ir_programs, copybooks, programs = data
        detector = SharedCopybookDetector()
        result = detector.detect(provenance, ir_programs)

        # Build expected: which copybooks are referenced by 2+ programs
        from collections import defaultdict
        cpy_to_progs = defaultdict(set)
        for prog, field_map in provenance.items():
            for cpy in set(field_map.values()):
                cpy_to_progs[cpy].add(prog)

        for cpy in copybooks:
            prog_count = len(cpy_to_progs.get(cpy, set()))
            if prog_count >= 2:
                assert cpy in result.shared_copybooks, (
                    f"Copybook {cpy} referenced by {prog_count} programs but not detected as shared"
                )
            else:
                assert cpy not in result.shared_copybooks, (
                    f"Copybook {cpy} referenced by {prog_count} program(s) but detected as shared"
                )


# ---------------------------------------------------------------------------
# CP-17: Annotation Completeness
# ---------------------------------------------------------------------------

class TestCP17AnnotationCompleteness:
    """Generate IRs with shared copybooks; assert all shared fields annotated."""

    @given(data=provenance_maps_strategy())
    @settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    def test_all_shared_fields_annotated(self, data):
        provenance, ir_programs, copybooks, programs = data
        detector = SharedCopybookDetector()
        result = detector.detect(provenance, ir_programs)

        for prog_name, ir in result.annotated_irs.items():
            field_map = provenance.get(prog_name, {})
            for cls in ir.get("data_model", {}).get("classes", []):
                for field in cls.get("fields", []):
                    fname = field.get("name", "")
                    cpy = field_map.get(fname)
                    if cpy and cpy in result.shared_copybooks:
                        assert field.get("source_copybook") == cpy, (
                            f"Field {fname} in {prog_name} missing source_copybook annotation"
                        )
                        assert field.get("is_shared_copybook") is True, (
                            f"Field {fname} in {prog_name} missing is_shared_copybook=True"
                        )
