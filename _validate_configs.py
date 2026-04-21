"""Quick validation script for Task 1 config files."""
import yaml
from pathlib import Path

base = Path("code-converter-cobol-java/backend_conversion_engine/config")

# 1. framework_contract.yaml
with open(base / "framework_contract.yaml") as f:
    fc = yaml.safe_load(f)
methods = fc["framework_ctx_methods"]
print(f"framework_contract.yaml: {len(methods)} methods -> {methods}")
assert len(methods) == 10, f"Expected 10, got {len(methods)}"
expected = [
    "getSqlCode", "setSqlCode", "getCurrentDate", "setCurrentDate",
    "getCurrentTime", "setCurrentTime", "getSqlerrmc", "setSqlerrmc",
    "getReturnCode", "setReturnCode",
]
assert methods == expected, f"Mismatch: {methods}"
print("  PASS")

# 2. stdlib_method_contract.yaml
with open(base / "stdlib_method_contract.yaml") as f:
    sc = yaml.safe_load(f)
print(f"stdlib_method_contract.yaml: {sorted(sc.keys())}")
for k, v in sc.items():
    print(f"  {k}: {len(v)} methods")
assert set(sc.keys()) == {"Optional", "List", "Set", "Map", "Stream"}
assert len(sc["Optional"]) == 12
assert len(sc["List"]) == 15
assert len(sc["Set"]) == 8
assert len(sc["Map"]) == 12
assert len(sc["Stream"]) == 16
print("  PASS")

# 3. generation_config.yaml
with open(base / "generation_config.yaml") as f:
    gc = yaml.safe_load(f)
sr = gc["generation"]["symbol_resolution"]
print(f"generation_config.yaml symbol_resolution: {sr}")
assert sr["enabled"] is True
assert sr["severity"] == "warn"
# Verify existing sections not broken
assert gc["generation"]["generate_tests"] is True
assert gc["generation"]["use_lombok"] is True
assert gc["generation"]["gate_b8"]["enabled"] is True
assert gc["generation"]["compilation"]["enabled"] is True
assert gc["generation"]["gate_d"]["enabled"] is True
print("  PASS (existing config intact)")

print("\nAll validations passed!")
