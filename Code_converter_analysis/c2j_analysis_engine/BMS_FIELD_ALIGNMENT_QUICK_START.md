# BMS Field Alignment - Quick Start

## Problem
BMS field names (OPTION, ERRMSG) don't match program field names (INQCOM-FUNCTION, INQCOM-ERROR-MSG), causing zero data flow in generated REST controllers.

## Solution
Automatically resolve BMS fields to program commarea fields during analysis.

---

## What Changed

### New Components
1. **BMS-Program Linker** (`services/bms_program_linker.py`)
   - Extracts which programs use which BMS maps
   - Identifies commarea fields from CICS SEND/RECEIVE commands

2. **Field Resolver** (`services/bms_field_resolver.py`)
   - Maps BMS fields to commarea fields
   - Uses position, name similarity, and data type matching

3. **Enhanced BMS Parser** (`services/bms_parser.py`)
   - New function: `parse_bms_files_enhanced()`
   - Emits resolved field names in `bms_maps.json`

### Integration
- **Batch Orchestrator** Stage 5b now:
  1. Extracts BMS linkage from IRs
  2. Resolves field names
  3. Generates `bms_maps.json` with commarea field names

---

## Quick Test

### 1. Run Analysis
```bash
python backend_engine_cbl_java/api/main.py
# Upload CICS project with BMS files
```

### 2. Check Output
```bash
# Before fix - BMS fields use screen names
cat output/project/analysis/unified/bms_maps.json
# "fields": ["OPTION", "ERRMSG"]

# After fix - BMS fields use commarea names
# "fields": [
#   {"name": "INQCOM-FUNCTION", "bms_symbol": "OPTION"},
#   {"name": "INQCOM-ERROR-MSG", "bms_symbol": "ERRMSG"}
# ]
```

### 3. Verify Linkage
```bash
cat output/project/analysis/unified/bms_program_linkage.json
# Shows which programs use which maps
```

---

## Expected Results

### Before Fix
- BMS: `option`, `errmsg`
- IR: `inqcomFunction`, `inqcomErrorMsg`
- **Overlap: 0 fields** ✗

### After Fix
- BMS: `inqcomFunction`, `inqcomErrorMsg`
- IR: `inqcomFunction`, `inqcomErrorMsg`
- **Overlap: 2 fields** ✓

---

## Files to Review

1. **Solution Architecture**: `BMS_FIELD_ALIGNMENT_SOLUTION.md`
2. **Testing Guide**: `BMS_FIELD_ALIGNMENT_TESTING_GUIDE.md`
3. **Requirements**: `ANALYSIS_ENGINE_BMS_FIELD_ALIGNMENT_REPORT.md`

---

## Validation

Run conversion engine alignment check:
```bash
cd backend_conversion_engine
python scripts/check_bms_ir_field_alignment.py /path/to/artifacts INQONLN
```

Should show field overlap instead of "(none)".

---

## Troubleshooting

**No linkage data?**
- Check if program has CICS commands in IR
- Verify `cics_ir.terminal_io` exists

**Fields not resolved?**
- Check commarea exists in IR
- Review confidence scores in `bms_maps.json`
- Enable debug logging in `bms_field_resolver.py`

**Wrong mappings?**
- Review field positions and data types
- Create manual override in `bms_field_overrides.json`

---

## Status

✅ **Phase 1**: BMS-Program Linker - COMPLETE
✅ **Phase 2**: Field Resolver - COMPLETE  
✅ **Phase 3**: Enhanced Parser - COMPLETE
✅ **Phase 4**: Integration - COMPLETE

**Ready for testing with real CICS projects!**
