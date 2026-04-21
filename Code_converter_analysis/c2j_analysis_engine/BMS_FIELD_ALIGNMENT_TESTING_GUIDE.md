# BMS Field Alignment - Testing Guide

## Overview

This guide explains how to test the BMS field alignment solution that resolves BMS screen field names to program commarea field names.

---

## What Was Implemented

### New Files Created

1. **`backend_engine_cbl_java/services/bms_program_linker.py`**
   - Extracts BMS-to-program linkage from CICS commands in IRs
   - Identifies which programs use which BMS maps
   - Extracts commarea field names from SEND/RECEIVE MAP commands

2. **`backend_engine_cbl_java/services/bms_field_resolver.py`**
   - Resolves BMS field names to commarea field names
   - Uses position, name similarity, and data type matching
   - Generates confidence scores for each match

3. **`BMS_FIELD_ALIGNMENT_SOLUTION.md`**
   - Complete solution architecture and implementation plan

### Modified Files

1. **`backend_engine_cbl_java/services/bms_parser.py`**
   - Added `parse_bms_files_enhanced()` function
   - Supports field name resolution when linkage data is provided
   - Maintains backward compatibility with existing code

2. **`backend_engine_cbl_java/modules/batch/services/batch_orchestrator.py`**
   - Updated `_stage5b_unified_artifact_extraction()` to accept IR files
   - Integrated BMS linkage extraction and field resolution
   - Generates `bms_program_linkage.json` for debugging

---

## Testing Steps

### Step 1: Run Analysis on CICS Project

```bash
cd backend_engine_cbl_java

# Start the API server
python api/main.py
```

In another terminal:

```bash
# Upload a CICS project with BMS files (e.g., INQONLN)
curl -X POST http://localhost:8000/api/v1/cobol/analyze \
  -F "project_name=test_bms_alignment" \
  -F "source_dir=/path/to/cobol/project"
```

### Step 2: Check Generated Artifacts

After analysis completes, check these files:

#### 2.1 BMS-Program Linkage
```bash
cat output/test_bms_alignment/analysis/unified/bms_program_linkage.json
```

**Expected Output**:
```json
{
  "INQSET": {
    "MENMAP": {
      "programs": ["INQONLN"],
      "commarea_fields": ["INQCOM-AREA"],
      "operations": [
        {
          "program": "INQONLN",
          "operation": "SEND",
          "from_field": "INQCOM-AREA",
          "line_number": 150
        }
      ]
    }
  }
}
```

#### 2.2 Enhanced BMS Maps
```bash
cat output/test_bms_alignment/analysis/unified/bms_maps.json
```

**Expected Output** (BEFORE fix):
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

**Expected Output** (AFTER fix):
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
          "pic": "X(4)",
          "level": 5,
          "java_name": "inqcomFunction",
          "match_confidence": 0.85,
          "match_method": "position"
        },
        {
          "name": "INQCOM-ERROR-MSG",
          "bms_symbol": "ERRMSG",
          "pic": "X(80)",
          "level": 5,
          "java_name": "inqcomErrorMsg",
          "match_confidence": 0.78,
          "match_method": "name_similarity"
        }
      ],
      "commarea": "INQCOM-AREA",
      "programs": ["INQONLN"]
    }]
  }]
}
```

### Step 3: Verify with Conversion Engine

If you have access to the conversion engine:

```bash
cd backend_conversion_engine

# Run field alignment check
python scripts/check_bms_ir_field_alignment.py \
  /path/to/output/test_bms_alignment/analysis \
  INQONLN
```

**Expected Output** (BEFORE fix):
```
Checking BMS-IR field alignment for program: INQONLN

Map: MENMAP
  BMS fields (Java names): option, errmsg
  IR fields (Java names): inqcomFunction, inqcomErrorMsg, inqcomAccountNo, ...
  In common with IR: (none) ✗
```

**Expected Output** (AFTER fix):
```
Checking BMS-IR field alignment for program: INQONLN

Map: MENMAP
  BMS fields (Java names): inqcomFunction, inqcomErrorMsg
  IR fields (Java names): inqcomFunction, inqcomErrorMsg, inqcomAccountNo, ...
  In common with IR: inqcomFunction, inqcomErrorMsg ✓
```

### Step 4: Check Generated REST Controller

If conversion engine generates Java code:

```bash
cat backend_conversion_engine/output/INQONLN/InqonlnController.java
```

**Look for** (AFTER fix):
```java
// Request mapping - should use commarea field names
ctx.setInqcomFunction(dto.getInqcomFunction());  // ✓ Correct
ctx.setInqcomErrorMsg(dto.getInqcomErrorMsg());  // ✓ Correct

// Response mapping
response.setInqcomFunction(result.getInqcomFunction());  // ✓ Correct
response.setInqcomErrorMsg(result.getInqcomErrorMsg());  // ✓ Correct
```

**NOT** (BEFORE fix):
```java
ctx.setOption(dto.getOption());  // ✗ Wrong - no such setter
ctx.setErrmsg(dto.getErrmsg());  // ✗ Wrong - no such setter
```

---

## Debugging

### Enable Debug Logging

Edit `backend_engine_cbl_java/services/bms_field_resolver.py`:

```python
# Change logger level
logger.setLevel(logging.DEBUG)
```

This will show detailed field matching:
```
[DEBUG] Resolving 2 BMS fields to 5 commarea fields for INQSET.MENMAP
[DEBUG]   OPTION → INQCOM-FUNCTION (confidence: 0.85)
[DEBUG]   ERRMSG → INQCOM-ERROR-MSG (confidence: 0.78)
```

### Check Confidence Scores

Low confidence scores (< 0.5) indicate uncertain matches:

```json
{
  "name": "INQCOM-FUNCTION",
  "bms_symbol": "OPTION",
  "match_confidence": 0.35,  // ⚠️ Low confidence
  "match_method": "combined"
}
```

**Actions**:
1. Review field positions in BMS and commarea
2. Check if field names have common substrings
3. Verify data types match (X vs 9)
4. Consider manual mapping for this field

### Manual Override

If automatic resolution fails, create manual mapping:

```json
// output/project/analysis/unified/bms_field_overrides.json
{
  "INQSET": {
    "MENMAP": {
      "OPTION": "INQCOM-FUNCTION",
      "ERRMSG": "INQCOM-ERROR-MSG"
    }
  }
}
```

---

## Common Issues

### Issue 1: No Linkage Data Generated

**Symptom**: `bms_program_linkage.json` is empty or missing

**Causes**:
- No CICS programs in project
- CICS commands not extracted (check `cics_ir` in program IR)
- BMS maps not referenced in SEND/RECEIVE MAP commands

**Solution**:
1. Check if program has CICS commands:
   ```bash
   cat output/project/analysis/batch_INQONLN/ir/IR.json | grep -A 10 "cics_ir"
   ```
2. Verify CICS processor is enabled in IR conversion

### Issue 2: All Fields Show "no_match"

**Symptom**: All BMS fields keep their original names

**Causes**:
- Commarea not found in IR
- Field positions don't align
- Data types mismatch

**Solution**:
1. Check commarea structure in IR:
   ```bash
   cat output/project/analysis/batch_INQONLN/ir/IR.json | grep -A 20 "INQCOM-AREA"
   ```
2. Verify field count matches between BMS and commarea
3. Check field order and data types

### Issue 3: Wrong Field Mappings

**Symptom**: BMS fields mapped to incorrect commarea fields

**Causes**:
- Field order differs between BMS and commarea
- Name similarity creates false matches
- Position-based matching fails

**Solution**:
1. Review match confidence scores
2. Adjust confidence weights in `_find_matching_commarea_field()`
3. Create manual override mapping

---

## Success Criteria

✅ **BMS linkage extracted**: `bms_program_linkage.json` contains map-to-program mappings

✅ **Fields resolved**: BMS fields use commarea names (e.g., `INQCOM-FUNCTION` not `OPTION`)

✅ **High confidence**: Most fields have confidence > 0.5

✅ **Conversion engine alignment**: Field overlap check shows common fields

✅ **Generated code correct**: REST controller uses matching field names

---

## Next Steps

1. Test with multiple CICS programs (not just INQONLN)
2. Handle edge cases:
   - Multiple programs using same BMS map
   - BMS maps with no commarea (direct field I/O)
   - Nested commarea structures
3. Add support for BMS copybooks (if used)
4. Generate field mapping report for documentation

---

## Contact

For issues or questions:
- Check logs in `output/project/batch_conversion_error.txt`
- Review `BMS_FIELD_ALIGNMENT_SOLUTION.md` for architecture details
- Consult conversion engine team for REST DTO generation issues
