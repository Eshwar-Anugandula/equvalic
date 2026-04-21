"""ProgramContext type coercion (caller vs callee COBOL programs)."""

from core.generator import ConversionEngine


def _minimal_engine():
    # ConversionEngine needs many deps; only static-ish helpers are used.
    from unittest.mock import MagicMock

    eng = ConversionEngine.__new__(ConversionEngine)
    eng.naming = MagicMock()
    eng.naming.to_pascal_case = lambda n: n.capitalize() if n.isupper() else n.title()
    eng.config = {"project": {"group_id": "com.company"}}
    return eng


def test_normalize_execute_signature_multiline():
    eng = _minimal_engine()
    src = """
    @Transactional
    public DatecalcProgramContext execute(
            DatecalcProgramContext ctx) {
        return ctx;
    }
"""
    out = eng._normalize_program_context_signatures(src, "DatedaysProgramContext")
    assert "DatedaysProgramContext execute" in out
    assert "DatecalcProgramContext" not in out


def test_coerce_preserves_callee_context_with_autowired():
    eng = _minimal_engine()
    eng.naming.to_pascal_case = lambda n: "Datedays" if n.upper() == "DATEDAYS" else n
    src = """
import com.company.shared.dto.DatecalcProgramContext;
import com.company.shared.dto.DatedaysProgramContext;
@Service
public class DatedaysService {
    @Autowired
    private DatecalcService datecalcService;

    public DatecalcProgramContext execute(DatecalcProgramContext ctx) {
        DatecalcProgramContext inner = new DatecalcProgramContext();
        return ctx;
    }
}
"""
    out = eng._coerce_service_program_context_type(src, "DATEDAYS")
    assert "public DatedaysProgramContext execute(DatedaysProgramContext ctx)" in out.replace(
        "\n", " "
    ).replace("  ", " ") or "DatedaysProgramContext execute" in out
    assert "DatecalcProgramContext inner" in out


def test_callee_types_from_autowired():
    src = """
    @Autowired
    private DatecalcService datecalcService;
"""
    t = ConversionEngine._callee_program_context_types_from_autowired(src)
    assert t == {"DatecalcProgramContext"}
