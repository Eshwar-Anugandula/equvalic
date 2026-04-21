"""Sanity check for queue pattern registration and code generation."""
import sys
sys.path.insert(0, ".")

from core.cics_code_generator import CicsCodeGenerator, CicsJavaPattern
from core.advanced_ir_models import (
    CicsCommandType, CicsCommand, CicsParameter, CicsResourceType, CicsIR,
)


def test_all_patterns_registered():
    gen = CicsCodeGenerator()
    queue_types = [
        CicsCommandType.WRITEQ_TS, CicsCommandType.READQ_TS, CicsCommandType.DELETEQ_TS,
        CicsCommandType.WRITEQ_TD, CicsCommandType.READQ_TD, CicsCommandType.DELETEQ_TD,
    ]
    for qt in queue_types:
        assert qt in gen.cics_patterns, f"{qt} not in patterns"
        assert gen.cics_patterns[qt].java_method_template == "__QUEUE_CALLABLE__"
    print("All 6 queue patterns registered OK")


def test_writeq_ts_literal():
    gen = CicsCodeGenerator()
    cmd = CicsCommand(
        command_type=CicsCommandType.WRITEQ_TS,
        resource_name="MYTSQ",
        resource_type=CicsResourceType.QUEUE_TS,
        parameters=[
            CicsParameter(name="QUEUE", value="MYTSQ", is_expression=False),
            CicsParameter(name="FROM", value="WS-DATA", is_expression=True),
            CicsParameter(name="LENGTH", value="WS-LEN", is_expression=True),
        ],
        line_number=10,
    )
    result = gen._generate_queue_method(cmd)
    assert "writeTsQueue" in result
    assert "QueueDataSerializer.toBytes" in result
    assert '"MYTSQ"' in result
    print("WRITEQ_TS (literal) OK")


def test_writeq_ts_rewrite():
    gen = CicsCodeGenerator()
    cmd = CicsCommand(
        command_type=CicsCommandType.WRITEQ_TS,
        resource_name="MYTSQ",
        resource_type=CicsResourceType.QUEUE_TS,
        parameters=[
            CicsParameter(name="QUEUE", value="MYTSQ", is_expression=False),
            CicsParameter(name="FROM", value="WS-DATA", is_expression=True),
            CicsParameter(name="ITEM", value="WS-ITEM", is_expression=True),
            CicsParameter(name="REWRITE", value="true", is_expression=False),
        ],
        line_number=20,
    )
    result = gen._generate_queue_method(cmd)
    assert "rewriteTsQueue" in result
    assert "ctx.getWsItem()" in result
    print("WRITEQ_TS (REWRITE) OK")


def test_readq_ts_into():
    gen = CicsCodeGenerator()
    cmd = CicsCommand(
        command_type=CicsCommandType.READQ_TS,
        resource_name="MYTSQ",
        resource_type=CicsResourceType.QUEUE_TS,
        parameters=[
            CicsParameter(name="QUEUE", value="MYTSQ", is_expression=False),
            CicsParameter(name="INTO", value="WS-TARGET", is_expression=True),
            CicsParameter(name="ITEM", value="WS-ITEM", is_expression=True),
        ],
        line_number=30,
    )
    result = gen._generate_queue_method(cmd)
    assert "readTsQueue" in result
    assert "QueueDataSerializer.fromBytes" in result
    assert "WS-TARGET" in result
    print("READQ_TS (INTO) OK")


def test_readq_ts_next():
    gen = CicsCodeGenerator()
    cmd = CicsCommand(
        command_type=CicsCommandType.READQ_TS,
        resource_name="MYTSQ",
        resource_type=CicsResourceType.QUEUE_TS,
        parameters=[
            CicsParameter(name="QUEUE", value="MYTSQ", is_expression=False),
            CicsParameter(name="INTO", value="WS-TARGET", is_expression=True),
            CicsParameter(name="NEXT", value="true", is_expression=False),
        ],
        line_number=40,
    )
    result = gen._generate_queue_method(cmd)
    assert "readNextTsQueue" in result
    print("READQ_TS (NEXT) OK")


def test_deleteq_ts():
    gen = CicsCodeGenerator()
    cmd = CicsCommand(
        command_type=CicsCommandType.DELETEQ_TS,
        resource_name="MYTSQ",
        resource_type=CicsResourceType.QUEUE_TS,
        parameters=[
            CicsParameter(name="QUEUE", value="MYTSQ", is_expression=False),
        ],
        line_number=50,
    )
    result = gen._generate_queue_method(cmd)
    assert "deleteTsQueue" in result
    print("DELETEQ_TS OK")


def test_writeq_td():
    gen = CicsCodeGenerator()
    cmd = CicsCommand(
        command_type=CicsCommandType.WRITEQ_TD,
        resource_name="LOGTDQ",
        resource_type=CicsResourceType.QUEUE_TD,
        parameters=[
            CicsParameter(name="QUEUE", value="LOGTDQ", is_expression=False),
            CicsParameter(name="FROM", value="WS-LOG-DATA", is_expression=True),
        ],
        line_number=60,
    )
    result = gen._generate_queue_method(cmd)
    assert "writeTdQueue" in result
    assert "QueueDataSerializer.toBytes" in result
    print("WRITEQ_TD OK")


def test_readq_td_into():
    gen = CicsCodeGenerator()
    cmd = CicsCommand(
        command_type=CicsCommandType.READQ_TD,
        resource_name="LOGTDQ",
        resource_type=CicsResourceType.QUEUE_TD,
        parameters=[
            CicsParameter(name="QUEUE", value="LOGTDQ", is_expression=False),
            CicsParameter(name="INTO", value="WS-LOG-REC", is_expression=True),
        ],
        line_number=70,
    )
    result = gen._generate_queue_method(cmd)
    assert "readTdQueue" in result
    assert "QueueDataSerializer.fromBytes" in result
    print("READQ_TD (INTO) OK")


def test_deleteq_td():
    gen = CicsCodeGenerator()
    cmd = CicsCommand(
        command_type=CicsCommandType.DELETEQ_TD,
        resource_name="LOGTDQ",
        resource_type=CicsResourceType.QUEUE_TD,
        parameters=[
            CicsParameter(name="QUEUE", value="LOGTDQ", is_expression=False),
        ],
        line_number=80,
    )
    result = gen._generate_queue_method(cmd)
    assert "deleteTdQueue" in result
    print("DELETEQ_TD OK")


def test_expression_queue_name():
    gen = CicsCodeGenerator()
    cmd = CicsCommand(
        command_type=CicsCommandType.WRITEQ_TS,
        resource_name="WS-QUEUE-NAME",
        resource_type=CicsResourceType.QUEUE_TS,
        parameters=[
            CicsParameter(name="QUEUE", value="WS-QUEUE-NAME", is_expression=True),
            CicsParameter(name="FROM", value="WS-DATA", is_expression=True),
        ],
        line_number=90,
    )
    result = gen._generate_queue_method(cmd)
    assert "ctx.getWsQueueName()" in result
    print("Expression queue name OK")


def test_resp_error_handling():
    gen = CicsCodeGenerator()
    cmd = CicsCommand(
        command_type=CicsCommandType.READQ_TS,
        resource_name="MYTSQ",
        resource_type=CicsResourceType.QUEUE_TS,
        parameters=[
            CicsParameter(name="QUEUE", value="MYTSQ", is_expression=False),
            CicsParameter(name="INTO", value="WS-TARGET", is_expression=True),
            CicsParameter(name="ITEM", value="1", is_expression=False),
        ],
        resp_field="WS-RESP",
        line_number=100,
    )
    result = gen._generate_queue_method(cmd)
    assert "CicsResponseCodes.getErrorCode" in result
    assert "WS-RESP" in result
    print("RESP error handling OK")


def test_full_generate_cics_method_flow():
    gen = CicsCodeGenerator()
    cmd = CicsCommand(
        command_type=CicsCommandType.WRITEQ_TS,
        resource_name="MYTSQ",
        resource_type=CicsResourceType.QUEUE_TS,
        parameters=[
            CicsParameter(name="QUEUE", value="MYTSQ", is_expression=False),
            CicsParameter(name="FROM", value="WS-DATA", is_expression=True),
        ],
        line_number=10,
    )
    method = gen._generate_cics_method(cmd)
    assert method is not None
    assert "writeTsQueue" in method
    print("Full _generate_cics_method flow OK")


def test_no_resp_rethrows():
    gen = CicsCodeGenerator()
    cmd = CicsCommand(
        command_type=CicsCommandType.DELETEQ_TS,
        resource_name="MYTSQ",
        resource_type=CicsResourceType.QUEUE_TS,
        parameters=[
            CicsParameter(name="QUEUE", value="MYTSQ", is_expression=False),
        ],
        line_number=50,
    )
    result = gen._generate_queue_method(cmd)
    assert "throw e;" in result
    assert "CicsResponseCodes" not in result
    print("No-RESP rethrow OK")


if __name__ == "__main__":
    test_all_patterns_registered()
    test_writeq_ts_literal()
    test_writeq_ts_rewrite()
    test_readq_ts_into()
    test_readq_ts_next()
    test_deleteq_ts()
    test_writeq_td()
    test_readq_td_into()
    test_deleteq_td()
    test_expression_queue_name()
    test_resp_error_handling()
    test_full_generate_cics_method_flow()
    test_no_resp_rethrows()
    print("\nALL TESTS PASSED")
