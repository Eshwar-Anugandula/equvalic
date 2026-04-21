"""Smoke tests for CICS queue command IR enrichment (Tasks 2.2, 2.3, 2.4)."""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.dialect.cics_plugin import CicsDialectPlugin
from core.advanced_ir_models import CicsCommandType, CicsResourceType


def _make_ir(source: str):
    return {"raw_source": source, "metadata": {}}


def _get_cics_ir(ir):
    return ir["metadata"]["dialects"]["cics"]["cics_ir"]


def _params_dict(cmd):
    return {p["name"]: p for p in cmd["parameters"]}


class TestWriteqTs:
    def test_writeq_ts_literal_queue(self):
        plugin = CicsDialectPlugin()
        source = (
            "       EXEC CICS WRITEQ TS\n"
            "           QUEUE('MYTSQ')\n"
            "           FROM(WS-DATA)\n"
            "           LENGTH(WS-LEN)\n"
            "           REWRITE\n"
            "           RESP(WS-RESP)\n"
            "       END-EXEC\n"
        )
        ir = _make_ir(source)
        plugin.enrich_ir(ir, {"cics_commands_count": 1}, "TEST")
        cics_ir = _get_cics_ir(ir)
        cmd = cics_ir["commands"][0]
        params = _params_dict(cmd)

        assert cmd["command_type"] == "WRITEQ_TS"
        assert cmd["resource_type"] == "QUEUE_TS"
        assert cmd["resource_name"] == "MYTSQ"
        assert cmd["resp_field"] == "WS-RESP"

        # QUEUE literal → is_expression=False
        assert params["QUEUE"]["value"] == "MYTSQ"
        assert params["QUEUE"]["is_expression"] is False
        # FROM → always is_expression=True
        assert params["FROM"]["value"] == "WS-DATA"
        assert params["FROM"]["is_expression"] is True
        # LENGTH → always is_expression=True
        assert params["LENGTH"]["value"] == "WS-LEN"
        assert params["LENGTH"]["is_expression"] is True
        # REWRITE flag → value="true", is_expression=False
        assert params["REWRITE"]["value"] == "true"
        assert params["REWRITE"]["is_expression"] is False
        # queues_accessed
        assert cics_ir["queues_accessed"] == ["MYTSQ"]


class TestReadqTd:
    def test_readq_td_field_ref_queue(self):
        plugin = CicsDialectPlugin()
        source = (
            "       EXEC CICS READQ TD\n"
            "           QUEUE(WS-QUEUE-NAME)\n"
            "           INTO(WS-BUFFER)\n"
            "           LENGTH(WS-LEN)\n"
            "           RESP(WS-RESP)\n"
            "           RESP2(WS-RESP2)\n"
            "       END-EXEC\n"
        )
        ir = _make_ir(source)
        plugin.enrich_ir(ir, {}, "TEST2")
        cics_ir = _get_cics_ir(ir)
        cmd = cics_ir["commands"][0]
        params = _params_dict(cmd)

        assert cmd["command_type"] == "READQ_TD"
        assert cmd["resource_type"] == "QUEUE_TD"
        # Field reference → is_expression=True
        assert params["QUEUE"]["value"] == "WS-QUEUE-NAME"
        assert params["QUEUE"]["is_expression"] is True
        assert params["INTO"]["is_expression"] is True
        assert cmd["resp_field"] == "WS-RESP"
        assert cmd["resp2_field"] == "WS-RESP2"


class TestMultipleCommandsDedup:
    def test_multiple_commands_dedup_queues_accessed(self):
        plugin = CicsDialectPlugin()
        source = (
            "       EXEC CICS WRITEQ TS\n"
            "           QUEUE('MYTSQ')\n"
            "           FROM(WS-DATA)\n"
            "       END-EXEC\n"
            "       EXEC CICS READQ TS\n"
            "           QUEUE('MYTSQ')\n"
            "           INTO(WS-DATA)\n"
            "           NEXT\n"
            "       END-EXEC\n"
            "       EXEC CICS DELETEQ TD\n"
            "           QUEUE('LOGTDQ')\n"
            "       END-EXEC\n"
        )
        ir = _make_ir(source)
        plugin.enrich_ir(ir, {}, "TEST3")
        cics_ir = _get_cics_ir(ir)

        assert len(cics_ir["commands"]) == 3
        # Deduplication: MYTSQ appears twice but only once in queues_accessed
        assert cics_ir["queues_accessed"] == ["MYTSQ", "LOGTDQ"]

        # READQ TS should have NEXT flag
        readq_cmd = cics_ir["commands"][1]
        readq_params = _params_dict(readq_cmd)
        assert "NEXT" in readq_params
        assert readq_params["NEXT"]["value"] == "true"
        assert readq_params["NEXT"]["is_expression"] is False


class TestDeleteqTs:
    def test_deleteq_ts_minimal(self):
        plugin = CicsDialectPlugin()
        source = (
            "       EXEC CICS DELETEQ TS\n"
            "           QUEUE('TEMPQ')\n"
            "       END-EXEC\n"
        )
        ir = _make_ir(source)
        plugin.enrich_ir(ir, {}, "TEST4")
        cics_ir = _get_cics_ir(ir)
        cmd = cics_ir["commands"][0]

        assert cmd["command_type"] == "DELETEQ_TS"
        assert cmd["resource_type"] == "QUEUE_TS"
        assert cmd["resource_name"] == "TEMPQ"


class TestAllSixCommandTypes:
    def test_all_six_types_detected(self):
        plugin = CicsDialectPlugin()
        source = (
            "       EXEC CICS WRITEQ TS QUEUE('Q1') FROM(WS-D) END-EXEC\n"
            "       EXEC CICS READQ TS QUEUE('Q2') INTO(WS-D) END-EXEC\n"
            "       EXEC CICS DELETEQ TS QUEUE('Q3') END-EXEC\n"
            "       EXEC CICS WRITEQ TD QUEUE('Q4') FROM(WS-D) END-EXEC\n"
            "       EXEC CICS READQ TD QUEUE('Q5') INTO(WS-D) END-EXEC\n"
            "       EXEC CICS DELETEQ TD QUEUE('Q6') END-EXEC\n"
        )
        ir = _make_ir(source)
        plugin.enrich_ir(ir, {}, "TEST5")
        cics_ir = _get_cics_ir(ir)

        assert len(cics_ir["commands"]) == 6
        types = [c["command_type"] for c in cics_ir["commands"]]
        assert types == [
            "WRITEQ_TS", "READQ_TS", "DELETEQ_TS",
            "WRITEQ_TD", "READQ_TD", "DELETEQ_TD",
        ]
        res_types = [c["resource_type"] for c in cics_ir["commands"]]
        assert res_types == [
            "QUEUE_TS", "QUEUE_TS", "QUEUE_TS",
            "QUEUE_TD", "QUEUE_TD", "QUEUE_TD",
        ]
        assert cics_ir["queues_accessed"] == ["Q1", "Q2", "Q3", "Q4", "Q5", "Q6"]


class TestItemAndNumitems:
    def test_item_and_numitems_extraction(self):
        plugin = CicsDialectPlugin()
        source = (
            "       EXEC CICS WRITEQ TS\n"
            "           QUEUE('TSQ1')\n"
            "           FROM(WS-DATA)\n"
            "           ITEM(WS-ITEM-NUM)\n"
            "           NUMITEMS(WS-COUNT)\n"
            "       END-EXEC\n"
        )
        ir = _make_ir(source)
        plugin.enrich_ir(ir, {}, "TEST6")
        cics_ir = _get_cics_ir(ir)
        params = _params_dict(cics_ir["commands"][0])

        assert params["ITEM"]["value"] == "WS-ITEM-NUM"
        assert params["ITEM"]["is_expression"] is True
        assert params["NUMITEMS"]["value"] == "WS-COUNT"
        assert params["NUMITEMS"]["is_expression"] is True


class TestNoQueueCommands:
    def test_no_queue_commands_still_enriches_metadata(self):
        plugin = CicsDialectPlugin()
        source = "       EXEC CICS SEND MAP('MYMAP') END-EXEC\n"
        ir = _make_ir(source)
        plugin.enrich_ir(ir, {"cics_commands_count": 1}, "TEST7")
        meta = ir["metadata"]
        assert meta["uses_cics"] is True
        cics_ir = meta["dialects"]["cics"]["cics_ir"]
        assert cics_ir["commands"] == []
        assert cics_ir["queues_accessed"] == []


class TestEmptyParsedData:
    def test_empty_parsed_data_uses_raw_source(self):
        """enrich_ir should work even when parsed_data is empty dict."""
        plugin = CicsDialectPlugin()
        source = (
            "       EXEC CICS WRITEQ TS\n"
            "           QUEUE('Q1')\n"
            "           FROM(WS-D)\n"
            "       END-EXEC\n"
        )
        ir = _make_ir(source)
        plugin.enrich_ir(ir, {}, "TEST8")
        cics_ir = _get_cics_ir(ir)
        assert len(cics_ir["commands"]) == 1
        assert cics_ir["queues_accessed"] == ["Q1"]


class TestRespResp2Ordering:
    def test_resp_and_resp2_both_extracted(self):
        """RESP2 must not be swallowed by RESP regex match."""
        plugin = CicsDialectPlugin()
        source = (
            "       EXEC CICS WRITEQ TS\n"
            "           QUEUE('Q1')\n"
            "           FROM(WS-D)\n"
            "           RESP(WS-RESP)\n"
            "           RESP2(WS-RESP2)\n"
            "       END-EXEC\n"
        )
        ir = _make_ir(source)
        plugin.enrich_ir(ir, {}, "TEST-RESP")
        cics_ir = _get_cics_ir(ir)
        cmd = cics_ir["commands"][0]
        params = _params_dict(cmd)

        assert cmd["resp_field"] == "WS-RESP"
        assert cmd["resp2_field"] == "WS-RESP2"
        assert "RESP" in params
        assert "RESP2" in params
        assert params["RESP"]["value"] == "WS-RESP"
        assert params["RESP2"]["value"] == "WS-RESP2"
