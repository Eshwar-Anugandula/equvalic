"""Patch script to add type resolution fields to IRField dataclass."""
import re

with open('ir_schema/models.py', 'r') as f:
    content = f.read()

# Find the IRField class's metadata field followed by the IRFieldGroup class
# We need to insert new fields after the metadata field in IRField
old_marker = "    metadata: Dict[str, Any] = field(default_factory=dict)\n\n\n@dataclass\nclass IRFieldGroup:"

new_fields = """    metadata: Dict[str, Any] = field(default_factory=dict)

    # === Type Resolution (Req 1) ===
    java_type: str = ""                              # Resolved Java type name
    java_precision: Optional[int] = None             # BigDecimal total digits
    java_scale: Optional[int] = None                 # BigDecimal decimal digits
    rounding_mode: Optional[str] = None              # Java RoundingMode enum name
    resolution_source: str = ""                      # How type was resolved
    resolution_confidence: float = 0.0               # 0.0-1.0 confidence

    # === REDEFINES Overlay (Req 2) ===
    redefines_target: Optional[str] = None           # Name of redefined field
    redefines_interpretations: List[dict] = field(default_factory=list)

    # === OCCURS Array (Req 3) ===
    occurs_max: Optional[int] = None                 # Max array size
    occurs_depending_on: Optional[str] = None        # Controlling field name


@dataclass
class IRFieldGroup:"""

count = content.count(old_marker)
print(f"Found {count} occurrence(s) of the marker")

if count == 1:
    content = content.replace(old_marker, new_fields)
    with open('ir_schema/models.py', 'w') as f:
        f.write(content)
    print("Successfully patched IRField with 10 new fields")
else:
    print(f"ERROR: Expected 1 occurrence, found {count}")
    # Debug: show what's around line 77
    lines = content.split('\n')
    for i in range(75, min(85, len(lines))):
        print(f"  {i+1}: {lines[i]}")
