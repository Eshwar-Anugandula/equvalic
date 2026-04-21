import json
from pathlib import Path

from core.compilation_manager import DependencyOrderedCompilationManager


class _FakeHealer:
    def __init__(self):
        self.calls = []

    def heal_file_errors(self, file_path, errors, classpath, reviewer_feedback=None):
        self.calls.append((Path(file_path).name, len(errors)))

        class Result:
            success = True

        return Result()


class _FakeCompiler:
    def __init__(self):
        self.calls = []

    def compile_files(self, project_path, java_files, log_name=None):
        self.calls.append(Path(java_files[0]).stem)
        return {
            "success": True,
            "errors": [],
            "classpath_entries": [],
            "log_path": str(Path(project_path) / (log_name or "compile.log")),
        }

    def get_classpath_entries(self, project_path):
        return []


def test_compilation_manager_uses_wave_order(tmp_path):
    wave_plan = tmp_path / "wave_plan.json"
    wave_plan.write_text(
        json.dumps(
            {
                "waves": [
                    {"wave_id": "wave_1", "programs": [{"program_name": "PROGA"}]},
                    {"wave_id": "wave_2", "programs": [{"program_name": "PROGB"}]},
                ]
            }
        ),
        encoding="utf-8",
    )
    file_a = tmp_path / "ProgaService.java"
    file_b = tmp_path / "ProgbService.java"
    file_a.write_text("class ProgaService {}", encoding="utf-8")
    file_b.write_text("class ProgbService {}", encoding="utf-8")

    manager = DependencyOrderedCompilationManager(
        wave_plan_path=wave_plan,
        output_dir=tmp_path,
        healing_module=_FakeHealer(),
        config={"max_healing_attempts_per_file": 2, "circuit_breaker_failures": 1},
        program_file_map={"PROGB": [file_b], "PROGA": [file_a]},
    )
    manager.file_compiler = _FakeCompiler()

    result = manager.compile_all_files()

    assert result["all_passed"] is True
    assert manager.file_compiler.calls == ["ProgaService", "ProgbService"]
    assert result["programs"]["PROGA"]["phase1_pass"] is True
    assert result["programs"]["PROGB"]["phase1_pass"] is True
    assert result["programs"]["PROGA"]["status_reason"] == "compile_passed"
    assert result["programs"]["PROGB"]["status_reason"] == "compile_passed"


def test_compilation_manager_records_javac_unavailable_reason(tmp_path):
    file_a = tmp_path / "ProgaService.java"
    file_a.write_text("class ProgaService {}", encoding="utf-8")

    manager = DependencyOrderedCompilationManager(
        wave_plan_path=None,
        output_dir=tmp_path,
        healing_module=_FakeHealer(),
        config={"max_healing_attempts_per_file": 1, "circuit_breaker_failures": 1},
        program_file_map={"PROGA": [file_a]},
    )

    class _UnavailableCompiler(_FakeCompiler):
        def compile_files(self, project_path, java_files, log_name=None):
            return {"success": None, "errors": [], "log_path": None}

    manager.file_compiler = _UnavailableCompiler()

    result = manager.compile_all_files()

    assert result["javac_unavailable"] is True
    assert result["programs"]["PROGA"]["phase1_pass"] is None
    assert result["programs"]["PROGA"]["status_reason"] == "javac_unavailable"
