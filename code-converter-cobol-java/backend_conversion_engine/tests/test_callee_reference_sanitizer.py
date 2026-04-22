"""Tests for callee typo / linkage setter repair (CALL -> Spring service)."""

from utils.naming_utils import NamingUtils
from core.callee_reference_sanitizer import sanitize_java_for_ir_callees


def test_fixes_balanceqry_typo_and_variable():
    bad = """
        BalanceqryProgramContext balanceqryCtx = new BalanceqryProgramContext();
        balanceqryCtx = balanceqryService.execute(balanceqryCtx);
    """
    ir = {"metadata": {"called_programs": ["BALQUERY"]}}
    out = sanitize_java_for_ir_callees(bad, ir, NamingUtils())
    assert "BalqueryProgramContext" in out
    assert "balqueryService" in out
    assert "Balanceqry" not in out
    assert "balanceqry" not in out


def test_fixes_ws_input_on_callee_context():
    java = """
        BalqueryProgramContext balqueryCtx = new BalqueryProgramContext();
        balqueryCtx.setWsInputAccount(wsInputAccount);
    """
    ir = {"metadata": {"called_programs": ["BALQUERY"]}}
    out = sanitize_java_for_ir_callees(java, ir, NamingUtils())
    assert "setLsAccountNumber" in out
    assert "setWsInputAccount" not in out


def test_no_op_without_callees():
    java = "void x() { int a = 1; }"
    assert sanitize_java_for_ir_callees(java, {}, NamingUtils()) == java


def test_fixes_resp_code_88_without_callees():
    java = 'if ("RESP-SUCCESS".equals(ctx.getRespCode())) { ok(); }'
    ir = {}
    out = sanitize_java_for_ir_callees(java, ir, NamingUtils())
    assert '"00".equals(ctx.getRespCode())' in out
    assert "RESP-SUCCESS" not in out


def test_replaces_missing_call_target_stub_with_delegation():
    bad = """
    private void callBalanceQuery(MainprogProgramContext ctx) {
        try {
            throw new IllegalStateException("Missing CALL target — wire BalqueryService");
        } catch (IllegalStateException e) {
            log.warn("Stub", e);
        }
    }
    """
    ir = {"metadata": {"called_programs": ["BALQUERY"]}}
    out = sanitize_java_for_ir_callees(bad, ir, NamingUtils())
    assert "Missing CALL target" not in out
    assert "BalqueryProgramContext calleeCtx = new BalqueryProgramContext()" in out
    assert "balqueryService.execute(calleeCtx)" in out
    assert "ctx.setRespCode(calleeCtx.getLsRespCode())" in out


def test_replaces_flat_missing_injected_service_stub_with_delegation():
    """LLM often emits log.error + throw with no try/catch (see test2 MainprogService)."""
    bad = """
    public void callBalanceQuery(MainprogProgramContext ctx) {
        ctx.setRespCode(null);
        // CALL (subprogram/service)
        log.error("CALL-BALANCE-QUERY cannot be executed: missing injected service. acctNumber={}", ctx.getAcctNumber());
        throw new IllegalStateException("Missing injected service for BALANCE-QUERY call (CALL-BALANCE-QUERY).");
    }
    """
    ir = {"metadata": {"called_programs": ["BALQUERY"]}}
    out = sanitize_java_for_ir_callees(bad, ir, NamingUtils())
    assert "Missing injected service for BALANCE-QUERY" not in out
    assert "balqueryService.execute(calleeCtx)" in out
    assert "ctx.getWsInputAccount()" in out


def test_preserves_own_service_context_when_callee_context_is_similar():
    bad = """
    import com.company.cobolconversion.shared.dto.DatedaysProgramContext;
    import org.springframework.beans.factory.annotation.Autowired;

    public class DatedaysService {
        @Autowired
        private DatecalcService datecalcService;

        public DatedaysProgramContext execute(DatedaysProgramContext ctx) {
            return ctx;
        }
    }
    """
    ir = {"metadata": {"called_programs": ["DATECALC"]}}
    out = sanitize_java_for_ir_callees(bad, ir, NamingUtils())
    assert "DatedaysProgramContext" in out
    assert "DatecalcProgramContext execute" not in out
    assert "DatecalcProgramContext ctx" not in out
