"""Quick verification of tasks 4.3, 4.4, 4.5."""
import sys
sys.path.insert(0, ".")
from core.cics_code_generator import CicsCodeGenerator

gen = CicsCodeGenerator()
exc = gen.generate_cics_exception_classes()

# Check all expected keys exist
expected = [
    "CicsOperationException.java", "CicsFileNotFoundException.java",
    "CicsProgramException.java", "CicsTerminalException.java",
    "CicsTransactionException.java", "CicsQueueException.java",
    "QueueDataSerializer.java", "CicsResponseCodes.java",
]
for k in expected:
    assert k in exc, f"Missing: {k}"
print("All expected keys present")

# Verify CicsQueueException content
qe = exc["CicsQueueException.java"]
assert "extends CicsOperationException" in qe
assert "private final String responseCode" in qe
assert "getResponseCode()" in qe
assert "CicsQueueException(String message, String responseCode)" in qe
print("CicsQueueException: OK")

# Verify QueueDataSerializer content
qds = exc["QueueDataSerializer.java"]
assert "StandardCharsets.UTF_8" in qds
assert "static byte[] toBytes(String s)" in qds
assert "static String fromBytes(byte[] data)" in qds
assert "Serializable" not in qds
print("QueueDataSerializer: OK")

# Verify CicsResponseCodes content
rc = exc["CicsResponseCodes.java"]
assert 'QIDERR = "44"' in rc
assert 'ITEMERR = "26"' in rc
assert 'NORMAL = "00"' in rc
assert 'NOTFND = "01"' in rc
assert 'NOSPACE = "18"' in rc
assert 'NOTOPEN = "19"' in rc
assert "e instanceof CicsQueueException" in rc
# Ensure CicsQueueException instanceof branch is BEFORE the generic IOERR fallback
assert "e instanceof CicsQueueException" in rc
idx_queue_branch = rc.index("e instanceof CicsQueueException")
idx_ioerr_fallback = rc.rindex("return IOERR")  # last occurrence = generic fallback
assert idx_queue_branch < idx_ioerr_fallback, "CicsQueueException branch must come before IOERR fallback"
print("CicsResponseCodes: OK - all constants present, CicsQueueException branch before IOERR fallback")

print("\nAll verifications passed!")
