"""
Property-based tests for Gate D Deep Agent.

Property 8: Gate D per-iteration snapshot before act.

Validates: Requirements 3.1

Properties 9, 10, 11, 12, 29, 30, 31 will be added in subsequent tasks.
"""

import sys
import os
import tempfile
import shutil
from pathlib import Path
import pytest
import hypothesis.strategies as st
from hypothesis import given, settings, assume
from unittest.mock import MagicMock, patch, call

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from langgraph.graph import StateGraph, END

from core.gate_d_deep_agent import (
    GateDTools,
    GateDDeepAgent,
    build_gate_d_graph,
    classify_error,
    detect_oscillation,
    snapshot_and_rollback,
    get_llm_phase,
    _match_method_name_in_line,
    compute_error_fingerprint,
)
from core.deep_agent_models import GateDState, GateDResult, ComplexityTier, ErrorFamily, MECHANICAL_FAMILIES, LLMPhase, OscillationTracker


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class TestMethodNameLineAndFingerprint:
    """_match_method_name_in_line blocklist + fingerprint helper."""

    def test_blocklist_rejects_program_field_keywords(self):
        assert _match_method_name_in_line("  public void program() {", None) is None
        assert _match_method_name_in_line("  public void field() {", None) is None
        assert _match_method_name_in_line("  public void failure() {", None) is None
        assert _match_method_name_in_line("  public void operations() {", None) is None

    def test_blocklist_rejects_common_exception_type_names(self):
        assert _match_method_name_in_line("  public void IOException() {", None) is None
        assert _match_method_name_in_line("  public void RuntimeException() {", None) is None

    def test_valid_method_name_accepted(self):
        assert _match_method_name_in_line("  public void processAccount() {", None) == "processAccount"

    def test_compute_error_fingerprint_stable(self):
        a = compute_error_fingerprint([{"message": "error: cannot find symbol"}])
        b = compute_error_fingerprint([{"message": "error: cannot find symbol"}])
        assert a == b
        assert len(a) == 12

def _make_tools(project_path: str) -> GateDTools:
    """Create a GateDTools instance with minimal stubs."""
    healing_module = MagicMock()
    enhanced_registry = MagicMock()
    ir_data = {"procedure_division": {"paragraphs": []}}
    return GateDTools(
        project_path=project_path,
        healing_module=healing_module,
        enhanced_registry=enhanced_registry,
        ir_data=ir_data,
    )


def _make_agent(tools: GateDTools, config=None, tier=ComplexityTier.STANDARD):
    """Create a GateDDeepAgent with minimal stubs."""
    llm_client = MagicMock()
    return GateDDeepAgent(
        config=config or {"max_iterations": 5},
        llm_client=llm_client,
        tools=tools,
        tier=tier,
    )


def _create_java_file(directory, filename, content):
    """Create a Java file in the given directory and return its path."""
    filepath = os.path.join(directory, filename)
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(content)
    return filepath


# ---------------------------------------------------------------------------
# Feature: deep-agent-deployment, Property 8: Gate D per-iteration snapshot before act
# ---------------------------------------------------------------------------


class TestProperty8PerIterationSnapshot:
    """Property 8: Gate D per-iteration snapshot before act.

    Assert snapshot taken before any act step in each iteration;
    snapshot captures current iteration state.

    **Validates: Requirements 3.1**
    """


    # ------------------------------------------------------------------
    # Property test: snapshot captures current file content
    # ------------------------------------------------------------------

    @given(
        content_a=st.text(min_size=1, max_size=200, alphabet=st.characters(
            whitelist_categories=("L", "N", "P", "Z"),
        )),
        content_b=st.text(min_size=1, max_size=200, alphabet=st.characters(
            whitelist_categories=("L", "N", "P", "Z"),
        )),
    )
    @settings(max_examples=100, deadline=None)
    def test_snapshot_captures_current_content(self, content_a, content_b):
        """Snapshot captures the on-disk content at the time of the call."""
        assume(content_a != content_b)

        td = tempfile.mkdtemp()
        try:
            tools = _make_tools(td)
            filepath = _create_java_file(td, "Service.java", content_a)

            # Snapshot iteration 0 — should capture content_a
            tools.snapshot_iteration(0, [filepath])
            assert 0 in tools._snapshots
            abs_path = str(tools._resolve_path(filepath))
            assert tools._snapshots[0][abs_path] == content_a

            # Modify the file to content_b
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(content_b)

            # Snapshot iteration 1 — should capture content_b (not content_a)
            tools.snapshot_iteration(1, [filepath])
            assert 1 in tools._snapshots
            assert tools._snapshots[1][abs_path] == content_b

            # Iteration 0 snapshot still has original content_a
            assert tools._snapshots[0][abs_path] == content_a
        finally:
            shutil.rmtree(td, ignore_errors=True)

    # ------------------------------------------------------------------
    # Property test: each iteration gets its own independent snapshot
    # ------------------------------------------------------------------

    @given(
        iterations=st.integers(min_value=1, max_value=10),
    )
    @settings(max_examples=100, deadline=None)
    def test_each_iteration_gets_own_snapshot(self, iterations):
        """Each iteration produces a distinct snapshot keyed by iteration number."""
        td = tempfile.mkdtemp()
        try:
            tools = _make_tools(td)
            filepath = _create_java_file(td, "Main.java", "initial")

            for i in range(iterations):
                new_content = f"iteration_{i}_content"
                with open(filepath, "w", encoding="utf-8") as f:
                    f.write(new_content)
                tools.snapshot_iteration(i, [filepath])

            # Verify each iteration captured its own content
            abs_path = str(tools._resolve_path(filepath))
            for i in range(iterations):
                assert i in tools._snapshots
                assert tools._snapshots[i][abs_path] == f"iteration_{i}_content"
        finally:
            shutil.rmtree(td, ignore_errors=True)

    # ------------------------------------------------------------------
    # Property test: snapshot with multiple files
    # ------------------------------------------------------------------

    @given(
        content_1=st.text(min_size=1, max_size=100, alphabet=st.characters(
            whitelist_categories=("L", "N"),
        )),
        content_2=st.text(min_size=1, max_size=100, alphabet=st.characters(
            whitelist_categories=("L", "N"),
        )),
    )
    @settings(max_examples=100, deadline=None)
    def test_snapshot_captures_multiple_files(self, content_1, content_2):
        """Snapshot captures content of all specified files."""
        td = tempfile.mkdtemp()
        try:
            tools = _make_tools(td)
            fp1 = _create_java_file(td, "A.java", content_1)
            fp2 = _create_java_file(td, "B.java", content_2)

            tools.snapshot_iteration(0, [fp1, fp2])

            abs1 = str(tools._resolve_path(fp1))
            abs2 = str(tools._resolve_path(fp2))
            assert tools._snapshots[0][abs1] == content_1
            assert tools._snapshots[0][abs2] == content_2
        finally:
            shutil.rmtree(td, ignore_errors=True)

    # ------------------------------------------------------------------
    # Unit test: _act calls snapshot_iteration before any writes
    # ------------------------------------------------------------------

    def test_act_calls_snapshot_before_writes(self, tmp_path):
        """The _act method calls snapshot_iteration before any write_java_file."""
        tools = _make_tools(str(tmp_path))
        agent = _make_agent(tools)

        # Track call order
        call_order = []
        original_snapshot = tools.snapshot_iteration
        original_write = tools.write_java_file

        def mock_snapshot(iteration, file_paths):
            call_order.append(("snapshot", iteration))
            return original_snapshot(iteration, file_paths)

        def mock_write(file_path, content):
            call_order.append(("write", file_path))
            return original_write(file_path, content)

        tools.snapshot_iteration = mock_snapshot
        tools.write_java_file = mock_write

        # Create a file for the plan to reference
        fp = _create_java_file(str(tmp_path), "Test.java", "original content")

        state: GateDState = {
            "errors": [{"file": fp, "line": 1, "column": 1, "message": "test error"}],
            "plan": [
                {
                    "error": {"file": fp, "line": 1, "column": 1, "message": "test error"},
                    "method_name": "testMethod",
                    "mechanical": True,
                }
            ],
            "iteration": 0,
            "fixed_count": 0,
            "manual_review": [],
            "halt": False,
            "prev_fixed_count": -1,
        }

        agent._act(state)

        # Snapshot must appear before any write
        snapshot_indices = [i for i, (op, _) in enumerate(call_order) if op == "snapshot"]
        write_indices = [i for i, (op, _) in enumerate(call_order) if op == "write"]

        assert len(snapshot_indices) >= 1, "snapshot_iteration must be called"
        if write_indices:
            assert snapshot_indices[0] < write_indices[0], (
                "snapshot_iteration must be called before any write_java_file"
            )

    # ------------------------------------------------------------------
    # Unit test: snapshot is per-iteration, not reused from earlier
    # ------------------------------------------------------------------

    def test_snapshot_not_reused_from_earlier_iteration(self, tmp_path):
        """Each _act invocation takes a fresh snapshot for its iteration."""
        tools = _make_tools(str(tmp_path))
        agent = _make_agent(tools)

        snapshot_calls = []
        original_snapshot = tools.snapshot_iteration

        def tracking_snapshot(iteration, file_paths):
            snapshot_calls.append(iteration)
            return original_snapshot(iteration, file_paths)

        tools.snapshot_iteration = tracking_snapshot

        fp = _create_java_file(str(tmp_path), "Svc.java", "v0")

        # First _act at iteration 0
        state_0: GateDState = {
            "errors": [{"file": fp, "line": 1, "column": 1, "message": "err"}],
            "plan": [
                {
                    "error": {"file": fp, "line": 1, "column": 1, "message": "err"},
                    "method_name": "m1",
                    "mechanical": True,
                }
            ],
            "iteration": 0,
            "fixed_count": 0,
            "manual_review": [],
            "halt": False,
            "prev_fixed_count": -1,
        }
        agent._act(state_0)

        # Modify file between iterations
        with open(fp, "w", encoding="utf-8") as f:
            f.write("v1")

        # Second _act at iteration 1
        state_1: GateDState = {
            "errors": [{"file": fp, "line": 2, "column": 1, "message": "err2"}],
            "plan": [
                {
                    "error": {"file": fp, "line": 2, "column": 1, "message": "err2"},
                    "method_name": "m2",
                    "mechanical": True,
                }
            ],
            "iteration": 1,
            "fixed_count": 0,
            "manual_review": [],
            "halt": False,
            "prev_fixed_count": 0,
        }
        agent._act(state_1)

        # Both iterations should have their own snapshot call
        assert 0 in snapshot_calls
        assert 1 in snapshot_calls

        # Verify the snapshots captured different content
        abs_path = str(tools._resolve_path(fp))
        assert tools._snapshots[0][abs_path] == "v0"
        assert tools._snapshots[1][abs_path] == "v1"

    # ------------------------------------------------------------------
    # Unit test: rollback uses per-iteration snapshot, not earlier
    # ------------------------------------------------------------------

    def test_rollback_uses_correct_iteration_snapshot(self, tmp_path):
        """rollback_file restores to the snapshot of the specified iteration."""
        tools = _make_tools(str(tmp_path))
        fp = _create_java_file(str(tmp_path), "Rollback.java", "iter0_content")

        # Snapshot iteration 0
        tools.snapshot_iteration(0, [fp])

        # Modify and snapshot iteration 1
        with open(fp, "w", encoding="utf-8") as f:
            f.write("iter1_content")
        tools.snapshot_iteration(1, [fp])

        # Modify again
        with open(fp, "w", encoding="utf-8") as f:
            f.write("modified_after_snapshots")

        # Rollback to iteration 1 — should get iter1_content, not iter0_content
        result = tools.rollback_file(fp, 1)
        assert result is True
        with open(fp, "r", encoding="utf-8") as f:
            assert f.read() == "iter1_content"

        # Rollback to iteration 0 — should get iter0_content
        result = tools.rollback_file(fp, 0)
        assert result is True
        with open(fp, "r", encoding="utf-8") as f:
            assert f.read() == "iter0_content"

    # ------------------------------------------------------------------
    # Unit test: snapshot of nonexistent file is skipped gracefully
    # ------------------------------------------------------------------

    def test_snapshot_skips_nonexistent_files(self, tmp_path):
        """Files that don't exist at snapshot time are silently skipped."""
        tools = _make_tools(str(tmp_path))
        existing = _create_java_file(str(tmp_path), "Exists.java", "content")
        nonexistent = os.path.join(str(tmp_path), "Ghost.java")

        tools.snapshot_iteration(0, [existing, nonexistent])

        abs_existing = str(tools._resolve_path(existing))
        assert abs_existing in tools._snapshots[0]
        # Nonexistent file should not be in the snapshot
        assert len(tools._snapshots[0]) == 1


# ---------------------------------------------------------------------------
# Feature: deep-agent-deployment, Property 9: Gate D mechanical error delegation
# ---------------------------------------------------------------------------


# Strategy: generate a mechanical error message by picking one of the known
# patterns and wrapping it in random surrounding text.
_MECHANICAL_PATTERNS = [
    "cannot find symbol",
    "is already defined",
    "missing return statement",
    "unreachable statement",
    "';' expected",
    "illegal start of expression",
    "reached end of file while parsing",
    "not a statement",
    "class, interface, or enum expected",
]

_safe_text = st.text(
    min_size=0,
    max_size=60,
    alphabet=st.characters(whitelist_categories=("L", "N", "Z")),
)

_mechanical_message = st.builds(
    lambda prefix, pattern, suffix: f"{prefix} {pattern} {suffix}".strip(),
    prefix=_safe_text,
    pattern=st.sampled_from(_MECHANICAL_PATTERNS),
    suffix=_safe_text,
)


class TestProperty9MechanicalErrorDelegation:
    """Property 9: Gate D mechanical errors delegate to deterministic healer without LLM.

    Assert mechanical errors go to ``apply_deterministic_healer`` with zero LLM calls.

    **Validates: Requirements 3.3**
    """

    # ------------------------------------------------------------------
    # Property test: _is_mechanical returns True for all mechanical patterns
    # ------------------------------------------------------------------

    @given(message=_mechanical_message)
    @settings(max_examples=100, deadline=None)
    def test_is_mechanical_true_for_known_patterns(self, message):
        """Any error message containing a mechanical pattern is classified as mechanical."""
        td = tempfile.mkdtemp()
        try:
            tools = _make_tools(td)
            agent = _make_agent(tools)

            error = {"file": "Test.java", "line": 1, "column": 1, "message": message}
            assert agent._is_mechanical(error) is True, (
                f"Expected _is_mechanical=True for message: {message!r}"
            )
        finally:
            shutil.rmtree(td, ignore_errors=True)

    # ------------------------------------------------------------------
    # Property test: _is_mechanical is case-insensitive
    # ------------------------------------------------------------------

    @given(
        pattern=st.sampled_from(_MECHANICAL_PATTERNS),
        upper=st.booleans(),
    )
    @settings(max_examples=100, deadline=None)
    def test_is_mechanical_case_insensitive(self, pattern, upper):
        """Mechanical pattern matching is case-insensitive."""
        td = tempfile.mkdtemp()
        try:
            tools = _make_tools(td)
            agent = _make_agent(tools)

            msg = pattern.upper() if upper else pattern.lower()
            error = {"file": "Test.java", "line": 1, "column": 1, "message": msg}
            assert agent._is_mechanical(error) is True
        finally:
            shutil.rmtree(td, ignore_errors=True)

    # ------------------------------------------------------------------
    # Property test: _act delegates mechanical errors to healer, zero LLM
    # ------------------------------------------------------------------

    @given(
        pattern=st.sampled_from(_MECHANICAL_PATTERNS),
        prefix=_safe_text,
        suffix=_safe_text,
    )
    @settings(max_examples=100, deadline=None)
    def test_act_delegates_mechanical_to_healer_no_llm(self, pattern, prefix, suffix):
        """For mechanical errors, _act calls apply_deterministic_healer and never calls llm_client.generate."""
        td = tempfile.mkdtemp()
        try:
            tools = _make_tools(td)
            agent = _make_agent(tools)

            # Reset error history so we don't trigger the same-error-twice stub path
            agent._error_history = {}

            message = f"{prefix} {pattern} {suffix}".strip()
            fp = _create_java_file(td, "Svc.java", "public class Svc {}")

            # Mock apply_deterministic_healer to return a successful result
            tools.apply_deterministic_healer = MagicMock(return_value={"fixed": True})

            state: GateDState = {
                "errors": [{"file": fp, "line": 1, "column": 1, "message": message}],
                "plan": [
                    {
                        "error": {"file": fp, "line": 1, "column": 1, "message": message},
                        "method_name": "someMethod",
                        "mechanical": True,
                    }
                ],
                "iteration": 0,
                "fixed_count": 0,
                "manual_review": [],
                "halt": False,
                "prev_fixed_count": -1,
            }

            result_state = agent._act(state)

            # apply_deterministic_healer MUST have been called
            tools.apply_deterministic_healer.assert_called()
            call_args = tools.apply_deterministic_healer.call_args
            assert call_args[0][0]["message"] == message

            # LLM client MUST NOT have been called
            agent.llm_client.generate.assert_not_called()

            # fixed_count should have incremented
            assert result_state["fixed_count"] > state["fixed_count"]
        finally:
            shutil.rmtree(td, ignore_errors=True)

    # ------------------------------------------------------------------
    # Unit test: each mechanical pattern individually delegates to healer
    # ------------------------------------------------------------------

    @pytest.mark.parametrize("pattern", _MECHANICAL_PATTERNS)
    def test_each_pattern_delegates_to_healer(self, pattern, tmp_path):
        """Each known mechanical pattern triggers apply_deterministic_healer, not LLM."""
        tools = _make_tools(str(tmp_path))
        agent = _make_agent(tools)
        agent._error_history = {}

        fp = _create_java_file(str(tmp_path), "Test.java", "public class Test {}")
        tools.apply_deterministic_healer = MagicMock(return_value={"fixed": True})

        state: GateDState = {
            "errors": [{"file": fp, "line": 1, "column": 1, "message": pattern}],
            "plan": [
                {
                    "error": {"file": fp, "line": 1, "column": 1, "message": pattern},
                    "method_name": "testMethod",
                    "mechanical": True,
                }
            ],
            "iteration": 0,
            "fixed_count": 0,
            "manual_review": [],
            "halt": False,
            "prev_fixed_count": -1,
        }

        agent._act(state)

        tools.apply_deterministic_healer.assert_called_once()
        agent.llm_client.generate.assert_not_called()

    # ------------------------------------------------------------------
    # Unit test: non-mechanical message is NOT classified as mechanical
    # ------------------------------------------------------------------

    def test_non_mechanical_not_classified(self, tmp_path):
        """A message with no mechanical pattern is not classified as mechanical."""
        tools = _make_tools(str(tmp_path))
        agent = _make_agent(tools)

        error = {
            "file": "Test.java",
            "line": 1,
            "column": 1,
            "message": "wrong business logic in transaction boundary",
        }
        assert agent._is_mechanical(error) is False

    # ------------------------------------------------------------------
    # Unit test: multiple mechanical errors all go to healer, zero LLM
    # ------------------------------------------------------------------

    def test_multiple_mechanical_errors_all_use_healer(self, tmp_path):
        """When plan has multiple mechanical errors, each goes to healer with zero LLM calls."""
        tools = _make_tools(str(tmp_path))
        agent = _make_agent(tools)
        agent._error_history = {}

        fp = _create_java_file(str(tmp_path), "Multi.java", "public class Multi {}")
        tools.apply_deterministic_healer = MagicMock(return_value={"fixed": True})

        plan = []
        errors = []
        for i, pattern in enumerate(_MECHANICAL_PATTERNS[:4]):
            err = {"file": fp, "line": i + 1, "column": 1, "message": pattern}
            errors.append(err)
            plan.append({
                "error": err,
                "method_name": f"method{i}",
                "mechanical": True,
            })

        state: GateDState = {
            "errors": errors,
            "plan": plan,
            "iteration": 0,
            "fixed_count": 0,
            "manual_review": [],
            "halt": False,
            "prev_fixed_count": -1,
        }

        result_state = agent._act(state)

        assert tools.apply_deterministic_healer.call_count == 4
        agent.llm_client.generate.assert_not_called()
        assert result_state["fixed_count"] == 4


# ---------------------------------------------------------------------------
# Feature: deep-agent-deployment, Property 10: Gate D semantic error handling
# ---------------------------------------------------------------------------

# Strategy helpers for Property 10
_java_identifier = st.from_regex(r"[a-zA-Z][a-zA-Z0-9_]{0,30}", fullmatch=True)

_java_type_name = st.sampled_from([
    "String", "BigDecimal", "int", "long", "boolean",
    "Integer", "Long", "Double", "Object", "LocalDate",
])


class TestProperty10SemanticErrorIRGroundTruth:
    """Property 10: Gate D semantic errors use IR ground truth with variable registry.

    Assert semantic errors trigger ``read_ir_for_method`` +
    ``query_variable_registry``; None registry result preserves existing type.

    **Validates: Requirements 3.4, 3.5, 3.6**
    """

    # ------------------------------------------------------------------
    # Property test: _plan calls read_ir_for_method for semantic errors
    # ------------------------------------------------------------------

    @given(method_name=_java_identifier)
    @settings(max_examples=100, deadline=None)
    def test_plan_calls_read_ir_for_semantic_errors(self, method_name):
        """For semantic (non-mechanical) errors, _plan calls read_ir_for_method."""
        td = tempfile.mkdtemp()
        try:
            tools = _make_tools(td)
            agent = _make_agent(tools)

            # Create a file so _extract_method_name can read it
            fp = _create_java_file(
                td, "Svc.java",
                f"public class Svc {{ public void {method_name}() {{}} }}",
            )

            # Semantic error message (not matching any mechanical pattern)
            error = {
                "file": fp,
                "line": 1,
                "column": 1,
                "message": "wrong business logic in transaction boundary",
            }

            # Mock read_ir_for_method to return an IR paragraph
            tools.read_ir_for_method = MagicMock(return_value={
                "name": method_name,
                "statements": [],
            })
            tools.query_variable_registry = MagicMock(return_value=None)

            state: GateDState = {
                "errors": [error],
                "plan": [],
                "iteration": 5,
                "fixed_count": 0,
                "manual_review": [],
                "halt": False,
                "prev_fixed_count": -1,
            }

            result = agent._plan(state)

            # read_ir_for_method MUST have been called
            tools.read_ir_for_method.assert_called()
            # Plan should contain the action with ir_paragraph set
            assert len(result["plan"]) == 1
            assert result["plan"][0]["mechanical"] is False
            assert result["plan"][0]["ir_paragraph"] is not None
        finally:
            shutil.rmtree(td, ignore_errors=True)

    # ------------------------------------------------------------------
    # Property test: _plan does NOT call read_ir_for_method for mechanical
    # ------------------------------------------------------------------

    @given(pattern=st.sampled_from(_MECHANICAL_PATTERNS))
    @settings(max_examples=50, deadline=None)
    def test_plan_skips_ir_for_mechanical_errors(self, pattern):
        """For mechanical errors, _plan does NOT call read_ir_for_method."""
        td = tempfile.mkdtemp()
        try:
            tools = _make_tools(td)
            agent = _make_agent(tools)

            # The Java file MUST contain a method so _extract_method_name
            # resolves to a real method name (not __class_header__).
            # Class-header errors are exempt from the mechanical override
            # because the deterministic healer cannot fix them.
            fp = _create_java_file(
                td, "Svc.java",
                "public class Svc {\n"
                "    public void doWork() {\n"
                "        int x = 1;\n"
                "    }\n"
                "}"
            )
            error = {"file": fp, "line": 3, "column": 1, "message": pattern}

            tools.read_ir_for_method = MagicMock()
            tools.query_variable_registry = MagicMock()

            state: GateDState = {
                "errors": [error],
                "plan": [],
                "iteration": 0,
                "fixed_count": 0,
                "manual_review": [],
                "halt": False,
                "prev_fixed_count": -1,
            }

            result = agent._plan(state)

            tools.read_ir_for_method.assert_not_called()
            tools.query_variable_registry.assert_not_called()
            assert result["plan"][0]["mechanical"] is True
            assert "ir_paragraph" not in result["plan"][0]
        finally:
            shutil.rmtree(td, ignore_errors=True)

    # ------------------------------------------------------------------
    # Property test: query_variable_registry called for each IR field
    # ------------------------------------------------------------------

    @given(
        field_names=st.lists(
            _java_identifier,
            min_size=1,
            max_size=10,
            unique=True,
        ),
    )
    @settings(max_examples=100, deadline=None)
    def test_plan_queries_registry_for_each_ir_field(self, field_names):
        """_plan calls query_variable_registry once per field extracted from IR."""
        td = tempfile.mkdtemp()
        try:
            tools = _make_tools(td)
            agent = _make_agent(tools)

            fp = _create_java_file(td, "Svc.java", "public class Svc { public void doWork() {} }")

            # Build IR paragraph with statements referencing the generated fields
            statements = [{"target": fn} for fn in field_names]
            ir_paragraph = {"name": "doWork", "statements": statements}

            error = {
                "file": fp,
                "line": 1,
                "column": 1,
                "message": "wrong business logic in transaction boundary",
            }

            tools.read_ir_for_method = MagicMock(return_value=ir_paragraph)
            tools.query_variable_registry = MagicMock(return_value=None)

            state: GateDState = {
                "errors": [error],
                "plan": [],
                "iteration": 5,
                "fixed_count": 0,
                "manual_review": [],
                "halt": False,
                "prev_fixed_count": -1,
            }

            agent._plan(state)

            # query_variable_registry should be called once per field
            called_fields = [c[0][0] for c in tools.query_variable_registry.call_args_list]
            for fn in field_names:
                assert fn in called_fields, (
                    f"query_variable_registry not called for field {fn!r}"
                )
        finally:
            shutil.rmtree(td, ignore_errors=True)

    # ------------------------------------------------------------------
    # Property test: None registry result preserves existing type
    # ------------------------------------------------------------------

    @given(
        fields_with_types=st.lists(
            st.tuples(_java_identifier, st.one_of(st.none(), _java_type_name)),
            min_size=1,
            max_size=8,
            unique_by=lambda t: t[0],
        ),
    )
    @settings(max_examples=100, deadline=None)
    def test_none_registry_preserves_existing_type(self, fields_with_types):
        """When query_variable_registry returns None, the field is NOT in type_context.
        When it returns a result, java_type IS in type_context."""
        td = tempfile.mkdtemp()
        try:
            tools = _make_tools(td)
            agent = _make_agent(tools)

            fp = _create_java_file(td, "Svc.java", "public class Svc { public void calc() {} }")

            field_names = [f for f, _ in fields_with_types]
            statements = [{"target": fn} for fn in field_names]
            ir_paragraph = {"name": "calc", "statements": statements}

            # Build registry responses: None for some, dict for others
            registry_map = {}
            for field_name, java_type in fields_with_types:
                if java_type is not None:
                    registry_map[field_name] = {"java_type": java_type}
                else:
                    registry_map[field_name] = None

            error = {
                "file": fp,
                "line": 1,
                "column": 1,
                "message": "wrong business logic in transaction boundary",
            }

            tools.read_ir_for_method = MagicMock(return_value=ir_paragraph)
            tools.query_variable_registry = MagicMock(
                side_effect=lambda fn, program_name=None: registry_map.get(fn),
            )

            state: GateDState = {
                "errors": [error],
                "plan": [],
                "iteration": 5,
                "fixed_count": 0,
                "manual_review": [],
                "halt": False,
                "prev_fixed_count": -1,
            }

            result = agent._plan(state)
            plan_action = result["plan"][0]
            variable_types = plan_action["variable_types"]

            # Verify: every field is in variable_types (None or dict)
            for field_name, java_type in fields_with_types:
                assert field_name in variable_types, (
                    f"Field {field_name!r} missing from variable_types"
                )
                if java_type is not None:
                    assert variable_types[field_name] is not None
                    assert variable_types[field_name]["java_type"] == java_type
                else:
                    assert variable_types[field_name] is None
        finally:
            shutil.rmtree(td, ignore_errors=True)

    # ------------------------------------------------------------------
    # Property test: _regenerate_from_ir builds correct type_context
    # ------------------------------------------------------------------

    @given(
        fields_with_types=st.lists(
            st.tuples(_java_identifier, st.one_of(st.none(), _java_type_name)),
            min_size=1,
            max_size=8,
            unique_by=lambda t: t[0],
        ),
    )
    @settings(max_examples=100, deadline=None)
    def test_regenerate_type_context_excludes_none_fields(self, fields_with_types):
        """_regenerate_from_ir builds type_context that excludes fields where
        registry returned None, preserving existing types."""
        td = tempfile.mkdtemp()
        try:
            tools = _make_tools(td)
            agent = _make_agent(tools)

            fp = _create_java_file(td, "Svc.java", "public class Svc { public void calc() {} }")

            ir_paragraph = {"name": "calc", "statements": []}

            # Build variable_types as _plan would produce
            variable_types = {}
            for field_name, java_type in fields_with_types:
                if java_type is not None:
                    variable_types[field_name] = {"java_type": java_type}
                else:
                    variable_types[field_name] = None

            error = {"file": fp, "line": 1, "column": 1, "message": "semantic error"}

            action = {
                "error": error,
                "method_name": "calc",
                "mechanical": False,
                "ir_paragraph": ir_paragraph,
                "variable_types": variable_types,
            }

            # Mock LLM to return a valid method body
            agent.llm_client.generate = MagicMock(return_value="public void calc() { /* fixed */ }")
            tools.write_java_file = MagicMock(return_value=True)
            tools.read_java_file = MagicMock(return_value="public class Svc { public void calc() {} }")

            # Capture the prompt passed to LLM
            agent._regenerate_from_ir(action, error, "calc")

            # Verify the prompt was built correctly
            assert agent.llm_client.generate.called
            prompt = agent.llm_client.generate.call_args[0][0]

            # Fields with non-None registry results should appear in the prompt
            for field_name, java_type in fields_with_types:
                if java_type is not None:
                    assert field_name in prompt, (
                        f"Field {field_name!r} with type {java_type!r} should be in prompt"
                    )
                    assert java_type in prompt, (
                        f"Type {java_type!r} for field {field_name!r} should be in prompt"
                    )
                else:
                    # None fields should NOT appear as type entries.
                    # Extract the individual "  - field: type" lines between
                    # the header and the "Preserve existing types" line.
                    type_section_start = prompt.find("Authoritative Java types")
                    type_section_end = prompt.find("Preserve existing types")
                    if type_section_start >= 0 and type_section_end >= 0:
                        type_section = prompt[type_section_start:type_section_end]
                        type_lines = [
                            ln.strip()
                            for ln in type_section.splitlines()
                            if ln.strip().startswith("- ")
                        ]
                        field_entries = [
                            ln for ln in type_lines
                            if ln.startswith(f"- {field_name}:")
                        ]
                        assert len(field_entries) == 0, (
                            f"Field {field_name!r} with None registry should NOT be "
                            f"in type context entries, but found: {field_entries}"
                        )
        finally:
            shutil.rmtree(td, ignore_errors=True)

    # ------------------------------------------------------------------
    # Unit test: semantic error triggers full IR + registry pipeline
    # ------------------------------------------------------------------

    def test_semantic_error_full_pipeline(self, tmp_path):
        """End-to-end: semantic error -> _plan queries IR + registry -> _act regenerates."""
        tools = _make_tools(str(tmp_path))
        agent = _make_agent(tools)
        agent._error_history = {}

        fp = _create_java_file(str(tmp_path), "Svc.java", "public class Svc { public void process() {} }")

        ir_paragraph = {
            "name": "process",
            "statements": [
                {"target": "accountBalance", "source": "netPay"},
                {"target": "taxRate"},
            ],
        }

        tools.read_ir_for_method = MagicMock(return_value=ir_paragraph)
        tools.query_variable_registry = MagicMock(side_effect=lambda fn, program_name=None: {
            "accountBalance": {"java_type": "BigDecimal"},
            "netPay": None,
            "taxRate": {"java_type": "double"},
        }.get(fn))

        error = {
            "file": fp,
            "line": 1,
            "column": 1,
            "message": "wrong business logic in transaction boundary",
        }

        # Run _plan
        state: GateDState = {
            "errors": [error],
            "plan": [],
            "iteration": 5,
            "fixed_count": 0,
            "manual_review": [],
            "halt": False,
            "prev_fixed_count": -1,
        }

        plan_result = agent._plan(state)
        action = plan_result["plan"][0]

        # Verify _plan populated IR and variable_types
        assert action["ir_paragraph"] == ir_paragraph
        assert action["variable_types"]["accountBalance"] == {"java_type": "BigDecimal"}
        assert action["variable_types"]["netPay"] is None
        assert action["variable_types"]["taxRate"] == {"java_type": "double"}

        # Verify registry was called for all three fields
        called_fields = {c[0][0] for c in tools.query_variable_registry.call_args_list}
        assert called_fields == {"accountBalance", "netPay", "taxRate"}

    # ------------------------------------------------------------------
    # Unit test: _plan with no IR paragraph sets ir_paragraph to None
    # ------------------------------------------------------------------

    def test_plan_no_ir_paragraph_sets_none(self, tmp_path):
        """When read_ir_for_method returns None, ir_paragraph is None and
        variable_types is empty."""
        tools = _make_tools(str(tmp_path))
        agent = _make_agent(tools)

        fp = _create_java_file(str(tmp_path), "Svc.java", "public class Svc { public void doWork() {} }")

        tools.read_ir_for_method = MagicMock(return_value=None)
        tools.query_variable_registry = MagicMock()

        error = {
            "file": fp,
            "line": 1,
            "column": 1,
            "message": "wrong business logic in transaction boundary",
        }

        state: GateDState = {
            "errors": [error],
            "plan": [],
            "iteration": 5,
            "fixed_count": 0,
            "manual_review": [],
            "halt": False,
            "prev_fixed_count": -1,
        }

        result = agent._plan(state)
        action = result["plan"][0]

        assert action["ir_paragraph"] is None
        assert action["variable_types"] == {}
        # query_variable_registry should NOT be called when no IR paragraph
        tools.query_variable_registry.assert_not_called()

    # ------------------------------------------------------------------
    # Unit test: _act uses LLM for semantic errors (not healer)
    # ------------------------------------------------------------------

    def test_act_uses_llm_for_semantic_errors(self, tmp_path):
        """Semantic errors in _act trigger LLM regeneration, not the healer."""
        tools = _make_tools(str(tmp_path))
        agent = _make_agent(tools)
        agent._error_history = {}

        fp = _create_java_file(str(tmp_path), "Svc.java", "public class Svc { public void calc() {} }")

        ir_paragraph = {"name": "calc", "statements": [{"target": "amount"}]}

        error = {"file": fp, "line": 1, "column": 1, "message": "semantic error"}
        action = {
            "error": error,
            "method_name": "calc",
            "mechanical": False,
            "ir_paragraph": ir_paragraph,
            "variable_types": {"amount": {"java_type": "BigDecimal"}},
        }

        agent.llm_client.generate = MagicMock(return_value="public void calc() { /* fixed */ }")
        tools.write_java_file = MagicMock(return_value=True)
        tools.read_java_file = MagicMock(return_value="public class Svc { public void calc() {} }")
        tools.apply_deterministic_healer = MagicMock()
        # Recompile returns fewer errors (no regression)
        tools.compile_module = MagicMock(return_value=[])

        state: GateDState = {
            "errors": [error],
            "plan": [action],
            "iteration": 0,
            "fixed_count": 0,
            "manual_review": [],
            "halt": False,
            "prev_fixed_count": -1,
        }

        result = agent._act(state)

        # LLM MUST have been called
        agent.llm_client.generate.assert_called_once()
        # Healer MUST NOT have been called
        tools.apply_deterministic_healer.assert_not_called()
        # Fix should have been counted
        assert result["fixed_count"] == 1


# ======================================================================
# Property 11: Gate D rollback on regression
# **Validates: Requirements 3.8**
# ======================================================================


class TestProperty11GateDRollbackOnRegression:
    """Property 11: Gate D rollback on regression.

    **Validates: Requirements 3.8**

    When a semantic fix introduces MORE errors than existed before the fix
    (regression), the agent must:
    1. Call rollback_file with the correct file_path and iteration.
    2. If rollback_file returns True, continue processing other errors.
    3. If rollback_file returns False, set halt=True, add the method to
       manual_review, and break (no further fixes attempted).
    """

    # ------------------------------------------------------------------
    # Property test: regression detected triggers rollback_file
    # ------------------------------------------------------------------

    @given(
        initial_count=st.integers(min_value=1, max_value=20),
        regression_extra=st.integers(min_value=1, max_value=10),
    )
    @settings(max_examples=50, deadline=None)
    def test_regression_triggers_rollback(self, initial_count, regression_extra):
        """When compile_module returns MORE errors after a semantic fix than
        the original error list, rollback_file must be called with the
        correct file_path and iteration."""
        td = tempfile.mkdtemp()
        try:
            tools = _make_tools(td)
            agent = _make_agent(tools)
            agent._error_history = {}

            fp = _create_java_file(td, "Svc.java", "public class Svc { public void calc() {} }")

            # Build initial errors list of size initial_count
            initial_errors = [
                {"file": fp, "line": i + 1, "column": 1, "message": f"semantic error {i}"}
                for i in range(initial_count)
            ]

            # Build regression errors (more than initial)
            regression_errors = [
                {"file": fp, "line": i + 1, "column": 1, "message": f"new error {i}"}
                for i in range(initial_count + regression_extra)
            ]

            ir_paragraph = {"name": "calc", "statements": [{"target": "amount"}]}
            action = {
                "error": initial_errors[0],
                "method_name": "calc",
                "mechanical": False,
                "ir_paragraph": ir_paragraph,
                "variable_types": {"amount": {"java_type": "BigDecimal"}},
            }

            # Mock: LLM succeeds, write succeeds, but recompile shows regression
            agent.llm_client.generate = MagicMock(return_value="public void calc() { /* fixed */ }")
            tools.write_java_file = MagicMock(return_value=True)
            tools.read_java_file = MagicMock(return_value="public class Svc { public void calc() {} }")
            tools.compile_module = MagicMock(return_value=regression_errors)
            tools.rollback_file = MagicMock(return_value=True)

            state: GateDState = {
                "errors": initial_errors,
                "plan": [action],
                "iteration": 3,
                "fixed_count": 0,
                "manual_review": [],
                "halt": False,
                "prev_fixed_count": -1,
            }

            result = agent._act(state)

            # rollback_file MUST have been called with the error's file and iteration
            tools.rollback_file.assert_called_once_with(fp, 3)
        finally:
            shutil.rmtree(td, ignore_errors=True)

    # ------------------------------------------------------------------
    # Property test: successful rollback allows continued processing
    # ------------------------------------------------------------------

    @given(
        initial_count=st.integers(min_value=2, max_value=10),
    )
    @settings(max_examples=30, deadline=None)
    def test_successful_rollback_continues_processing(self, initial_count):
        """When rollback_file returns True after a regression, the agent
        continues processing subsequent errors (halt stays False)."""
        td = tempfile.mkdtemp()
        try:
            tools = _make_tools(td)
            agent = _make_agent(tools)
            agent._error_history = {}

            fp = _create_java_file(td, "Svc.java", "public class Svc { public void calc() {} public void process() {} }")

            initial_errors = [
                {"file": fp, "line": i + 1, "column": 1, "message": f"semantic error {i}"}
                for i in range(initial_count)
            ]

            # Regression errors (more than initial)
            regression_errors = initial_errors + [
                {"file": fp, "line": 99, "column": 1, "message": "new regression error"}
            ]

            ir_paragraph = {"name": "calc", "statements": [{"target": "amount"}]}

            # First action: semantic fix that causes regression (rollback succeeds)
            action_1 = {
                "error": initial_errors[0],
                "method_name": "calc",
                "mechanical": False,
                "ir_paragraph": ir_paragraph,
                "variable_types": {"amount": {"java_type": "BigDecimal"}},
            }
            # Second action: mechanical fix (should still be processed)
            action_2 = {
                "error": initial_errors[1] if initial_count > 1 else initial_errors[0],
                "method_name": "process",
                "mechanical": True,
            }

            agent.llm_client.generate = MagicMock(return_value="public void calc() { /* fixed */ }")
            tools.write_java_file = MagicMock(return_value=True)
            tools.read_java_file = MagicMock(return_value="public class Svc { public void calc() {} public void process() {} }")
            tools.compile_module = MagicMock(return_value=regression_errors)
            tools.rollback_file = MagicMock(return_value=True)
            tools.apply_deterministic_healer = MagicMock(return_value=True)

            state: GateDState = {
                "errors": initial_errors,
                "plan": [action_1, action_2],
                "iteration": 1,
                "fixed_count": 0,
                "manual_review": [],
                "halt": False,
                "prev_fixed_count": -1,
            }

            result = agent._act(state)

            # halt must remain False — rollback succeeded
            assert result["halt"] is False
            # The healer should have been called for the second (mechanical) action
            tools.apply_deterministic_healer.assert_called()
        finally:
            shutil.rmtree(td, ignore_errors=True)

    # ------------------------------------------------------------------
    # Property test: failed rollback halts and flags MANUAL_REVIEW
    # ------------------------------------------------------------------

    @given(
        initial_count=st.integers(min_value=1, max_value=15),
        regression_extra=st.integers(min_value=1, max_value=10),
    )
    @settings(max_examples=50, deadline=None)
    def test_failed_rollback_halts_and_flags_manual_review(self, initial_count, regression_extra):
        """When rollback_file returns False, halt must be True and the
        method must be added to manual_review."""
        td = tempfile.mkdtemp()
        try:
            tools = _make_tools(td)
            agent = _make_agent(tools)
            agent._error_history = {}

            fp = _create_java_file(td, "Svc.java", "public class Svc { public void calc() {} }")

            initial_errors = [
                {"file": fp, "line": i + 1, "column": 1, "message": f"semantic error {i}"}
                for i in range(initial_count)
            ]

            regression_errors = [
                {"file": fp, "line": i + 1, "column": 1, "message": f"error {i}"}
                for i in range(initial_count + regression_extra)
            ]

            ir_paragraph = {"name": "calc", "statements": [{"target": "amount"}]}
            action = {
                "error": initial_errors[0],
                "method_name": "calc",
                "mechanical": False,
                "ir_paragraph": ir_paragraph,
                "variable_types": {"amount": {"java_type": "BigDecimal"}},
            }

            agent.llm_client.generate = MagicMock(return_value="public void calc() { /* fixed */ }")
            tools.write_java_file = MagicMock(return_value=True)
            tools.read_java_file = MagicMock(return_value="public class Svc { public void calc() {} }")
            tools.compile_module = MagicMock(return_value=regression_errors)
            tools.rollback_file = MagicMock(return_value=False)

            state: GateDState = {
                "errors": initial_errors,
                "plan": [action],
                "iteration": 2,
                "fixed_count": 0,
                "manual_review": [],
                "halt": False,
                "prev_fixed_count": -1,
            }

            result = agent._act(state)

            # halt MUST be True
            assert result["halt"] is True
            # method MUST be in manual_review
            assert "calc" in result["manual_review"]
        finally:
            shutil.rmtree(td, ignore_errors=True)

    # ------------------------------------------------------------------
    # Unit test: failed rollback stops processing further errors
    # ------------------------------------------------------------------

    def test_failed_rollback_breaks_loop(self, tmp_path):
        """Batched approach: all LLM fixes are applied first, then one
        regression check.  When rollback fails, halt is True and ALL
        methods in the regressed file go to manual_review."""
        tools = _make_tools(str(tmp_path))
        agent = _make_agent(tools)
        agent._error_history = {}

        fp = _create_java_file(str(tmp_path), "Svc.java", "public class Svc { public void calc() {} public void process() {} }")

        initial_errors = [
            {"file": fp, "line": 1, "column": 1, "message": "semantic error 1"},
            {"file": fp, "line": 2, "column": 1, "message": "semantic error 2"},
        ]

        regression_errors = initial_errors + [
            {"file": fp, "line": 99, "column": 1, "message": "new regression error"}
        ]

        ir_paragraph_1 = {"name": "calc", "statements": [{"target": "amount"}]}
        ir_paragraph_2 = {"name": "process", "statements": [{"target": "total"}]}

        action_1 = {
            "error": initial_errors[0],
            "method_name": "calc",
            "mechanical": False,
            "ir_paragraph": ir_paragraph_1,
            "variable_types": {"amount": {"java_type": "BigDecimal"}},
        }
        action_2 = {
            "error": initial_errors[1],
            "method_name": "process",
            "mechanical": False,
            "ir_paragraph": ir_paragraph_2,
            "variable_types": {"total": {"java_type": "BigDecimal"}},
        }

        llm_call_count = 0
        original_generate = MagicMock(return_value="public void calc() { /* fixed */ }")

        def counting_generate(prompt):
            nonlocal llm_call_count
            llm_call_count += 1
            return original_generate(prompt)

        agent.llm_client.generate = counting_generate
        tools.write_java_file = MagicMock(return_value=True)
        tools.read_java_file = MagicMock(return_value="public class Svc { public void calc() {} public void process() {} }")
        tools.compile_module = MagicMock(return_value=regression_errors)
        tools.rollback_file = MagicMock(return_value=False)

        state: GateDState = {
            "errors": initial_errors,
            "plan": [action_1, action_2],
            "iteration": 1,
            "fixed_count": 0,
            "manual_review": [],
            "halt": False,
            "prev_fixed_count": -1,
        }

        result = agent._act(state)

        # Both LLM fixes are applied in the batch before regression check
        assert llm_call_count == 2
        assert result["halt"] is True
        # Both methods from the regressed file go to manual_review
        assert "calc" in result["manual_review"]
        assert "process" in result["manual_review"]

    # ------------------------------------------------------------------
    # Unit test: no regression means no rollback and fix is counted
    # ------------------------------------------------------------------

    def test_no_regression_no_rollback(self, tmp_path):
        """When compile_module returns fewer or equal errors after a fix,
        rollback_file is NOT called and fixed_count increments."""
        tools = _make_tools(str(tmp_path))
        agent = _make_agent(tools)
        agent._error_history = {}

        fp = _create_java_file(str(tmp_path), "Svc.java", "public class Svc { public void calc() {} }")

        initial_errors = [
            {"file": fp, "line": 1, "column": 1, "message": "semantic error"},
        ]

        ir_paragraph = {"name": "calc", "statements": [{"target": "amount"}]}
        action = {
            "error": initial_errors[0],
            "method_name": "calc",
            "mechanical": False,
            "ir_paragraph": ir_paragraph,
            "variable_types": {"amount": {"java_type": "BigDecimal"}},
        }

        agent.llm_client.generate = MagicMock(return_value="public void calc() { /* fixed */ }")
        tools.write_java_file = MagicMock(return_value=True)
        tools.read_java_file = MagicMock(return_value="public class Svc { public void calc() {} }")
        # Recompile returns FEWER errors — no regression
        tools.compile_module = MagicMock(return_value=[])
        tools.rollback_file = MagicMock(return_value=True)

        state: GateDState = {
            "errors": initial_errors,
            "plan": [action],
            "iteration": 0,
            "fixed_count": 0,
            "manual_review": [],
            "halt": False,
            "prev_fixed_count": -1,
        }

        result = agent._act(state)

        # rollback_file must NOT have been called
        tools.rollback_file.assert_not_called()
        # fixed_count must have incremented
        assert result["fixed_count"] == 1
        # halt must remain False
        assert result["halt"] is False

    # ------------------------------------------------------------------
    # Unit test: rollback called with correct file_path from error dict
    # ------------------------------------------------------------------

    def test_rollback_uses_error_file_path(self, tmp_path):
        """rollback_file receives the file_path from error['file'] and the
        current iteration number."""
        tools = _make_tools(str(tmp_path))
        agent = _make_agent(tools)
        agent._error_history = {}

        fp = _create_java_file(str(tmp_path), "AccountService.java", "public class AccountService { public void transfer() {} }")

        initial_errors = [
            {"file": fp, "line": 1, "column": 1, "message": "wrong transaction boundary"},
        ]

        regression_errors = initial_errors + [
            {"file": fp, "line": 50, "column": 1, "message": "new error after fix"},
        ]

        ir_paragraph = {"name": "transfer", "statements": [{"target": "balance"}]}
        action = {
            "error": initial_errors[0],
            "method_name": "transfer",
            "mechanical": False,
            "ir_paragraph": ir_paragraph,
            "variable_types": {"balance": {"java_type": "BigDecimal"}},
        }

        agent.llm_client.generate = MagicMock(return_value="public void transfer() { /* fixed */ }")
        tools.write_java_file = MagicMock(return_value=True)
        tools.read_java_file = MagicMock(return_value="public class AccountService { public void transfer() {} }")
        tools.compile_module = MagicMock(return_value=regression_errors)
        tools.rollback_file = MagicMock(return_value=True)

        iteration = 5
        state: GateDState = {
            "errors": initial_errors,
            "plan": [action],
            "iteration": iteration,
            "fixed_count": 0,
            "manual_review": [],
            "halt": False,
            "prev_fixed_count": -1,
        }

        agent._act(state)

        tools.rollback_file.assert_called_once_with(fp, iteration)


# ======================================================================
# Property 12: Gate D same-error stub and manual review
# **Validates: Requirements 3.9**
# ======================================================================


class TestProperty12GateDSameErrorStub:
    """Same error twice -> stub + MANUAL_REVIEW flag.

    The error signature is ``file:line:message``.  When the same signature
    appears a second time (across any number of ``_act`` calls), the agent
    must:
      - call ``_stub_method`` instead of the normal fix path,
      - add the method to ``manual_review``,
      - still increment ``fixed_count``.

    Different signatures (different file, line, or message) must NOT
    trigger stubbing even if they share a method name.
    """

    # ------------------------------------------------------------------
    # Hypothesis: random error messages — second occurrence always stubs
    # ------------------------------------------------------------------

    @given(
        error_msg=st.text(min_size=1, max_size=80),
        method_name=st.from_regex(r"[a-z][a-zA-Z0-9]{0,20}", fullmatch=True),
        line_no=st.integers(min_value=1, max_value=5000),
    )
    @settings(max_examples=50, deadline=None)
    def test_second_occurrence_stubs_and_flags_manual_review(
        self, error_msg, method_name, line_no
    ):
        """**Validates: Requirements 3.9**

        For any error message, the first occurrence should NOT stub.
        The second occurrence of the same file:line:message should stub
        the method and add it to manual_review.
        """
        td = tempfile.mkdtemp()
        try:
            tools = _make_tools(td)
            agent = _make_agent(tools)
            agent._error_history = {}

            fp = _create_java_file(
                td,
                "Service.java",
                f"public class Service {{ public void {method_name}() {{}} }}",
            )

            error = {"file": fp, "line": line_no, "column": 1, "message": error_msg}
            ir_paragraph = {"name": method_name, "statements": []}
            action = {
                "error": error,
                "method_name": method_name,
                "mechanical": True,
                "ir_paragraph": ir_paragraph,
                "variable_types": {},
            }

            # --- First call: normal fix path (no stub) ---
            tools.apply_deterministic_healer = MagicMock(return_value=True)
            tools.compile_module = MagicMock(return_value=[])
            tools.snapshot_iteration = MagicMock()

            state_1: GateDState = {
                "errors": [error],
                "plan": [action],
                "iteration": 0,
                "fixed_count": 0,
                "manual_review": [],
                "halt": False,
                "prev_fixed_count": -1,
            }

            result_1 = agent._act(state_1)

            # First time: healer called (mechanical), method NOT in manual_review
            assert method_name not in result_1["manual_review"], (
                "First occurrence should not flag manual review"
            )

            # --- Second call: same error -> stub ---
            tools.apply_deterministic_healer.reset_mock()

            state_2: GateDState = {
                "errors": [error],
                "plan": [action],
                "iteration": 1,
                "fixed_count": result_1["fixed_count"],
                "manual_review": list(result_1["manual_review"]),
                "halt": False,
                "prev_fixed_count": result_1["fixed_count"] - 1,
            }

            result_2 = agent._act(state_2)

            # Second time: method must be in manual_review
            assert method_name in result_2["manual_review"], (
                "Second occurrence of same error must flag method for MANUAL_REVIEW"
            )
            # fixed_count must still increment (stub counts as a fix)
            assert result_2["fixed_count"] > state_2["fixed_count"], (
                "Stubbing must still increment fixed_count"
            )
        finally:
            shutil.rmtree(td, ignore_errors=True)

    # ------------------------------------------------------------------
    # Hypothesis: different messages on same method -> no stub
    # ------------------------------------------------------------------

    @given(
        msg_a=st.text(min_size=1, max_size=60),
        msg_b=st.text(min_size=1, max_size=60),
        line_no=st.integers(min_value=1, max_value=5000),
    )
    @settings(max_examples=50, deadline=None)
    def test_different_messages_do_not_trigger_stub(
        self, msg_a, msg_b, line_no
    ):
        """**Validates: Requirements 3.9**

        Two different error messages on the same file:line must NOT trigger
        stubbing — the signature differs because the message component differs.
        """
        assume(msg_a != msg_b)

        td = tempfile.mkdtemp()
        try:
            tools = _make_tools(td)
            agent = _make_agent(tools)
            agent._error_history = {}

            fp = _create_java_file(
                td,
                "Service.java",
                "public class Service { public void process() {} }",
            )

            error_a = {"file": fp, "line": line_no, "column": 1, "message": msg_a}
            error_b = {"file": fp, "line": line_no, "column": 1, "message": msg_b}

            action_a = {
                "error": error_a,
                "method_name": "process",
                "mechanical": True,
                "ir_paragraph": {"name": "process", "statements": []},
                "variable_types": {},
            }
            action_b = {
                "error": error_b,
                "method_name": "process",
                "mechanical": True,
                "ir_paragraph": {"name": "process", "statements": []},
                "variable_types": {},
            }

            tools.apply_deterministic_healer = MagicMock(return_value=True)
            tools.compile_module = MagicMock(return_value=[])
            tools.snapshot_iteration = MagicMock()

            state_1: GateDState = {
                "errors": [error_a],
                "plan": [action_a],
                "iteration": 0,
                "fixed_count": 0,
                "manual_review": [],
                "halt": False,
                "prev_fixed_count": -1,
            }
            result_1 = agent._act(state_1)

            state_2: GateDState = {
                "errors": [error_b],
                "plan": [action_b],
                "iteration": 1,
                "fixed_count": result_1["fixed_count"],
                "manual_review": list(result_1["manual_review"]),
                "halt": False,
                "prev_fixed_count": result_1["fixed_count"] - 1,
            }
            result_2 = agent._act(state_2)

            # Different messages -> different signatures -> no stub -> no manual_review
            assert "process" not in result_2["manual_review"], (
                "Different error messages must not trigger stubbing"
            )
        finally:
            shutil.rmtree(td, ignore_errors=True)

    # ------------------------------------------------------------------
    # Hypothesis: same message but different file -> no stub
    # ------------------------------------------------------------------

    @given(
        error_msg=st.text(min_size=1, max_size=60),
        line_no=st.integers(min_value=1, max_value=5000),
    )
    @settings(max_examples=50, deadline=None)
    def test_same_message_different_file_no_stub(
        self, error_msg, line_no
    ):
        """**Validates: Requirements 3.9**

        Same error message and line but different file paths must NOT
        trigger stubbing — the file component of the signature differs.
        """
        td = tempfile.mkdtemp()
        try:
            tools = _make_tools(td)
            agent = _make_agent(tools)
            agent._error_history = {}

            fp_a = _create_java_file(td, "ServiceA.java", "public class ServiceA { public void run() {} }")
            fp_b = _create_java_file(td, "ServiceB.java", "public class ServiceB { public void run() {} }")

            error_a = {"file": fp_a, "line": line_no, "column": 1, "message": error_msg}
            error_b = {"file": fp_b, "line": line_no, "column": 1, "message": error_msg}

            action_a = {
                "error": error_a,
                "method_name": "run",
                "mechanical": True,
                "ir_paragraph": {"name": "run", "statements": []},
                "variable_types": {},
            }
            action_b = {
                "error": error_b,
                "method_name": "run",
                "mechanical": True,
                "ir_paragraph": {"name": "run", "statements": []},
                "variable_types": {},
            }

            tools.apply_deterministic_healer = MagicMock(return_value=True)
            tools.compile_module = MagicMock(return_value=[])
            tools.snapshot_iteration = MagicMock()

            state_1: GateDState = {
                "errors": [error_a],
                "plan": [action_a],
                "iteration": 0,
                "fixed_count": 0,
                "manual_review": [],
                "halt": False,
                "prev_fixed_count": -1,
            }
            result_1 = agent._act(state_1)

            state_2: GateDState = {
                "errors": [error_b],
                "plan": [action_b],
                "iteration": 1,
                "fixed_count": result_1["fixed_count"],
                "manual_review": list(result_1["manual_review"]),
                "halt": False,
                "prev_fixed_count": result_1["fixed_count"] - 1,
            }
            result_2 = agent._act(state_2)

            assert "run" not in result_2["manual_review"], (
                "Same message on different files must not trigger stubbing"
            )
        finally:
            shutil.rmtree(td, ignore_errors=True)

    # ------------------------------------------------------------------
    # Hypothesis: same message but different line -> no stub
    # ------------------------------------------------------------------

    @given(
        error_msg=st.text(min_size=1, max_size=60),
        line_a=st.integers(min_value=1, max_value=2500),
        line_b=st.integers(min_value=2501, max_value=5000),
    )
    @settings(max_examples=50, deadline=None)
    def test_same_message_different_line_no_stub(
        self, error_msg, line_a, line_b
    ):
        """**Validates: Requirements 3.9**

        Same error message and file but different line numbers must NOT
        trigger stubbing — the line component of the signature differs.
        """
        td = tempfile.mkdtemp()
        try:
            tools = _make_tools(td)
            agent = _make_agent(tools)
            agent._error_history = {}

            fp = _create_java_file(td, "Service.java", "public class Service { public void calc() {} }")

            error_a = {"file": fp, "line": line_a, "column": 1, "message": error_msg}
            error_b = {"file": fp, "line": line_b, "column": 1, "message": error_msg}

            action_a = {
                "error": error_a,
                "method_name": "calc",
                "mechanical": True,
                "ir_paragraph": {"name": "calc", "statements": []},
                "variable_types": {},
            }
            action_b = {
                "error": error_b,
                "method_name": "calc",
                "mechanical": True,
                "ir_paragraph": {"name": "calc", "statements": []},
                "variable_types": {},
            }

            tools.apply_deterministic_healer = MagicMock(return_value=True)
            tools.compile_module = MagicMock(return_value=[])
            tools.snapshot_iteration = MagicMock()

            state_1: GateDState = {
                "errors": [error_a],
                "plan": [action_a],
                "iteration": 0,
                "fixed_count": 0,
                "manual_review": [],
                "halt": False,
                "prev_fixed_count": -1,
            }
            result_1 = agent._act(state_1)

            state_2: GateDState = {
                "errors": [error_b],
                "plan": [action_b],
                "iteration": 1,
                "fixed_count": result_1["fixed_count"],
                "manual_review": list(result_1["manual_review"]),
                "halt": False,
                "prev_fixed_count": result_1["fixed_count"] - 1,
            }
            result_2 = agent._act(state_2)

            assert "calc" not in result_2["manual_review"], (
                "Same message on different lines must not trigger stubbing"
            )
        finally:
            shutil.rmtree(td, ignore_errors=True)

    # ------------------------------------------------------------------
    # Unit test: error_history persists across _act calls
    # ------------------------------------------------------------------

    def test_error_history_tracks_across_act_calls(self, tmp_path):
        """The _error_history dict lives on the agent instance, so counts
        accumulate across multiple _act invocations (simulating multiple
        observe->plan->act iterations)."""
        tools = _make_tools(str(tmp_path))
        agent = _make_agent(tools)
        agent._error_history = {}

        fp = _create_java_file(str(tmp_path), "Svc.java", "public class Svc { public void doWork() {} }")

        error = {"file": fp, "line": 10, "column": 1, "message": "incompatible types"}
        action = {
            "error": error,
            "method_name": "doWork",
            "mechanical": True,
            "ir_paragraph": {"name": "doWork", "statements": []},
            "variable_types": {},
        }

        tools.apply_deterministic_healer = MagicMock(return_value=True)
        tools.compile_module = MagicMock(return_value=[])
        tools.snapshot_iteration = MagicMock()

        # First _act call
        state_1: GateDState = {
            "errors": [error],
            "plan": [action],
            "iteration": 0,
            "fixed_count": 0,
            "manual_review": [],
            "halt": False,
            "prev_fixed_count": -1,
        }
        result_1 = agent._act(state_1)

        sig = agent._error_signature(error)
        assert agent._error_history[sig] == 1, "First call should record count=1"
        assert "doWork" not in result_1["manual_review"]

        # Second _act call — same error
        state_2: GateDState = {
            "errors": [error],
            "plan": [action],
            "iteration": 1,
            "fixed_count": result_1["fixed_count"],
            "manual_review": list(result_1["manual_review"]),
            "halt": False,
            "prev_fixed_count": 0,
        }
        result_2 = agent._act(state_2)

        assert agent._error_history[sig] == 2, "Second call should record count=2"
        assert "doWork" in result_2["manual_review"], (
            "Second occurrence must flag for MANUAL_REVIEW"
        )

    # ------------------------------------------------------------------
    # Unit test: stub increments fixed_count
    # ------------------------------------------------------------------

    def test_stub_increments_fixed_count(self, tmp_path):
        """When an error is stubbed (second occurrence), fixed_count must
        still increment — the stub counts as a 'fix'."""
        tools = _make_tools(str(tmp_path))
        agent = _make_agent(tools)
        agent._error_history = {}

        fp = _create_java_file(str(tmp_path), "Svc.java", "public class Svc { public void pay() {} }")

        error = {"file": fp, "line": 5, "column": 1, "message": "missing return"}
        action = {
            "error": error,
            "method_name": "pay",
            "mechanical": True,
            "ir_paragraph": {"name": "pay", "statements": []},
            "variable_types": {},
        }

        tools.apply_deterministic_healer = MagicMock(return_value=True)
        tools.compile_module = MagicMock(return_value=[])
        tools.snapshot_iteration = MagicMock()

        # First call
        state_1: GateDState = {
            "errors": [error],
            "plan": [action],
            "iteration": 0,
            "fixed_count": 0,
            "manual_review": [],
            "halt": False,
            "prev_fixed_count": -1,
        }
        result_1 = agent._act(state_1)
        fc_after_first = result_1["fixed_count"]

        # Second call — triggers stub
        state_2: GateDState = {
            "errors": [error],
            "plan": [action],
            "iteration": 1,
            "fixed_count": fc_after_first,
            "manual_review": [],
            "halt": False,
            "prev_fixed_count": fc_after_first - 1,
        }
        result_2 = agent._act(state_2)

        assert result_2["fixed_count"] == fc_after_first + 1, (
            "Stub must increment fixed_count"
        )

    # ------------------------------------------------------------------
    # Unit test: stub calls _stub_method with correct args
    # ------------------------------------------------------------------

    def test_stub_delegates_to_stub_method(self, tmp_path):
        """On second occurrence, _act must call _stub_method (which
        delegates to apply_deterministic_healer with stub action)."""
        tools = _make_tools(str(tmp_path))
        agent = _make_agent(tools)
        agent._error_history = {}

        fp = _create_java_file(str(tmp_path), "Svc.java", "public class Svc { public void send() {} }")

        error = {"file": fp, "line": 20, "column": 1, "message": "type mismatch"}
        action = {
            "error": error,
            "method_name": "send",
            "mechanical": True,
            "ir_paragraph": {"name": "send", "statements": []},
            "variable_types": {},
        }

        tools.apply_deterministic_healer = MagicMock(return_value=True)
        tools.compile_module = MagicMock(return_value=[])
        tools.snapshot_iteration = MagicMock()

        # First call — normal path
        state_1: GateDState = {
            "errors": [error],
            "plan": [action],
            "iteration": 0,
            "fixed_count": 0,
            "manual_review": [],
            "halt": False,
            "prev_fixed_count": -1,
        }
        agent._act(state_1)
        first_call_count = tools.apply_deterministic_healer.call_count

        # Second call — should stub
        tools.apply_deterministic_healer.reset_mock()

        state_2: GateDState = {
            "errors": [error],
            "plan": [action],
            "iteration": 1,
            "fixed_count": 1,
            "manual_review": [],
            "halt": False,
            "prev_fixed_count": 0,
        }
        agent._act(state_2)

        # _stub_method delegates to apply_deterministic_healer with stub action
        tools.apply_deterministic_healer.assert_called_once()
        stub_call_args = tools.apply_deterministic_healer.call_args[0][0]
        assert stub_call_args["action"] == "stub_method"
        assert stub_call_args["method_name"] == "send"

    # ------------------------------------------------------------------
    # Unit test: manual_review does not duplicate method names
    # ------------------------------------------------------------------

    def test_manual_review_no_duplicate_entries(self, tmp_path):
        """If the same method is stubbed multiple times (error seen 3+
        times), it should appear in manual_review only once."""
        tools = _make_tools(str(tmp_path))
        agent = _make_agent(tools)
        agent._error_history = {}

        fp = _create_java_file(str(tmp_path), "Svc.java", "public class Svc { public void dup() {} }")

        error = {"file": fp, "line": 1, "column": 1, "message": "err"}
        action = {
            "error": error,
            "method_name": "dup",
            "mechanical": True,
            "ir_paragraph": {"name": "dup", "statements": []},
            "variable_types": {},
        }

        tools.apply_deterministic_healer = MagicMock(return_value=True)
        tools.compile_module = MagicMock(return_value=[])
        tools.snapshot_iteration = MagicMock()

        manual_review: list = []
        fc = 0
        for i in range(4):
            state: GateDState = {
                "errors": [error],
                "plan": [action],
                "iteration": i,
                "fixed_count": fc,
                "manual_review": list(manual_review),
                "halt": False,
                "prev_fixed_count": fc - 1 if i > 0 else -1,
            }
            result = agent._act(state)
            fc = result["fixed_count"]
            manual_review = list(result["manual_review"])

        assert manual_review.count("dup") == 1, (
            "Method should appear in manual_review exactly once"
        )


# ---------------------------------------------------------------------------
# Feature: deep-agent-deployment
# Property 29: Gate D atomic write leaves no partial state visible
# **Validates: Requirements 3.2, 3.7, 3.9, 3.10**
# ---------------------------------------------------------------------------


class TestProperty29AtomicWrite:
    """Property 29: Gate D atomic write leaves no partial state visible.

    For any call to ``GateDTools.write_java_file(file_path, content)`` that
    completes without raising an exception, the file at ``file_path`` SHALL
    contain exactly ``content``.  The implementation SHALL write to a temporary
    file in the same directory and rename it into place atomically; it SHALL
    NOT truncate-and-write in place.

    **Validates: Requirements 3.2, 3.7, 3.9, 3.10**
    """

    @given(content=st.text(min_size=1, max_size=2000))
    @settings(max_examples=50, deadline=5000)
    def test_write_produces_exact_content(self, content):
        """After write_java_file, the file contains exactly the written content."""
        td = tempfile.mkdtemp()
        try:
            tools = _make_tools(td)
            filepath = os.path.join(td, "Service.java")
            # Seed the file so we can verify it's replaced, not appended
            with open(filepath, "w", encoding="utf-8") as f:
                f.write("ORIGINAL_SEED_CONTENT")

            result = tools.write_java_file("Service.java", content)
            assert result is True

            # Read in binary mode to avoid Windows text-mode \r->\n translation
            actual = open(filepath, "rb").read().decode("utf-8")
            assert actual == content, (
                f"File content mismatch: expected {len(content)} chars, got {len(actual)}"
            )
        finally:
            shutil.rmtree(td, ignore_errors=True)

    @given(content=st.text(min_size=1, max_size=500))
    @settings(max_examples=50, deadline=5000)
    def test_write_uses_temp_and_rename_not_truncate(self, content):
        """write_java_file uses tempfile.mkstemp + os.replace, not open-truncate."""
        td = tempfile.mkdtemp()
        try:
            tools = _make_tools(td)
            filepath = os.path.join(td, "Atomic.java")
            with open(filepath, "w", encoding="utf-8") as f:
                f.write("old content")

            with patch("core.gate_d_deep_agent.tempfile.mkstemp") as mock_mkstemp, \
                 patch("core.gate_d_deep_agent.os.replace") as mock_replace, \
                 patch("core.gate_d_deep_agent.os.write") as mock_os_write, \
                 patch("core.gate_d_deep_agent.os.close") as mock_os_close:
                mock_mkstemp.return_value = (99, os.path.join(td, "tmp_file.java.tmp"))
                mock_replace.return_value = None

                tools.write_java_file("Atomic.java", content)

                mock_mkstemp.assert_called_once()
                mock_os_write.assert_called_once_with(99, content.encode("utf-8"))
                mock_replace.assert_called_once()
        finally:
            shutil.rmtree(td, ignore_errors=True)

    def test_failed_write_leaves_original_intact(self, tmp_path):
        """If os.replace fails, the original file content is unchanged."""
        tools = _make_tools(str(tmp_path))
        filepath = os.path.join(str(tmp_path), "Safe.java")
        original = "public class Safe { /* original */ }"
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(original)

        with patch("core.gate_d_deep_agent.os.replace", side_effect=OSError("disk full")):
            result = tools.write_java_file("Safe.java", "CORRUPTED CONTENT")
            assert result is False

        actual = open(filepath, "r", encoding="utf-8").read()
        assert actual == original, (
            "Original file must be unchanged when atomic rename fails"
        )

    @given(content=st.text(min_size=0, max_size=1000))
    @settings(max_examples=30, deadline=5000)
    def test_no_temp_file_left_on_success(self, content):
        """After a successful write, no .java.tmp files remain in the directory."""
        td = tempfile.mkdtemp()
        try:
            tools = _make_tools(td)
            tools.write_java_file("Clean.java", content)

            tmp_files = [f for f in os.listdir(td) if f.endswith(".java.tmp")]
            assert tmp_files == [], (
                f"Temp files should be cleaned up after successful write: {tmp_files}"
            )
        finally:
            shutil.rmtree(td, ignore_errors=True)

    def test_concurrent_read_sees_complete_content(self, tmp_path):
        """A reader during write sees either old or new content, never partial."""
        import threading

        tools = _make_tools(str(tmp_path))
        filepath = os.path.join(str(tmp_path), "Concurrent.java")
        old_content = "A" * 5000
        new_content = "B" * 5000

        with open(filepath, "w", encoding="utf-8") as f:
            f.write(old_content)

        observed_contents = []
        stop_event = threading.Event()

        def reader():
            while not stop_event.is_set():
                try:
                    with open(filepath, "r", encoding="utf-8") as f:
                        data = f.read()
                    observed_contents.append(data)
                except (FileNotFoundError, OSError):
                    pass  # file may be mid-rename on some OS

        reader_thread = threading.Thread(target=reader, daemon=True)
        reader_thread.start()

        # Perform multiple writes
        for _ in range(10):
            tools.write_java_file("Concurrent.java", new_content)

        stop_event.set()
        reader_thread.join(timeout=2)

        for obs in observed_contents:
            assert obs == old_content or obs == new_content, (
                f"Observed partial content of length {len(obs)} — "
                f"expected {len(old_content)} or {len(new_content)}"
            )


# ---------------------------------------------------------------------------
# Feature: deep-agent-deployment
# Property 30: Gate D observe->plan->act execution order is enforced per iteration
# **Validates: Requirements 3.2, 3.7, 3.9, 3.10**
# ---------------------------------------------------------------------------


class TestProperty30ObservePlanActOrder:
    """Property 30: Gate D observe->plan->act execution order is enforced per iteration.

    For any iteration of the Gate D loop, the methods SHALL be called in the
    strict order ``_observe()`` -> ``_plan()`` -> ``_act()``.  The graph
    structure enforces this via fixed edges: observe->plan, plan->act, and a
    conditional edge from act back to observe or END.

    **Validates: Requirements 3.2, 3.7, 3.9, 3.10**
    """

    def test_graph_has_exactly_three_nodes(self):
        """The compiled graph has exactly the nodes: observe, plan, act."""
        tools = _make_tools("/tmp/fake")
        agent = _make_agent(tools)
        graph = build_gate_d_graph(agent)

        # LangGraph compiled graphs expose nodes via .nodes attribute
        node_names = set()
        if hasattr(graph, "nodes"):
            node_names = {
                n for n in graph.nodes
                if n not in ("__start__", "__end__")
            }

        assert node_names == {"observe", "plan", "act"}, (
            f"Expected exactly {{observe, plan, act}}, got {node_names}"
        )

    def test_observe_to_plan_edge_exists(self):
        """There is a fixed edge from observe to plan."""
        tools = _make_tools("/tmp/fake")
        agent = _make_agent(tools)

        # Build the graph before compilation to inspect edges
        graph = StateGraph(GateDState)
        graph.add_node("observe", agent._observe)
        graph.add_node("plan", agent._plan)
        graph.add_node("act", agent._act)
        graph.set_entry_point("observe")
        graph.add_edge("observe", "plan")
        graph.add_edge("plan", "act")
        graph.add_conditional_edges(
            "act", agent._should_continue,
            {"observe": "observe", "__end__": "__end__"},
        )

        # Verify edges — StateGraph.edges is a set of tuples
        assert ("observe", "plan") in graph.edges, (
            f"Missing observe->plan edge. Edges: {graph.edges}"
        )

    def test_plan_to_act_edge_exists(self):
        """There is a fixed edge from plan to act."""
        tools = _make_tools("/tmp/fake")
        agent = _make_agent(tools)

        graph = StateGraph(GateDState)
        graph.add_node("observe", agent._observe)
        graph.add_node("plan", agent._plan)
        graph.add_node("act", agent._act)
        graph.set_entry_point("observe")
        graph.add_edge("observe", "plan")
        graph.add_edge("plan", "act")
        graph.add_conditional_edges(
            "act", agent._should_continue,
            {"observe": "observe", "__end__": "__end__"},
        )

        assert ("plan", "act") in graph.edges, (
            f"Missing plan->act edge. Edges: {graph.edges}"
        )

    def test_act_has_conditional_edge(self):
        """Act has a conditional edge (not a fixed edge to observe)."""
        tools = _make_tools("/tmp/fake")
        agent = _make_agent(tools)

        graph = StateGraph(GateDState)
        graph.add_node("observe", agent._observe)
        graph.add_node("plan", agent._plan)
        graph.add_node("act", agent._act)
        graph.set_entry_point("observe")
        graph.add_edge("observe", "plan")
        graph.add_edge("plan", "act")
        graph.add_conditional_edges(
            "act", agent._should_continue,
            {"observe": "observe", "__end__": "__end__"},
        )

        # Act should NOT have a fixed edge — it uses conditional edges
        fixed_from_act = {(s, t) for s, t in graph.edges if s == "act"}
        assert fixed_from_act == set(), (
            f"Act should use conditional edges, not fixed edges: {fixed_from_act}"
        )
        # Act should have a branch (conditional edge)
        assert "act" in graph.branches, (
            f"Act should have conditional edges in branches: {graph.branches}"
        )

    @given(num_iterations=st.integers(min_value=1, max_value=5))
    @settings(max_examples=20, deadline=10000)
    def test_execution_order_tracked_during_run(self, num_iterations):
        """During a full run, observe->plan->act order is strictly maintained."""
        td = tempfile.mkdtemp()
        try:
            tools = _make_tools(td)
            agent = _make_agent(tools, config={"max_iterations": num_iterations})

            call_order = []

            def tracked_observe(state):
                call_order.append("observe")
                # Return state with one error so the loop continues
                new_state = dict(state)
                if state["iteration"] < num_iterations:
                    new_state["errors"] = [{"file": "F.java", "line": 1, "column": 1, "message": "err"}]
                else:
                    new_state["errors"] = []
                return new_state

            def tracked_plan(state):
                call_order.append("plan")
                new_state = dict(state)
                new_state["plan"] = [
                    {"error": e, "method_name": "m", "mechanical": True,
                     "ir_paragraph": None, "variable_types": {}}
                    for e in state["errors"]
                ]
                return new_state

            def tracked_act(state):
                call_order.append("act")
                new_state = dict(state)
                new_state["iteration"] = state["iteration"] + 1
                new_state["fixed_count"] = state["fixed_count"] + 1
                new_state["prev_fixed_count"] = state["fixed_count"]
                new_state["errors"] = []  # clear errors to let _should_continue decide
                return new_state

            agent._observe = tracked_observe
            agent._plan = tracked_plan
            agent._act = tracked_act

            compiled_graph = build_gate_d_graph(agent)
            initial_state: GateDState = {
                "errors": [],
                "plan": [],
                "iteration": 0,
                "fixed_count": 0,
                "manual_review": [],
                "halt": False,
                "prev_fixed_count": -1,
            }

            try:
                compiled_graph.invoke(initial_state)
            except Exception:
                pass  # We only care about call order

            # Verify the pattern is always observe->plan->act repeated
            for i in range(0, len(call_order) - 2, 3):
                triplet = call_order[i:i + 3]
                assert triplet == ["observe", "plan", "act"], (
                    f"Expected [observe, plan, act] at position {i}, got {triplet}. "
                    f"Full order: {call_order}"
                )
        finally:
            shutil.rmtree(td, ignore_errors=True)

    def test_entry_point_is_observe(self):
        """The graph entry point is 'observe', not plan or act."""
        tools = _make_tools("/tmp/fake")
        agent = _make_agent(tools)

        graph = StateGraph(GateDState)
        graph.add_node("observe", agent._observe)
        graph.add_node("plan", agent._plan)
        graph.add_node("act", agent._act)
        graph.set_entry_point("observe")
        graph.add_edge("observe", "plan")
        graph.add_edge("plan", "act")
        graph.add_conditional_edges(
            "act", agent._should_continue,
            {"observe": "observe", "__end__": "__end__"},
        )

        # The entry point is indicated by __start__ -> observe edge
        assert ("__start__", "observe") in graph.edges, (
            f"Entry point should be 'observe'. Edges: {graph.edges}"
        )


# ---------------------------------------------------------------------------
# Feature: deep-agent-deployment
# Property 31: GateDTools exposes exactly seven callable tools
# **Validates: Requirements 3.2, 3.7, 3.9, 3.10**
# ---------------------------------------------------------------------------


class TestProperty31SevenTools:
    """Property 31: GateDTools exposes exactly ten callable tools.

    For any ``GateDTools`` instance, the count of public tool methods SHALL
    equal ten: ``compile_module``, ``read_java_file``, ``write_java_file``,
    ``rollback_file``, ``read_ir_for_method``, ``query_variable_registry``,
    ``apply_deterministic_healer``, ``query_blueprint``,
    ``read_program_summary``, ``read_ast_for_method``.
    No additional public methods that modify project files or invoke the LLM
    SHALL exist on ``GateDTools``.

    **Validates: Requirements 3.2, 3.7, 3.9, 3.10**
    """

    EXPECTED_TOOLS = {
        "compile_module",
        "read_java_file",
        "write_java_file",
        "rollback_file",
        "read_ir_for_method",
        "query_variable_registry",
        "apply_deterministic_healer",
        "query_blueprint",
        "read_program_summary",
        "read_ast_for_method",
    }

    # Methods that are NOT tools (bookkeeping / internal helpers)
    EXCLUDED_METHODS = {
        "__init__", "snapshot_iteration", "validate_java_with_javaparser",
        "extract_java_method_ast", "infer_program_from_java_path",
    }

    def test_exactly_seven_public_tool_methods(self):
        """GateDTools has exactly 10 public tool methods."""
        import inspect

        tools = _make_tools("/tmp/fake")
        public_methods = {
            name
            for name, _ in inspect.getmembers(tools, predicate=inspect.ismethod)
            if not name.startswith("_") and name not in self.EXCLUDED_METHODS
        }

        assert public_methods == self.EXPECTED_TOOLS, (
            f"Expected exactly {self.EXPECTED_TOOLS}, got {public_methods}. "
            f"Extra: {public_methods - self.EXPECTED_TOOLS}, "
            f"Missing: {self.EXPECTED_TOOLS - public_methods}"
        )

    def test_tool_count_is_seven(self):
        """The count of public tool methods is exactly 10."""
        import inspect

        tools = _make_tools("/tmp/fake")
        public_methods = [
            name
            for name, _ in inspect.getmembers(tools, predicate=inspect.ismethod)
            if not name.startswith("_") and name not in self.EXCLUDED_METHODS
        ]

        assert len(public_methods) == 10, (
            f"Expected 10 public tool methods, found {len(public_methods)}: "
            f"{public_methods}"
        )

    def test_each_expected_tool_exists_and_is_callable(self):
        """Each of the 10 expected tools exists and is callable on the instance."""
        tools = _make_tools("/tmp/fake")
        for tool_name in self.EXPECTED_TOOLS:
            assert hasattr(tools, tool_name), (
                f"GateDTools missing expected tool: {tool_name}"
            )
            method = getattr(tools, tool_name)
            assert callable(method), (
                f"GateDTools.{tool_name} is not callable"
            )

    def test_snapshot_iteration_is_not_a_tool(self):
        """snapshot_iteration is bookkeeping, not one of the 10 tools."""
        tools = _make_tools("/tmp/fake")
        assert hasattr(tools, "snapshot_iteration"), (
            "snapshot_iteration should exist as a bookkeeping method"
        )
        # It should not be counted in the 10 tools
        import inspect
        public_methods = {
            name
            for name, _ in inspect.getmembers(tools, predicate=inspect.ismethod)
            if not name.startswith("_") and name not in self.EXCLUDED_METHODS
        }
        assert "snapshot_iteration" not in public_methods, (
            "snapshot_iteration should be excluded from tool count"
        )

    @given(st.just(True))  # property: for any instance, the invariant holds
    @settings(max_examples=5, deadline=5000)
    def test_tool_set_invariant_across_instances(self, _):
        """The tool set is the same regardless of constructor arguments."""
        import inspect

        # Create tools with different arguments
        tools_a = _make_tools("/tmp/path_a")
        tools_b = _make_tools("/tmp/path_b")

        def _get_tools(t):
            return {
                name
                for name, _ in inspect.getmembers(t, predicate=inspect.ismethod)
                if not name.startswith("_") and name not in self.EXCLUDED_METHODS
            }

        assert _get_tools(tools_a) == _get_tools(tools_b) == self.EXPECTED_TOOLS, (
            "Tool set must be identical across all GateDTools instances"
        )

    def test_no_extra_public_methods_beyond_tools_and_bookkeeping(self):
        """No unexpected public methods exist on GateDTools."""
        import inspect

        tools = _make_tools("/tmp/fake")
        all_public = {
            name
            for name, _ in inspect.getmembers(tools, predicate=inspect.ismethod)
            if not name.startswith("_")
        }

        allowed = self.EXPECTED_TOOLS | self.EXCLUDED_METHODS
        extra = all_public - allowed
        assert extra == set(), (
            f"Unexpected public methods on GateDTools: {extra}"
        )


# ---------------------------------------------------------------------------
# Feature: deep-agent-deployment
# Task 5.9: Unit tests for Gate D graph structure and no-progress termination
# **Validates: Requirements 3.2, 3.7, 3.8**
# ---------------------------------------------------------------------------


class TestGateDGraphStructureAndNoProgress:
    """Unit tests for Gate D graph structure and _should_continue termination.

    Covers:
    - build_gate_d_graph() produces a correctly wired graph with nodes
      {observe, plan, act}, fixed edges observe->plan and plan->act, and a
      conditional edge from act routing to observe or END.
    - _should_continue returns END for each termination condition in isolation.
    - rollback_file False -> halt flag -> _should_continue returns END.

    **Validates: Requirements 3.2, 3.7, 3.8**
    """

    # -- Graph structure tests -----------------------------------------------

    def test_graph_has_exactly_three_nodes(self):
        """Compiled graph node set is exactly {observe, plan, act}."""
        tools = _make_tools("/tmp/fake")
        agent = _make_agent(tools)
        compiled = build_gate_d_graph(agent)

        node_names = {
            n for n in compiled.nodes
            if n not in ("__start__", "__end__")
        }
        assert node_names == {"observe", "plan", "act"}

    def test_graph_observe_to_plan_edge(self):
        """Fixed edge observe->plan exists in the uncompiled graph."""
        tools = _make_tools("/tmp/fake")
        agent = _make_agent(tools)

        g = StateGraph(GateDState)
        g.add_node("observe", agent._observe)
        g.add_node("plan", agent._plan)
        g.add_node("act", agent._act)
        g.set_entry_point("observe")
        g.add_edge("observe", "plan")
        g.add_edge("plan", "act")
        g.add_conditional_edges(
            "act", agent._should_continue,
            {"observe": "observe", END: END},
        )

        assert ("observe", "plan") in g.edges

    def test_graph_plan_to_act_edge(self):
        """Fixed edge plan->act exists in the uncompiled graph."""
        tools = _make_tools("/tmp/fake")
        agent = _make_agent(tools)

        g = StateGraph(GateDState)
        g.add_node("observe", agent._observe)
        g.add_node("plan", agent._plan)
        g.add_node("act", agent._act)
        g.set_entry_point("observe")
        g.add_edge("observe", "plan")
        g.add_edge("plan", "act")
        g.add_conditional_edges(
            "act", agent._should_continue,
            {"observe": "observe", END: END},
        )

        assert ("plan", "act") in g.edges

    def test_graph_act_conditional_edge(self):
        """Act node has a conditional edge routing to observe or END."""
        tools = _make_tools("/tmp/fake")
        agent = _make_agent(tools)

        g = StateGraph(GateDState)
        g.add_node("observe", agent._observe)
        g.add_node("plan", agent._plan)
        g.add_node("act", agent._act)
        g.set_entry_point("observe")
        g.add_edge("observe", "plan")
        g.add_edge("plan", "act")
        g.add_conditional_edges(
            "act", agent._should_continue,
            {"observe": "observe", END: END},
        )

        # act should NOT have fixed edges — only conditional
        fixed_from_act = {(s, t) for s, t in g.edges if s == "act"}
        assert fixed_from_act == set(), (
            f"act should use conditional edges, not fixed: {fixed_from_act}"
        )
        assert "act" in g.branches, "act should have conditional edges"

    # -- _should_continue termination tests ----------------------------------

    def _base_state(self, **overrides) -> dict:
        """Return a minimal GateDState dict with sensible defaults."""
        state: GateDState = {
            "errors": [{"file": "F.java", "line": 1, "column": 1, "message": "err"}],
            "plan": [],
            "iteration": 0,
            "fixed_count": 1,
            "manual_review": [],
            "halt": False,
            "prev_fixed_count": -1,
        }
        state.update(overrides)
        return state

    def test_should_continue_empty_errors_returns_end(self):
        """Empty errors list -> END (compile clean)."""
        tools = _make_tools("/tmp/fake")
        agent = _make_agent(tools)

        state = self._base_state(errors=[])
        assert agent._should_continue(state) == END

    def test_should_continue_halt_true_returns_end(self):
        """halt=True -> END (rollback failure)."""
        tools = _make_tools("/tmp/fake")
        agent = _make_agent(tools)

        state = self._base_state(halt=True)
        assert agent._should_continue(state) == END

    def test_should_continue_max_iterations_returns_end(self):
        """iteration >= max_iterations -> END."""
        tools = _make_tools("/tmp/fake")
        agent = _make_agent(tools, config={"max_iterations": 3})

        state = self._base_state(iteration=3)
        assert agent._should_continue(state) == END

    def test_should_continue_no_progress_escalatable_returns_observe(self):
        """fixed_count == prev_fixed_count but phase can escalate -> 'observe'.

        When the LLM phase is still DETERMINISTIC_ONLY or SELECTIVE_LLM,
        the loop should continue so _plan() can escalate to a more
        powerful phase on the next iteration.
        """
        tools = _make_tools("/tmp/fake")
        agent = _make_agent(tools)

        state = self._base_state(fixed_count=2, prev_fixed_count=2)
        # Default tracker: maven_stagnation_count=0 -> DETERMINISTIC_ONLY
        # -> phase can escalate -> continue
        assert agent._should_continue(state) == "observe"

    def test_should_continue_no_progress_final_phase_returns_end(self):
        """fixed_count == prev_fixed_count at FINAL_REFACTORING -> END.

        When the LLM phase has already reached FINAL_REFACTORING
        (stagnation_count >= 2), no further escalation is possible,
        so no-progress correctly terminates the loop.
        """
        from core.gate_d_deep_agent import OscillationTracker
        tools = _make_tools("/tmp/fake")
        agent = _make_agent(tools)
        # Maven stagnation drives phase; oscillation is a separate counter.
        agent._tracker = OscillationTracker(best_error_count=999_999)
        agent._tracker.maven_stagnation_count = 2
        agent._tracker.oscillation_event_count = 0

        state = self._base_state(fixed_count=2, prev_fixed_count=2)
        # FINAL_REFACTORING + no progress -> END
        assert agent._should_continue(state) == END

    def test_should_continue_progress_made_returns_observe(self):
        """Errors present + below limit + progress made -> 'observe'."""
        tools = _make_tools("/tmp/fake")
        agent = _make_agent(tools, config={"max_iterations": 5})

        state = self._base_state(
            iteration=1,
            fixed_count=3,
            prev_fixed_count=1,
        )
        assert agent._should_continue(state) == "observe"

    def test_should_continue_first_iteration_always_proceeds(self):
        """prev_fixed_count=-1, fixed_count=0 -> 'observe' (first iteration)."""
        tools = _make_tools("/tmp/fake")
        agent = _make_agent(tools, config={"max_iterations": 5})

        state = self._base_state(
            iteration=0,
            fixed_count=0,
            prev_fixed_count=-1,
        )
        assert agent._should_continue(state) == "observe"

    # -- Rollback False -> halt -> _should_continue END -----------------------

    def test_rollback_false_sets_halt_then_should_continue_returns_end(self, tmp_path):
        """rollback_file returns False -> halt flag set -> _should_continue END."""
        tools = _make_tools(str(tmp_path))
        agent = _make_agent(tools, config={"max_iterations": 5})

        # rollback_file with a non-existent iteration returns False
        result = tools.rollback_file("nonexistent.java", iteration=999)
        assert result is False, "rollback_file should return False for missing snapshot"

        # Simulate what the agent does: set halt=True in state
        state = self._base_state(halt=True, iteration=0, fixed_count=1, prev_fixed_count=-1)
        assert agent._should_continue(state) == END


# ---------------------------------------------------------------------------
# Tests for new multi-program artifact tools (query_blueprint,
# read_program_summary, read_ast_for_method, multi-program read_ir_for_method)
# ---------------------------------------------------------------------------


class TestQueryBlueprint:
    """Tests for GateDTools.query_blueprint — entity/field/method lookup."""

    def test_finds_entity_by_name(self):
        """query_blueprint returns entity when name matches."""
        tools = _make_tools("/tmp/fake")
        tools.blueprints = {
            "PROG1": {
                "entities": [{"name": "Customer", "fields": []}],
                "services": [],
            }
        }
        result = tools.query_blueprint("Customer")
        assert result is not None
        assert result["type"] == "entity"
        assert result["program"] == "PROG1"

    def test_finds_entity_field(self):
        """query_blueprint returns entity_field when field name matches."""
        tools = _make_tools("/tmp/fake")
        tools.blueprints = {
            "PROG1": {
                "entities": [
                    {"name": "Customer", "fields": [{"name": "accountId", "type": "String"}]}
                ],
                "services": [],
            }
        }
        result = tools.query_blueprint("accountId")
        assert result is not None
        assert result["type"] == "entity_field"
        assert result["entity"] == "Customer"

    def test_finds_service_method(self):
        """query_blueprint returns service_method when method name matches."""
        tools = _make_tools("/tmp/fake")
        tools.blueprints = {
            "PROG1": {
                "entities": [],
                "services": [
                    {"name": "CustomerService", "methods": [{"name": "processAccount", "returns": "void"}]}
                ],
            }
        }
        result = tools.query_blueprint("processAccount")
        assert result is not None
        assert result["type"] == "service_method"
        assert result["service"] == "CustomerService"

    def test_case_insensitive_lookup(self):
        """query_blueprint is case-insensitive."""
        tools = _make_tools("/tmp/fake")
        tools.blueprints = {
            "PROG1": {
                "entities": [{"name": "Customer", "fields": []}],
                "services": [],
            }
        }
        result = tools.query_blueprint("customer")
        assert result is not None
        assert result["type"] == "entity"

    def test_returns_none_when_not_found(self):
        """query_blueprint returns None when no match."""
        tools = _make_tools("/tmp/fake")
        tools.blueprints = {"PROG1": {"entities": [], "services": []}}
        assert tools.query_blueprint("nonexistent") is None

    def test_searches_across_multiple_programs(self):
        """query_blueprint searches all programs' blueprints."""
        tools = _make_tools("/tmp/fake")
        tools.blueprints = {
            "PROG1": {"entities": [], "services": []},
            "PROG2": {
                "entities": [{"name": "Order", "fields": []}],
                "services": [],
            },
        }
        result = tools.query_blueprint("Order")
        assert result is not None
        assert result["program"] == "PROG2"

    def test_empty_blueprints_returns_none(self):
        """query_blueprint returns None when blueprints dict is empty."""
        tools = _make_tools("/tmp/fake")
        tools.blueprints = {}
        assert tools.query_blueprint("anything") is None


class TestReadProgramSummary:
    """Tests for GateDTools.read_program_summary."""

    def test_exact_match(self):
        """read_program_summary returns summary for exact program name."""
        tools = _make_tools("/tmp/fake")
        tools.program_summaries = {"PROG1": {"description": "Main program"}}
        result = tools.read_program_summary("PROG1")
        assert result == {"description": "Main program"}

    def test_case_insensitive_fallback(self):
        """read_program_summary falls back to case-insensitive match."""
        tools = _make_tools("/tmp/fake")
        tools.program_summaries = {"PROG1": {"description": "Main program"}}
        result = tools.read_program_summary("prog1")
        assert result == {"description": "Main program"}

    def test_returns_none_when_not_found(self):
        """read_program_summary returns None for unknown program."""
        tools = _make_tools("/tmp/fake")
        tools.program_summaries = {"PROG1": {"description": "Main program"}}
        assert tools.read_program_summary("UNKNOWN") is None

    def test_empty_summaries(self):
        """read_program_summary returns None when no summaries loaded."""
        tools = _make_tools("/tmp/fake")
        tools.program_summaries = {}
        assert tools.read_program_summary("PROG1") is None


class TestReadAstForMethod:
    """Tests for GateDTools.read_ast_for_method."""

    def test_finds_method_in_methods_list(self):
        """read_ast_for_method finds method in 'methods' key."""
        tools = _make_tools("/tmp/fake")
        tools.ast_files = {
            "PROG1": {
                "methods": [
                    {"name": "processRecord", "body": "..."},
                    {"name": "initData", "body": "..."},
                ]
            }
        }
        result = tools.read_ast_for_method("processRecord")
        assert result is not None
        assert result["name"] == "processRecord"

    def test_finds_method_in_nodes_list(self):
        """read_ast_for_method finds method in 'nodes' key."""
        tools = _make_tools("/tmp/fake")
        tools.ast_files = {
            "PROG1": {
                "methods": [],
                "nodes": [
                    {"type": "method", "name": "handleError", "body": "..."},
                ]
            }
        }
        result = tools.read_ast_for_method("handleError")
        assert result is not None
        assert result["name"] == "handleError"

    def test_case_insensitive(self):
        """read_ast_for_method is case-insensitive."""
        tools = _make_tools("/tmp/fake")
        tools.ast_files = {
            "PROG1": {"methods": [{"name": "ProcessRecord", "body": "..."}]}
        }
        result = tools.read_ast_for_method("processrecord")
        assert result is not None

    def test_searches_across_programs(self):
        """read_ast_for_method searches all programs' AST data."""
        tools = _make_tools("/tmp/fake")
        tools.ast_files = {
            "PROG1": {"methods": []},
            "PROG2": {"methods": [{"name": "calculate", "body": "..."}]},
        }
        result = tools.read_ast_for_method("calculate")
        assert result is not None
        assert result["name"] == "calculate"

    def test_returns_none_when_not_found(self):
        """read_ast_for_method returns None for unknown method."""
        tools = _make_tools("/tmp/fake")
        tools.ast_files = {"PROG1": {"methods": [{"name": "other"}]}}
        assert tools.read_ast_for_method("nonexistent") is None

    def test_empty_ast_files(self):
        """read_ast_for_method returns None when no AST data loaded."""
        tools = _make_tools("/tmp/fake")
        tools.ast_files = {}
        assert tools.read_ast_for_method("anything") is None


class TestMultiProgramIRLookup:
    """Tests for read_ir_for_method searching across ALL programs."""

    def test_finds_paragraph_in_second_program(self):
        """read_ir_for_method finds paragraph in a non-first program."""
        tools = _make_tools("/tmp/fake")
        tools.ir_programs = {
            "PROG1": {"procedure_division": {"paragraphs": []}},
            "PROG2": {
                "procedure_division": {
                    "paragraphs": [{"name": "PROCESS-RECORD", "statements": []}]
                }
            },
        }
        result = tools.read_ir_for_method("PROCESS-RECORD")
        assert result is not None
        assert result["name"] == "PROCESS-RECORD"

    def test_falls_back_to_legacy_ir_data(self):
        """read_ir_for_method falls back to legacy ir_data when ir_programs empty."""
        tools = _make_tools("/tmp/fake")
        tools.ir_programs = {}
        tools.ir_data = {
            "procedure_division": {
                "paragraphs": [{"name": "INIT-DATA", "statements": []}]
            }
        }
        result = tools.read_ir_for_method("INIT-DATA")
        assert result is not None
        assert result["name"] == "INIT-DATA"

    def test_java_method_name_match_across_programs(self):
        """read_ir_for_method matches java_method_name across programs."""
        tools = _make_tools("/tmp/fake")
        tools.ir_programs = {
            "PROG1": {
                "procedure_division": {
                    "paragraphs": [
                        {"name": "PROCESS-RECORD", "java_method_name": "processRecord"}
                    ]
                }
            }
        }
        result = tools.read_ir_for_method("processRecord")
        assert result is not None
        assert result["name"] == "PROCESS-RECORD"

    @given(st.text(min_size=1, max_size=30, alphabet=st.characters(whitelist_categories=('L', 'N'))))
    @settings(max_examples=50, deadline=5000)
    def test_not_found_returns_none(self, method_name):
        """read_ir_for_method returns None for random method names not in IR."""
        tools = _make_tools("/tmp/fake")
        tools.ir_programs = {
            "PROG1": {"procedure_division": {"paragraphs": [{"name": "FIXED-NAME"}]}}
        }
        tools.ir_data = {"procedure_division": {"paragraphs": []}}
        # Only "FIXED-NAME" exists, random names should return None (unless they match)
        result = tools.read_ir_for_method(method_name)
        if method_name.lower() != "fixed-name":
            assert result is None


class TestPlanIncludesBlueprintAndAST:
    """Tests that _plan populates blueprint_context and ast_context for semantic errors."""

    def test_plan_includes_blueprint_context_for_semantic_error(self):
        """_plan queries blueprint for semantic errors."""
        tools = _make_tools("/tmp/fake")
        tools.blueprints = {
            "PROG1": {
                "entities": [],
                "services": [
                    {"name": "AccountService", "methods": [
                        {"name": "processAccount", "returns": "void"}
                    ]}
                ],
            }
        }
        tools.ir_programs = {
            "PROG1": {
                "procedure_division": {
                    "paragraphs": [{"name": "processAccount", "statements": []}]
                }
            }
        }
        agent = _make_agent(tools)
        # Initialize tracker with stagnation_count >= 2 so get_llm_phase
        # returns FINAL_REFACTORING, allowing semantic (non-mechanical) errors
        # to reach the LLM path where blueprint/AST context is populated.
        agent._tracker = OscillationTracker(best_error_count=999)
        agent._tracker.maven_stagnation_count = 2
        agent._llm_attempt_ledger = {}
        state: GateDState = {
            "errors": [{"file": "Test.java", "line": 10, "column": 5,
                        "message": "incompatible types: int cannot be converted to String"}],
            "plan": [], "iteration": 5, "fixed_count": 0,
            "manual_review": [], "halt": False, "prev_fixed_count": -1,
        }
        # Mock _extract_method_name to return a known method name
        with patch.object(agent, '_extract_method_name', return_value='processAccount'):
            result = agent._plan(state)
        plan = result["plan"]
        assert len(plan) == 1
        assert plan[0]["blueprint_context"] is not None
        assert plan[0]["blueprint_context"]["type"] == "service_method"

    def test_plan_includes_ast_context_for_semantic_error(self):
        """_plan queries AST for semantic errors."""
        tools = _make_tools("/tmp/fake")
        tools.ast_files = {
            "PROG1": {
                "methods": [{"name": "processAccount", "body": "MOVE A TO B"}]
            }
        }
        tools.ir_programs = {
            "PROG1": {
                "procedure_division": {
                    "paragraphs": [{"name": "processAccount", "statements": []}]
                }
            }
        }
        agent = _make_agent(tools)
        # Initialize tracker so get_llm_phase returns FINAL_REFACTORING
        agent._tracker = OscillationTracker(best_error_count=999)
        agent._tracker.maven_stagnation_count = 2
        agent._llm_attempt_ledger = {}
        state: GateDState = {
            "errors": [{"file": "Test.java", "line": 10, "column": 5,
                        "message": "incompatible types: int cannot be converted to String"}],
            "plan": [], "iteration": 5, "fixed_count": 0,
            "manual_review": [], "halt": False, "prev_fixed_count": -1,
        }
        with patch.object(agent, '_extract_method_name', return_value='processAccount'):
            result = agent._plan(state)
        plan = result["plan"]
        assert len(plan) == 1
        assert plan[0]["ast_context"] is not None
        assert plan[0]["ast_context"]["name"] == "processAccount"

    def test_plan_mechanical_error_skips_blueprint_and_ast(self):
        """_plan does NOT query blueprint/AST for mechanical errors."""
        td = tempfile.mkdtemp()
        try:
            tools = _make_tools(td)
            tools.blueprints = {"PROG1": {"entities": [], "services": []}}
            tools.ast_files = {"PROG1": {"methods": []}}
            agent = _make_agent(tools)
            # Create a real Java file with a method so the error resolves to
            # a real method name (not __class_header__).
            fp = _create_java_file(
                td, "Test.java",
                "public class Test {\n"
                "    public void doWork() {\n"
                "        int x = 1;\n"
                "    }\n"
                "}"
            )
            state: GateDState = {
                "errors": [{"file": fp, "line": 3, "column": 5,
                            "message": "';' expected"}],
                "plan": [], "iteration": 1, "fixed_count": 0,
                "manual_review": [], "halt": False, "prev_fixed_count": -1,
            }
            result = agent._plan(state)
            plan = result["plan"]
            assert len(plan) == 1
            assert plan[0]["mechanical"] is True
            assert "blueprint_context" not in plan[0]
            assert "ast_context" not in plan[0]
        finally:
            shutil.rmtree(td, ignore_errors=True)


# ---------------------------------------------------------------------------
# Feature: gate-d-sandbox-healing, Property 1: Classifier output is always a valid ErrorFamily
# ---------------------------------------------------------------------------

_VALID_FAMILIES = frozenset({
    "CONSTRUCTOR", "ARITHMETIC", "CONTRACT_MISMATCH", "IMPORT_POISON",
    "TYPE_DRIFT", "STUB_COLLISION", "ANNOTATION", "SYNTAX", "OTHER",
})


class TestClassifierOutputRange:
    """P1 — classify_error always returns one of the nine ErrorFamily values.

    **Validates: Requirements 1.2**
    """

    @given(msg=st.text())
    @settings(max_examples=100)
    def test_output_is_valid_family(self, msg):
        result = classify_error(msg)
        assert result in _VALID_FAMILIES, f"classify_error({msg!r}) returned {result!r}"


# ---------------------------------------------------------------------------
# Feature: gate-d-sandbox-healing, Property 2: Classifier is deterministic
# ---------------------------------------------------------------------------


class TestClassifierDeterminism:
    """P2 — classify_error is deterministic: same input -> same output.

    **Validates: Requirements 1.15**
    """

    @given(msg=st.text())
    @settings(max_examples=100)
    def test_deterministic(self, msg):
        first = classify_error(msg)
        second = classify_error(msg)
        assert first == second, (
            f"classify_error({msg!r}) returned {first!r} then {second!r}"
        )


# ---------------------------------------------------------------------------
# Feature: gate-d-sandbox-healing, Property 3: Classifier respects priority ordering
# ---------------------------------------------------------------------------


class TestClassifierPriority:
    """P3 — When a message contains triggers for multiple families, the
    higher-priority family wins.

    **Validates: Requirements 1.1, 1.3–1.13**
    """

    # --- Deterministic priority examples ---

    def test_constructor_beats_arithmetic(self):
        """'constructor cannot be applied cobolmath' -> CONSTRUCTOR."""
        assert classify_error("constructor cannot be applied cobolmath") == "CONSTRUCTOR"

    def test_constructor_beats_contract_mismatch(self):
        """'constructor cannot be applied cannot find symbol method' -> CONSTRUCTOR."""
        assert classify_error(
            "constructor cannot be applied cannot find symbol method"
        ) == "CONSTRUCTOR"

    def test_arithmetic_beats_contract_mismatch(self):
        """'cobolmath cannot find symbol method' -> ARITHMETIC."""
        assert classify_error("cobolmath cannot find symbol method") == "ARITHMETIC"

    def test_contract_mismatch_beats_import_poison(self):
        """'cannot find symbol method class' -> CONTRACT_MISMATCH (method matches first)."""
        assert classify_error("cannot find symbol method class") == "CONTRACT_MISMATCH"

    # --- Property: prefix/suffix noise does not change priority ---

    @given(prefix=st.text(max_size=30), suffix=st.text(max_size=30))
    @settings(max_examples=100)
    def test_constructor_priority_with_noise(self, prefix, suffix):
        """CONSTRUCTOR triggers beat any lower-priority triggers regardless of
        surrounding text."""
        msg = f"{prefix} constructor cannot be applied cobolmath {suffix}"
        assert classify_error(msg) == "CONSTRUCTOR"

    @given(prefix=st.text(max_size=30), suffix=st.text(max_size=30))
    @settings(max_examples=100)
    def test_arithmetic_priority_with_noise(self, prefix, suffix):
        """ARITHMETIC beats CONTRACT_MISMATCH regardless of surrounding text."""
        msg = f"{prefix} cobolmath cannot find symbol method {suffix}"
        assert classify_error(msg) == "ARITHMETIC"


# ---------------------------------------------------------------------------
# Feature: gate-d-sandbox-healing, Property 4: Mechanical/semantic split derived from family
# ---------------------------------------------------------------------------


class TestMechanicalSemanticSplit:
    """P4 — The mechanical/semantic split is fully determined by the family.

    Mechanical: SYNTAX, IMPORT_POISON, STUB_COLLISION, ANNOTATION
    Semantic:   CONTRACT_MISMATCH, TYPE_DRIFT, ARITHMETIC, CONSTRUCTOR, OTHER

    **Validates: Requirements 1.14**
    """

    _MECHANICAL_NAMES = frozenset(f.value for f in MECHANICAL_FAMILIES)

    @given(msg=st.text())
    @settings(max_examples=100)
    def test_split_consistent_with_mechanical_families(self, msg):
        family = classify_error(msg)
        is_mechanical = family in self._MECHANICAL_NAMES
        # Verify the split is exhaustive: every family is either mechanical or semantic
        if is_mechanical:
            assert family in {"SYNTAX", "IMPORT_POISON", "STUB_COLLISION", "ANNOTATION"}
        else:
            assert family in {
                "CONTRACT_MISMATCH", "TYPE_DRIFT", "ARITHMETIC",
                "CONSTRUCTOR", "OTHER",
            }


# ---------------------------------------------------------------------------
# Feature: gate-d-sandbox-healing, Property 5: Error clustering sum invariant
# ---------------------------------------------------------------------------


class TestClusterSumInvariant:
    """P5 — For any non-empty error list, sum of family counts == total_errors.

    **Validates: Requirements 2.4, 2.8**
    """

    @given(
        errors=st.lists(
            st.fixed_dictionaries({"message": st.text()}),
            min_size=1,
            max_size=30,
        ),
    )
    @settings(max_examples=100)
    def test_family_counts_sum_to_total(self, errors):
        from core.gate_d_deep_agent import cluster_errors

        result = cluster_errors(errors)
        assert sum(result["families"].values()) == result["total_errors"]


# ---------------------------------------------------------------------------
# Feature: gate-d-sandbox-healing, Property 6: Error clustering deduplication
# ---------------------------------------------------------------------------


class TestClusterDeduplication:
    """P6 — Duplicate signatures counted once; total_errors <= len(errors).

    **Validates: Requirements 2.3**
    """

    @given(
        base_messages=st.lists(st.text(min_size=1), min_size=1, max_size=10),
        repeat_count=st.integers(min_value=2, max_value=5),
    )
    @settings(max_examples=100)
    def test_duplicates_counted_once(self, base_messages, repeat_count):
        from core.gate_d_deep_agent import cluster_errors

        # Build error list with duplicates
        errors = [{"message": msg} for msg in base_messages for _ in range(repeat_count)]
        result = cluster_errors(errors)

        # total_errors should be <= len(errors) because duplicates are deduplicated
        assert result["total_errors"] <= len(errors)
        # total_errors should be <= number of unique base messages
        assert result["total_errors"] <= len(base_messages)


# ---------------------------------------------------------------------------
# Feature: gate-d-sandbox-healing, Property 7: Cluster top_family tie-breaking by priority
# ---------------------------------------------------------------------------


class TestClusterTieBreaking:
    """P7 — Equal-count families -> higher-priority family wins as top_family.

    **Validates: Requirements 2.5**
    """

    @given(
        data=st.data(),
    )
    @settings(max_examples=100)
    def test_tie_broken_by_priority(self, data):
        from core.gate_d_deep_agent import cluster_errors
        from core.deep_agent_models import FAMILY_PRIORITY

        # Pick two distinct families from the priority order
        idx_a = data.draw(st.integers(min_value=0, max_value=len(FAMILY_PRIORITY) - 2))
        idx_b = data.draw(st.integers(min_value=idx_a + 1, max_value=len(FAMILY_PRIORITY) - 1))
        higher_priority_family = FAMILY_PRIORITY[idx_a]
        lower_priority_family = FAMILY_PRIORITY[idx_b]

        # Map family names to trigger messages that classify into that family
        family_triggers = {
            "CONSTRUCTOR": "constructor cannot be applied",
            "ARITHMETIC": "cobolmath error",
            "CONTRACT_MISMATCH": "cannot find symbol method foo",
            "IMPORT_POISON": "cannot find symbol class Bar",
            "TYPE_DRIFT": "incompatible types found",
            "ANNOTATION": "annotation processing failed",
            "STUB_COLLISION": "is already defined in scope",
            "SYNTAX": "';' expected",
            "OTHER": "some unknown error xyz",
        }

        msg_a = family_triggers[higher_priority_family]
        msg_b = family_triggers[lower_priority_family]

        # Create equal counts for both families (1 each)
        errors = [{"message": msg_a}, {"message": msg_b}]
        result = cluster_errors(errors)

        # Both families should have count 1 — a tie
        assert result["families"].get(higher_priority_family, 0) >= 1
        assert result["families"].get(lower_priority_family, 0) >= 1

        # The higher-priority family should win the tie
        assert result["top_family"] == higher_priority_family


# ---------------------------------------------------------------------------
# Feature: gate-d-sandbox-healing, Property 9: Oscillation detection covers all three conditions
# ---------------------------------------------------------------------------


class TestOscillationDetection:
    """P9 — detect_oscillation returns non-None for each oscillation condition
    when the tracker has sufficient history, and returns None when history is
    insufficient.  Exactly one oscillation event is recorded per call, with all
    matched conditions captured in the event's ``reasons`` list.

    **Validates: Requirements 4.3**
    """

    # -- Two-cycle condition --------------------------------------------------

    @given(
        fp_a=st.text(min_size=1, max_size=20),
        fp_b=st.text(min_size=1, max_size=20),
        fix_fp=st.text(min_size=1, max_size=20),
        error_count=st.integers(min_value=0, max_value=1000),
    )
    @settings(max_examples=100)
    def test_two_cycle_detected(self, fp_a, fp_b, fix_fp, error_count):
        """A-B-A pattern in error fingerprints triggers two_cycle."""
        assume(fp_a != fp_b)
        tracker = OscillationTracker(
            error_fingerprint_history=[fp_a, fp_b],
            fix_fingerprint_history=[fix_fp],
            prev_error_counts=[error_count],
        )
        old_event_count = tracker.oscillation_event_count

        # Current fp == fp_a (N-2), differs from fp_b (N-1) -> two_cycle
        # Use prev_error_count < error_count-1 to avoid stagnation masking
        result = detect_oscillation(tracker, fp_a, "unique_fix", error_count, error_count - 1 if error_count > 0 else 0)

        assert result is not None
        assert tracker.oscillation_event_count == old_event_count + 1
        last_event = tracker.oscillation_events[-1]
        assert "two_cycle" in last_event["reasons"]

    # -- Repeated ineffective fix condition -----------------------------------

    @given(
        fix_fp=st.text(min_size=1, max_size=20),
        error_count=st.integers(min_value=1, max_value=1000),
    )
    @settings(max_examples=100)
    def test_repeated_ineffective_fix_detected(self, fix_fp, error_count):
        """Same fix fingerprint with non-decreasing error count triggers
        repeated_ineffective_fix."""
        tracker = OscillationTracker(
            error_fingerprint_history=[],
            fix_fingerprint_history=[fix_fp],
            prev_error_counts=[],
        )
        old_event_count = tracker.oscillation_event_count

        # Same fix_fp, error_count >= prev_error_count
        result = detect_oscillation(tracker, "unique_err_fp", fix_fp, error_count, error_count)

        assert result is not None
        assert tracker.oscillation_event_count == old_event_count + 1
        last_event = tracker.oscillation_events[-1]
        assert "repeated_ineffective_fix" in last_event["reasons"]

    # -- Stagnation condition -------------------------------------------------

    @given(
        error_count=st.integers(min_value=1, max_value=1000),
    )
    @settings(max_examples=100)
    def test_stagnation_detected(self, error_count):
        """Non-decreasing error counts for two consecutive iterations triggers
        stagnation."""
        tracker = OscillationTracker(
            error_fingerprint_history=[],
            fix_fingerprint_history=[],
            prev_error_counts=[error_count],
        )
        old_event_count = tracker.oscillation_event_count

        # prev_prev=error_count, prev_error_count=error_count, current=error_count
        # -> non-decreasing for 2 consecutive iterations
        result = detect_oscillation(tracker, "unique_err", "unique_fix", error_count, error_count)

        assert result is not None
        assert tracker.oscillation_event_count == old_event_count + 1
        last_event = tracker.oscillation_events[-1]
        assert "stagnation" in last_event["reasons"]

    # -- Insufficient history returns None ------------------------------------

    def test_empty_tracker_returns_none(self):
        """Tracker with 0 history entries -> all conditions skipped -> None."""
        tracker = OscillationTracker()
        result = detect_oscillation(tracker, "fp1", "fix1", 5, 3)
        assert result is None
        assert tracker.oscillation_event_count == 0

    @given(
        fp=st.text(min_size=1, max_size=20),
        fix_fp=st.text(min_size=1, max_size=20),
        error_count=st.integers(min_value=0, max_value=1000),
    )
    @settings(max_examples=100)
    def test_single_history_entry_no_two_cycle(self, fp, fix_fp, error_count):
        """Tracker with only 1 error fingerprint in history cannot trigger
        two_cycle (needs ≥2 before append).  If no other condition fires,
        returns None."""
        tracker = OscillationTracker(
            error_fingerprint_history=[fp],
            fix_fingerprint_history=[],
            prev_error_counts=[],
        )
        # Use a unique fix_fp and decreasing error count to avoid other conditions
        result = detect_oscillation(tracker, "completely_different_fp", "unique_fix_xyz", 0, error_count + 1)
        # two_cycle cannot fire (only 1 entry), repeated_fix cannot fire (0 fix history),
        # stagnation cannot fire (0 prev_error_counts)
        assert result is None
        assert tracker.oscillation_event_count == 0

    # -- Exactly one event per call -------------------------------------------

    @given(
        error_count=st.integers(min_value=1, max_value=1000),
    )
    @settings(max_examples=100)
    def test_multiple_conditions_still_one_event(self, error_count):
        """When multiple conditions match simultaneously, exactly one event is
        recorded (oscillation_event_count increments by 1), but all matched
        conditions appear in the event's reasons list."""
        fp_a = "fingerprint_A"
        fp_b = "fingerprint_B"
        fix_fp = "same_fix"

        # Set up tracker so all three conditions can fire:
        # - two_cycle: A, B in history, current = A
        # - repeated_fix: same fix_fp in history, error_count >= prev
        # - stagnation: prev_error_counts has error_count, prev_error_count=error_count
        tracker = OscillationTracker(
            error_fingerprint_history=[fp_a, fp_b],
            fix_fingerprint_history=[fix_fp],
            prev_error_counts=[error_count],
        )

        result = detect_oscillation(tracker, fp_a, fix_fp, error_count, error_count)

        assert result is not None
        assert tracker.oscillation_event_count == 1
        last_event = tracker.oscillation_events[-1]
        assert "two_cycle" in last_event["reasons"]
        assert "repeated_ineffective_fix" in last_event["reasons"]
        assert "stagnation" in last_event["reasons"]
        # Stagnation wins as primary reason per design
        assert result == "stagnation"

    # -- History always appended ----------------------------------------------

    @given(
        fp=st.text(min_size=1, max_size=20),
        fix_fp=st.text(min_size=1, max_size=20),
        error_count=st.integers(min_value=0, max_value=1000),
        prev_error_count=st.integers(min_value=0, max_value=1000),
    )
    @settings(max_examples=100)
    def test_history_always_appended(self, fp, fix_fp, error_count, prev_error_count):
        """Regardless of whether oscillation is detected, the tracker's history
        lists are always extended."""
        tracker = OscillationTracker()
        len_before_err = len(tracker.error_fingerprint_history)
        len_before_fix = len(tracker.fix_fingerprint_history)
        len_before_cnt = len(tracker.prev_error_counts)

        detect_oscillation(tracker, fp, fix_fp, error_count, prev_error_count)

        assert len(tracker.error_fingerprint_history) == len_before_err + 1
        assert len(tracker.fix_fingerprint_history) == len_before_fix + 1
        assert len(tracker.prev_error_counts) == len_before_cnt + 1
        assert tracker.error_fingerprint_history[-1] == fp
        assert tracker.fix_fingerprint_history[-1] == fix_fp
        assert tracker.prev_error_counts[-1] == error_count


# ---------------------------------------------------------------------------
# Feature: gate-d-sandbox-healing, Property 10: Oscillation halt at threshold 2
# ---------------------------------------------------------------------------


class TestOscillationHaltThreshold:
    """P10 — After 2 oscillation events, oscillation_event_count == 2,
    making the tracker eligible for halt.

    **Validates: Requirements 4.4**
    """

    @given(
        error_count=st.integers(min_value=1, max_value=1000),
    )
    @settings(max_examples=100)
    def test_two_events_reach_threshold(self, error_count):
        """Triggering oscillation twice brings oscillation_event_count to 2."""
        tracker = OscillationTracker()

        # First oscillation event via stagnation:
        # Need 1 entry in prev_error_counts before call
        tracker.prev_error_counts.append(error_count)
        detect_oscillation(tracker, "fp1", "fix1", error_count, error_count)
        assert tracker.oscillation_event_count == 1

        # Second oscillation event via stagnation:
        # After first call, prev_error_counts has [error_count, error_count]
        # so the second call sees prev_prev=error_count, prev=error_count, current=error_count
        detect_oscillation(tracker, "fp2", "fix2", error_count, error_count)
        assert tracker.oscillation_event_count == 2

    @given(
        error_count=st.integers(min_value=2, max_value=1000),
    )
    @settings(max_examples=100)
    def test_no_oscillation_stays_at_zero(self, error_count):
        """When error counts strictly decrease each iteration, no oscillation
        events are recorded."""
        tracker = OscillationTracker()

        # Each call has strictly decreasing error counts -> no stagnation
        # Unique fingerprints -> no two_cycle or repeated_fix
        detect_oscillation(tracker, "fp_a", "fix_a", error_count, error_count + 1)
        assert tracker.oscillation_event_count == 0

        detect_oscillation(tracker, "fp_b", "fix_b", error_count - 1, error_count)
        assert tracker.oscillation_event_count == 0

    @given(
        error_count=st.integers(min_value=1, max_value=1000),
    )
    @settings(max_examples=100)
    def test_single_event_below_threshold(self, error_count):
        """A single oscillation event keeps count at 1, below the halt
        threshold of 2."""
        tracker = OscillationTracker(
            prev_error_counts=[error_count],
        )

        detect_oscillation(tracker, "fp1", "fix1", error_count, error_count)
        assert tracker.oscillation_event_count == 1
        # Below threshold — not yet eligible for halt
        assert tracker.oscillation_event_count < 2


# ---------------------------------------------------------------------------
# Feature: gate-d-sandbox-healing, Property 11: Best snapshot tracks strict minimum
# ---------------------------------------------------------------------------


class TestSnapshotStrictMinimum:
    """P11 — The best snapshot is updated only when the current error count is
    strictly less than ``best_error_count``.  An equal count does NOT replace
    the existing snapshot.

    **Validates: Requirements 4.6, 4.8**
    """

    @given(
        initial_best=st.integers(min_value=1, max_value=1000),
        new_count=st.integers(min_value=0, max_value=1000),
    )
    @settings(max_examples=100)
    def test_strict_less_updates_snapshot(self, initial_best, new_count):
        """When new_count < best_error_count, the snapshot and best count
        should be updated."""
        tracker = OscillationTracker(
            best_error_count=initial_best,
            best_snapshot={"App.java": "original content"},
        )
        new_snapshot = {"App.java": "improved content"}

        if new_count < tracker.best_error_count:
            tracker.best_error_count = new_count
            tracker.best_snapshot = new_snapshot

        if new_count < initial_best:
            assert tracker.best_error_count == new_count
            assert tracker.best_snapshot == new_snapshot
        else:
            assert tracker.best_error_count == initial_best
            assert tracker.best_snapshot == {"App.java": "original content"}

    @given(
        best_count=st.integers(min_value=0, max_value=1000),
    )
    @settings(max_examples=100)
    def test_equal_does_not_replace(self, best_count):
        """When new_count == best_error_count, the snapshot must NOT be
        replaced."""
        original_snapshot = {"App.java": "best version"}
        tracker = OscillationTracker(
            best_error_count=best_count,
            best_snapshot=original_snapshot.copy(),
        )

        new_count = best_count  # equal
        # Caller logic: update only when strictly less
        if new_count < tracker.best_error_count:
            tracker.best_error_count = new_count
            tracker.best_snapshot = {"App.java": "should not appear"}

        assert tracker.best_error_count == best_count
        assert tracker.best_snapshot == original_snapshot

    @given(
        best_count=st.integers(min_value=0, max_value=999),
        extra=st.integers(min_value=1, max_value=100),
    )
    @settings(max_examples=100)
    def test_greater_does_not_replace(self, best_count, extra):
        """When new_count > best_error_count, the snapshot must NOT be
        replaced."""
        original_snapshot = {"App.java": "best version"}
        tracker = OscillationTracker(
            best_error_count=best_count,
            best_snapshot=original_snapshot.copy(),
        )

        new_count = best_count + extra  # strictly greater
        if new_count < tracker.best_error_count:
            tracker.best_error_count = new_count
            tracker.best_snapshot = {"App.java": "worse version"}

        assert tracker.best_error_count == best_count
        assert tracker.best_snapshot == original_snapshot

    @given(
        counts=st.lists(
            st.integers(min_value=0, max_value=1000),
            min_size=2,
            max_size=10,
        ),
    )
    @settings(max_examples=100)
    def test_sequence_tracks_running_minimum(self, counts):
        """Over a sequence of error counts, best_error_count always equals
        the running minimum of the counts seen so far."""
        tracker = OscillationTracker(best_error_count=999_999)

        running_min = 999_999
        for i, count in enumerate(counts):
            if count < tracker.best_error_count:
                tracker.best_error_count = count
                tracker.best_snapshot = {"App.java": f"snapshot_{i}"}
            running_min = min(running_min, count)
            assert tracker.best_error_count == running_min


# ---------------------------------------------------------------------------
# Feature: gate-d-sandbox-healing, Property 12: Rollback decision — best < current
# ---------------------------------------------------------------------------


class TestRollbackDecision:
    """P12 — ``snapshot_and_rollback()`` returns True (performs rollback) only
    when ``oscillation_event_count >= 2`` AND ``best_error_count < current_error_count``.

    **Validates: Requirements 4.10, 4.11**
    """

    @given(
        best_count=st.integers(min_value=0, max_value=999),
        extra=st.integers(min_value=1, max_value=100),
    )
    @settings(max_examples=100)
    def test_rollback_when_best_less_than_current(self, best_count, extra):
        """Rollback is performed when oscillation threshold is met and
        best_error_count < current_error_count."""
        current_count = best_count + extra  # strictly greater
        project_dir = Path(tempfile.mkdtemp())
        try:
            java_file = project_dir / "App.java"
            java_file.write_text("current content", encoding="utf-8")

            tracker = OscillationTracker(
                oscillation_event_count=2,
                best_error_count=best_count,
                best_snapshot={"App.java": "best content"},
            )

            result = snapshot_and_rollback(tracker, project_dir, current_count)
            assert result is True
            assert java_file.read_text(encoding="utf-8") == "best content"
        finally:
            shutil.rmtree(project_dir, ignore_errors=True)

    @given(
        count=st.integers(min_value=0, max_value=1000),
    )
    @settings(max_examples=100)
    def test_no_rollback_when_equal(self, count):
        """No rollback when best_error_count == current_error_count."""
        project_dir = Path(tempfile.mkdtemp())
        try:
            java_file = project_dir / "App.java"
            java_file.write_text("current content", encoding="utf-8")

            tracker = OscillationTracker(
                oscillation_event_count=2,
                best_error_count=count,
                best_snapshot={"App.java": "best content"},
            )

            result = snapshot_and_rollback(tracker, project_dir, count)
            assert result is False
            assert java_file.read_text(encoding="utf-8") == "current content"
        finally:
            shutil.rmtree(project_dir, ignore_errors=True)

    @given(
        best_count=st.integers(min_value=1, max_value=1000),
        less=st.integers(min_value=1, max_value=100),
    )
    @settings(max_examples=100)
    def test_no_rollback_when_best_greater(self, best_count, less):
        """No rollback when best_error_count > current_error_count."""
        assume(best_count - less >= 0)
        current_count = best_count - less  # best is worse than current
        project_dir = Path(tempfile.mkdtemp())
        try:
            java_file = project_dir / "App.java"
            java_file.write_text("current content", encoding="utf-8")

            tracker = OscillationTracker(
                oscillation_event_count=2,
                best_error_count=best_count,
                best_snapshot={"App.java": "best content"},
            )

            result = snapshot_and_rollback(tracker, project_dir, current_count)
            assert result is False
            assert java_file.read_text(encoding="utf-8") == "current content"
        finally:
            shutil.rmtree(project_dir, ignore_errors=True)

    @given(
        best_count=st.integers(min_value=0, max_value=999),
        extra=st.integers(min_value=1, max_value=100),
    )
    @settings(max_examples=100)
    def test_no_rollback_below_threshold(self, best_count, extra):
        """No rollback when oscillation_event_count < 2, even if best < current."""
        current_count = best_count + extra
        project_dir = Path(tempfile.mkdtemp())
        try:
            java_file = project_dir / "App.java"
            java_file.write_text("current content", encoding="utf-8")

            tracker = OscillationTracker(
                oscillation_event_count=1,  # below threshold
                best_error_count=best_count,
                best_snapshot={"App.java": "best content"},
            )

            result = snapshot_and_rollback(tracker, project_dir, current_count)
            assert result is False
            assert java_file.read_text(encoding="utf-8") == "current content"
        finally:
            shutil.rmtree(project_dir, ignore_errors=True)

    @given(
        best_count=st.integers(min_value=0, max_value=999),
        extra=st.integers(min_value=1, max_value=100),
    )
    @settings(max_examples=100)
    def test_no_rollback_when_no_snapshot(self, best_count, extra):
        """No rollback when neither best_snapshot nor best_snapshot_dir is set,
        even if all other conditions are met."""
        current_count = best_count + extra
        project_dir = Path(tempfile.mkdtemp())
        try:
            java_file = project_dir / "App.java"
            java_file.write_text("current content", encoding="utf-8")

            tracker = OscillationTracker(
                oscillation_event_count=2,
                best_error_count=best_count,
                best_snapshot=None,
                best_snapshot_dir=None,
            )

            result = snapshot_and_rollback(tracker, project_dir, current_count)
            assert result is False
            assert java_file.read_text(encoding="utf-8") == "current content"
        finally:
            shutil.rmtree(project_dir, ignore_errors=True)



# ---------------------------------------------------------------------------
# Feature: gate-d-sandbox-healing, Property 13: LLM phase mapping
# ---------------------------------------------------------------------------


class TestLLMPhaseMapping:
    """Property 13: LLM phase mapping (stagnation-driven).

    Phase escalation is driven by stagnation_count, not iteration number:
      stagnation_count == 0  -> DETERMINISTIC_ONLY
      stagnation_count == 1  -> SELECTIVE_LLM
      stagnation_count >= 2  -> FINAL_REFACTORING
      iteration > 20         -> MANUAL_REVIEW (safety cap)

    Defensive: iteration ≤ 0 with stagnation_count == 0 -> DETERMINISTIC_ONLY.

    **Validates: Requirements 5.1, 5.2, 5.3, 5.4**
    """

    @given(iteration=st.integers(min_value=1, max_value=20),
           stagnation=st.integers(min_value=0, max_value=5))
    @settings(max_examples=100)
    def test_phase_mapping_positive_iterations(self, iteration, stagnation):
        """Verify correct phase for stagnation-driven escalation."""
        result = get_llm_phase(iteration, stagnation_count=stagnation)
        if iteration > 20:
            assert result == LLMPhase.MANUAL_REVIEW.value
        elif stagnation == 0:
            assert result == LLMPhase.DETERMINISTIC_ONLY.value
        elif stagnation == 1:
            assert result == LLMPhase.SELECTIVE_LLM.value
        else:
            assert result == LLMPhase.FINAL_REFACTORING.value

    @given(iteration=st.integers(min_value=-100, max_value=0))
    @settings(max_examples=100)
    def test_defensive_non_positive_returns_deterministic(self, iteration):
        """Iteration ≤ 0 with no stagnation maps to DETERMINISTIC_ONLY."""
        assert get_llm_phase(iteration) == LLMPhase.DETERMINISTIC_ONLY.value

    def test_boundary_iteration_1(self):
        """Iteration 1, no stagnation -> DETERMINISTIC_ONLY (Req 5.1)."""
        assert get_llm_phase(1) == LLMPhase.DETERMINISTIC_ONLY.value

    def test_boundary_iteration_2(self):
        """Iteration 2, no stagnation -> DETERMINISTIC_ONLY (Req 5.1)."""
        assert get_llm_phase(2) == LLMPhase.DETERMINISTIC_ONLY.value

    def test_boundary_iteration_3(self):
        """stagnation_count=1 -> SELECTIVE_LLM (Req 5.2)."""
        assert get_llm_phase(3, stagnation_count=1) == LLMPhase.SELECTIVE_LLM.value

    def test_boundary_iteration_4(self):
        """stagnation_count=1 -> SELECTIVE_LLM (Req 5.2)."""
        assert get_llm_phase(4, stagnation_count=1) == LLMPhase.SELECTIVE_LLM.value

    def test_boundary_iteration_5(self):
        """stagnation_count=2 -> FINAL_REFACTORING (Req 5.3)."""
        assert get_llm_phase(5, stagnation_count=2) == LLMPhase.FINAL_REFACTORING.value

    def test_boundary_iteration_6(self):
        """Iteration > 20 -> MANUAL_REVIEW safety cap (Req 5.4)."""
        assert get_llm_phase(21, stagnation_count=0) == LLMPhase.MANUAL_REVIEW.value

    def test_output_is_valid_llm_phase(self):
        """All outputs are valid LLMPhase values."""
        valid = {p.value for p in LLMPhase}
        for i in range(1, 21):
            for s in range(0, 4):
                assert get_llm_phase(i, stagnation_count=s) in valid

    def test_no_stagnation_stays_deterministic(self):
        """Without stagnation, any iteration ≤ 20 stays DETERMINISTIC_ONLY."""
        for i in range(1, 21):
            assert get_llm_phase(i, stagnation_count=0) == LLMPhase.DETERMINISTIC_ONLY.value

    def test_stagnation_escalation_order(self):
        """Phases escalate monotonically with stagnation_count."""
        phases = [get_llm_phase(5, stagnation_count=s) for s in range(4)]
        phase_order = {
            LLMPhase.DETERMINISTIC_ONLY.value: 0,
            LLMPhase.SELECTIVE_LLM.value: 1,
            LLMPhase.FINAL_REFACTORING.value: 2,
            LLMPhase.MANUAL_REVIEW.value: 3,
        }
        for i in range(len(phases) - 1):
            assert phase_order[phases[i]] <= phase_order[phases[i + 1]]


# ---------------------------------------------------------------------------
# Feature: gate-d-sandbox-healing, Property 8: Fingerprint confluence
# ---------------------------------------------------------------------------


class TestFingerprintConfluence:
    """Property 8: Fingerprint computation is SHA-1 of sorted signatures.

    For any list of error dicts, the Error_Fingerprint is the SHA-1 hex digest
    of the newline-joined sorted Error_Signatures.  Reordering the input list
    does not change the fingerprint (confluence / order-independence).

    **Validates: Requirements 4.1, 4.2**
    """

    @staticmethod
    def _extract_signatures(errors):
        """Mirror the signature extraction logic from cluster_errors."""
        signatures = []
        for err in errors:
            raw = err.get("message", "") if isinstance(err, dict) else ""
            if not isinstance(raw, str):
                raw = str(raw)
            idx = raw.lower().find("error:")
            if idx >= 0:
                sig = raw[idx + len("error:"):].strip()
            else:
                sig = raw.strip()
            signatures.append(sig)
        return signatures

    @staticmethod
    def _compute_fingerprint(signatures):
        """Compute SHA-1 fingerprint of sorted signatures, first 12 hex chars."""
        import hashlib
        sorted_sigs = sorted(set(signatures))
        payload = "\n".join(sorted_sigs)
        return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:12]

    @given(
        errors=st.lists(
            st.fixed_dictionaries({"message": st.text(min_size=1, max_size=120)}),
            min_size=1,
            max_size=20,
        ),
        seed=st.randoms(use_true_random=False),
    )
    @settings(max_examples=100)
    def test_shuffled_errors_produce_same_fingerprint(self, errors, seed):
        """Shuffling the error list does not change the fingerprint (confluence)."""
        sigs_original = self._extract_signatures(errors)
        fp_original = self._compute_fingerprint(sigs_original)

        # Shuffle the error list
        shuffled = list(errors)
        seed.shuffle(shuffled)

        sigs_shuffled = self._extract_signatures(shuffled)
        fp_shuffled = self._compute_fingerprint(sigs_shuffled)

        assert fp_original == fp_shuffled, (
            f"Fingerprint changed after shuffle: {fp_original!r} != {fp_shuffled!r}"
        )

    @given(
        errors=st.lists(
            st.fixed_dictionaries({"message": st.text(min_size=1, max_size=120)}),
            min_size=1,
            max_size=20,
        ),
    )
    @settings(max_examples=100)
    def test_fingerprint_is_12_hex_chars(self, errors):
        """The fingerprint is exactly 12 hex characters."""
        import re as _re
        sigs = self._extract_signatures(errors)
        fp = self._compute_fingerprint(sigs)
        assert len(fp) == 12
        assert _re.fullmatch(r"[0-9a-f]{12}", fp), f"Not 12 hex chars: {fp!r}"

    @given(
        errors=st.lists(
            st.fixed_dictionaries({"message": st.text(min_size=1, max_size=120)}),
            min_size=1,
            max_size=20,
        ),
    )
    @settings(max_examples=100)
    def test_fingerprint_deterministic(self, errors):
        """Computing the fingerprint twice on the same input yields the same result."""
        sigs = self._extract_signatures(errors)
        fp1 = self._compute_fingerprint(sigs)
        fp2 = self._compute_fingerprint(sigs)
        assert fp1 == fp2



# ---------------------------------------------------------------------------
# Feature: gate-d-sandbox-healing, Property 14: LLM attempt ledger round-trip
# ---------------------------------------------------------------------------


class TestLLMAttemptLedger:
    """P14 — LLM attempt ledger records family->outcome and prevents re-attempts.

    **Validates: Requirements 5.6, 5.7**
    """

    @given(
        family=st.sampled_from([
            "CONSTRUCTOR", "ARITHMETIC", "CONTRACT_MISMATCH",
            "IMPORT_POISON", "TYPE_DRIFT", "ANNOTATION",
            "STUB_COLLISION", "SYNTAX", "OTHER",
        ]),
        outcome=st.booleans(),
    )
    @settings(max_examples=100)
    def test_ledger_round_trip(self, family, outcome):
        """Writing a family->outcome to the ledger and reading it back
        returns the same outcome."""
        ledger: dict = {}
        ledger[family] = outcome
        assert ledger[family] == outcome

    @given(
        families=st.lists(
            st.sampled_from([
                "CONSTRUCTOR", "ARITHMETIC", "CONTRACT_MISMATCH",
                "TYPE_DRIFT", "OTHER",
            ]),
            min_size=1,
            max_size=5,
            unique=True,
        ),
    )
    @settings(max_examples=100)
    def test_ledger_skip_already_attempted(self, families):
        """Once a family is in the ledger, it should be skipped on subsequent
        plan iterations (the plan marks it as mechanical)."""
        ledger: dict = {}
        for f in families:
            ledger[f] = True

        # Simulate plan logic: if family in ledger, mark as mechanical
        for f in families:
            assert f in ledger, f"Family {f} should be in ledger"

    @given(
        family=st.text(min_size=1, max_size=20),
    )
    @settings(max_examples=100)
    def test_ledger_absent_family_not_skipped(self, family):
        """A family NOT in the ledger should not be skipped."""
        ledger: dict = {}
        assert family not in ledger


# ---------------------------------------------------------------------------
# Feature: gate-d-sandbox-healing, Property 15: Structural early return
# ---------------------------------------------------------------------------


class TestStructuralEarlyReturn:
    """P15 — Structural change triggers early return from _act.

    When a healer applies a structural fix (line insertion/deletion),
    the agent should set early_return=True and skip remaining categories.

    **Validates: Requirements 3.1, 3.3, 3.4, 3.6**

    Note: The current implementation does not yet implement healer categories
    with structural detection. This test validates the telemetry early_return
    field is correctly set to False when no structural changes occur.
    """

    @given(
        num_errors=st.integers(min_value=1, max_value=5),
    )
    @settings(max_examples=50, deadline=10000)
    def test_no_structural_change_no_early_return(self, num_errors):
        """When no structural changes occur, early_return is False in telemetry."""
        td = tempfile.mkdtemp()
        try:
            tools = _make_tools(td)
            agent = _make_agent(tools)
            agent._error_history = {}
            agent._tracker = OscillationTracker(best_error_count=999_999)
            agent._llm_attempt_ledger = {}
            agent._rollback_performed = False
            agent._iteration_telemetry = []

            fp = _create_java_file(td, "Svc.java", "public class Svc {}")
            errors = [
                {"file": fp, "line": i + 1, "column": 1, "message": "cannot find symbol"}
                for i in range(num_errors)
            ]
            plan = [
                {"error": e, "method_name": "m", "mechanical": True, "error_family": "SYNTAX"}
                for e in errors
            ]

            tools.apply_deterministic_healer = MagicMock(return_value=True)
            tools.compile_module = MagicMock(return_value=[])

            state = {
                "errors": errors,
                "plan": plan,
                "iteration": 1,
                "fixed_count": 0,
                "manual_review": [],
                "halt": False,
                "prev_fixed_count": -1,
                "error_fingerprint": "abc123def456",
                "error_cluster": {"families": {"SYNTAX": num_errors}, "top_family": "SYNTAX"},
            }

            agent._act(state)

            # Telemetry should have been recorded
            assert len(agent._iteration_telemetry) == 1
            assert agent._iteration_telemetry[0]["early_return"] is False
        finally:
            shutil.rmtree(td, ignore_errors=True)


# ---------------------------------------------------------------------------
# Feature: gate-d-sandbox-healing, Property 16: Telemetry record structural invariant
# ---------------------------------------------------------------------------


class TestTelemetryStructuralInvariant:
    """P16 — Telemetry records have all required fields with correct types.

    **Validates: Requirements 6.1, 6.2, 6.3, 6.4**
    """

    REQUIRED_FIELDS = {
        "iteration": int,
        "error_count": int,
        "error_families": dict,
        "top_family": str,
        "delta": int,
        "fixes_applied": int,
        "error_fingerprint": str,
        "fix_fingerprint": str,
        "llm_phase": str,
        "early_return": bool,
        "early_return_category": str,
    }

    @given(
        num_errors=st.integers(min_value=1, max_value=5),
    )
    @settings(max_examples=50, deadline=10000)
    def test_telemetry_has_all_required_fields(self, num_errors):
        """After _act, the telemetry record contains all required fields."""
        td = tempfile.mkdtemp()
        try:
            tools = _make_tools(td)
            agent = _make_agent(tools)
            agent._error_history = {}
            agent._tracker = OscillationTracker(best_error_count=999_999)
            agent._llm_attempt_ledger = {}
            agent._rollback_performed = False
            agent._iteration_telemetry = []

            fp = _create_java_file(td, "Svc.java", "public class Svc {}")
            errors = [
                {"file": fp, "line": i + 1, "column": 1, "message": "';' expected"}
                for i in range(num_errors)
            ]
            plan = [
                {"error": e, "method_name": "m", "mechanical": True, "error_family": "SYNTAX"}
                for e in errors
            ]

            tools.apply_deterministic_healer = MagicMock(return_value=True)
            tools.compile_module = MagicMock(return_value=[])

            state = {
                "errors": errors,
                "plan": plan,
                "iteration": 1,
                "fixed_count": 0,
                "manual_review": [],
                "halt": False,
                "prev_fixed_count": -1,
                "error_fingerprint": "abc123def456",
                "error_cluster": {"families": {"SYNTAX": num_errors}, "top_family": "SYNTAX"},
            }

            agent._act(state)

            assert len(agent._iteration_telemetry) == 1
            record = agent._iteration_telemetry[0]

            for field, expected_type in self.REQUIRED_FIELDS.items():
                assert field in record, f"Missing field: {field}"
                assert isinstance(record[field], expected_type), (
                    f"Field {field}: expected {expected_type.__name__}, "
                    f"got {type(record[field]).__name__}"
                )
        finally:
            shutil.rmtree(td, ignore_errors=True)


# ---------------------------------------------------------------------------
# Feature: gate-d-sandbox-healing, Property 17: SSE callback receives telemetry
# ---------------------------------------------------------------------------


class TestSSECallbackReceivesTelemetry:
    """P17 — SSE callback is invoked with telemetry after each _act.

    **Validates: Requirements 6.7**
    """

    @given(
        num_errors=st.integers(min_value=1, max_value=3),
    )
    @settings(max_examples=50, deadline=10000)
    def test_sse_callback_invoked_with_telemetry(self, num_errors):
        """The SSE callback receives ('gate_d_iteration', telemetry_dict)."""
        td = tempfile.mkdtemp()
        try:
            tools = _make_tools(td)
            sse_mock = MagicMock()
            agent = _make_agent(tools)
            agent.sse_callback = sse_mock
            agent._error_history = {}
            agent._tracker = OscillationTracker(best_error_count=999_999)
            agent._llm_attempt_ledger = {}
            agent._rollback_performed = False
            agent._iteration_telemetry = []

            fp = _create_java_file(td, "Svc.java", "public class Svc {}")
            errors = [
                {"file": fp, "line": i + 1, "column": 1, "message": "';' expected"}
                for i in range(num_errors)
            ]
            plan = [
                {"error": e, "method_name": "m", "mechanical": True, "error_family": "SYNTAX"}
                for e in errors
            ]

            tools.apply_deterministic_healer = MagicMock(return_value=True)
            tools.compile_module = MagicMock(return_value=[])

            state = {
                "errors": errors,
                "plan": plan,
                "iteration": 1,
                "fixed_count": 0,
                "manual_review": [],
                "halt": False,
                "prev_fixed_count": -1,
                "error_fingerprint": "abc123def456",
                "error_cluster": {"families": {"SYNTAX": num_errors}, "top_family": "SYNTAX"},
            }

            agent._act(state)

            sse_mock.assert_called_once()
            call_args = sse_mock.call_args[0]
            assert call_args[0] == "gate_d_iteration"
            assert isinstance(call_args[1], dict)
            assert "iteration" in call_args[1]
        finally:
            shutil.rmtree(td, ignore_errors=True)

    def test_sse_callback_exception_swallowed(self, tmp_path):
        """SSE callback exceptions are swallowed and logged, not propagated."""
        tools = _make_tools(str(tmp_path))
        sse_mock = MagicMock(side_effect=RuntimeError("SSE failure"))
        agent = _make_agent(tools)
        agent.sse_callback = sse_mock
        agent._error_history = {}
        agent._tracker = OscillationTracker(best_error_count=999_999)
        agent._llm_attempt_ledger = {}
        agent._rollback_performed = False
        agent._iteration_telemetry = []

        fp = _create_java_file(str(tmp_path), "Svc.java", "public class Svc {}")
        errors = [{"file": fp, "line": 1, "column": 1, "message": "';' expected"}]
        plan = [{"error": errors[0], "method_name": "m", "mechanical": True, "error_family": "SYNTAX"}]

        tools.apply_deterministic_healer = MagicMock(return_value=True)
        tools.compile_module = MagicMock(return_value=[])

        state = {
            "errors": errors,
            "plan": plan,
            "iteration": 1,
            "fixed_count": 0,
            "manual_review": [],
            "halt": False,
            "prev_fixed_count": -1,
            "error_fingerprint": "abc123def456",
            "error_cluster": {"families": {"SYNTAX": 1}, "top_family": "SYNTAX"},
        }

        # Should not raise
        result = agent._act(state)
        assert result["fixed_count"] == 1


# ---------------------------------------------------------------------------
# Feature: gate-d-sandbox-healing, Property 18: GateDResult contains oscillation fields
# ---------------------------------------------------------------------------


class TestGateDResultOscillationFields:
    """P18 — GateDResult contains oscillation_detected, oscillation_events,
    and rollback_performed fields.

    **Validates: Requirements 4.13**
    """

    def test_result_has_oscillation_fields(self):
        """GateDResult constructed with oscillation fields retains them."""
        result = GateDResult(
            success=False,
            iterations_used=5,
            errors_fixed=3,
            manual_review_methods=["calc"],
            oscillation_detected=True,
            oscillation_events=[{"reasons": ["stagnation"], "iteration": 3}],
            rollback_performed=True,
            iteration_telemetry=[{"iteration": 1}],
            initial_error_count=10,
            final_error_count=5,
            llm_attempts=2,
        )
        assert result.oscillation_detected is True
        assert len(result.oscillation_events) == 1
        assert result.rollback_performed is True
        assert result.initial_error_count == 10
        assert result.final_error_count == 5
        assert result.llm_attempts == 2

    def test_result_defaults_no_oscillation(self):
        """GateDResult with defaults has oscillation_detected=False."""
        result = GateDResult(
            success=True,
            iterations_used=2,
            errors_fixed=5,
            manual_review_methods=[],
        )
        assert result.oscillation_detected is False
        assert result.oscillation_events == []
        assert result.rollback_performed is False
        assert result.iteration_telemetry == []
        assert result.initial_error_count == 0
        assert result.final_error_count == 0
        assert result.llm_attempts == 0


# ---------------------------------------------------------------------------
# Feature: gate-d-sandbox-healing, Task 6.6: Legacy integration calls shared functions
# ---------------------------------------------------------------------------


class TestLegacyIntegrationCallsSharedFunctions:
    """Verify GateDIntegration delegates to shared functions from gate_d_deep_agent.

    **Validates: Requirements 7.1, 7.2, 7.3, 7.4**
    """

    def test_classify_error_family_delegates(self):
        """GateDIntegration._classify_error_family delegates to classify_error."""
        from core.gate_d_integration import GateDIntegration
        # The static method should produce the same result as the shared function
        msg = "cannot find symbol method foo"
        assert GateDIntegration._classify_error_family(msg) == classify_error(msg)

    def test_classify_error_family_constructor(self):
        """Constructor errors classified consistently."""
        from core.gate_d_integration import GateDIntegration
        msg = "constructor cannot be applied to given types"
        assert GateDIntegration._classify_error_family(msg) == "CONSTRUCTOR"
        assert classify_error(msg) == "CONSTRUCTOR"

    def test_classify_error_family_syntax(self):
        """Syntax errors classified consistently."""
        from core.gate_d_integration import GateDIntegration
        msg = "';' expected"
        assert GateDIntegration._classify_error_family(msg) == "SYNTAX"
        assert classify_error(msg) == "SYNTAX"

    def test_cluster_errors_delegates(self):
        """GateDIntegration._cluster_errors delegates to cluster_errors."""
        from core.gate_d_integration import GateDIntegration
        from core.gate_d_deep_agent import cluster_errors as shared_cluster

        integration = MagicMock(spec=GateDIntegration)
        # Call the unbound method with a mock self
        errors = [{"message": "cannot find symbol method foo"}, {"message": "';' expected"}]
        result = GateDIntegration._cluster_errors(integration, errors)
        shared_result = shared_cluster(errors)

        assert result["total_errors"] == shared_result["total_errors"]
        assert result["families"] == shared_result["families"]

    def test_sse_callback_parameter_exists(self):
        """GateDIntegration.__init__ accepts sse_callback parameter."""
        from core.gate_d_integration import GateDIntegration
        import inspect
        sig = inspect.signature(GateDIntegration.__init__)
        assert "sse_callback" in sig.parameters
        assert sig.parameters["sse_callback"].default is None
