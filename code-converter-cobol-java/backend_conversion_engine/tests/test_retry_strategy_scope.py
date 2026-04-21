"""
Unit tests for error_scope classification in load_before_snapshot.

Validates: Requirement 3.7 — WHEN the error set is empty,
THE Retry_Strategy SHALL set the scope field to "none".
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.retry_strategy import load_before_snapshot


class TestEmptyErrorSetScopeNone:
    """Req 3.7: empty error set → scope "none"."""

    def test_no_report_file(self, tmp_path: Path) -> None:
        """No conversion_report.json at all → error_scope is "none"."""
        snapshot = load_before_snapshot("PROG1", str(tmp_path))
        assert snapshot["error_scope"] == "none"

    def test_report_with_no_errors(self, tmp_path: Path) -> None:
        """Report exists but program has zero compilation errors → scope "none"."""
        report = {
            "program_outcomes": {
                "PROG1": {"gate_failed": "Gate D", "status": "FAIL"},
            },
            "compilation_report": {
                "programs": {
                    "PROG1": {
                        "compilation_status": "PASS",
                        "compilation_errors": 0,
                        "errors": [],
                    }
                }
            },
        }
        (tmp_path / "conversion_report.json").write_text(
            json.dumps(report), encoding="utf-8"
        )
        snapshot = load_before_snapshot("PROG1", str(tmp_path))
        assert snapshot["error_scope"] == "none"
        assert snapshot["error_types"] == {}

    def test_report_program_absent(self, tmp_path: Path) -> None:
        """Report exists but the target program is not mentioned → scope "none"."""
        report = {
            "program_outcomes": {
                "OTHER": {"gate_failed": "Gate D"},
            },
            "compilation_report": {"programs": {}},
        }
        (tmp_path / "conversion_report.json").write_text(
            json.dumps(report), encoding="utf-8"
        )
        snapshot = load_before_snapshot("PROG1", str(tmp_path))
        assert snapshot["error_scope"] == "none"
        assert snapshot["error_types"] == {}
