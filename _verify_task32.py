"""Verify task 3.2: IRErrorHandler, IRSqlContext, IRCicsContext dataclasses."""
import sys
sys.path.insert(0, "ir-schema")

from ir_schema.models import (
    IRErrorHandler, IRSqlContext, IRCicsContext,
    IRStatement, IRStatementType,
)

# Verify EXEC_SQL/EXEC_CICS in IRStatementType
assert hasattr(IRStatementType, "EXEC_SQL"), "Missing EXEC_SQL"
assert hasattr(IRStatementType, "EXEC_CICS"), "Missing EXEC_CICS"
print("EXEC_SQL/EXEC_CICS enum members: OK")

# --- IRErrorHandler ---
eh = IRErrorHandler(handler_type="AT_END")
assert eh.handler_type == "AT_END"
assert eh.body == []
d = eh.to_dict()
assert d == {"handler_type": "AT_END", "body": []}
eh2 = IRErrorHandler.from_dict(d)
assert eh2.handler_type == "AT_END"
assert eh2.body == []

# With body
stmt = IRStatement(stmt_type=IRStatementType.DISPLAY, metadata={"text": "hello"})
eh3 = IRErrorHandler(handler_type="INVALID_KEY", body=[stmt])
d3 = eh3.to_dict()
assert d3["handler_type"] == "INVALID_KEY"
assert d3["body"] == [{"text": "hello"}]
print("IRErrorHandler: OK")

# --- IRSqlContext ---
sc = IRSqlContext()
assert sc.whenever_not_found is None
assert sc.whenever_sqlerror is None
assert sc.whenever_sqlwarning is None
assert sc.host_variables == []
assert sc.cursor_name is None
d = sc.to_dict()
sc2 = IRSqlContext.from_dict(d)
assert sc2.whenever_not_found is None

sc3 = IRSqlContext(
    whenever_not_found="CONTINUE",
    whenever_sqlerror="GOTO ERR-PARA",
    host_variables=[":WS-ID", ":WS-NAME"],
    cursor_name="CSR1",
)
d3 = sc3.to_dict()
assert d3["whenever_not_found"] == "CONTINUE"
assert d3["whenever_sqlerror"] == "GOTO ERR-PARA"
assert d3["whenever_sqlwarning"] is None
assert d3["host_variables"] == [":WS-ID", ":WS-NAME"]
assert d3["cursor_name"] == "CSR1"
sc4 = IRSqlContext.from_dict(d3)
assert sc4.whenever_not_found == "CONTINUE"
assert sc4.whenever_sqlerror == "GOTO ERR-PARA"
assert sc4.host_variables == [":WS-ID", ":WS-NAME"]
assert sc4.cursor_name == "CSR1"
print("IRSqlContext: OK")

# --- IRCicsContext ---
cc = IRCicsContext()
assert cc.resp_field is None
assert cc.resp2_field is None
assert cc.command is None
assert cc.resp_checks == []
d = cc.to_dict()
cc2 = IRCicsContext.from_dict(d)
assert cc2.resp_field is None

cc3 = IRCicsContext(
    resp_field="WS-RESP",
    resp2_field="WS-RESP2",
    command="READ",
    resp_checks=[{"resp": 13, "action": "GOTO NOT-FOUND"}],
)
d3 = cc3.to_dict()
assert d3["resp_field"] == "WS-RESP"
assert d3["resp2_field"] == "WS-RESP2"
assert d3["command"] == "READ"
assert len(d3["resp_checks"]) == 1
assert d3["resp_checks"][0]["resp"] == 13
cc4 = IRCicsContext.from_dict(d3)
assert cc4.resp_field == "WS-RESP"
assert cc4.resp2_field == "WS-RESP2"
assert cc4.command == "READ"
assert cc4.resp_checks[0]["resp"] == 13
print("IRCicsContext: OK")

# --- Round-trip tests ---
# IRSqlContext round-trip with all fields
sc_full = IRSqlContext(
    whenever_not_found="CONTINUE",
    whenever_sqlerror="GOTO ERR",
    whenever_sqlwarning="CONTINUE",
    host_variables=[":H1", ":H2"],
    cursor_name="C1",
)
d_full = sc_full.to_dict()
sc_rt = IRSqlContext.from_dict(d_full)
assert sc_rt.to_dict() == d_full
print("IRSqlContext round-trip: OK")

# IRCicsContext round-trip
cc_full = IRCicsContext(
    resp_field="R1",
    resp2_field="R2",
    command="SEND",
    resp_checks=[{"resp": 16, "action": "HANDLE"}],
)
d_full = cc_full.to_dict()
cc_rt = IRCicsContext.from_dict(d_full)
assert cc_rt.to_dict() == d_full
print("IRCicsContext round-trip: OK")

# IRErrorHandler from_dict with missing fields
eh_empty = IRErrorHandler.from_dict({})
assert eh_empty.handler_type == "UNKNOWN"
assert eh_empty.body == []
print("IRErrorHandler from_dict defaults: OK")

# IRSqlContext from_dict with missing fields
sc_empty = IRSqlContext.from_dict({})
assert sc_empty.whenever_not_found is None
assert sc_empty.host_variables == []
print("IRSqlContext from_dict defaults: OK")

# IRCicsContext from_dict with missing fields
cc_empty = IRCicsContext.from_dict({})
assert cc_empty.resp_field is None
assert cc_empty.resp_checks == []
print("IRCicsContext from_dict defaults: OK")

print("\nAll task 3.2 verifications passed!")
