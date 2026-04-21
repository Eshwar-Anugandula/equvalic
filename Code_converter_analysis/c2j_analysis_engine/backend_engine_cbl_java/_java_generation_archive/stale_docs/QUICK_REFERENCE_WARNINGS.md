# Quick Reference: Preprocessor Warnings API

## Quick Start

```python
from parsers.Antler-proleap_parser.tools.cobol_preprocessor import CobolPreprocessor

# 1. Create preprocessor
preprocessor = CobolPreprocessor(copybook_paths=['copybooks'])

# 2. Preprocess code
preprocessed = preprocessor.preprocess(cobol_code, "MYFILE.cbl")

# 3. Check warnings
if preprocessor.has_warnings():
    for warning in preprocessor.get_warnings():
        print(f"⚠️  {warning['message']}")
```

## Warning Structure

```python
{
    "file": "PORTTRAN.cbl",           # Source file
    "line_number": 8,                  # Line where issue occurred
    "severity": "WARNING",             # WARNING, ERROR, INFO
    "message": "Copybook 'PORTREC'...", # Human-readable message
    "type": "MISSING_DEPENDENCY",      # Warning type
    "copybook_name": "PORTREC",        # Extra context (varies by type)
    "original_statement": "COPY PORTREC."
}
```

## Common Patterns

### Pattern 1: API Response with Warnings

```python
def analyze_file(file_path):
    preprocessor = CobolPreprocessor()
    code = preprocessor.preprocess_file(file_path)
    
    return {
        "status": "success",
        "parsed": True,
        "warnings": preprocessor.get_warnings(),
        "has_issues": preprocessor.has_warnings()
    }
```

### Pattern 2: Filter by Warning Type

```python
warnings = preprocessor.get_warnings()

missing_deps = [w for w in warnings if w['type'] == 'MISSING_DEPENDENCY']
errors = [w for w in warnings if w['severity'] == 'ERROR']
```

### Pattern 3: Group by File

```python
from collections import defaultdict

warnings_by_file = defaultdict(list)
for warning in preprocessor.get_warnings():
    warnings_by_file[warning['file']].append(warning)
```

### Pattern 4: Extract Missing Copybooks

```python
missing_copybooks = {
    w['copybook_name'] 
    for w in preprocessor.get_warnings() 
    if w['type'] == 'MISSING_DEPENDENCY'
}
print(f"Missing: {', '.join(missing_copybooks)}")
```

## Frontend Integration

### File List with Icons

```python
def get_file_status(file_path):
    preprocessor = CobolPreprocessor()
    preprocessor.preprocess_file(file_path)
    
    if not preprocessor.has_warnings():
        return {"icon": "✅", "status": "complete"}
    
    warning_count = len(preprocessor.get_warnings())
    return {
        "icon": "⚠️",
        "status": f"{warning_count} warning(s)",
        "warnings": preprocessor.get_warnings()
    }
```

### Warning Summary Card

```python
def get_warning_summary(warnings):
    return {
        "total": len(warnings),
        "by_severity": {
            "ERROR": len([w for w in warnings if w['severity'] == 'ERROR']),
            "WARNING": len([w for w in warnings if w['severity'] == 'WARNING']),
            "INFO": len([w for w in warnings if w['severity'] == 'INFO'])
        },
        "missing_copybooks": [
            w['copybook_name'] 
            for w in warnings 
            if w['type'] == 'MISSING_DEPENDENCY'
        ]
    }
```

## Testing

```bash
# Run test suite
python backend_engine_cbl_java/test_graceful_degradation.py

# Expected output:
# ✅ Parser succeeds (code is commented out)
# ⚠️  Warnings collected (user is informed)
# 📊 JSON output (API-ready)
```

## Warning Types Reference

| Type | When It Occurs | Extra Fields |
|------|----------------|--------------|
| `MISSING_DEPENDENCY` | Copybook not found | `copybook_name`, `original_statement` |
| `CIRCULAR_INCLUDE` | Copybook includes itself | `copybook_name` |
| `MIXED_COPYBOOK` | Copybook has procedure code | `copybook_name` |
| `PARSE_ERROR` | Syntax error in copybook | `error_details` |

## Best Practices

✅ **DO**: Always check `has_warnings()` after preprocessing
✅ **DO**: Display warnings prominently in UI
✅ **DO**: Include warnings in analysis reports
✅ **DO**: Log warnings for debugging

❌ **DON'T**: Ignore warnings silently
❌ **DON'T**: Treat warnings as errors (analysis can continue)
❌ **DON'T**: Hide missing dependencies from users

## Example: Complete Analysis Pipeline

```python
def complete_analysis(file_path):
    # 1. Preprocess
    preprocessor = CobolPreprocessor(copybook_paths=['copybooks'])
    preprocessed = preprocessor.preprocess_file(file_path)
    
    # 2. Parse
    parser = CobolParser()
    ast = parser.parse(preprocessed)
    
    # 3. Analyze
    analyzer = CodeAnalyzer()
    analysis = analyzer.analyze(ast)
    
    # 4. Return with warnings
    return {
        "file": file_path,
        "analysis": analysis,
        "completeness": "partial" if preprocessor.has_warnings() else "complete",
        "warnings": preprocessor.get_warnings(),
        "warning_summary": {
            "count": len(preprocessor.get_warnings()),
            "missing_deps": [
                w['copybook_name'] 
                for w in preprocessor.get_warnings() 
                if w['type'] == 'MISSING_DEPENDENCY'
            ]
        }
    }
```

## Troubleshooting

**Q: Warnings not appearing?**
- Check that you're calling `preprocess()` or `preprocess_file()`
- Verify copybook paths are correct
- Ensure you're checking warnings AFTER preprocessing

**Q: Too many warnings?**
- Filter by severity: `[w for w in warnings if w['severity'] == 'ERROR']`
- Group by type: `[w for w in warnings if w['type'] == 'MISSING_DEPENDENCY']`

**Q: Need to reset warnings?**
- Warnings are automatically reset on each `preprocess()` call
- Each file gets its own warning set

## See Also

- [GRACEFUL_DEGRADATION_GUIDE.md](./GRACEFUL_DEGRADATION_GUIDE.md) - Full documentation
- [test_graceful_degradation.py](./test_graceful_degradation.py) - Test examples
- [cobol_preprocessor.py](./parsers/Antler-proleap_parser/tools/cobol_preprocessor.py) - Source code
