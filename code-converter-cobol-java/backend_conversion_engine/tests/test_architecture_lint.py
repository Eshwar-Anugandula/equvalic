"""Tests for post-generation Spring scan lint."""

import tempfile
from pathlib import Path

from core.architecture_lint import run_architecture_lint


def test_lint_passes_when_service_under_scan():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        mod = root / "P-module" / "src" / "main" / "java" / "com" / "example" / "svc"
        mod.mkdir(parents=True)
        (mod / "MainApplication.java").write_text(
            """
package com.example.main;
import org.springframework.boot.autoconfigure.SpringBootApplication;
@SpringBootApplication(scanBasePackages = {
    "com.example.main",
    "com.example.svc"
})
public class MainApplication {}
""",
            encoding="utf-8",
        )
        (mod / "FooService.java").write_text(
            """
package com.example.svc;
import org.springframework.stereotype.Service;
@Service
public class FooService {}
""",
            encoding="utf-8",
        )
        assert run_architecture_lint(root) == []


def test_lint_fails_when_service_outside_scan():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        mod = root / "P-module" / "src" / "main" / "java" / "com" / "example" / "svc"
        mod.mkdir(parents=True)
        (mod / "MainApplication.java").write_text(
            """
package com.example.main;
@SpringBootApplication(scanBasePackages = {
    "com.example.main"
})
public class MainApplication {}
""",
            encoding="utf-8",
        )
        (mod / "FooService.java").write_text(
            """
package com.other.util;
import org.springframework.stereotype.Service;
@Service
public class FooService {}
""",
            encoding="utf-8",
        )
        errs = run_architecture_lint(root)
        assert len(errs) == 1
        assert "com.other.util" in errs[0]
