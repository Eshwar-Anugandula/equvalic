"""Guards on Gate D structural stubs (ProgramContext / shared.* shadowing)."""

from pathlib import Path

from core.post_compilation_healing_module import PostCompilationHealingModule


def test_stub_refuses_program_context(tmp_path):
    mod = PostCompilationHealingModule()
    pkg_dir = tmp_path / "DATECALC-module" / "src" / "main" / "java" / "com" / "x" / "shared" / "dto"
    pkg_dir.mkdir(parents=True)
    mod._create_stub_class(pkg_dir, "com.x.shared.dto", "DatecalcProgramContext")
    assert not (pkg_dir / "DatecalcProgramContext.java").exists()


def test_stub_refuses_shared_package_in_program_module(tmp_path):
    mod = PostCompilationHealingModule()
    pkg_dir = tmp_path / "UTIL-module" / "src" / "main" / "java" / "com" / "x" / "shared" / "exception"
    pkg_dir.mkdir(parents=True)
    mod._create_stub_class(pkg_dir, "com.x.shared.exception", "BusinessException")
    assert not (pkg_dir / "BusinessException.java").exists()


def test_stub_allows_shared_module_shared_dto(tmp_path):
    mod = PostCompilationHealingModule()
    pkg_dir = tmp_path / "shared-module" / "src" / "main" / "java" / "com" / "x" / "shared" / "dto"
    pkg_dir.mkdir(parents=True)
    mod._create_stub_class(pkg_dir, "com.x.shared.dto", "SomeAdHocDto")
    assert (pkg_dir / "SomeAdHocDto.java").exists()


def test_maven_module_from_stub_dir():
    p = Path("a/b/DATECALC-module/src/main/java")
    assert PostCompilationHealingModule._maven_module_from_stub_dir(p) == "DATECALC-module"
