"""Tests for wave_plan ↔ conversion handoff (see architecture/conversion-engine-hld.md §6)."""

import pytest

from shared.wave_plan_contract import wave_plan_program_contract


@pytest.mark.parametrize(
    "env,requires_ir,mode",
    [
        ("UTILITY", False, "utility"),
        ("JCL", False, "jcl_dialect"),
        ("COPYBOOK", False, "copybook_inline"),
        ("COPY", False, "copybook_inline"),
        ("BATCH", True, "cobol_ir"),
        ("ONLINE", True, "cobol_ir"),
        ("CICS", True, "cobol_ir"),
    ],
)
def test_wave_plan_program_contract(env, requires_ir, mode):
    c = wave_plan_program_contract(env)
    assert c["requires_ir"] is requires_ir
    assert c["conversion_mode"] == mode
