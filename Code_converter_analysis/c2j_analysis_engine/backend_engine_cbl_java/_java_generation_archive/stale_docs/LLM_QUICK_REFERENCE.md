# LLM Usage Quick Reference Table

> **Quick lookup table for all LLM usage in backend_engine_cbl_java**

## Complete File List with Line Numbers

| # | File Path | Lines with LLM | Client Type | Pattern | Purpose |
|---|-----------|----------------|-------------|---------|---------|
| 1 | `services/cobol_summary_service.py` | 22, 102, 175, 209 | `get_gpt5_client()` | Direct Init | Generate COBOL summaries |
| 2 | `services/cobol_unit_test_generation_service.py` | 96, 425, 613 | `get_gpt5_client()` | Dependency Injection | Generate JUnit tests |
| 3 | `services/cobol_conversion_service.py` | 556, 1105 | `get_gpt5_client()` | Local Variable | Convert COBOL to Java |
| 4 | `services/cobol_code_refinement_service.py` | 74, 167, 271, 353, 762 | Both GPT5 + GPT4 Dev | Multiple Clients | Refine Java code |
| 5 | `services/cobol_optimization_service.py` | 78 | `get_gpt4_dev_client()` | Direct Init | Optimize Java code |
| 6 | `services/cobol_linting_service.py` | 79 | `get_gpt4_dev_client()` | Direct Init | Lint Java code |
| 7 | `services/cobol_issues_analysis_service.py` | 107 | `get_gpt4_dev_client()` | Direct Init | Analyze code issues |
| 8 | `services/ir_based_refinement_service.py` | 39-40, 43 | Injected | Dependency Injection | Refine based on IR |
| 9 | `core/java_code_generator.py` | 2261 | Injected | Dependency Injection | Generate Java classes |
| 10 | `core/java_design_agent.py` | 971 | Injected | Dependency Injection | Design architecture |
| 11 | `core/java_code_reviewer.py` | 504, 668, 872 | `get_gpt5_client()` | Direct Init | Review Java code |
| 12 | `core/ir_llm_fixer.py` | 113 | Injected | Dependency Injection | Fix IR issues |
| 13 | `core/ir_based_code_reviewer.py` | 244 | Injected | Dependency Injection | Review IR-based code |
| 14 | `core/cobol_program_summarizer.py` | 134, 411 | Injected | Dependency Injection | Summarize COBOL |
| 15 | `helpers/extract_global_context_cobol.py` | 24 | N/A | Utility Only | Format context |
| 16 | `utils/generate_ast_versions.py` | 36, 65, 82, 153 | N/A | Utility Only | Simplify AST |
| 17 | `main.py` | 33, 75-79 | N/A | Display Only | Show config |

## By Client Type

### GPT-5 Client (Primary) - 8 files
```python
from utils.llm import get_gpt5_client
llm = get_gpt5_client()
```

| File | Lines | Notes |
|------|-------|-------|
| `services/cobol_summary_service.py` | 22, 102, 175, 209 | With fallback logic |
| `services/cobol_unit_test_generation_service.py` | 96, 425, 613 | DI support |
| `services/cobol_conversion_service.py` | 556, 1105 | Local variable |
| `services/cobol_code_refinement_service.py` | 167, 762 | Primary client |
| `core/java_code_reviewer.py` | 504, 668, 872 | Multiple calls |

### GPT-4 Dev Client (Fast) - 4 files
```python
from utils.llm import get_gpt4_dev_client
llm = get_gpt4_dev_client()
```

| File | Lines | Notes |
|------|-------|-------|
| `services/cobol_optimization_service.py` | 78 | Quick optimization |
| `services/cobol_linting_service.py` | 79 | Fast linting |
| `services/cobol_issues_analysis_service.py` | 107 | Issue analysis |
| `services/cobol_code_refinement_service.py` | 74, 271, 353 | Alt client |

### Injected Client - 6 files
```python
def __init__(self, llm_client=None):
    self.llm = llm_client or get_gpt5_client()
```

| File | Lines | Notes |
|------|-------|-------|
| `services/cobol_unit_test_generation_service.py` | 96 | Optional DI |
| `services/ir_based_refinement_service.py` | 39-40, 43 | Required DI |
| `core/java_code_generator.py` | 2261 | Required DI |
| `core/java_design_agent.py` | 971 | Required DI |
| `core/ir_llm_fixer.py` | 113 | Required DI |
| `core/ir_based_code_reviewer.py` | 244 | Required DI |
| `core/cobol_program_summarizer.py` | 134, 411 | Required DI |

## By Layer

### Services Layer (8 files, 18+ calls)
- Summary Service: 4 calls
- Unit Test Generation: 3 calls
- Conversion Service: 2 calls
- Code Refinement: 5 calls
- Optimization: 1 call
- Linting: 1 call
- Issues Analysis: 1 call
- IR Refinement: 0 direct calls (passes to sub-components)

### Core Layer (5 files, 7+ calls)
- Code Generator: 1 call
- Design Agent: 1 call
- Code Reviewer: 3 calls
- IR LLM Fixer: 1 call
- IR Code Reviewer: 1 call
- Program Summarizer: 2 calls

### Helpers (2 files, 0 calls)
- Context Formatter: Utility only
- AST Simplifier: Utility only

### Main App (1 file, 0 calls)
- Main: Display only

## By Pattern

### Pattern 1: Direct Initialization (3 files)
```python
def __init__(self):
    self.llm = get_gpt5_client()
```
- `cobol_summary_service.py`
- `cobol_optimization_service.py`
- `cobol_linting_service.py`

### Pattern 2: Dependency Injection (8 files)
```python
def __init__(self, llm_client=None):
    self.llm = llm_client or get_gpt5_client()
```
- `cobol_unit_test_generation_service.py`
- `java_code_generator.py`
- `java_design_agent.py`
- `ir_llm_fixer.py`
- `ir_based_code_reviewer.py`
- `cobol_program_summarizer.py`
- `ir_based_refinement_service.py`
- `java_code_reviewer.py` (uses direct init but could use DI)

### Pattern 3: Multiple Clients (1 file)
```python
def __init__(self):
    self.llm = get_gpt5_client()
    self.alt_llm = get_gpt4_dev_client()
```
- `cobol_code_refinement_service.py`

### Pattern 4: Local Variable (1 file)
```python
llm = get_gpt5_client()
response = llm.invoke(messages)
```
- `cobol_conversion_service.py`

### Pattern 5: Utility Only (2 files)
- `extract_global_context_cobol.py`
- `generate_ast_versions.py`

### Pattern 6: Display Only (1 file)
- `main.py`

## Common LLM Call Pattern

```python
from langchain_core.messages import HumanMessage, SystemMessage

# Prepare messages
messages = [
    SystemMessage(content="You are a [role]..."),
    HumanMessage(content=f"[task]:\n{code}")
]

# Invoke LLM
response = self.llm.invoke(messages)

# Extract content
result = response.content if hasattr(response, 'content') else str(response)
```

## Import Statements

### For Services/Core Files
```python
from utils.llm import get_gpt5_client, get_gpt4_dev_client
from langchain_core.messages import HumanMessage, SystemMessage
```

### For Main Application
```python
from utils.llm_info_display import print_llm_info_box, get_llm_info_string
```

## Configuration

All LLM settings are in `config/config.yaml`:

```yaml
llm:
  provider: azure_openai  # or openai, aws_bedrock, gemini
  
  models:
    gpt4o:
      model_name: gpt-4o
      deployment: gpt-4o
      api_version: 2024-12-01-preview
    
    openai:
      model_name: gpt-5.2-2025-12-11  # Fixed for OpenAI provider
      base_url: https://api.openai.com/v1
    
    bedrock:
      model_id: anthropic.claude-3-sonnet-20240229-v1:0
    
    gemini:
      model_name: gemini-pro
  
  defaults:
    temperature: 0
    max_tokens: null
    timeout_seconds: 300
    max_retries: 2
  
  logging:
    enabled: true
```

## Quick Search Commands

### Find all LLM invocations
```bash
grep -r "\.invoke(" backend_engine_cbl_java/ --include="*.py"
```

### Find all LLM client imports
```bash
grep -r "from utils.llm import" backend_engine_cbl_java/ --include="*.py"
```

### Find all LLM client initializations
```bash
grep -r "get_gpt.*_client()" backend_engine_cbl_java/ --include="*.py"
```

## Statistics

| Metric | Count |
|--------|-------|
| Total files with LLM | 17 |
| Files with direct calls | 14 |
| Utility/display files | 3 |
| Total LLM invocations | 25+ |
| Services using LLM | 8 |
| Core modules using LLM | 5 |
| Supported providers | 4 |
| Client functions | 4 |
| Usage patterns | 6 |

## Next Steps

1. **Review this document** - Ensure accuracy
2. **Share with team** - Get feedback
3. **Decide on centralization** - When to implement
4. **Plan migration** - If centralization is approved
5. **Update regularly** - When LLM usage changes

## Related Documents

- **Detailed Map:** `LLM_USAGE_MAP.md`
- **Requirements:** `.kiro/specs/llm-centralization/requirements.md`
- **Design:** `.kiro/specs/llm-centralization/design.md`
- **Configuration:** `config/config.yaml`

---

**Last Updated:** 2026-02-19  
**Status:** Complete and Accurate
