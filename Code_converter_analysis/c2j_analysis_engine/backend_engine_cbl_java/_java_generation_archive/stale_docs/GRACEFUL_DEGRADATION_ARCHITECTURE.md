# Graceful Degradation Architecture

## System Flow Diagram

```
┌─────────────────────────────────────────────────────────────────────┐
│                         COBOL Source File                           │
│                         (PORTTRAN.cbl)                              │
│                                                                     │
│  WORKING-STORAGE SECTION.                                          │
│  01  WS-COUNTER PIC 9(4).                                          │
│  COPY PORTREC.              ← Missing Copybook                     │
│  01  WS-RESULT PIC 9(6).                                           │
└────────────────────────────┬────────────────────────────────────────┘
                             │
                             ▼
┌─────────────────────────────────────────────────────────────────────┐
│                    CobolPreprocessor                                │
│                                                                     │
│  1. Discover copybook paths                                        │
│  2. Process COPY statements                                        │
│  3. Try to load PORTREC                                            │
│     ├─ Found? → Expand inline                                      │
│     └─ Not Found? → GRACEFUL DEGRADATION                           │
│                                                                     │
│  ┌──────────────────────────────────────────────────────────────┐  │
│  │ Graceful Degradation Logic                                   │  │
│  │                                                              │  │
│  │ A. Comment out COPY (keeps parser happy)                    │  │
│  │    *> MISSING COPYBOOK: COPY PORTREC.                       │  │
│  │    *> Copybook 'PORTREC' was not found...                   │  │
│  │                                                              │  │
│  │ B. Record warning (informs user)                            │  │
│  │    self._record_warning(                                    │  │
│  │        line_number=8,                                        │  │
│  │        severity="WARNING",                                   │  │
│  │        message="Copybook 'PORTREC' was not found...",       │  │
│  │        type="MISSING_DEPENDENCY",                            │  │
│  │        copybook_name="PORTREC"                               │  │
│  │    )                                                         │  │
│  └──────────────────────────────────────────────────────────────┘  │
│                                                                     │
│  self.warnings = [...]  ← Collected warnings                       │
└────────────────────────────┬────────────────────────────────────────┘
                             │
                ┌────────────┴────────────┐
                │                         │
                ▼                         ▼
┌───────────────────────────┐  ┌──────────────────────────┐
│  Preprocessed Code        │  │  Warnings Collection     │
│  (Parser-Friendly)        │  │  (User-Friendly)         │
│                           │  │                          │
│  WORKING-STORAGE SECTION. │  │  [{                      │
│  01  WS-COUNTER PIC 9(4). │  │    "file": "PORTTRAN...",│
│  *> MISSING COPYBOOK:     │  │    "line_number": 8,     │
│  *> COPY PORTREC.         │  │    "severity": "WARNING",│
│  *> Copybook 'PORTREC'... │  │    "type": "MISSING_...",│
│  01  WS-RESULT PIC 9(6).  │  │    "message": "Copybook..│
│                           │  │    "copybook_name": "..." │
└────────────┬──────────────┘  │  }]                      │
             │                 └────────┬─────────────────┘
             │                          │
             ▼                          ▼
┌────────────────────────┐   ┌──────────────────────────┐
│   ANTLR Parser         │   │   Frontend API           │
│                        │   │                          │
│   ✅ Parses Successfully│   │   GET /api/warnings      │
│   ✅ Generates AST      │   │                          │
│   ✅ No Errors          │   │   Response:              │
│                        │   │   {                      │
│   (Comments ignored)   │   │     "warnings": [...],   │
│                        │   │     "count": 1           │
└────────────┬───────────┘   │   }                      │
             │               └────────┬─────────────────┘
             │                        │
             ▼                        ▼
┌────────────────────────┐   ┌──────────────────────────┐
│   Analysis Engine      │   │   Frontend UI            │
│                        │   │                          │
│   • AST Analysis       │   │   File List:             │
│   • Flow Diagram       │   │   ⚠️  PORTTRAN.cbl       │
│   • SQL Extraction     │   │   (1 missing dependency) │
│   • Dependency Graph   │   │                          │
│                        │   │   Detail View:           │
│   ⚠️  Partial Results  │   │   ┌──────────────────┐   │
│   (Missing PORTREC     │   │   │ ⚠️  Missing Deps │   │
│    data definitions)   │   │   │ PORTREC (Line 8) │   │
│                        │   │   └──────────────────┘   │
└────────────────────────┘   │                          │
                             │   Graph View:            │
                             │   PORTTRAN ──┬──► ...    │
                             │              └──► ┊PORTREC┊│
                             │                   (Ghost) │
                             └──────────────────────────┘
```

## Component Responsibilities

### 1. CobolPreprocessor (Backend)

**Primary Responsibility**: Transform COBOL source into parser-friendly format

**Graceful Degradation Features**:
- ✅ Comments out missing COPY statements
- ✅ Records structured warnings
- ✅ Maintains line number tracking
- ✅ Provides warning API

**Key Methods**:
```python
preprocess(code, source_file) -> str
get_warnings() -> List[Dict]
has_warnings() -> bool
_record_warning(line_number, severity, message, type, **extra)
```

### 2. Warning Collection System

**Data Structure**:
```python
{
    "file": str,              # Source file path
    "line_number": int,       # Line where issue occurred
    "severity": str,          # WARNING, ERROR, INFO
    "message": str,           # Human-readable description
    "type": str,              # MISSING_DEPENDENCY, etc.
    "copybook_name": str,     # Context-specific data
    "original_statement": str # Original COBOL statement
}
```

**Warning Types**:
- `MISSING_DEPENDENCY`: Copybook not found
- `CIRCULAR_INCLUDE`: Copybook includes itself
- `MIXED_COPYBOOK`: Copybook contains procedure code
- `PARSE_ERROR`: Syntax error in copybook

### 3. Parser Integration

**Input**: Preprocessed COBOL (with comments)
**Output**: AST (Abstract Syntax Tree)

**Behavior**:
- Comments are ignored by parser
- Missing copybooks don't cause parse failures
- AST represents available code structure

### 4. Analysis Engine

**Input**: AST + Warnings
**Output**: Analysis results with completeness indicators

**Behavior**:
- Analyzes available code structure
- Flags incomplete areas
- Includes warnings in output
- Marks analysis as "partial" if warnings exist

### 5. Frontend API

**Endpoints**:
```
GET /api/analyze/{file}
Response:
{
  "status": "success",
  "parsed": true,
  "warnings": [...],
  "completeness": "partial"
}

GET /api/warnings/{file}
Response:
{
  "warnings": [...],
  "count": 1
}
```

### 6. Frontend UI

**Display Components**:

**A. File List**
```
📁 COBOL Programs
  ✅ CUSTOMER.cbl
  ⚠️  PORTTRAN.cbl (1 missing dependency)
  ✅ INVOICE.cbl
```

**B. Warning Card**
```
┌─────────────────────────────────────┐
│ ⚠️  Missing Dependencies            │
├─────────────────────────────────────┤
│ PORTREC (Line 8)                    │
│ Data definitions may be incomplete  │
│                                     │
│ Original: COPY PORTREC.             │
└─────────────────────────────────────┘
```

**C. Dependency Graph**
```
PORTTRAN ──┬──► CUSTOMER (Found)
           └──► ┊PORTREC┊ (Missing - Ghost Node)
```

## Data Flow

### Success Path (Copybook Found)

```
COBOL Source
    ↓
Preprocessor: Load PORTREC.cpy
    ↓
Expand COPY inline
    ↓
Parser: Full AST
    ↓
Analysis: Complete
    ↓
Frontend: ✅ No warnings
```

### Graceful Degradation Path (Copybook Missing)

```
COBOL Source
    ↓
Preprocessor: PORTREC.cpy not found
    ↓
Comment out COPY + Record warning
    ↓
Parser: Partial AST (no errors)
    ↓
Analysis: Partial (with warnings)
    ↓
Frontend: ⚠️  Show warnings
```

## Error Handling Strategy

### Traditional Approach (Bad)
```
Missing Copybook → Parser Error → Analysis Fails → User Blocked
```

### Graceful Degradation (Good)
```
Missing Copybook → Comment Out → Parser Success → Partial Analysis → User Informed
```

## Benefits by Stakeholder

### For Developers (Backend)
- ✅ Clean separation of concerns
- ✅ Structured warning system
- ✅ Easy to extend with new warning types
- ✅ Testable components

### For Users (Frontend)
- ✅ Clear visibility of issues
- ✅ Analysis continues despite problems
- ✅ Actionable information
- ✅ Professional error handling

### For System (Overall)
- ✅ Robust error handling
- ✅ Partial results better than no results
- ✅ Quality metrics include completeness
- ✅ Debugging information preserved

## Extension Points

### Adding New Warning Types

```python
# In preprocessor
self._record_warning(
    line_number=line_num,
    severity="WARNING",
    message="Custom warning message",
    warning_type="CUSTOM_TYPE",
    custom_field="custom_value"
)
```

### Custom Warning Handlers

```python
# In analysis pipeline
def handle_warnings(warnings):
    for warning in warnings:
        if warning['type'] == 'MISSING_DEPENDENCY':
            suggest_similar_copybooks(warning['copybook_name'])
        elif warning['type'] == 'CIRCULAR_INCLUDE':
            log_circular_dependency(warning)
```

### Frontend Customization

```javascript
// Custom warning display
function renderWarning(warning) {
    switch(warning.type) {
        case 'MISSING_DEPENDENCY':
            return <MissingDepCard warning={warning} />;
        case 'CIRCULAR_INCLUDE':
            return <CircularIncludeAlert warning={warning} />;
        default:
            return <GenericWarning warning={warning} />;
    }
}
```

## Testing Strategy

### Unit Tests
- Test warning recording
- Test warning retrieval
- Test warning filtering

### Integration Tests
- Test preprocessor + parser
- Test API endpoints
- Test frontend display

### End-to-End Tests
- Test complete analysis pipeline
- Test UI warning display
- Test user workflows

## Performance Considerations

### Warning Collection
- ✅ Minimal overhead (list append)
- ✅ No impact on parsing speed
- ✅ Memory efficient (structured data)

### Frontend Display
- ✅ Lazy loading of warnings
- ✅ Pagination for large warning lists
- ✅ Caching of warning data

## Security Considerations

### Input Validation
- ✅ Sanitize file paths
- ✅ Validate copybook names
- ✅ Limit warning message length

### Output Sanitization
- ✅ Escape HTML in messages
- ✅ Validate JSON structure
- ✅ Rate limit API requests

## Monitoring & Observability

### Metrics to Track
- Number of missing copybooks per file
- Most commonly missing copybooks
- Warning distribution by type
- Analysis completeness percentage

### Logging
```python
logger.info(f"Preprocessed {file_path}: {len(warnings)} warnings")
logger.warning(f"Missing copybook: {copybook_name} in {file_path}")
```

## Conclusion

The Graceful Degradation architecture ensures that missing copybooks become visible, trackable issues rather than blocking errors. The system continues to provide value through partial analysis while keeping users fully informed about what's missing.

**Key Principle**: *Fail gracefully, inform completely, continue productively.*
