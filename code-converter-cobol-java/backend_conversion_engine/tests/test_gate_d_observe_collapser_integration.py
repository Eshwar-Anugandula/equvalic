"""
Integration test: Gate D _observe calls ErrorCollapser.collapse() and logs
the collapse ratio.

Validates: Requirements 1.7, 1.8
"""

import logging
import os
import sys
import tempfile
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.gate_d_deep_agent import GateDTools, GateDDeepAgent
from core.deep_agent_models import ComplexityTier, GateDState
from core.error_collapser import ErrorCollapser, ErrorGroup


# ---------------------------------------------------------------------------
# Helpers (same pattern as test_gate_d_deep_agent_properties.py)
# ---------------------------------------------------------------------------

def _make_tools(project_path: str) -> GateDTools:
    healing_module = MagicMock()
    enhanced_registry = MagicMock()
    ir_data = {"procedure_division": {"paragraphs": []}}
    return GateDTools(
        project_path=project_path,
        healing_module=healing_module,
        enhanced_registry=enhanced_registry,
        ir_data=ir_data,
    )


def _make_agent(tools: GateDTools, config=None):
    llm_client = MagicMock()
    return GateDDeepAgent(
        config=config or {"max_iterations": 5},
        llm_client=llm_client,
        tools=tools,
        tier=ComplexityTier.STANDARD,
    )


def _initial_state() -> dict:
    return {
        "errors": [],
        "plan": [],
        "iteration": 0,
        "fixed_count": 0,
        "manual_review": [],
        "halt": False,
        "prev_fixed_count": -1,
    }


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestObserveCallsErrorCollapser:
    """Verify _observe invokes ErrorCollapser.collapse() on raw errors
    and logs the collapse ratio when groups < errors.

    Validates: Requirements 1.7, 1.8
    """

    def test_observe_calls_collapse_on_raw_errors(self, tmp_path):
        """Req 1.7: _observe SHALL invoke ErrorCollapser on raw compilation errors."""
        tools = _make_tools(str(tmp_path))
        agent = _make_agent(tools)

        raw_errors = [
            {"file": "Svc.java", "line": 1, "column": 1,
             "message": "cannot find symbol; symbol: class Foo"},
            {"file": "Svc.java", "line": 5, "column": 1,
             "message": "cannot find symbol; symbol: class Foo"},
            {"file": "Svc.java", "line": 10, "column": 1,
             "message": "cannot find symbol; symbol: class Bar"},
        ]
        tools.compile_module = MagicMock(return_value=raw_errors)

        mock_groups = [
            ErrorGroup(root_symbol="Foo",
                       primary_error=raw_errors[0],
                       derivatives=[raw_errors[1]]),
            ErrorGroup(root_symbol="Bar",
                       primary_error=raw_errors[2],
                       derivatives=[]),
        ]

        with patch(
            "core.error_collapser.ErrorCollapser"
        ) as MockCollapser:
            instance = MockCollapser.return_value
            instance.collapse.return_value = mock_groups

            result = agent._observe(_initial_state())

            # ErrorCollapser was instantiated and collapse() called with raw errors
            MockCollapser.assert_called_once()
            instance.collapse.assert_called_once_with(raw_errors)

            # error_groups stored in state
            assert result["error_groups"] == mock_groups

    def test_observe_logs_collapse_ratio_when_reduced(self, tmp_path, caplog):
        """Req 1.8: _observe SHALL log the collapse ratio when groups < errors."""
        tools = _make_tools(str(tmp_path))
        agent = _make_agent(tools)

        raw_errors = [
            {"file": "A.java", "line": i, "column": 1,
             "message": f"cannot find symbol; symbol: class Foo; location: line {i}"}
            for i in range(1, 15)
        ]
        tools.compile_module = MagicMock(return_value=raw_errors)

        mock_groups = [
            ErrorGroup(root_symbol="Foo",
                       primary_error=raw_errors[0],
                       derivatives=raw_errors[1:]),
        ]

        with patch(
            "core.error_collapser.ErrorCollapser"
        ) as MockCollapser:
            instance = MockCollapser.return_value
            instance.collapse.return_value = mock_groups

            with caplog.at_level(logging.INFO, logger="core.gate_d_deep_agent"):
                agent._observe(_initial_state())

            # Check that the collapse ratio log message is present
            collapse_msgs = [
                r.message for r in caplog.records
                if "Collapsed" in r.message and "root causes" in r.message
            ]
            assert len(collapse_msgs) == 1
            assert "14" in collapse_msgs[0]  # original count
            assert "1" in collapse_msgs[0]   # collapsed count

    def test_observe_no_collapse_log_when_no_reduction(self, tmp_path, caplog):
        """When groups == errors (no collapsing), no collapse ratio is logged."""
        tools = _make_tools(str(tmp_path))
        agent = _make_agent(tools)

        raw_errors = [
            {"file": "A.java", "line": 1, "column": 1,
             "message": "cannot find symbol; symbol: class Foo"},
            {"file": "A.java", "line": 2, "column": 1,
             "message": "cannot find symbol; symbol: class Bar"},
        ]
        tools.compile_module = MagicMock(return_value=raw_errors)

        # Each error in its own group — no reduction
        mock_groups = [
            ErrorGroup(root_symbol="Foo",
                       primary_error=raw_errors[0], derivatives=[]),
            ErrorGroup(root_symbol="Bar",
                       primary_error=raw_errors[1], derivatives=[]),
        ]

        with patch(
            "core.error_collapser.ErrorCollapser"
        ) as MockCollapser:
            instance = MockCollapser.return_value
            instance.collapse.return_value = mock_groups

            with caplog.at_level(logging.INFO, logger="core.gate_d_deep_agent"):
                agent._observe(_initial_state())

            collapse_msgs = [
                r.message for r in caplog.records
                if "Collapsed" in r.message and "root causes" in r.message
            ]
            assert len(collapse_msgs) == 0

    def test_observe_empty_errors_still_calls_collapse(self, tmp_path):
        """Even with zero errors, _observe calls collapse() (returns [])."""
        tools = _make_tools(str(tmp_path))
        agent = _make_agent(tools)

        tools.compile_module = MagicMock(return_value=[])

        with patch(
            "core.error_collapser.ErrorCollapser"
        ) as MockCollapser:
            instance = MockCollapser.return_value
            instance.collapse.return_value = []

            result = agent._observe(_initial_state())

            instance.collapse.assert_called_once_with([])
            assert result["error_groups"] == []
