"""Validate strengthened BlueprintEntity with auto-coercing validators."""
import sys
sys.path.insert(0, 'backend_engine_cbl_java')
from core.blueprint_models import (
    BlueprintField, BooleanMethod, BlueprintEntity,
    normalize_field_list, normalize_entity, normalize_blueprint_entities
)

# ── Test 1: BlueprintEntity auto-coerces string fields on construction ──
entity = BlueprintEntity(
    name="TestEntity",
    fields=["WS-FLAG", {"name": "wsMode", "type": "int"}, None],
    boolean_methods=["isActive", {"name": "isValid"}, None],
)
print(f"Test 1 - fields type: {type(entity.fields[0])}")
assert len(entity.fields) == 2, f"Expected 2 fields, got {len(entity.fields)}"
assert isinstance(entity.fields[0], BlueprintField), f"Expected BlueprintField, got {type(entity.fields[0])}"
assert entity.fields[0].name == "WS-FLAG"
assert entity.fields[0].type == "String"
assert entity.fields[1].name == "wsMode"
assert entity.fields[1].type == "int"
assert len(entity.boolean_methods) == 2
assert isinstance(entity.boolean_methods[0], BooleanMethod)
assert entity.boolean_methods[0].name == "isActive"
print("  PASS: Auto-coercion on construction works")

# ── Test 2: Extra fields still tolerated ──
field = BlueprintField(name="test", custom_key="custom_value")
assert field.name == "test"
print("  PASS: Extra fields tolerated")

# ── Test 3: Missing name gets default ──
entity2 = BlueprintEntity(fields=[{"type": "int"}])
assert entity2.fields[0].name == "unnamed_field"
print("  PASS: Missing name gets default")

# ── Test 4: Empty/None inputs ──
entity3 = BlueprintEntity(fields=None, boolean_methods=None)
assert entity3.fields == []
assert entity3.boolean_methods == []
print("  PASS: None inputs handled")

# ── Test 5: normalize_* functions still work (backward compat) ──
raw = {"name": "E1", "fields": ["f1", {"name": "f2"}], "boolean_methods": ["m1"]}
normalize_entity(raw)
assert all(isinstance(f, dict) for f in raw["fields"])
assert all(isinstance(m, dict) for m in raw["boolean_methods"])
print("  PASS: normalize_entity backward compat")

# ── Test 6: normalize_blueprint_entities still works ──
bp = {"entities": [
    {"name": "E1", "fields": ["f1"]},
    {"name": "E2", "fields": [{"name": "f2"}]},
]}
normalize_blueprint_entities(bp)
for e in bp["entities"]:
    assert all(isinstance(f, dict) for f in e["fields"])
print("  PASS: normalize_blueprint_entities backward compat")

# ── Test 7: BlueprintField.model_dump() / .dict() produces dict ──
f = BlueprintField(name="amount", type="BigDecimal", pic="S9(7)V99")
try:
    d = f.model_dump(exclude_none=True)
except AttributeError:
    d = f.dict(exclude_none=True)
assert isinstance(d, dict)
assert d["name"] == "amount"
print("  PASS: model_dump produces dict")

# ── Test 8: BlueprintEntity with dict fields can be serialized ──
try:
    serialized = entity.model_dump()
except AttributeError:
    serialized = entity.dict()
assert isinstance(serialized, dict)
assert isinstance(serialized["fields"], list)
assert isinstance(serialized["fields"][0], dict)
print("  PASS: Entity serialization works")

print("\nAll 8 tests passed!")
