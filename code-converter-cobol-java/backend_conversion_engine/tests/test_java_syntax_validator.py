"""JavaSyntaxValidator accepts Spring Data repository interfaces."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.java_syntax_validator import JavaSyntaxValidator


def test_interface_repository_valid():
    src = """
package com.example.repo;

import org.springframework.data.jpa.repository.JpaRepository;

public interface InventoryRepository extends JpaRepository<Inventory, Long> {
}
"""
    v = JavaSyntaxValidator()
    ok, errs, _warns = v.validate(src, "InventoryRepository.java")
    assert ok, errs


def test_enum_decl_valid():
    src = """
package com.example;

public enum Status { A, B }
"""
    v = JavaSyntaxValidator()
    ok, errs, _warns = v.validate(src, "Status.java")
    assert ok, errs


def test_apostrophe_in_line_comment_does_not_break_validation():
    """Regression: // isn't ... must not toggle naive quote state (Gate D static check)."""
    src = """
package com.example;

public class X {
    void m() {
        // Do not fail; this isn't applicable.
        String s = "ok";
    }
}
"""
    v = JavaSyntaxValidator()
    ok, errs, _warns = v.validate(src, "X.java")
    assert ok, errs


def test_block_comment_with_braces_ignored():
    src = """
package com.example;

public class Y {
    void m() {
        /* { ( [ 'fake' } ) ] */
        int x = 1;
    }
}
"""
    v = JavaSyntaxValidator()
    ok, errs, _warns = v.validate(src, "Y.java")
    assert ok, errs


def test_double_slash_inside_string_is_not_line_comment():
    src = """
package com.example;

public class Z {
    String u = "http://example.com";
}
"""
    v = JavaSyntaxValidator()
    ok, errs, _warns = v.validate(src, "Z.java")
    assert ok, errs
