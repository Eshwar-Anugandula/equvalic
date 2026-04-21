# BMS Field Alignment Solution

## Problem Summary

The conversion engine generates REST DTOs from BMS maps and program context from IR, but they use different field names:
- **BMS**: Screen names (OPTION, ERRMSG, ACCTIN)
- **IR**: Copybook/commarea names (INQCOM-FUNCTION, INQCOM-ERROR-MSG, INQCOM-ACCOUNT-NO)

Result: Zero overlap → No data flow between REST layer and backend service.

---

## Root Cause Analysis

### Current BMS Parser Behavior
`backend_engine_cbl_java/services/bms_parser.py` extracts:
- Raw DFHMDF field names from BMS source
- No resolution to program/commarea fields
- No linkage to CICS programs

### What's Missing
1. **BMS → Program Linkage**: Which program uses which BMS map?
2. **Field Name Resolution**: Which BMS field maps to which commarea field?
3. **Commarea Structure**: What's the layout of the communication area?

---

## Solution Strategy (Option A - Recommended)

**Emit BMS fields using program/commarea names** so conversion engine sees same Java names in both BMS and IR.

### Implementation Approach

#### Phase 1: Extract BMS-to-Program Linkage
**Goal**: Identify which programs use which BMS maps

**Data Source**: CICS commands in program IR
```cobol
EXEC CICS SEND MAP('MENMAP') MAPSET('INQSET') FROM(INQCOM-AREA) END-EXEC
EXEC CICS RECEIVE MAP('MENMAP') MAPSET('INQSET') INTO(INQCOM-AREA) END-EXEC
```

**Implementation**:
- Read all program IRs
- Extract CICS terminal I/O operations (already captured in `cics_ir.terminal_io`)
- Build mapping: `{mapset: {map: {programs: [...], commarea_fields: [...]}}}`

#### Phase 2: Resolve BMS Field → Commarea Field Mapping
**Goal**: Map each BMS field to its corresponding commarea field

**Strategy**: Use BMS copybook or positional analysis
- **Option 2a**: If BMS uses copybook (e.g., `COPY INQCOM-AREA`), parse copybook
- **Option 2b**: If no copybook, use field position/length matching
- **Option 2c**: Use naming conventions (OPTION → INQCOM-FUNCTION based on context)

**Heuristics**:
1. Check if BMS source references a copybook
2. Match field positions and lengths between BMS and commarea
3. Use semantic analysis (field purpose, data type)

#### Phase 3: Update BMS Parser Output
**Goal**: Emit program field names in `bms_maps.json`

**Current Output**:
```json
{
  "mapsets": [{
    "mapset": "INQSET",
    "maps": [{
      "name": "MENMAP",
      "fields": ["OPTION", "ERRMSG"]
    }]
  }]
}
```

**New Output** (Option A):
```json
{
  "mapsets": [{
    "mapset": "INQSET",
    "maps": [{
      "name": "MENMAP",
      "fields": [
        {
          "name": "INQCOM-FUNCTION",
          "bms_symbol": "OPTION",
          "length": 4,
          "position": {"line": 1, "column": 10}
        },
        {
          "name": "INQCOM-ERROR-MSG",
          "bms_symbol": "ERRMSG",
          "length": 80,
          "position": {"line": 2, "column": 1}
        }
      ],
      "commarea": "INQCOM-AREA",
      "programs": ["INQONLN"]
    }]
  }]
}
```

---

## Implementation Plan

### Step 1: Create BMS-Program Linkage Extractor
**File**: `backend_engine_cbl_java/services/bms_program_linker.py`

**Function**: `extract_bms_program_linkage(ir_files: List[Path]) -> Dict[str, Any]`

**Output**:
```json
{
  "INQSET": {
    "MENMAP": {
      "programs": ["INQONLN"],
      "commarea_fields": ["INQCOM-AREA"],
      "operations": [
        {"program": "INQONLN", "operation": "SEND", "from_field": "INQCOM-AREA"},
        {"program": "INQONLN", "operation": "RECEIVE", "into_field": "INQCOM-AREA"}
      ]
    }
  }
}
```

### Step 2: Create Field Resolver
**File**: `backend_engine_cbl_java/services/bms_field_resolver.py`

**Function**: `resolve_bms_fields(bms_data, program_linkage, ir_files) -> Dict[str, Any]`

**Logic**:
1. For each BMS map, get linked programs
2. For each program, load IR and find commarea structure
3. Match BMS fields to commarea fields by:
   - Position and length
   - Field order
   - Data type (X vs 9)
4. Return mapping: `{bms_field: commarea_field}`

### Step 3: Update BMS Parser
**File**: `backend_engine_cbl_java/services/bms_parser.py`

**Changes**:
1. Add `resolve_field_names` parameter to `parse_bms_files()`
2. If enabled, call field resolver
3. Emit enriched field objects instead of strings
4. Maintain backward compatibility (can still emit strings)

### Step 4: Integrate into Batch Orchestrator
**File**: `backend_engine_cbl_java/modules/batch/services/batch_orchestrator.py`

**Changes in Stage 5b**:
```python
# After IR generation (Stage 2), before BMS parsing (Stage 5b)
from services.bms_program_linker import extract_bms_program_linkage
from services.bms_field_resolver import resolve_bms_fields

# Extract BMS-program linkage
linkage = extract_bms_program_linkage(analysis_result['irs'].values())

# Parse BMS with field resolution
from services.bms_parser import parse_bms_files_enhanced
r = parse_bms_files_enhanced(
    bms_list, 
    unified_dir / "bms_maps.json",
    program_linkage=linkage,
    ir_files=analysis_result['irs']
)
```

---

## Validation

### Test with Conversion Engine
```bash
# After implementing changes, re-run analysis
python backend_engine_cbl_java/api/main.py

# Run conversion engine alignment check
cd backend_conversion_engine
python scripts/check_bms_ir_field_alignment.py /path/to/artifacts INQONLN
```

**Expected Output**:
```
Map: MENMAP
  BMS fields: inqcomFunction, inqcomErrorMsg
  IR fields: inqcomFunction, inqcomErrorMsg, inqcomAccountNo, ...
  In common with IR: inqcomFunction, inqcomErrorMsg ✓
```

### Verify Generated Code
Check REST controller for correct mapping:
```java
// Should see:
ctx.setInqcomFunction(dto.getInqcomFunction());  // ✓ Correct
response.setInqcomErrorMsg(result.getInqcomErrorMsg());  // ✓ Correct

// NOT:
ctx.setOption(dto.getOption());  // ✗ Wrong (old behavior)
```

---

## Fallback Strategy

If automatic resolution fails:
1. **Manual Mapping File**: Create `bms_field_mappings.json` with explicit mappings
2. **Partial Resolution**: Emit both BMS and program names, let conversion engine choose
3. **Documentation**: Generate report of unresolved fields for manual review

---

## Timeline Estimate

- **Step 1** (BMS-Program Linker): 2-3 hours
- **Step 2** (Field Resolver): 4-5 hours (complex logic)
- **Step 3** (Update Parser): 1-2 hours
- **Step 4** (Integration): 1 hour
- **Testing & Validation**: 2-3 hours

**Total**: 10-14 hours (1.5-2 days)

---

## Next Steps

1. Review this solution with team
2. Implement Step 1 (BMS-Program Linker) first
3. Test linkage extraction with INQONLN
4. Proceed to Step 2 (Field Resolver) once linkage is validated
5. Integrate and test end-to-end

---

## Questions to Resolve

1. **BMS Copybook Usage**: Do BMS files reference copybooks for field definitions?
2. **Naming Conventions**: Are there consistent patterns (e.g., OPTION always maps to *-FUNCTION)?
3. **Multiple Programs**: Can one BMS map be used by multiple programs with different commareas?
4. **Field Ordering**: Is BMS field order guaranteed to match commarea field order?
