"""
Tests for RiskAssessmentService
"""
import sys
import json
import pytest
from pathlib import Path
from unittest.mock import MagicMock
from datetime import datetime

# Add backend to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.risk_assessment_service import RiskAssessmentService


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _make_programs(count=3):
    """Create a list of sample program dicts matching the shape from _extract_programs_from_classification."""
    programs = []
    for i in range(count):
        programs.append({
            "program_name": f"PROG{i}",
            "execution_environment": "BATCH" if i % 2 == 0 else "ONLINE_CICS",
            "data_access_pattern": "SQL_HEAVY" if i % 2 == 0 else "FILE_IO",
            "complexity": ["LOW", "MEDIUM", "HIGH"][i % 3],
            "lines_of_code": 100 * (i + 1),
            "sql_statement_count": i * 2,
            "file_operation_count": i,
            "dependencies": i + 1,
            "complexity_metrics": {
                "equivalic": {
                    "equivalic_score": 20.0 + i * 10,
                    "tshirt_size": ["AUTOMATED", "STANDARD", "COMPLEX"][i % 3],
                    "conversion_risk": {"risk_level": ["LOW", "MEDIUM", "HIGH"][i % 3]},
                    "estimated_effort": {"adjusted_person_weeks": 1.0 + i},
                }
            },
        })
    return programs


def _make_classification_report():
    return {
        "programs_by_environment": {
            "BATCH": ["PROG0", "PROG2"],
            "ONLINE_CICS": ["PROG1"],
        },
        "programs_by_data_access": {
            "SQL_HEAVY": ["PROG0", "PROG2"],
            "FILE_IO": ["PROG1"],
        },
        "programs_by_functional_role": {
            "Main Program": ["PROG0"],
            "Subprogram": ["PROG1", "PROG2"],
        },
        "hybrid_patterns": {"CICS-DB2": 1},
        "programming_model": {"Structured": 2, "Legacy": 1},
    }


def _make_dependency_graph():
    return {
        "nodes": [{"id": "A"}, {"id": "B"}, {"id": "C"}],
        "edges": [{"source": "A", "target": "B"}, {"source": "B", "target": "C"}],
        "circular_dependencies": [["A", "B", "A"]],
        "semantic_validation": {
            "validation_passed": False,
            "copybook_consistency": {"status": "PASS", "copybooks_validated": 5, "fields_validated": 20},
            "call_linkage_matching": {"matched": 10, "unmatched": 1, "details": []},
            "errors": ["err1"],
            "warnings": ["warn1"],
        },
    }


# ---------------------------------------------------------------------------
# Unit Tests
# ---------------------------------------------------------------------------

class TestInit:
    def test_init_creates_dna_service_and_logger(self):
        service = RiskAssessmentService()
        assert service.dna_service is not None
        assert service.logger is not None


class TestGetRiskMitigation:
    def test_delegates_to_dna_service(self):
        service = RiskAssessmentService()
        service.dna_service._current_project_dir = Path("/tmp/fake")
        service.dna_service._calculate_risk_mitigation = MagicMock(return_value={"dead_code_pct": 5.0})
        result = service._get_risk_mitigation([], {})
        service.dna_service._calculate_risk_mitigation.assert_called_once_with([], {})
        assert result == {"dead_code_pct": 5.0}

    def test_returns_empty_dict_on_error(self):
        service = RiskAssessmentService()
        service.dna_service._calculate_risk_mitigation = MagicMock(side_effect=Exception("boom"))
        result = service._get_risk_mitigation([], {})
        assert result == {}


class TestGetModernizationReadiness:
    def test_delegates_to_dna_service(self):
        service = RiskAssessmentService()
        service.dna_service._calculate_modernization_readiness = MagicMock(
            return_value={"quality_score": 80}
        )
        result = service._get_modernization_readiness([], {})
        assert result == {"quality_score": 80}

    def test_returns_empty_dict_on_error(self):
        service = RiskAssessmentService()
        service.dna_service._calculate_modernization_readiness = MagicMock(side_effect=Exception("boom"))
        result = service._get_modernization_readiness([], {})
        assert result == {}


class TestGetMigrationRoadmap:
    def test_delegates_to_dna_service(self):
        service = RiskAssessmentService()
        service.dna_service._generate_migration_roadmap = MagicMock(
            return_value={"phase1": {}}
        )
        result = service._get_migration_roadmap([])
        assert result == {"phase1": {}}

    def test_returns_empty_dict_on_error(self):
        service = RiskAssessmentService()
        service.dna_service._generate_migration_roadmap = MagicMock(side_effect=Exception("boom"))
        result = service._get_migration_roadmap([])
        assert result == {}


class TestGetComplexityAnalysis:
    def test_delegates_to_dna_service(self):
        service = RiskAssessmentService()
        service.dna_service._analyze_program_complexity = MagicMock(
            return_value={"wave_plan": {}}
        )
        result = service._get_complexity_analysis([])
        assert result == {"wave_plan": {}}

    def test_returns_empty_dict_on_error(self):
        service = RiskAssessmentService()
        service.dna_service._analyze_program_complexity = MagicMock(side_effect=Exception("boom"))
        result = service._get_complexity_analysis([])
        assert result == {}


class TestGetClassificationSummary:
    def test_reads_report_and_extracts_distributions(self, tmp_path):
        report = _make_classification_report()
        analysis_dir = tmp_path / "analysis"
        analysis_dir.mkdir()
        (analysis_dir / "classification_report.json").write_text(json.dumps(report))

        service = RiskAssessmentService()
        result = service._get_classification_summary(tmp_path)

        assert result["total_programs"] == 3
        assert result["execution_environment"] == {"BATCH": 2, "ONLINE_CICS": 1}
        assert result["data_access"] == {"SQL_HEAVY": 2, "FILE_IO": 1}
        assert result["functional_role"] == {"Main Program": 1, "Subprogram": 2}
        assert result["hybrid_patterns"] == {"CICS-DB2": 1}
        assert result["programming_model"] == {"Structured": 2, "Legacy": 1}

    def test_returns_empty_dict_when_file_missing(self, tmp_path):
        service = RiskAssessmentService()
        result = service._get_classification_summary(tmp_path)
        assert result == {}


class TestGetDependencyHealth:
    def test_extracts_health_metrics(self):
        service = RiskAssessmentService()
        dep_graph = _make_dependency_graph()
        service.dna_service._load_dependency_graph = MagicMock(return_value=dep_graph)

        result = service._get_dependency_health(Path("/tmp/fake"))

        assert result["node_count"] == 3
        assert result["edge_count"] == 2
        # circular_dependencies are now weighted dicts from _weight_circular_deps
        circ = result["circular_dependencies"]
        assert len(circ) == 1
        assert circ[0]["cycle"] == ["A", "B", "A"]
        assert "max_criticality_score" in circ[0]
        assert circ[0]["severity"] in ("LOW", "MEDIUM", "HIGH")
        assert result["semantic_validation"]["validation_passed"] is False
        assert result["semantic_validation"]["errors"] == ["err1"]
        assert result["semantic_validation"]["warnings"] == ["warn1"]

    def test_returns_empty_dict_on_error(self):
        service = RiskAssessmentService()
        service.dna_service._load_dependency_graph = MagicMock(side_effect=Exception("boom"))
        result = service._get_dependency_health(Path("/tmp/fake"))
        assert result == {}


class TestBuildPerProgramMetrics:
    def test_flattens_equivalic_fields(self):
        programs = _make_programs(1)
        service = RiskAssessmentService()
        result = service._build_per_program_metrics(programs)

        assert len(result) == 1
        m = result[0]
        assert m["program_name"] == "PROG0"
        assert m["lines_of_code"] == 100
        assert m["complexity"] == "LOW"
        assert m["execution_environment"] == "BATCH"
        assert m["data_access_pattern"] == "SQL_HEAVY"
        assert m["sql_statement_count"] == 0
        assert m["file_operation_count"] == 0
        assert m["dependency_count"] == 1
        assert m["equivalic_score"] == 20.0
        assert m["tshirt_size"] == "AUTOMATED"
        assert m["conversion_risk"] == "LOW"
        assert m["estimated_effort_weeks"] == 1.0

    def test_handles_missing_equivalic(self):
        programs = [{"program_name": "EMPTY", "complexity_metrics": {}}]
        service = RiskAssessmentService()
        result = service._build_per_program_metrics(programs)

        assert len(result) == 1
        m = result[0]
        assert m["equivalic_score"] is None
        assert m["tshirt_size"] is None
        assert m["conversion_risk"] is None
        assert m["estimated_effort_weeks"] is None


class TestGenerateRiskAssessment:
    def test_returns_success_false_when_dir_missing(self, tmp_path):
        service = RiskAssessmentService()
        missing = tmp_path / "nonexistent"
        result = service.generate_risk_assessment("id1", missing)
        assert result["success"] is False
        assert "not found" in result["error"]

    def test_returns_success_false_when_no_programs(self, tmp_path):
        # Create empty classification report
        analysis_dir = tmp_path / "analysis"
        analysis_dir.mkdir()
        (analysis_dir / "classification_report.json").write_text("{}")

        service = RiskAssessmentService()
        result = service.generate_risk_assessment("id1", tmp_path)
        assert result["success"] is False
        assert "No programs" in result["error"]

    def test_returns_all_required_keys_on_success(self, tmp_path):
        service = RiskAssessmentService()
        programs = _make_programs(2)
        dep_graph = _make_dependency_graph()
        classification_report = _make_classification_report()

        # Write classification report to disk
        analysis_dir = tmp_path / "analysis"
        analysis_dir.mkdir()
        (analysis_dir / "classification_report.json").write_text(
            json.dumps(classification_report)
        )

        # Mock the heavy methods on dna_service
        service.dna_service._load_classification_report = MagicMock(return_value=classification_report)
        service.dna_service._load_dependency_graph = MagicMock(return_value=dep_graph)
        service.dna_service._extract_programs_from_classification = MagicMock(return_value=programs)
        service.dna_service._calculate_risk_mitigation = MagicMock(return_value={"dead_code_pct": 0})
        service.dna_service._calculate_modernization_readiness = MagicMock(return_value={"quality_score": 80})
        service.dna_service._generate_migration_roadmap = MagicMock(return_value={"phase1": {}})
        service.dna_service._analyze_program_complexity = MagicMock(return_value={"wave_plan": {}})

        result = service.generate_risk_assessment("id1", tmp_path, raw_project_name="myproject_abc123")

        assert result["success"] is True
        assert result["project_id"] == "id1"
        assert result["project_name"] == "myproject"
        assert "generated_at" in result
        required_keys = [
            "risk_mitigation", "modernization_readiness", "migration_roadmap",
            "complexity_analysis", "classification_summary", "dependency_health",
            "per_program_metrics",
        ]
        for key in required_keys:
            assert key in result, f"Missing key: {key}"

    def test_try_except_returns_error_on_unexpected_exception(self, tmp_path):
        service = RiskAssessmentService()
        # Force an exception after dir check by making _load_classification_report blow up
        service.dna_service._load_classification_report = MagicMock(side_effect=RuntimeError("unexpected"))

        result = service.generate_risk_assessment("id1", tmp_path)
        assert result["success"] is False
        assert "unexpected" in result["error"]

    def test_project_name_from_dir_when_raw_name_missing(self, tmp_path):
        service = RiskAssessmentService()
        programs = _make_programs(1)

        service.dna_service._load_classification_report = MagicMock(return_value={})
        service.dna_service._load_dependency_graph = MagicMock(return_value={"nodes": [], "edges": []})
        service.dna_service._extract_programs_from_classification = MagicMock(return_value=programs)
        service.dna_service._calculate_risk_mitigation = MagicMock(return_value={})
        service.dna_service._calculate_modernization_readiness = MagicMock(return_value={})
        service.dna_service._generate_migration_roadmap = MagicMock(return_value={})
        service.dna_service._analyze_program_complexity = MagicMock(return_value={})

        result = service.generate_risk_assessment("id1", tmp_path, raw_project_name=None)
        # project_name should be derived from tmp_path.name.split("_")[0]
        assert result["success"] is True
        assert result["project_name"] == tmp_path.name.split("_")[0]
