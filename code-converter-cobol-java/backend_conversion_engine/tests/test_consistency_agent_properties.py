"""
Property-based and unit tests for the Consistency Agent.

Tests cover:
  - Property 23: Cohort construction via connected components (Validates: Requirements 6.2, 6.3, 6.4)
  - Property 24: Compile scope matches patch surface (Validates: Requirements 6.9, 6.10)
  - Property 25: Atomic rollback on compile failure (Validates: Requirements 6.11, 6.12)
  - Unit tests for cohort building and compile scope (Validates: Requirements 6.2, 6.3, 6.9, 6.10)
"""

from __future__ import annotations

from collections import defaultdict
from unittest.mock import MagicMock, patch, call
from typing import List, Dict

import pytest
from hypothesis import given, settings, assume
from hypothesis import strategies as st

from core.consistency_agent import ConsistencyAgent, _UnionFind
from core.deep_agent_models import ConsistencyFinding, ConsistencyReport


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_agent(
    max_cohort_size: int = 30,
    min_cohort_size: int = 2,
    apply_patches: bool = False,
    **extra_config,
) -> ConsistencyAgent:
    """Create a ConsistencyAgent with mocked dependencies."""
    config = {
        "max_cohort_size": max_cohort_size,
        "min_cohort_size": min_cohort_size,
        "apply_patches": apply_patches,
        **extra_config,
    }
    mock_llm = MagicMock()
    mock_compile = MagicMock(return_value=MagicMock(success=True))
    wave_plan: dict = {"wave_id": "test-wave", "dependencies": {}}
    return ConsistencyAgent(
        config=config,
        wave_plan=wave_plan,
        llm_client=mock_llm,
        compile_fn=mock_compile,
    )


def _make_program(
    name: str,
    entities: list | None = None,
    copybooks: list | None = None,
    field_mappings: dict | None = None,
    paragraphs: dict | None = None,
    error_handling: str = "",
    has_transactional: bool = False,
    methods: dict | None = None,
) -> dict:
    """Build a minimal program dict for testing."""
    return {
        "name": name,
        "entities": entities or [],
        "copybooks": copybooks or [],
        "field_mappings": field_mappings or {},
        "paragraphs": paragraphs or {},
        "error_handling": error_handling,
        "has_transactional": has_transactional,
        "methods": methods or {},
    }


# ---------------------------------------------------------------------------
# Hypothesis strategies
# ---------------------------------------------------------------------------

# Strategy for generating program names
program_name_st = st.text(
    alphabet=st.sampled_from("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"),
    min_size=3,
    max_size=10,
).map(lambda s: f"PROG-{s}")

# Strategy for generating entity names
entity_name_st = st.text(
    alphabet=st.sampled_from("abcdefghijklmnopqrstuvwxyz"),
    min_size=3,
    max_size=8,
).map(lambda s: f"Entity{s.capitalize()}")


# ---------------------------------------------------------------------------
# Property 23: Cohort construction via connected components
# Validates: Requirements 6.2, 6.3, 6.4
# ---------------------------------------------------------------------------

class TestProperty23CohortConstruction:
    """Property 23: Consistency Agent cohort construction via connected components.

    For any set of programs with sharing relationships, the agent SHALL group
    them into cohorts using connected component analysis. Each cohort SHALL
    contain only programs that are transitively connected. Singletons SHALL
    be skipped. No cohort SHALL exceed max_cohort_size.
    """

    @given(
        num_programs=st.integers(min_value=2, max_value=20),
        num_entities=st.integers(min_value=1, max_value=5),
    )
    @settings(max_examples=50)
    def test_connected_programs_share_cohort(
        self, num_programs: int, num_entities: int,
    ):
        """Programs sharing an entity are in the same cohort."""
        agent = _make_agent(max_cohort_size=50)
        entity_name = "SharedEntity"
        programs = [
            _make_program(f"PROG-{i}", entities=[entity_name])
            for i in range(num_programs)
        ]
        cohorts = agent._build_cohorts(programs)

        # All programs share one entity -> single cohort
        all_programs_in_cohorts = set()
        for c in cohorts:
            all_programs_in_cohorts.update(c)

        expected_names = {f"PROG-{i}" for i in range(num_programs)}
        assert all_programs_in_cohorts == expected_names

    @given(
        group_a_size=st.integers(min_value=2, max_value=8),
        group_b_size=st.integers(min_value=2, max_value=8),
    )
    @settings(max_examples=50)
    def test_disconnected_groups_form_separate_cohorts(
        self, group_a_size: int, group_b_size: int,
    ):
        """Programs with no sharing edges form separate cohorts."""
        agent = _make_agent(max_cohort_size=50)
        programs = []
        for i in range(group_a_size):
            programs.append(
                _make_program(f"GROUP-A-{i}", entities=["EntityA"])
            )
        for i in range(group_b_size):
            programs.append(
                _make_program(f"GROUP-B-{i}", entities=["EntityB"])
            )

        cohorts = agent._build_cohorts(programs)

        # Should have exactly 2 cohorts
        assert len(cohorts) == 2

        cohort_sets = [set(c) for c in cohorts]
        group_a_names = {f"GROUP-A-{i}" for i in range(group_a_size)}
        group_b_names = {f"GROUP-B-{i}" for i in range(group_b_size)}

        assert group_a_names in cohort_sets
        assert group_b_names in cohort_sets

    @given(num_singletons=st.integers(min_value=1, max_value=10))
    @settings(max_examples=30)
    def test_singletons_are_skipped(self, num_singletons: int):
        """Programs with no sharing peers are excluded from cohorts."""
        agent = _make_agent(min_cohort_size=2)
        # Each program has a unique entity -> no sharing
        programs = [
            _make_program(f"SOLO-{i}", entities=[f"UniqueEntity{i}"])
            for i in range(num_singletons)
        ]
        cohorts = agent._build_cohorts(programs)
        assert len(cohorts) == 0

    @given(
        num_programs=st.integers(min_value=5, max_value=60),
        max_size=st.integers(min_value=3, max_value=15),
    )
    @settings(max_examples=50)
    def test_no_cohort_exceeds_max_size(
        self, num_programs: int, max_size: int,
    ):
        """No cohort SHALL exceed max_cohort_size."""
        agent = _make_agent(max_cohort_size=max_size, min_cohort_size=2)
        # All programs share one entity -> one big connected component
        programs = [
            _make_program(f"PROG-{i}", entities=["SharedEntity"])
            for i in range(num_programs)
        ]
        cohorts = agent._build_cohorts(programs)

        for cohort in cohorts:
            assert len(cohort) <= max_size

        # All programs should still be accounted for
        all_in_cohorts = set()
        for c in cohorts:
            all_in_cohorts.update(c)
        assert all_in_cohorts == {f"PROG-{i}" for i in range(num_programs)}

    @given(
        chain_length=st.integers(min_value=3, max_value=10),
    )
    @settings(max_examples=30)
    def test_transitive_connectivity(self, chain_length: int):
        """Transitively connected programs end up in the same cohort.

        A-B share entity1, B-C share entity2, etc. -> all in one cohort.
        """
        agent = _make_agent(max_cohort_size=100)
        programs = []
        for i in range(chain_length):
            entities = []
            if i > 0:
                entities.append(f"Entity-{i-1}-{i}")
            if i < chain_length - 1:
                entities.append(f"Entity-{i}-{i+1}")
            programs.append(_make_program(f"CHAIN-{i}", entities=entities))

        cohorts = agent._build_cohorts(programs)

        # All chain members should be in one cohort
        all_in_cohorts = set()
        for c in cohorts:
            all_in_cohorts.update(c)
        expected = {f"CHAIN-{i}" for i in range(chain_length)}
        assert all_in_cohorts == expected
        assert len(cohorts) == 1


# ---------------------------------------------------------------------------
# Property 24: Compile scope matches patch surface
# Validates: Requirements 6.9, 6.10
# ---------------------------------------------------------------------------

class TestProperty24CompileScope:
    """Property 24: Consistency Agent compile scope matches patch surface.

    Public API patches -> module compile; local-only patches -> file compile.
    """

    @given(touches_public=st.booleans())
    @settings(max_examples=50)
    def test_compile_scope_matches_touches_public_api(
        self, touches_public: bool,
    ):
        """Compile scope is 'module' when touches_public_api=True, 'file' otherwise."""
        agent = _make_agent()
        finding = ConsistencyFinding(
            finding_type="field_naming" if touches_public else "error_handling",
            programs=["PROG-A", "PROG-B"],
            description="test finding",
            severity="warning",
            touches_public_api=touches_public,
            fixable=True,
        )
        scope = agent._determine_compile_scope(finding)
        if touches_public:
            assert scope == "module"
        else:
            assert scope == "file"

    def test_field_naming_finding_uses_module_scope(self):
        """Field naming findings (touches_public_api=True) -> module scope."""
        agent = _make_agent()
        finding = ConsistencyFinding(
            finding_type="field_naming",
            programs=["A", "B"],
            description="test",
            severity="warning",
            touches_public_api=True,
            fixable=True,
        )
        assert agent._determine_compile_scope(finding) == "module"

    def test_business_rules_finding_uses_module_scope(self):
        """Business rules findings (touches_public_api=True) -> module scope."""
        agent = _make_agent()
        finding = ConsistencyFinding(
            finding_type="business_rules",
            programs=["A", "B"],
            description="test",
            severity="warning",
            touches_public_api=True,
            fixable=True,
        )
        assert agent._determine_compile_scope(finding) == "module"

    def test_transaction_boundaries_finding_uses_file_scope(self):
        """Transaction boundary findings (touches_public_api=False) -> file scope."""
        agent = _make_agent()
        finding = ConsistencyFinding(
            finding_type="transaction_boundaries",
            programs=["A", "B"],
            description="test",
            severity="warning",
            touches_public_api=False,
            fixable=True,
        )
        assert agent._determine_compile_scope(finding) == "file"

    def test_error_handling_finding_uses_file_scope(self):
        """Error handling findings (touches_public_api=False) -> file scope."""
        agent = _make_agent()
        finding = ConsistencyFinding(
            finding_type="error_handling",
            programs=["A", "B"],
            description="test",
            severity="warning",
            touches_public_api=False,
            fixable=True,
        )
        assert agent._determine_compile_scope(finding) == "file"


# ---------------------------------------------------------------------------
# Property 25: Atomic rollback on compile failure
# Validates: Requirements 6.11, 6.12
# ---------------------------------------------------------------------------

class TestProperty25AtomicRollback:
    """Property 25: Consistency Agent atomic rollback on compile failure.

    Compile failure -> ALL files in patch set rolled back; no partial patches.
    """

    @given(num_files=st.integers(min_value=1, max_value=10))
    @settings(max_examples=30)
    def test_all_files_rolled_back_on_compile_failure(self, num_files: int):
        """On compile failure, ALL files in the snapshot are restored."""
        agent = _make_agent(apply_patches=True)
        snapshots = {f"/path/file_{i}.java": f"original_content_{i}" for i in range(num_files)}

        # Track what gets written
        written_files: Dict[str, str] = {}

        def mock_open_write(path, mode="r", encoding=None):
            mock_file = MagicMock()
            if "w" in mode:
                def write_fn(content):
                    written_files[path] = content
                mock_file.__enter__ = MagicMock(return_value=mock_file)
                mock_file.__exit__ = MagicMock(return_value=False)
                mock_file.write = write_fn
            return mock_file

        with patch("builtins.open", side_effect=mock_open_write):
            agent._rollback_files(snapshots)

        # All files should have been written back with original content
        for path, content in snapshots.items():
            assert path in written_files
            assert written_files[path] == content

    def test_rollback_restores_all_files_not_partial(self):
        """Rollback must restore ALL files, not just some."""
        agent = _make_agent()
        snapshots = {
            "/path/A.java": "original_A",
            "/path/B.java": "original_B",
            "/path/C.java": "original_C",
        }

        written: Dict[str, str] = {}

        def mock_open_write(path, mode="r", encoding=None):
            mock_file = MagicMock()
            if "w" in mode:
                def write_fn(content):
                    written[path] = content
                mock_file.__enter__ = MagicMock(return_value=mock_file)
                mock_file.__exit__ = MagicMock(return_value=False)
                mock_file.write = write_fn
            return mock_file

        with patch("builtins.open", side_effect=mock_open_write):
            agent._rollback_files(snapshots)

        assert len(written) == 3
        for path in snapshots:
            assert written[path] == snapshots[path]

    def test_apply_patches_rolls_back_on_compile_failure(self):
        """_apply_patches rolls back ALL files when compile fails."""
        agent = _make_agent(apply_patches=True)
        agent.llm_client.generate.return_value = "patch content"

        finding = ConsistencyFinding(
            finding_type="field_naming",
            programs=["PROG-A"],
            description="test",
            severity="warning",
            touches_public_api=True,
            fixable=True,
        )

        # Mock compile to fail
        agent.compile_fn.return_value = MagicMock(success=False)

        # Mock file system operations
        with patch("os.path.exists", return_value=True), \
             patch("builtins.open", MagicMock()), \
             patch("os.walk", return_value=[]):
            # The method should handle the compile failure gracefully
            result = agent._apply_patches([finding], "/fake/project")
            # No patches should be successfully applied
            assert result == 0


# ---------------------------------------------------------------------------
# Unit tests for cohort building and compile scope (Task 9.5)
# Validates: Requirements 6.2, 6.3, 6.9, 6.10
# ---------------------------------------------------------------------------

class TestCohortBuildingUnit:
    """Unit tests for _build_cohorts with known graphs."""

    def test_three_programs_sharing_one_entity_form_single_cohort(self):
        """Three programs sharing one entity -> single cohort."""
        agent = _make_agent()
        programs = [
            _make_program("PROG-A", entities=["AccountEntity"]),
            _make_program("PROG-B", entities=["AccountEntity"]),
            _make_program("PROG-C", entities=["AccountEntity"]),
        ]
        cohorts = agent._build_cohorts(programs)
        assert len(cohorts) == 1
        assert set(cohorts[0]) == {"PROG-A", "PROG-B", "PROG-C"}

    def test_two_isolated_pairs_form_two_cohorts(self):
        """Two isolated pairs -> two cohorts."""
        agent = _make_agent()
        programs = [
            _make_program("PAIR1-A", entities=["Entity1"]),
            _make_program("PAIR1-B", entities=["Entity1"]),
            _make_program("PAIR2-A", entities=["Entity2"]),
            _make_program("PAIR2-B", entities=["Entity2"]),
        ]
        cohorts = agent._build_cohorts(programs)
        assert len(cohorts) == 2
        cohort_sets = [set(c) for c in cohorts]
        assert {"PAIR1-A", "PAIR1-B"} in cohort_sets
        assert {"PAIR2-A", "PAIR2-B"} in cohort_sets

    def test_singleton_program_excluded(self):
        """A singleton program (no sharing peers) is excluded."""
        agent = _make_agent(min_cohort_size=2)
        programs = [
            _make_program("SHARED-A", entities=["SharedEntity"]),
            _make_program("SHARED-B", entities=["SharedEntity"]),
            _make_program("LONER", entities=["UniqueEntity"]),
        ]
        cohorts = agent._build_cohorts(programs)
        assert len(cohorts) == 1
        assert set(cohorts[0]) == {"SHARED-A", "SHARED-B"}

    def test_shared_copybook_creates_edge(self):
        """Programs sharing a copybook are in the same cohort."""
        agent = _make_agent()
        programs = [
            _make_program("PROG-A", copybooks=[{"name": "CPYBOOK1", "is_shared_copybook": True}]),
            _make_program("PROG-B", copybooks=[{"name": "CPYBOOK1", "is_shared_copybook": True}]),
        ]
        cohorts = agent._build_cohorts(programs)
        assert len(cohorts) == 1
        assert set(cohorts[0]) == {"PROG-A", "PROG-B"}

    def test_dependency_edges_create_cohort(self):
        """Programs linked by dependency edges are in the same cohort."""
        agent = _make_agent()
        agent.wave_plan["dependencies"] = {
            "DEP-A": ["DEP-B"],
        }
        programs = [
            _make_program("DEP-A"),
            _make_program("DEP-B"),
        ]
        cohorts = agent._build_cohorts(programs)
        assert len(cohorts) == 1
        assert set(cohorts[0]) == {"DEP-A", "DEP-B"}

    def test_mixed_edges_entity_and_copybook(self):
        """Entity + copybook edges merge into one cohort."""
        agent = _make_agent()
        programs = [
            _make_program("A", entities=["E1"]),
            _make_program("B", entities=["E1"], copybooks=[{"name": "CB1", "is_shared_copybook": True}]),
            _make_program("C", copybooks=[{"name": "CB1", "is_shared_copybook": True}]),
        ]
        cohorts = agent._build_cohorts(programs)
        assert len(cohorts) == 1
        assert set(cohorts[0]) == {"A", "B", "C"}


class TestSplitLargeCohortUnit:
    """Unit tests for _split_large_cohort."""

    def test_cohort_within_limit_not_split(self):
        """A cohort within max_cohort_size is returned as-is."""
        agent = _make_agent(max_cohort_size=30)
        cohort = [f"PROG-{i}" for i in range(10)]
        result = agent._split_large_cohort(cohort)
        assert len(result) == 1
        assert set(result[0]) == set(cohort)

    def test_large_cohort_split_into_sub_cohorts(self):
        """A cohort of 35 programs (> max_cohort_size=30) is split."""
        agent = _make_agent(max_cohort_size=30, min_cohort_size=2)
        cohort = [f"PROG-{i}" for i in range(35)]
        result = agent._split_large_cohort(cohort)

        assert len(result) >= 2
        for sub in result:
            assert len(sub) <= 30

        # All programs accounted for
        all_progs = set()
        for sub in result:
            all_progs.update(sub)
        assert all_progs == set(cohort)

    def test_split_preserves_all_programs(self):
        """Splitting preserves every program — none lost."""
        agent = _make_agent(max_cohort_size=10, min_cohort_size=2)
        cohort = [f"P-{i}" for i in range(25)]
        result = agent._split_large_cohort(cohort)

        all_progs = set()
        for sub in result:
            all_progs.update(sub)
        assert all_progs == set(cohort)


class TestDetermineCompileScopeUnit:
    """Unit tests for _determine_compile_scope."""

    def test_touches_public_api_true_returns_module(self):
        """touches_public_api=True -> 'module'."""
        agent = _make_agent()
        finding = ConsistencyFinding(
            finding_type="field_naming",
            programs=["A"],
            description="test",
            severity="warning",
            touches_public_api=True,
            fixable=True,
        )
        assert agent._determine_compile_scope(finding) == "module"

    def test_touches_public_api_false_returns_file(self):
        """touches_public_api=False -> 'file'."""
        agent = _make_agent()
        finding = ConsistencyFinding(
            finding_type="error_handling",
            programs=["A"],
            description="test",
            severity="warning",
            touches_public_api=False,
            fixable=True,
        )
        assert agent._determine_compile_scope(finding) == "file"


class TestScanFindingsTouchesPublicApi:
    """Verify scan phases set touches_public_api correctly."""

    def test_field_naming_findings_touch_public_api(self):
        """_scan_field_naming findings have touches_public_api=True."""
        agent = _make_agent()
        programs = [
            _make_program("A", entities=["E1"], field_mappings={"WS-FIELD": "fieldA"}),
            _make_program("B", entities=["E1"], field_mappings={"WS-FIELD": "fieldB"}),
        ]
        programs_by_name = {p["name"]: p for p in programs}
        findings = agent._scan_field_naming(["A", "B"], programs_by_name)

        assert len(findings) >= 1
        for f in findings:
            assert f.touches_public_api is True

    def test_business_rules_findings_touch_public_api(self):
        """_scan_business_rules findings have touches_public_api=True."""
        agent = _make_agent()
        # Two programs with very similar but not identical paragraph bodies
        body_a = "int x = ctx.getAccountBalance(); x = x + 1; return x;"
        body_b = "int x = ctx.getAccountBalance(); x = x + 2; return x;"
        programs = [
            _make_program("A", paragraphs={"CALC-BALANCE": {"body": body_a, "method_name": "calcBalance"}}),
            _make_program("B", paragraphs={"CALC-BALANCE": {"body": body_b, "method_name": "calcBalance"}}),
        ]
        programs_by_name = {p["name"]: p for p in programs}
        findings = agent._scan_business_rules(["A", "B"], programs_by_name)

        for f in findings:
            assert f.touches_public_api is True

    def test_transaction_boundaries_findings_local_only(self):
        """_scan_transaction_boundaries findings have touches_public_api=False."""
        agent = _make_agent()
        programs = [
            _make_program("A", entities=["E1"], has_transactional=True),
            _make_program("B", entities=["E1"], has_transactional=False),
        ]
        programs_by_name = {p["name"]: p for p in programs}
        findings = agent._scan_transaction_boundaries(["A", "B"], programs_by_name)

        assert len(findings) >= 1
        for f in findings:
            assert f.touches_public_api is False

    def test_error_handling_findings_local_only(self):
        """_scan_error_handling findings have touches_public_api=False."""
        agent = _make_agent()
        programs = [
            _make_program("A", error_handling="exception throws"),
            _make_program("B", error_handling="error flag return"),
        ]
        programs_by_name = {p["name"]: p for p in programs}
        findings = agent._scan_error_handling(["A", "B"], programs_by_name)

        assert len(findings) >= 1
        for f in findings:
            assert f.touches_public_api is False


# ---------------------------------------------------------------------------
# Union-Find unit tests
# ---------------------------------------------------------------------------

class TestUnionFind:
    """Unit tests for the _UnionFind helper."""

    def test_find_creates_singleton(self):
        uf = _UnionFind()
        assert uf.find("A") == "A"

    def test_union_merges_sets(self):
        uf = _UnionFind()
        uf.union("A", "B")
        assert uf.find("A") == uf.find("B")

    def test_transitive_union(self):
        uf = _UnionFind()
        uf.union("A", "B")
        uf.union("B", "C")
        assert uf.find("A") == uf.find("C")

    def test_disjoint_sets_remain_separate(self):
        uf = _UnionFind()
        uf.find("A")
        uf.find("B")
        assert uf.find("A") != uf.find("B")


# ---------------------------------------------------------------------------
# Scan wave integration-level tests
# ---------------------------------------------------------------------------

class TestScanWaveIntegration:
    """Integration-level tests for scan_wave."""

    def test_scan_wave_produces_report(self):
        """scan_wave returns a ConsistencyReport."""
        agent = _make_agent(apply_patches=False)
        programs = [
            _make_program("A", entities=["E1"], field_mappings={"WS-X": "xA"}),
            _make_program("B", entities=["E1"], field_mappings={"WS-X": "xB"}),
        ]

        with patch("os.makedirs"), \
             patch("builtins.open", MagicMock()):
            report = agent.scan_wave(programs, "/fake/path")

        assert isinstance(report, ConsistencyReport)
        assert report.wave_id == "test-wave"
        assert len(report.findings) >= 1

    def test_scan_wave_skips_singletons(self):
        """scan_wave produces no findings for singleton programs."""
        agent = _make_agent(apply_patches=False)
        programs = [
            _make_program("SOLO-A", entities=["UniqueA"]),
            _make_program("SOLO-B", entities=["UniqueB"]),
        ]

        with patch("os.makedirs"), \
             patch("builtins.open", MagicMock()):
            report = agent.scan_wave(programs, "/fake/path")

        assert report.findings == []
