# BMS Field Alignment - Flow Diagram

## Complete Pipeline Flow

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         BATCH ANALYSIS PIPELINE                          │
└─────────────────────────────────────────────────────────────────────────┘

Stage 1: File Discovery
  ├─ Discover COBOL programs
  ├─ Discover BMS files
  └─ Discover copybooks

Stage 2: IR Generation
  ├─ Parse COBOL programs
  ├─ Extract CICS commands ──────────┐
  ├─ Generate IR.json                │
  └─ Save to output/batch_*/ir/      │
                                     │
Stage 5b: Unified Artifact Extraction│
  │                                  │
  ├─ Phase 1: BMS-Program Linkage ◄─┘
  │   │
  │   ├─ Read all IR files
  │   ├─ Extract CICS terminal_io operations
  │   │   └─ SEND MAP('MENMAP') MAPSET('INQSET') FROM(INQCOM-AREA)
  │   │   └─ RECEIVE MAP('MENMAP') MAPSET('INQSET') INTO(INQCOM-AREA)
  │   │
  │   ├─ Build linkage map:
  │   │   {
  │   │     "INQSET": {
  │   │       "MENMAP": {
  │   │         "programs": ["INQONLN"],
  │   │         "commarea_fields": ["INQCOM-AREA"]
  │   │       }
  │   │     }
  │   │   }
  │   │
  │   └─ Save: bms_program_linkage.json
  │
  ├─ Phase 2: BMS Parsing
  │   │
  │   ├─ Parse BMS files (raw)
  │   │   └─ Extract: OPTION, ERRMSG, ACCTIN, ...
  │   │
  │   └─ For each BMS map:
  │       │
  │       ├─ Get linked programs from linkage
  │       ├─ Get commarea name (e.g., INQCOM-AREA)
  │       │
  │       └─ Phase 3: Field Resolution
  │           │
  │           ├─ Load commarea structure from IR
  │           │   └─ Fields: INQCOM-FUNCTION, INQCOM-ERROR-MSG, ...
  │           │
  │           ├─ Match BMS fields to commarea fields
  │           │   │
  │           │   ├─ Position matching (50% weight)
  │           │   │   └─ Field 0 → Field 0, Field 1 → Field 1, ...
  │           │   │
  │           │   ├─ Name similarity (30% weight)
  │           │   │   └─ ERRMSG contains "ERR" and "MSG"
  │           │   │   └─ INQCOM-ERROR-MSG contains "ERROR" and "MSG"
  │           │   │   └─ Similarity: 0.7
  │           │   │
  │           │   └─ Data type matching (20% weight)
  │           │       └─ BMS: *IN → X(n)
  │           │       └─ Commarea: PIC X(n)
  │           │       └─ Match: 0.7
  │           │
  │           ├─ Calculate confidence scores
  │           │   └─ Combined: 0.5 * pos + 0.3 * name + 0.2 * type
  │           │
  │           └─ Generate resolved fields:
  │               [
  │                 {
  │                   "name": "INQCOM-FUNCTION",  ← Commarea name
  │                   "bms_symbol": "OPTION",     ← Original BMS name
  │                   "pic": "X(4)",
  │                   "java_name": "inqcomFunction",
  │                   "match_confidence": 0.85,
  │                   "match_method": "position"
  │                 }
  │               ]
  │
  └─ Save: bms_maps.json (enhanced)

┌─────────────────────────────────────────────────────────────────────────┐
│                      CONVERSION ENGINE USAGE                             │
└─────────────────────────────────────────────────────────────────────────┘

Read bms_maps.json
  │
  ├─ Generate BMS DTO
  │   └─ public class MenmapRequest {
  │         private String inqcomFunction;  ← Uses commarea name
  │         private String inqcomErrorMsg;  ← Uses commarea name
  │       }
  │
  ├─ Read IR.json
  │   └─ Generate ProgramContext
  │       └─ public class InqonlnContext {
  │             private String inqcomFunction;  ← Same name!
  │             private String inqcomErrorMsg;  ← Same name!
  │           }
  │
  └─ Generate REST Controller
      └─ @PostMapping("/menmap")
         public MenmapResponse process(MenmapRequest dto) {
           InqonlnContext ctx = new InqonlnContext();
           
           // ✓ Field names match - data flows correctly
           ctx.setInqcomFunction(dto.getInqcomFunction());
           ctx.setInqcomErrorMsg(dto.getInqcomErrorMsg());
           
           InqonlnContext result = service.execute(ctx);
           
           MenmapResponse response = new MenmapResponse();
           response.setInqcomFunction(result.getInqcomFunction());
           response.setInqcomErrorMsg(result.getInqcomErrorMsg());
           
           return response;
         }
```

---

## Data Flow Comparison

### BEFORE Fix (Broken)

```
BMS File (INQSET.bms)
  ├─ OPTION    DFHMDF POS=(1,10),LENGTH=4
  └─ ERRMSG    DFHMDF POS=(2,1),LENGTH=80

        ↓ BMS Parser (old)

bms_maps.json
  └─ "fields": ["OPTION", "ERRMSG"]

        ↓ Conversion Engine

BMS DTO
  ├─ private String option;     ← Screen name
  └─ private String errmsg;     ← Screen name

        ↓ REST Controller

ctx.setOption(dto.getOption());     ✗ No such method!
ctx.setErrmsg(dto.getErrmsg());     ✗ No such method!

        ↓ Runtime

NullPointerException / No data flow
```

### AFTER Fix (Working)

```
BMS File (INQSET.bms)
  ├─ OPTION    DFHMDF POS=(1,10),LENGTH=4
  └─ ERRMSG    DFHMDF POS=(2,1),LENGTH=80

        ↓ BMS Parser (enhanced)
        ↓ + BMS-Program Linker
        ↓ + Field Resolver

bms_maps.json
  └─ "fields": [
       {"name": "INQCOM-FUNCTION", "bms_symbol": "OPTION"},
       {"name": "INQCOM-ERROR-MSG", "bms_symbol": "ERRMSG"}
     ]

        ↓ Conversion Engine

BMS DTO
  ├─ private String inqcomFunction;  ← Commarea name
  └─ private String inqcomErrorMsg;  ← Commarea name

        ↓ REST Controller

ctx.setInqcomFunction(dto.getInqcomFunction());  ✓ Works!
ctx.setInqcomErrorMsg(dto.getInqcomErrorMsg());  ✓ Works!

        ↓ Runtime

Data flows correctly from REST → Service → Database
```

---

## Field Matching Algorithm

```
For each BMS field:
  │
  ├─ Get candidate commarea fields (not already matched)
  │
  ├─ For each candidate:
  │   │
  │   ├─ Calculate position confidence
  │   │   └─ distance = |bms_pos - commarea_pos| / total_fields
  │   │   └─ confidence = 1.0 - distance
  │   │
  │   ├─ Calculate name similarity
  │   │   └─ Extract name parts (split on -, _)
  │   │   └─ Find common parts (≥3 chars)
  │   │   └─ Jaccard similarity = common / (bms ∪ commarea)
  │   │
  │   ├─ Calculate type confidence
  │   │   └─ Check if data types match (X vs 9)
  │   │   └─ Use naming conventions (*IN, *LBL, etc.)
  │   │
  │   └─ Combined confidence
  │       └─ 0.5 * position + 0.3 * name + 0.2 * type
  │
  ├─ Select best match (highest confidence > 0.3)
  │
  └─ Generate resolved field:
      {
        "name": commarea_field_name,
        "bms_symbol": bms_field_name,
        "match_confidence": confidence,
        "match_method": "position|name_similarity|combined"
      }
```

---

## File Dependencies

```
batch_orchestrator.py
  │
  ├─ calls: bms_program_linker.py
  │   └─ reads: IR.json files
  │   └─ extracts: cics_ir.terminal_io
  │   └─ generates: bms_program_linkage.json
  │
  └─ calls: bms_parser.py (enhanced)
      │
      ├─ calls: bms_field_resolver.py
      │   └─ reads: bms_program_linkage.json
      │   └─ reads: IR.json files
      │   └─ matches: BMS fields → commarea fields
      │
      └─ generates: bms_maps.json (enhanced)
```

---

## Output Artifacts

```
output/
└── {project_name}/
    └── analysis/
        └── unified/
            ├── bms_program_linkage.json  ← NEW: Map-to-program linkage
            └── bms_maps.json             ← ENHANCED: Resolved field names
```

---

## Success Indicators

```
✓ bms_program_linkage.json exists
  └─ Contains mapset → map → programs mapping

✓ bms_maps.json has resolved fields
  └─ Fields are objects (not strings)
  └─ Each field has "name" (commarea) and "bms_symbol" (screen)

✓ High confidence scores
  └─ Most fields have confidence > 0.5
  └─ Match method is "position" or "name_similarity"

✓ Conversion engine alignment check passes
  └─ Shows field overlap between BMS and IR
  └─ Generated controller has matching setters

✓ Generated REST code works
  └─ No NullPointerException
  └─ Data flows from REST → Service → Database
```

---

## Troubleshooting Flow

```
Problem: No linkage data
  │
  ├─ Check: Does program have CICS commands?
  │   └─ Look for: cics_ir in IR.json
  │
  ├─ Check: Are SEND/RECEIVE MAP commands present?
  │   └─ Look for: terminal_io in cics_ir
  │
  └─ Solution: Verify CICS processor enabled

Problem: Fields not resolved
  │
  ├─ Check: Does commarea exist in IR?
  │   └─ Search IR.json for commarea name
  │
  ├─ Check: Do field counts match?
  │   └─ Compare BMS field count vs commarea field count
  │
  └─ Solution: Review field positions and data types

Problem: Wrong mappings
  │
  ├─ Check: Confidence scores
  │   └─ Low confidence (< 0.5) indicates uncertain match
  │
  ├─ Check: Field order
  │   └─ BMS and commarea fields should be in similar order
  │
  └─ Solution: Create manual override mapping
```
