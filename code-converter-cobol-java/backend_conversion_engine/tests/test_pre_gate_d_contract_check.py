"""Pre–Gate D contract drift classification."""

from core.pre_gate_d_contract_check import analyze_pre_gate_errors


def test_empty_errors_no_skip():
    r = analyze_pre_gate_errors([])
    assert not r.should_skip_full_gate_d
    assert r.contract_mismatch_hits == 0


def test_contract_mismatch_storm_triggers_skip():
    lines = [
        "Foo.java:10: error: cannot find symbol",
        "  symbol:   variable ctx",
        "Foo.java:11: error: cannot find symbol",
        "  symbol:   variable ctx",
        "Foo.java:12: error: cannot find symbol",
        "  symbol:   variable ctx",
        "Foo.java:13: error: cannot find symbol",
        "  symbol:   variable ctx",
        "Foo.java:14: error: cannot find symbol",
        "  symbol:   variable ctx",
        "Bar.java:1: error: some other problem",
    ]
    r = analyze_pre_gate_errors(
        lines, min_contract_mismatch_errors=5, min_ratio=0.35
    )
    assert r.should_skip_full_gate_d
    assert r.failure_kind == "CONTRACT_MISMATCH"
    assert r.contract_mismatch_hits >= 5


def test_below_threshold_no_skip():
    lines = [
        "x.java:1: error: cannot find symbol",
        "  symbol:   variable ctx",
        "y.java:1: error: cannot resolve method foo",
    ]
    r = analyze_pre_gate_errors(
        lines, min_contract_mismatch_errors=5, min_ratio=0.35
    )
    assert not r.should_skip_full_gate_d
