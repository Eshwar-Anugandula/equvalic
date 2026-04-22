import os

from pathlib import Path

from core.template_renderer import TemplateRenderer
from core.gate_c.compatibility_fixers import CompatibilityFixers
from generators.service_generator import ServiceGenerator


def _make_service_generator():
    templates_dir = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "templates",
    )
    template_renderer = TemplateRenderer(templates_dir)
    config = {
        "project": {"group_id": "com.company.cobolconversion", "name": "cobol-conversion"},
        "generation": {},
        "architecture": {},
    }
    return ServiceGenerator(template_renderer, llm_client=None, config=config)


def test_service_template_imports_cobol_stop_run_exception():
    templates_dir = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "templates",
    )
    template_renderer = TemplateRenderer(templates_dir)
    rendered = template_renderer.render(
        "service/service.java.j2",
        {
            "package": "com.company.util.service",
            "use_lombok": False,
            "dto_package": "com.company.cobolconversion.shared.dto",
            "class_name": "InvcicsService",
            "exception_package": "com.company.cobolconversion.shared.exception",
            "service_dependencies": [],
            "repositories": [],
            "entities": [],
            "cursor_dtos": [],
            "program_name": "INVCICS",
            "purpose": "test",
            "overview": "test",
            "has_business_logic": True,
            "main_method_name": "mainProcess",
            "generated_methods": [],
        },
    )

    assert "import com.company.cobolconversion.shared.exception.CobolStopRunException;" in rendered


def test_cics_integer_bigdecimal_coercion_is_normalized_for_context_fields():
    sg = _make_service_generator()
    variable_mapping = {
        "PROD-QTY-ON-HAND": {"java_name": "prodQtyOnHand", "type": "Integer"},
        "MAP-ORD-QUANTITY": {"java_name": "mapOrdQuantity", "type": "Integer"},
    }
    method_code = """
public void updateStock(InvcicsProgramContext ctx) {
    final java.math.BigDecimal qtyOnHand =
            ctx.getProdQtyOnHand() != null ? ctx.getProdQtyOnHand() : java.math.BigDecimal.ZERO;
    final java.math.BigDecimal ordQty =
            ctx.getMapOrdQuantity() != null ? ctx.getMapOrdQuantity() : java.math.BigDecimal.ZERO;
    final java.math.BigDecimal newQtyOnHand = qtyOnHand.subtract(ordQty);
    ctx.setProdQtyOnHand(newQtyOnHand);
}
""".strip()

    fixed = sg._fix_local_var_decl_coercion(method_code, variable_mapping)
    fixed = sg._fix_program_context_setter_type_coercion(fixed, variable_mapping)

    assert "java.math.BigDecimal.valueOf((ctx.getProdQtyOnHand()).longValue())" in fixed
    assert "java.math.BigDecimal.valueOf((ctx.getMapOrdQuantity()).longValue())" in fixed
    assert "ctx.setProdQtyOnHand((newQtyOnHand).intValue())" in fixed


def test_post_process_rewrites_hallucinated_integer_of_date_helper():
    sg = _make_service_generator()
    method_code = """
public void calcDays(DatecalcProgramContext ctx) {
    ctx.setInputDateInt(CobolFunction.integerOfDate(inputYyyymmdd));
}
""".strip()

    fixed = sg._post_process_llm_code(method_code, {})

    assert "CobolFunction.integerOfDate" not in fixed
    assert "java.time.LocalDate.parse(" in fixed
    assert "134775L" in fixed


def test_gate_c_compatibility_fix_rewrites_hallucinated_integer_of_date_helper():
    fixer = CompatibilityFixers()
    content = """
package com.company.util.service;

public class DatecalcService {
    public void calcDays(DatecalcProgramContext ctx) {
        ctx.setInputDateInt(CobolFunction.integerOfDate(inputYyyymmdd));
    }
}
""".strip()

    fixed, fixes = fixer._fix_integer_of_date_hallucination(
        content, Path("DatecalcService.java")
    )

    assert "CobolFunction.integerOfDate" not in fixed
    assert "java.time.LocalDate.parse(" in fixed
    assert fixes and fixes[0]["type"] == "integer_of_date_fix"
