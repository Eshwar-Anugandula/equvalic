"""Quick verification script for tasks 4.3, 4.4, 4.5."""
from core.cics_code_generator import CicsCodeGenerator

gen = CicsCodeGenerator()
exceptions = gen.generate_cics_exception_classes()

# Task 4.3: CicsQueueException
assert "CicsQueueException.java" in exceptions, "Missing CicsQueueException.java"
qe = exceptions["CicsQueueException.java"]
assert "extends CicsOperationException" in qe, "Missing extends"
assert "private final String responseCode" in qe, "Missing responseCode field"
assert "CicsQueueException(String message, String responseCode)" in qe, "Missing constructor"
assert "getResponseCode()" in qe, "Missing getter"
print("Task 4.3 CicsQueueException: PASS")

# Task 4.4: QueueDataSerializer
assert "QueueDataSerializer.java" in exceptions, "Missing QueueDataSerializer.java"
qds = exceptions["QueueDataSerializer.java"]
assert "StandardCharsets.UTF_8" in qds, "Missing UTF_8"
assert "static byte[] toBytes(String s)" in qds, "Missing toBytes"
assert "static String fromBytes(byte[] data)" in qds, "Missing fromBytes"
assert "import java.nio.charset.StandardCharsets" in qds, "Missing import"
print("Task 4.4 QueueDataSerializer: PASS")

# Task 4.5: CicsResponseCodes
assert "CicsResponseCodes.java" in exceptions, "Missing CicsResponseCodes.java"
rc = exceptions["CicsResponseCodes.java"]
# Existing constants preserved
for name, val in [("NORMAL", "00"), ("NOTFND", "01"), ("DUPKEY", "02"),
                  ("INVREQ", "16"), ("IOERR", "17"), ("NOSPACE", "18"), ("NOTOPEN", "19")]:
    assert f'{name} = "{val}"' in rc, f"Missing existing constant {name}"
# New constants added
assert 'QIDERR = "44"' in rc, "Missing QIDERR"
assert 'ITEMERR = "26"' in rc, "Missing ITEMERR"
# CicsQueueException branch before generic fallback
assert "e instanceof CicsQueueException" in rc, "Missing CicsQueueException branch"
assert "((CicsQueueException) e).getResponseCode()" in rc, "Missing getResponseCode call"
# Verify ordering: CicsQueueException branch comes before generic else { return IOERR }
qi_pos = rc.index("e instanceof CicsQueueException")
# Find the generic fallback (the "else { return IOERR" that is NOT inside an else-if)
generic_fallback = "} else {\n            return IOERR"
fallback_pos = rc.index(generic_fallback)
assert qi_pos < fallback_pos, "CicsQueueException branch must come before generic IOERR fallback"
print("Task 4.5 CicsResponseCodes: PASS")

print()
print("All 3 tasks verified successfully!")
