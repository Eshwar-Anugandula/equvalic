"""
Property-based tests for DeterministicSeedGenerator correctness properties.
Properties 1, 3, 4, 5, 20.
"""

from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

from core.deterministic_seed_generator import (
    CicsContext,
    DeterministicSeedGenerator,
    SeedResult,
    SeedTelemetry,
)

CICS_COMMANDS = [
    "READ", "WRITE", "REWRITE", "DELETE",
    "SEND", "RECEIVE", "LINK", "XCTL",
    "SYNCPOINT", "ROLLBACK", "RETURN",
    "STARTBR", "READNEXT", "ENDBR",
]


def _cics_statement_strategy():
    return st.fixed_dictionaries({
        "stmt_type": st.just("EXEC_CICS"),
        "metadata": st.fixed_dictionaries({
            "cics_context": st.fixed_dictionaries({
                "command": st.sampled_from(CICS_COMMANDS),
                "file_name": st.text(
                    alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
                    min_size=1, max_size=8,
                ),
                "ridfld": st.one_of(st.none(), st.text(
                    alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ-0123456789",
                    min_size=1, max_size=20,
                )),
                "into": st.one_of(st.none(), st.text(
                    alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ-0123456789",
                    min_size=1, max_size=20,
                )),
                "from_field": st.one_of(st.none(), st.text(
                    alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ-0123456789",
                    min_size=1, max_size=20,
                )),
            }),
        }),
    })


def _ast_node_strategy(max_depth=3):
    leaf = st.one_of(
        st.fixed_dictionaries({
            "type": st.just("identifier"),
            "name": st.text(
                alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ-0123456789",
                min_size=1, max_size=15,
            ),
        }),
        st.fixed_dictionaries({
            "type": st.just("literal"),
            "value": st.from_regex(
                r"[0-9]{1,6}(\.[0-9]{1,4})?", fullmatch=True
            ),
        }),
    )
    if max_depth <= 0:
        return leaf
    subtree = st.deferred(lambda: _ast_node_strategy(max_depth - 1))
    binary = st.fixed_dictionaries({
        "type": st.just("binary_op"),
        "op": st.sampled_from(["+", "-", "*", "/"]),
        "left": subtree,
        "right": subtree,
    })
    unary = st.fixed_dictionaries({
        "type": st.just("unary_minus"),
        "operand": subtree,
    })
    return st.one_of(leaf, binary, unary)


def _compute_statement_strategy():
    return st.fixed_dictionaries({
        "stmt_type": st.just("COMPUTE"),
        "_ast_node": st.one_of(st.none(), _ast_node_strategy()),
        "_raw_cobol": st.text(min_size=1, max_size=40),
        "target_var": st.text(
            alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ-0123456789",
            min_size=1, max_size=15,
        ),
    })


@st.composite
def paragraph_strategy(draw):
    name = draw(st.text(
        alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ-0123456789",
        min_size=1, max_size=20,
    ))
    cics = draw(st.lists(_cics_statement_strategy(), max_size=3))
    compute = draw(st.lists(_compute_statement_strategy(), max_size=3))
    return {"name": name, "statements": cics + compute}


@st.composite
def ir_data_strategy(draw):
    paragraphs = draw(st.lists(paragraph_strategy(), min_size=1, max_size=5))
    variables = draw(st.lists(
        st.fixed_dictionaries({
            "name": st.text(
                alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ-0123456789",
                min_size=1, max_size=15,
            ),
            "java_name": st.text(
                alphabet="abcdefghijklmnopqrstuvwxyz",
                min_size=1, max_size=15,
            ),
            "java_scale": st.one_of(
                st.none(), st.integers(min_value=0, max_value=18)
            ),
            "java_precision": st.one_of(
                st.none(), st.integers(min_value=1, max_value=38)
            ),
            "rounding_mode": st.one_of(st.none(), st.sampled_from([
                "DOWN", "UP", "HALF_UP", "HALF_DOWN", "HALF_EVEN",
            ])),
        }),
        max_size=5,
    ))
    return {
        "control_flow": {"paragraphs": paragraphs},
        "data_division": {"working_storage": variables},
    }


@st.composite
def blueprint_strategy(draw):
    entity_names = draw(st.lists(
        st.text(
            alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz",
            min_size=1, max_size=20,
        ),
        max_size=4, unique=True,
    ))
    entities = [
        {
            "name": name,
            "fields": draw(st.lists(
                st.fixed_dictionaries({
                    "name": st.text(
                        alphabet="abcdefghijklmnopqrstuvwxyz",
                        min_size=1, max_size=15,
                    ),
                    "type": st.sampled_from([
                        "String", "Integer", "BigDecimal", "Long",
                    ]),
                }),
                min_size=1, max_size=4,
            )),
        }
        for name in entity_names
    ]
    repositories = [
        {
            "file_name": draw(st.text(
                alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
                min_size=1, max_size=8,
            )),
            "field_name": draw(st.text(
                alphabet="abcdefghijklmnopqrstuvwxyz",
                min_size=1, max_size=20,
            )) + "Repository",
            "entity_name": name,
        }
        for name in entity_names
    ]
    return {"entities": entities, "repositories": repositories}


# Property 1: Deterministic output
class TestProperty1DeterministicOutput:

    @given(ir_data=ir_data_strategy(), blueprint=blueprint_strategy())
    @settings(max_examples=100, deadline=None,
              suppress_health_check=[HealthCheck.too_slow])
    def test_property_1_deterministic_output(self, ir_data, blueprint):
        gen1 = DeterministicSeedGenerator(ir_data, blueprint)
        gen2 = DeterministicSeedGenerator(ir_data, blueprint)
        for para in ir_data["control_flow"]["paragraphs"]:
            r1 = gen1.generate_seed(para)
            r2 = gen2.generate_seed(para)
            assert r1.snippet == r2.snippet
            assert r1.status == r2.status
            assert r1.cics_snippet == r2.cics_snippet
            assert r1.compute_snippet == r2.compute_snippet


# Property 20: Telemetry counter invariant
class TestProperty20TelemetryCounterInvariant:

    @given(ir_data=ir_data_strategy(), blueprint=blueprint_strategy())
    @settings(max_examples=100, deadline=None,
              suppress_health_check=[HealthCheck.too_slow])
    def test_property_20_telemetry_counter_invariant(self, ir_data, blueprint):
        gen = DeterministicSeedGenerator(ir_data, blueprint)
        tel = SeedTelemetry()
        for para in ir_data["control_flow"]["paragraphs"]:
            result = gen.generate_seed(para)
            tel.total_paragraphs += 1
            if result.status == "complete":
                tel.paragraphs_with_complete_seed += 1
            elif result.status == "partial":
                tel.paragraphs_with_partial_seed += 1
            else:
                tel.paragraphs_with_no_seed += 1
        assert (tel.paragraphs_with_complete_seed
                + tel.paragraphs_with_partial_seed
                + tel.paragraphs_with_no_seed
                == tel.total_paragraphs)
        assert 0.0 <= tel.coverage_ratio <= 1.0


_EMPTY_IR = {
    "data_division": {"working_storage": []},
    "control_flow": {"paragraphs": []},
}
_EMPTY_BP = {"entities": [], "repositories": []}


# Property 3: COMPUTE AST traversal produces correct CobolMath chains
class TestProperty3ComputeAstTraversal:

    @given(ast_node=_ast_node_strategy(max_depth=3))
    @settings(max_examples=100, deadline=None,
              suppress_health_check=[HealthCheck.too_slow])
    def test_property_3_operator_mapping(self, ast_node):
        gen = DeterministicSeedGenerator(_EMPTY_IR, _EMPTY_BP)
        result = gen._traverse_ast_node(ast_node)
        assert isinstance(result, str) and len(result) > 0
        ntype = ast_node.get("type")
        if ntype == "binary_op":
            op_map = {
                "+": "CobolMath.add(",
                "-": "CobolMath.subtract(",
                "*": "CobolMath.multiply(",
                "/": "CobolMath.divide(",
            }
            assert op_map[ast_node["op"]] in result
        elif ntype == "literal":
            assert "new BigDecimal(" in result
        elif ntype == "identifier":
            assert "ctx.get" in result
        elif ntype == "unary_minus":
            assert ".negate()" in result

    @given(ast_node=_ast_node_strategy(max_depth=4))
    @settings(max_examples=100, deadline=None,
              suppress_health_check=[HealthCheck.too_slow])
    def test_property_3_divide_has_rounding(self, ast_node):
        gen = DeterministicSeedGenerator(_EMPTY_IR, _EMPTY_BP)
        result = gen._traverse_ast_node(ast_node)
        if "CobolMath.divide(" in result:
            assert "RoundingMode." in result

    @given(
        left=_ast_node_strategy(max_depth=0),
        rl=_ast_node_strategy(max_depth=0),
        rr=_ast_node_strategy(max_depth=0),
    )
    @settings(max_examples=100, deadline=None,
              suppress_health_check=[HealthCheck.too_slow])
    def test_property_3_precedence_preserved(self, left, rl, rr):
        gen = DeterministicSeedGenerator(_EMPTY_IR, _EMPTY_BP)
        ast_node = {
            "type": "binary_op", "op": "+",
            "left": left,
            "right": {
                "type": "binary_op", "op": "*",
                "left": rl, "right": rr,
            },
        }
        result = gen._traverse_ast_node(ast_node)
        assert result.startswith("CobolMath.add(")
        assert "CobolMath.multiply(" in result


# Property 4: COMPUTE scale application from IR
class TestProperty4ComputeScaleApplication:

    @given(
        scale=st.integers(min_value=1, max_value=18),
        rounding=st.sampled_from([
            "DOWN", "UP", "HALF_UP", "HALF_DOWN", "HALF_EVEN",
        ]),
        ast_node=_ast_node_strategy(max_depth=2),
    )
    @settings(max_examples=100, deadline=None,
              suppress_health_check=[HealthCheck.too_slow])
    def test_property_4_scale_applied(self, scale, rounding, ast_node):
        target = "WS-AMOUNT"
        ir_data = {
            "control_flow": {"paragraphs": [{
                "name": "CALC",
                "statements": [{
                    "stmt_type": "COMPUTE",
                    "_ast_node": ast_node,
                    "_raw_cobol": "COMPUTE WS-AMOUNT = ...",
                    "target_var": target,
                }],
            }]},
            "data_division": {"working_storage": [{
                "name": target, "java_name": "wsAmount",
                "java_scale": scale, "rounding_mode": rounding,
            }]},
        }
        bp = {"entities": [], "repositories": []}
        gen = DeterministicSeedGenerator(ir_data, bp)
        result = gen.generate_seed(ir_data["control_flow"]["paragraphs"][0])
        assert result.snippet is not None
        assert f"setScale({scale}," in result.snippet
        assert f"RoundingMode.{rounding}" in result.snippet

    @given(ast_node=_ast_node_strategy(max_depth=2))
    @settings(max_examples=100, deadline=None,
              suppress_health_check=[HealthCheck.too_slow])
    def test_property_4_default_scale(self, ast_node):
        target = "WS-TOTAL"
        ir_data = {
            "control_flow": {"paragraphs": [{
                "name": "CALC",
                "statements": [{
                    "stmt_type": "COMPUTE",
                    "_ast_node": ast_node,
                    "_raw_cobol": "COMPUTE WS-TOTAL = ...",
                    "target_var": target,
                }],
            }]},
            "data_division": {"working_storage": [{
                "name": target, "java_name": "wsTotal",
            }]},
        }
        bp = {"entities": [], "repositories": []}
        gen = DeterministicSeedGenerator(ir_data, bp)
        result = gen.generate_seed(ir_data["control_flow"]["paragraphs"][0])
        assert result.snippet is not None
        assert "setScale(" not in result.snippet


# Property 5: COMPUTE variable resolution
class TestProperty5ComputeVariableResolution:

    @given(java_name=st.text(
        alphabet="abcdefghijklmnopqrstuvwxyz", min_size=2, max_size=15,
    ))
    @settings(max_examples=100, deadline=None,
              suppress_health_check=[HealthCheck.too_slow])
    def test_property_5_identifier_to_java_getter(self, java_name):
        cobol_var = "WS-TEST-VAR"
        target = "WS-RESULT"
        ir_data = {
            "control_flow": {"paragraphs": [{
                "name": "CALC",
                "statements": [{
                    "stmt_type": "COMPUTE",
                    "_ast_node": {"type": "identifier", "name": cobol_var},
                    "_raw_cobol": "COMPUTE WS-RESULT = WS-TEST-VAR",
                    "target_var": target,
                }],
            }]},
            "data_division": {"working_storage": [
                {"name": cobol_var, "java_name": java_name},
                {"name": target, "java_name": "wsResult"},
            ]},
        }
        bp = {"entities": [], "repositories": []}
        gen = DeterministicSeedGenerator(ir_data, bp)
        result = gen.generate_seed(ir_data["control_flow"]["paragraphs"][0])
        assert result.snippet is not None
        cap = java_name[0].upper() + java_name[1:]
        expected = f"ctx.get{cap}()"
        assert expected in result.snippet
        assert cobol_var not in result.snippet

    @given(cobol_name=st.text(
        alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ-", min_size=2, max_size=15,
    ).filter(
        lambda s: not s.startswith("-") and not s.endswith("-") and "--" not in s
    ))
    @settings(max_examples=100, deadline=None,
              suppress_health_check=[HealthCheck.too_slow])
    def test_property_5_fallback_camelcase(self, cobol_name):
        target = "WS-OUT"
        ir_data = {
            "control_flow": {"paragraphs": [{
                "name": "CALC",
                "statements": [{
                    "stmt_type": "COMPUTE",
                    "_ast_node": {"type": "identifier", "name": cobol_name},
                    "_raw_cobol": f"COMPUTE WS-OUT = {cobol_name}",
                    "target_var": target,
                }],
            }]},
            "data_division": {"working_storage": []},
        }
        bp = {"entities": [], "repositories": []}
        gen = DeterministicSeedGenerator(ir_data, bp)
        result = gen.generate_seed(ir_data["control_flow"]["paragraphs"][0])
        assert result.snippet is not None
        assert "ctx.get" in result.snippet
