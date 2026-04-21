# BMS Field Alignment - Status Report

**Date**: February 25, 2026  
**Output Directory**: `/Users/raghav/Downloads/code_wiki_artifacts_73232fb6-745c-40b2-9b40-7a99cb6e449c`

---

## Current Status: ✅ PARTIAL SUCCESS

### What's Working

✅ **BMS-Program Linkage Extraction** - WORKING
- Successfully extracts CICS SEND/RECEIVE MAP commands from IR
- Identifies which programs use which BMS maps
- Extracts commarea field references

**Results**:
```
Mapset: INQSET
  - INQMAP → INQONLN (commarea: WS-COMMAREA)
  - INQMNU → INQONLN (no commarea)
  - POSMAP → INQPORT (commarea: WS-POSITION-RECORD)
  - HISMAP → INQHIST (commarea: WS-HISTORY-TABLE)
```

---

## Current Issue: Commarea Resolution

### Problem
The CICS commands reference `WS-COMMAREA` but the actual data structure is `INQCOM-AREA`.

**CICS Command**:
```cobol
EXEC CICS RECEIVE MAP('INQMAP') MAPSET('INQSET') INTO(WS-COMMAREA) END-EXEC
```

**IR Data Model**:
```
Records:
  - WS-COMMAREA (0 fields) ← Empty wrapper
  - INQCOM-AREA (4 fields) ← Actual structure
      - INQCOM-FUNCTION: X(4)
      - INQCOM-ACCOUNT-NO: X(10)
      - INQCOM-RESPONSE-CODE: S9(8)
      - INQCOM-ERROR-MSG: X(80)
```

**BMS Fields** (MENMAP):
```
- OPTION
- ERRMSG
```

---

## What Needs to Happen

### Step 1: Resolve WS-COMMAREA → INQCOM-AREA

The field resolver needs to:
1. Detect that `WS-COMMAREA` is a wrapper/pointer
2. Find the actual structure (INQCOM-AREA) that has fields
3. Use INQCOM-AREA for field matching

**Possible Approaches**:
- Check if commarea record has 0 fields → look for REDEFINES or similar structure
- Search for records with similar names (INQCOM-AREA contains "COM")
- Use LINKAGE SECTION records (INQCOM-AREA is likely in LINKAGE)

### Step 2: Match BMS Fields to INQCOM-AREA Fields

Once we have INQCOM-AREA, match:
```
BMS Field       → INQCOM-AREA Field
-----------------------------------------
OPTION          → INQCOM-FUNCTION (position 0, similar purpose)
ERRMSG          → INQCOM-ERROR-MSG (position 3, name similarity: ERR+MSG)
```

### Step 3: Generate Enhanced BMS Output

**Current** (`bms_maps.json`):
```json
{
  "name": "MENMAP",
  "fields": ["OPTION", "ERRMSG"]
}
```

**Target** (enhanced):
```json
{
  "name": "MENMAP",
  "fields": [
    {
      "name": "INQCOM-FUNCTION",
      "bms_symbol": "OPTION",
      "pic": "X(4)",
      "java_name": "inqcomFunction",
      "match_confidence": 0.85
    },
    {
      "name": "INQCOM-ERROR-MSG",
      "bms_symbol": "ERRMSG",
      "pic": "X(80)",
      "java_name": "inqcomErrorMsg",
      "match_confidence": 0.78
    }
  ],
  "commarea": "INQCOM-AREA",
  "programs": ["INQONLN"]
}
```

---

## Implementation Status

### ✅ Completed
1. BMS-Program Linker (`bms_program_linker.py`)
   - Extracts linkage from both `cics_ir` and `metadata.cics_commands`
   - Handles dict and list parameter formats
   - Generates `bms_program_linkage.json`

2. Field Resolver (`bms_field_resolver.py`)
   - Position-based matching (50% weight)
   - Name similarity matching (30% weight)
   - Data type matching (20% weight)

3. Enhanced BMS Parser (`bms_parser.py`)
   - `parse_bms_files_enhanced()` function
   - Calls field resolver when linkage available

4. Integration (`batch_orchestrator.py`)
   - Stage 5b calls linkage extraction
   - Passes IR files to BMS parser

### 🔧 Needs Fix
1. **Commarea Resolution Logic**
   - Current: Uses commarea name from CICS command directly
   - Needed: Resolve wrapper → actual structure
   - Location: `bms_field_resolver.py` → `_get_commarea_structure()`

---

## Recommended Fix

### Update `_get_commarea_structure()` in `bms_field_resolver.py`

```python
def _get_commarea_structure(ir_data: Dict[str, Any], commarea_name: str) -> Optional[Dict[str, Any]]:
    """
    Extract commarea structure from IR, resolving wrappers to actual structures.
    """
    data_model = ir_data.get('data_model', {})
    records = data_model.get('records', [])
    
    # First, try direct match
    for record in records:
        if record.get('name') == commarea_name:
            # Check if it has fields
            if len(record.get('fields', [])) > 0:
                return record
            # If no fields, it's a wrapper - continue searching
    
    # If commarea has no fields, search for actual structure
    # Strategy 1: Look for records with similar names
    commarea_base = commarea_name.replace('WS-', '').replace('-', '')
    
    for record in records:
        record_name = record.get('name', '')
        record_base = record_name.replace('WS-', '').replace('-', '')
        
        # Check if names are similar (e.g., WS-COMMAREA → INQCOM-AREA)
        if commarea_base.upper() in record_base.upper() or record_base.upper() in commarea_base.upper():
            if len(record.get('fields', [])) > 0:
                logger.info(f"Resolved {commarea_name} → {record_name} ({len(record['fields'])} fields)")
                return record
    
    # Strategy 2: Look for LINKAGE SECTION records (common for commareas)
    linkage_records = [
        r for r in records
        if r.get('metadata', {}).get('section') == 'LINKAGE'
        and len(r.get('fields', [])) > 0
    ]
    
    if len(linkage_records) == 1:
        # Only one LINKAGE record with fields - likely the commarea
        logger.info(f"Resolved {commarea_name} → {linkage_records[0]['name']} (LINKAGE SECTION)")
        return linkage_records[0]
    
    # Strategy 3: Look for records with "COM" in name (communication area)
    for record in records:
        if 'COM' in record.get('name', '').upper() and len(record.get('fields', [])) > 0:
            logger.info(f"Resolved {commarea_name} → {record['name']} (contains COM)")
            return record
    
    logger.warning(f"Could not resolve commarea structure for {commarea_name}")
    return None
```

---

## Testing Plan

### Test 1: Commarea Resolution
```bash
python3 test_bms_field_resolution.py
```

Expected:
- WS-COMMAREA resolves to INQCOM-AREA
- INQCOM-AREA has 4 fields

### Test 2: Field Matching
Expected matches:
- OPTION → INQCOM-FUNCTION (confidence > 0.5)
- ERRMSG → INQCOM-ERROR-MSG (confidence > 0.7)

### Test 3: Enhanced Output
Check `bms_maps.json`:
- Fields are objects (not strings)
- Each field has `name` (commarea) and `bms_symbol` (BMS)
- Confidence scores present

---

## Next Steps

1. **Implement commarea resolution fix** (30 minutes)
2. **Test with INQONLN data** (15 minutes)
3. **Verify field matching** (15 minutes)
4. **Re-run full analysis** (if needed)
5. **Validate with conversion engine** (when available)

---

## Success Criteria

✅ BMS linkage extracted (DONE)
⏳ Commarea resolved (WS-COMMAREA → INQCOM-AREA)
⏳ Fields matched (OPTION → INQCOM-FUNCTION)
⏳ Enhanced BMS output generated
⏳ Conversion engine alignment check passes

---

## Files to Update

1. `backend_engine_cbl_java/services/bms_field_resolver.py`
   - Update `_get_commarea_structure()` with resolution logic

2. Test with existing output:
   - Input: `/Users/raghav/Downloads/COBOL-Legacy-Benchmark-Suite-main 2`
   - Output: `/Users/raghav/Downloads/code_wiki_artifacts_73232fb6-745c-40b2-9b40-7a99cb6e449c`

---

## Summary

**Current State**: BMS linkage extraction working, but commarea resolution needs enhancement

**Blocker**: WS-COMMAREA is a wrapper with 0 fields; need to resolve to INQCOM-AREA

**Solution**: Implement smart commarea resolution in field resolver

**ETA**: 1 hour to complete and test
