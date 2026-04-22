from pathlib import Path

from core.file_compiler import FileCompiler
from core.gate_c.fast_javac_compiler import FastJavacCompiler
from core.generator import ConversionEngine
from core.testing_orchestrator import TestingOrchestrator


def test_gate_e_disk_scan_stays_within_manifest_module_root(tmp_path):
    output_dir = tmp_path / "repo"
    ordinv_service = output_dir / "ORDINV-module" / "src" / "main" / "java" / "com" / "company" / "main" / "service" / "OrdinvService.java"
    stray_service = output_dir / "main-module" / "src" / "main" / "java" / "com" / "company" / "main" / "service" / "OrdinvService.java"
    ordinv_service.parent.mkdir(parents=True, exist_ok=True)
    stray_service.parent.mkdir(parents=True, exist_ok=True)
    service_code = (
        "package com.company.main.service;\n"
        "public class OrdinvService {}\n"
    )
    ordinv_service.write_text(service_code, encoding="utf-8")
    stray_service.write_text(service_code, encoding="utf-8")

    stub = type("StubGen", (), {})()
    stub.writer = type("Writer", (), {"output_dir": output_dir})()
    stub.config = {"generation": {"gate_e": {"post_healing_disk_scan": True}}}
    stub.ir_files = {"ORDINV": {}}
    stub.consolidated_program_name = "ORDINV"
    stub.service_gen = type(
        "ServiceGen",
        (),
        {"naming": type("Naming", (), {"to_pascal_case": staticmethod(lambda name: "Ordinv")})()},
    )()
    stub._gather_service_files = lambda: [ordinv_service]
    stub._gate_e_service_scan_roots = lambda base: ConversionEngine._gate_e_service_scan_roots(stub, base)

    gathered = ConversionEngine._gather_service_files_for_gate_e(stub)

    assert gathered == [ordinv_service]


def test_sync_gate_d_errors_backfills_error_details_when_only_count_survives():
    stub = type("StubGen", (), {})()
    stub._compilation_report = {
        "programs": {
            "ORDINV": {
                "compilation_status": "FAIL",
                "compilation_errors": 1,
                "errors": [],
            }
        }
    }
    stub._gate_d_report = {
        "result": {
            "final_error_count": 1,
            "remaining_errors": [
                {
                    "file": "OrdinvService.java",
                    "line": 166,
                    "message": "incompatible types: long cannot be converted to java.lang.Integer",
                }
            ],
        }
    }

    ConversionEngine._sync_gate_d_errors_to_compilation_report(stub)

    synced = stub._compilation_report["programs"]["ORDINV"]
    assert synced["compilation_errors"] == 1
    assert synced["errors"] == stub._gate_d_report["result"]["remaining_errors"]


def test_testing_orchestrator_skips_duplicate_service_identity(tmp_path):
    project_dir = tmp_path / "repo"
    module_a = project_dir / "ORDINV-module" / "src" / "main" / "java" / "com" / "company" / "main" / "service"
    module_b = project_dir / "main-module" / "src" / "main" / "java" / "com" / "company" / "main" / "service"
    module_a.mkdir(parents=True, exist_ok=True)
    module_b.mkdir(parents=True, exist_ok=True)
    service_code = (
        "package com.company.main.service;\n"
        "public class OrdinvService {}\n"
    )
    path_a = module_a / "OrdinvService.java"
    path_b = module_b / "OrdinvService.java"
    path_a.write_text(service_code, encoding="utf-8")
    path_b.write_text(service_code, encoding="utf-8")

    orchestrator = TestingOrchestrator()

    created = orchestrator._generate_tests_for_services(
        project_dir,
        [path_a, path_b],
        program_summaries={},
        stem_to_program={},
    )

    assert len(created) == 1
    assert Path(created[0]).name == "OrdinvServiceTest.java"


def test_file_compiler_invokes_javac_without_shell(monkeypatch, tmp_path):
    project_dir = tmp_path / "repo"
    src = project_dir / "Sample.java"
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_text("class Sample {}", encoding="utf-8")

    compiler = FileCompiler()
    compiler._helper = type(
        "Helper",
        (),
        {
            "_resolve_classpath": staticmethod(lambda project_path: ""),
            "_find_source_root": staticmethod(lambda project_path: str(project_path)),
            "_detect_java_version": staticmethod(lambda project_path: "17"),
            "_parse_javac_errors": staticmethod(lambda output: []),
        },
    )()

    captured = {}

    class _Result:
        returncode = 0
        stdout = ""
        stderr = ""

    def _fake_run(args, **kwargs):
        captured["args"] = args
        captured["shell"] = kwargs.get("shell", False)
        return _Result()

    monkeypatch.setattr("core.file_compiler.subprocess.run", _fake_run)

    result = compiler.compile_files(project_dir, [src], log_name="sample.log")

    assert result["success"] is True
    assert captured["args"][0] == "javac"
    assert captured["shell"] is False


def test_fast_javac_compiler_uses_shell_false_for_local_maven(monkeypatch, tmp_path):
    project_dir = tmp_path / "repo"
    project_dir.mkdir(parents=True, exist_ok=True)
    cp_file = project_dir / ".gate_c_classpath.txt"

    compiler = FastJavacCompiler()
    captured = {}

    class _Result:
        returncode = 0
        stdout = ""
        stderr = ""

    def _fake_check_maven_available(preference=None):
        return ("local", True)

    def _fake_run(args, **kwargs):
        captured["args"] = args
        captured["shell"] = kwargs.get("shell", False)
        cp_file.write_text("dep-a.jar", encoding="utf-8")
        return _Result()

    monkeypatch.setattr("core.docker_maven.check_maven_available", _fake_check_maven_available)
    monkeypatch.setattr("core.gate_c.fast_javac_compiler.subprocess.run", _fake_run)

    classpath = compiler._resolve_classpath(project_dir)

    assert "dep-a.jar" in classpath
    assert captured["args"][0].endswith("mvn.cmd") or captured["args"][0] == "mvn"
    assert captured["shell"] is False
