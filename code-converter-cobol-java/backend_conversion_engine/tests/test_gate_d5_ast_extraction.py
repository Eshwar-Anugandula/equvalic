"""Tests for Gate D.5 depth-limited Java AST extraction functions.

Validates REQ-2.1 through REQ-2.6 and REQ-3.1:
- if/else-if/else chain -> 3 branches not 1
- switch with 4 cases -> 4 not 1
- nested for inside while -> count=1 not 2
- repo call counting with multiple repo fields
- switch(resp) counted, non-resp switch excluded
- error handler patterns (catch, throw, Optional guard)
- swallowed handler exclusion (empty catch, log-only catch)
- parse failure detection
"""

from __future__ import annotations

import pytest

try:
    import tree_sitter_java
    from tree_sitter import Language, Parser
    _TS_AVAILABLE = True
except ImportError:
    _TS_AVAILABLE = False

pytestmark = pytest.mark.skipif(not _TS_AVAILABLE, reason="tree-sitter-java not installed")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_method_body(java_code: str):
    """Parse Java source and return the method body node of the first method."""
    import tree_sitter_java as _tsjava
    from tree_sitter import Language as _Lang, Parser as _P

    lang = _Lang(_tsjava.language(), "java")
    parser = _P()
    parser.set_language(lang)
    source_bytes = java_code.encode("utf-8")
    tree = parser.parse(source_bytes)

    def _find(node, type_name):
        if node.type == type_name:
            return node
        for child in node.children:
            result = _find(child, type_name)
            if result:
                return result
        return None

    md = _find(tree.root_node, "method_declaration")
    assert md is not None, "No method_declaration found in test code"
    body = md.child_by_field_name("body")
    assert body is not None, "No body found on method_declaration"
    return body


# ---------------------------------------------------------------------------
# _count_branches / _count_if_chain / _count_switch_cases
# ---------------------------------------------------------------------------

class TestCountBranches:
    """Validates REQ-2.2: Branch counting with if-chains and switch cases."""

    def test_if_else_if_else_chain_returns_3(self):
        """An if/else-if/else chain has 3 branches, not 1."""
        from backend_conversion_engine.core.structural_completeness_checker import _count_branches

        code = """
class T {
    void m() {
        if (x > 0) {
            a();
        } else if (x < 0) {
            b();
        } else {
            c();
        }
    }
}
"""
        body = _parse_method_body(code)
        assert _count_branches(body) == 3

    def test_simple_if_returns_1(self):
        """A single if with no else returns 1 branch."""
        from backend_conversion_engine.core.structural_completeness_checker import _count_branches

        code = """
class T {
    void m() {
        if (x > 0) {
            a();
        }
    }
}
"""
        body = _parse_method_body(code)
        assert _count_branches(body) == 1

    def test_if_else_returns_2(self):
        """An if/else returns 2 branches."""
        from backend_conversion_engine.core.structural_completeness_checker import _count_branches

        code = """
class T {
    void m() {
        if (x > 0) {
            a();
        } else {
            b();
        }
    }
}
"""
        body = _parse_method_body(code)
        assert _count_branches(body) == 2

    def test_switch_with_4_cases_returns_4(self):
        """A switch with 4 case groups returns 4, not 1. (REQ-2.2)"""
        from backend_conversion_engine.core.structural_completeness_checker import _count_branches

        code = """
class T {
    void m() {
        switch (x) {
            case 1: a(); break;
            case 2: b(); break;
            case 3: c(); break;
            default: d(); break;
        }
    }
}
"""
        body = _parse_method_body(code)
        assert _count_branches(body) == 4

    def test_if_chain_plus_switch(self):
        """Combined if-chain and switch sums correctly."""
        from backend_conversion_engine.core.structural_completeness_checker import _count_branches

        code = """
class T {
    void m() {
        if (a) {
            x();
        } else if (b) {
            y();
        } else {
            z();
        }
        switch (v) {
            case 1: one(); break;
            case 2: two(); break;
        }
    }
}
"""
        body = _parse_method_body(code)
        # 3 from if-chain + 2 from switch = 5
        assert _count_branches(body) == 5

    def test_nested_if_not_counted(self):
        """Nested if inside another if is NOT counted (depth-limited)."""
        from backend_conversion_engine.core.structural_completeness_checker import _count_branches

        code = """
class T {
    void m() {
        if (x > 0) {
            if (y > 0) {
                a();
            } else {
                b();
            }
        }
    }
}
"""
        body = _parse_method_body(code)
        # Only the outer if counts (1 branch), nested if is excluded
        assert _count_branches(body) == 1

    def test_no_branches_returns_0(self):
        """Method with no branches returns 0."""
        from backend_conversion_engine.core.structural_completeness_checker import _count_branches

        code = """
class T {
    void m() {
        doSomething();
    }
}
"""
        body = _parse_method_body(code)
        assert _count_branches(body) == 0


# ---------------------------------------------------------------------------
# _count_loops
# ---------------------------------------------------------------------------

class TestCountLoops:
    """Validates REQ-2.3: Loop counting depth-limited to direct children."""

    def test_nested_for_inside_while_returns_1(self):
        """Nested for inside while -> count=1 not 2. (REQ-2.3)"""
        from backend_conversion_engine.core.structural_completeness_checker import _count_loops

        code = """
class T {
    void m() {
        while (running) {
            for (int i = 0; i < 10; i++) {
                process(i);
            }
        }
    }
}
"""
        body = _parse_method_body(code)
        assert _count_loops(body) == 1

    def test_two_direct_loops(self):
        """Two direct-child loops count as 2."""
        from backend_conversion_engine.core.structural_completeness_checker import _count_loops

        code = """
class T {
    void m() {
        while (a) { x(); }
        for (int i = 0; i < 5; i++) { y(); }
    }
}
"""
        body = _parse_method_body(code)
        assert _count_loops(body) == 2

    def test_enhanced_for_counted(self):
        """Enhanced for-each loop is counted."""
        from backend_conversion_engine.core.structural_completeness_checker import _count_loops

        code = """
class T {
    void m() {
        for (String s : items) {
            process(s);
        }
    }
}
"""
        body = _parse_method_body(code)
        assert _count_loops(body) == 1

    def test_do_while_counted(self):
        """do-while loop is counted."""
        from backend_conversion_engine.core.structural_completeness_checker import _count_loops

        code = """
class T {
    void m() {
        do {
            process();
        } while (condition);
    }
}
"""
        body = _parse_method_body(code)
        assert _count_loops(body) == 1

    def test_no_loops_returns_0(self):
        """Method with no loops returns 0."""
        from backend_conversion_engine.core.structural_completeness_checker import _count_loops

        code = """
class T {
    void m() {
        doSomething();
    }
}
"""
        body = _parse_method_body(code)
        assert _count_loops(body) == 0


# ---------------------------------------------------------------------------
# _count_repo_calls
# ---------------------------------------------------------------------------

class TestCountRepoCalls:
    """Validates REQ-2.4: Repository call counting with multiple repo fields."""

    def test_multiple_repo_fields(self):
        """Repo call counting with multiple repo fields. (REQ-2.4)"""
        from backend_conversion_engine.core.structural_completeness_checker import _count_repo_calls
        from backend_conversion_engine.core.java_ast_service import JavaAstService

        code = """
import org.springframework.data.jpa.repository.JpaRepository;

public class AccountService {
    private AccountRepository accountRepo;
    private TransactionRepository txnRepo;
    private String helperField;

    public void process() {
        accountRepo.findById(1);
        accountRepo.save(entity);
        txnRepo.findAll();
        helperField.toString();
    }
}
"""
        svc = JavaAstService()
        result = svc.parse(code)
        assert _count_repo_calls(result) == 3

    def test_no_repo_fields_returns_0(self):
        """No repository fields -> 0 repo calls."""
        from backend_conversion_engine.core.structural_completeness_checker import _count_repo_calls
        from backend_conversion_engine.core.java_ast_service import JavaAstService

        code = """
public class PlainService {
    private String name;
    public void run() {
        name.toString();
    }
}
"""
        svc = JavaAstService()
        result = svc.parse(code)
        assert _count_repo_calls(result) == 0

    def test_non_repo_invocations_excluded(self):
        """Invocations on non-repo fields are excluded."""
        from backend_conversion_engine.core.structural_completeness_checker import _count_repo_calls
        from backend_conversion_engine.core.java_ast_service import JavaAstService

        code = """
public class MixedService {
    private AccountRepository accountRepo;
    private HelperService helper;

    public void run() {
        accountRepo.findById(1);
        helper.doWork();
        System.out.println("test");
    }
}
"""
        svc = JavaAstService()
        result = svc.parse(code)
        assert _count_repo_calls(result) == 1


# ---------------------------------------------------------------------------
# _count_error_handlers
# ---------------------------------------------------------------------------

class TestCountErrorHandlers:
    """Validates REQ-2.5, REQ-16.1, REQ-16.2: Error handler counting."""

    def test_catch_with_rethrow_counted(self):
        """Catch clause with rethrow IS counted."""
        from backend_conversion_engine.core.structural_completeness_checker import _count_error_handlers

        code = """
class T {
    void m() {
        try {
            doSomething();
        } catch (Exception e) {
            logger.error(e);
            throw new RuntimeException(e);
        }
    }
}
"""
        body = _parse_method_body(code)
        assert _count_error_handlers(body) == 1

    def test_empty_catch_not_counted(self):
        """Empty catch block NOT counted (REQ-16.1)."""
        from backend_conversion_engine.core.structural_completeness_checker import _count_error_handlers

        code = """
class T {
    void m() {
        try {
            doSomething();
        } catch (Exception e) {
        }
    }
}
"""
        body = _parse_method_body(code)
        assert _count_error_handlers(body) == 0

    def test_log_only_catch_not_counted(self):
        """Log-only catch (no rethrow) NOT counted (REQ-16.2)."""
        from backend_conversion_engine.core.structural_completeness_checker import _count_error_handlers

        code = """
class T {
    void m() {
        try {
            doSomething();
        } catch (Exception e) {
            logger.error("failed", e);
        }
    }
}
"""
        body = _parse_method_body(code)
        assert _count_error_handlers(body) == 0

    def test_throw_as_direct_child(self):
        """throw_statement as direct child of method body is counted."""
        from backend_conversion_engine.core.structural_completeness_checker import _count_error_handlers

        code = """
class T {
    void m() {
        throw new IllegalStateException("bad");
    }
}
"""
        body = _parse_method_body(code)
        assert _count_error_handlers(body) == 1

    def test_optional_guard_isempty(self):
        """Optional guard isEmpty() in if_statement is counted."""
        from backend_conversion_engine.core.structural_completeness_checker import _count_error_handlers

        code = """
class T {
    void m() {
        if (result.isEmpty()) {
            handleEmpty();
        }
    }
}
"""
        body = _parse_method_body(code)
        assert _count_error_handlers(body) == 1

    def test_optional_guard_ispresent(self):
        """Optional guard isPresent() in if_statement is counted."""
        from backend_conversion_engine.core.structural_completeness_checker import _count_error_handlers

        code = """
class T {
    void m() {
        if (result.isPresent()) {
            process(result.get());
        }
    }
}
"""
        body = _parse_method_body(code)
        assert _count_error_handlers(body) == 1

    def test_combined_patterns(self):
        """Multiple error handler patterns counted independently."""
        from backend_conversion_engine.core.structural_completeness_checker import _count_error_handlers

        code = """
class T {
    void m() {
        try {
            doSomething();
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
        throw new IllegalStateException();
        if (opt.isEmpty()) {
            handleMissing();
        }
    }
}
"""
        body = _parse_method_body(code)
        # 1 catch with rethrow + 1 throw + 1 Optional guard = 3
        assert _count_error_handlers(body) == 3

    def test_switch_resp_not_counted_as_error_handler(self):
        """switch(resp) is NOT counted by _count_error_handlers (separate)."""
        from backend_conversion_engine.core.structural_completeness_checker import _count_error_handlers

        code = """
class T {
    void m() {
        switch (resp) {
            case 0: ok(); break;
            case 1: err(); break;
        }
    }
}
"""
        body = _parse_method_body(code)
        assert _count_error_handlers(body) == 0

    def test_catch_with_recovery_logic_counted(self):
        """Catch with recovery method call (no rethrow) IS counted (REQ-16.3)."""
        from backend_conversion_engine.core.structural_completeness_checker import _count_error_handlers

        code = """
class T {
    void m() {
        try {
            doSomething();
        } catch (Exception e) {
            rollbackTransaction();
            notifyAdmin(e);
        }
    }
}
"""
        body = _parse_method_body(code)
        assert _count_error_handlers(body) == 1


# ---------------------------------------------------------------------------
# _count_cics_handlers
# ---------------------------------------------------------------------------

class TestCountCicsHandlers:
    """Validates REQ-2.6: CICS handler counting via switch(resp)."""

    def test_switch_resp_counted(self):
        """switch(resp) is counted as CICS handler."""
        from backend_conversion_engine.core.structural_completeness_checker import _count_cics_handlers

        code = """
class T {
    void m() {
        switch (resp) {
            case 0: ok(); break;
            case 1: err(); break;
        }
    }
}
"""
        body = _parse_method_body(code)
        assert _count_cics_handlers(body) == 1

    def test_non_resp_switch_excluded(self):
        """switch(status) is NOT counted as CICS handler."""
        from backend_conversion_engine.core.structural_completeness_checker import _count_cics_handlers

        code = """
class T {
    void m() {
        switch (status) {
            case 0: a(); break;
            case 1: b(); break;
        }
    }
}
"""
        body = _parse_method_body(code)
        assert _count_cics_handlers(body) == 0

    def test_mixed_switches(self):
        """Only switch(resp) counted among multiple switches."""
        from backend_conversion_engine.core.structural_completeness_checker import _count_cics_handlers

        code = """
class T {
    void m() {
        switch (resp) {
            case 0: ok(); break;
        }
        switch (status) {
            case 1: a(); break;
        }
        switch (resp) {
            case 2: retry(); break;
        }
    }
}
"""
        body = _parse_method_body(code)
        assert _count_cics_handlers(body) == 2

    def test_nested_switch_resp_not_counted(self):
        """Nested switch(resp) inside another block is NOT counted (depth-limited)."""
        from backend_conversion_engine.core.structural_completeness_checker import _count_cics_handlers

        code = """
class T {
    void m() {
        if (condition) {
            switch (resp) {
                case 0: ok(); break;
            }
        }
    }
}
"""
        body = _parse_method_body(code)
        assert _count_cics_handlers(body) == 0


# ---------------------------------------------------------------------------
# parse_java_method_body / parse failure
# ---------------------------------------------------------------------------

class TestParseFailure:
    """Validates REQ-3.1: Parse failure detection."""

    def test_valid_java_parses_successfully(self):
        """Valid Java source parses without failure."""
        from backend_conversion_engine.core.structural_completeness_checker import parse_java_method_body

        code = """
public class Service {
    public void process() {
        doWork();
    }
}
"""
        body, result, failed = parse_java_method_body(code)
        assert body is not None
        assert result is not None
        assert failed is False

    def test_garbage_input_sets_parse_failed(self):
        """Completely unparseable input sets parse_failed=True."""
        from backend_conversion_engine.core.structural_completeness_checker import parse_java_method_body

        code = "@@@ this is not java at all %%% !!!"
        body, result, failed = parse_java_method_body(code)
        assert failed is True
        assert body is None

    def test_specific_method_found(self):
        """Can find a specific method by name."""
        from backend_conversion_engine.core.structural_completeness_checker import parse_java_method_body

        code = """
public class Service {
    public void alpha() { a(); }
    public void beta() { b(); }
}
"""
        body, result, failed = parse_java_method_body(code, method_name="beta")
        assert body is not None
        assert failed is False
