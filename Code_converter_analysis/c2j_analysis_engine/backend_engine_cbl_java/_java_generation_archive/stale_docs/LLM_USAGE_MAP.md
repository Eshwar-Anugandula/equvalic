# LLM Usage Map - Complete Reference

> **Generated:** 2026-02-19  
> **Purpose:** Document all LLM usage across backend_engine_cbl_java  
> **Status:** Complete Documentation (No Implementation Changes)

## Quick Reference

| Category | Count | Files |
|----------|-------|-------|
| **Services with LLM** | 8 | Summary, Unit Test Gen, Conversion, Refinement, Optimization, Linting, Issues Analysis, IR Refinement |
| **Core with LLM** | 5 | Code Generator, Design Agent, Code Reviewer, IR Fixer, IR Code Reviewer |
| **Helpers (Utility)** | 2 | Context Formatter, AST Simplifier |
| **Main App (Display)** | 1 | Configuration Display |
| **Total Files** | 17 | - |
| **Total LLM Calls** | 25+ | Across all files |

## LLM Infrastructure

### Core Module: `utils/llm/`

```
utils/llm/
├── client.py              # Main client wrapper
│   ├── get_client()       # Generic client getter
│   ├── get_gpt5_client()  # Primary client (configured provider)
│   ├── get_gpt4_dev_client()  # Dev client (backward compatible)
│   └── get_gpt4_test_client() # Test client (backward compatible)
│
├── providers.py           # Provider implementations
│   ├── AzureOpenAIProvider    # Azure OpenAI (GPT-4o)
│   ├── OpenAIProvider         # Direct OpenAI (gpt-5.2-2025-12-11)
│   ├── AWSBedrockProvider     # AWS Bedrock (Claude)
│   └── GeminiProvider         # Google Gemini
│
├── logging_wrapper.py     # Wraps LLM calls with logging
├── errors.py              # Error handling and classification
└── __init__.py            # Public API exports
```

### Supporting Files

- `utils/llm_logging.py` - LLM call logging infrastructure
- `utils/llm_info_display.py` - Display LLM configuration
- `config/config_loader.py` - Configuration management

## Detailed File-by-File Breakdown

### 📁 Services Layer (8 files)

---

#### 1. `services/cobol_summary_service.py`
**Purpose:** Generate summaries of COBOL programs

```python
# Line 22: Initialize LLM client
self.llm = get_gpt5_client()

# Line 102: Main summary generation
response = self.llm.invoke(messages)

# Line 175: Fallback on Azure failure
response = self._fallback_llm.invoke(messages)

# Line 209: OpenAI fallback
response = self._fallback_llm.invoke(messages)
```

**Features:**
- ✅ Fallback logic (Azure → OpenAI)
- ✅ Timing tracking
- ✅ Rate limit handling
- ✅ Comprehensive logging

**LLM Client:** `get_gpt5_client()`

---

#### 2. `services/cobol_unit_test_generation_service.py`
**Purpose:** Generate JUnit tests for Java classes

```python
# Line 96: Initialize with dependency injection
self.llm = llm_client or get_gpt5_client()

# Line 425: Generate Java tests
response = self.llm.invoke(messages)

# Line 613: Generate COBOL tests
cobol_response = self.llm.invoke(cobol_messages)
```

**Features:**
- ✅ Dependency injection support
- ✅ Generates Java and COBOL tests
- ✅ Token usage tracking
- ✅ Test validation

**LLM Client:** `get_gpt5_client()` (default) or injected

---

#### 3. `services/cobol_conversion_service.py`
**Purpose:** Convert COBOL code to Java

```python
# Line 556: Convert COBOL block (with retry)
response = llm.invoke(messages)

# Line 1105: Generate Java code
response = llm.invoke(messages)
```

**Features:**
- ✅ Retry logic for rate limits
- ✅ Chunked conversion for large files
- ✅ Conversion metrics tracking
- ⚠️ Uses local variable (not instance)

**LLM Client:** Local variable from `get_gpt5_client()`

---

#### 4. `services/cobol_code_refinement_service.py`
**Purpose:** Refine and fix generated Java code

```python
# Uses TWO LLM clients:
# self.llm = get_gpt5_client()        # For complex tasks
# self.alt_llm = get_gpt4_dev_client() # For faster analysis

# Line 74: Quick analysis with alt client
response = self.alt_llm.invoke(messages)

# Line 167: Fix compilation errors with primary
response = self.llm.invoke(messages)

# Line 271: Fix Spring issues with alt
response = self.alt_llm.invoke(messages)

# Line 353: Code review with alt
response = self.alt_llm.invoke(messages)

# Line 762: Apply instructions with primary
response = self.llm.invoke(messages)
```

**Features:**
- ✅ Dual client strategy (primary + alt)
- ✅ Timing per call
- ✅ JSON response parsing
- ⚠️ Most complex LLM usage pattern

**LLM Clients:** `get_gpt5_client()` + `get_gpt4_dev_client()`

---

#### 5. `services/cobol_optimization_service.py`
**Purpose:** Optimize generated Java code

```python
# Line 78: Optimize code
response = self.llm.invoke(messages)
```

**Features:**
- ✅ Performance optimization focus
- ✅ JSON response format
- ✅ Fast client for quick responses

**LLM Client:** `get_gpt4_dev_client()`

---

#### 6. `services/cobol_linting_service.py`
**Purpose:** Lint and validate Java code

```python
# Line 79: Lint code
response = self.llm.invoke(messages)
```

**Features:**
- ✅ Code quality checks
- ✅ JSON response with issues
- ✅ Severity categorization

**LLM Client:** `get_gpt4_dev_client()`

---

#### 7. `services/cobol_issues_analysis_service.py`
**Purpose:** Analyze code issues and suggest fixes

```python
# Line 107: Analyze issues
response = self.llm.invoke(messages)
```

**Features:**
- ✅ Issue analysis
- ✅ Fix suggestions
- ✅ Detailed explanations

**LLM Client:** `get_gpt4_dev_client()`

---

#### 8. `services/ir_based_refinement_service.py`
**Purpose:** Refine code based on IR comparison

```python
# Line 39-40: Store injected client
self.llm_client = llm_client

# Line 43: Pass to sub-component
self.fix_applier = IRDifferenceFixer(llm_client=llm_client)
```

**Features:**
- ✅ Dependency injection pattern
- ✅ Passes client to sub-components
- ℹ️ No direct LLM calls in this file

**LLM Client:** Injected dependency

---

### 📁 Core Layer (5 files)

---

#### 9. `core/java_code_generator.py`
**Purpose:** Generate Java code from COBOL IR

```python
# Line 2261: Generate Java class
response = self.llm.invoke(messages)
```

**Features:**
- ✅ Complete Java class generation
- ✅ Import and package handling
- ✅ Fixes common LLM mistakes
- ✅ Dependency injection

**LLM Client:** Injected via constructor

---

#### 10. `core/java_design_agent.py`
**Purpose:** Design Java architecture from COBOL

```python
# Line 971: Design architecture
response = self.llm.invoke(messages)
```

**Features:**
- ✅ Package structure design
- ✅ Class relationship mapping
- ✅ Architectural blueprints
- ✅ Dependency injection

**LLM Client:** Injected via constructor

---

#### 11. `core/java_code_reviewer.py`
**Purpose:** Review generated Java code

```python
# Line 504: Review code quality
response = self.llm.invoke(messages)

# Line 668: Check Spring annotations
response = self.llm.invoke(messages)

# Line 872: Validate structure
response = self.llm.invoke(messages)
```

**Features:**
- ✅ Multiple review passes
- ✅ JSON response format
- ✅ Quality checks
- ✅ Direct client initialization

**LLM Client:** `get_gpt5_client()`

---

#### 12. `core/ir_llm_fixer.py`
**Purpose:** Fix IR issues using LLM

```python
# Line 113: Fix IR issues
response = self.llm.invoke(messages)
```

**Features:**
- ✅ IR structural fixes
- ✅ Timing tracking
- ✅ Token usage monitoring
- ✅ Dependency injection

**LLM Client:** Injected via constructor

---

#### 13. `core/ir_based_code_reviewer.py`
**Purpose:** Review code based on IR comparison

```python
# Line 244: Review IR-based code
response = self.llm.invoke(messages)
```

**Features:**
- ✅ IR comparison
- ✅ Semantic difference detection
- ✅ Dependency injection

**LLM Client:** Injected via constructor

---

#### 14. `core/cobol_program_summarizer.py`
**Purpose:** Summarize COBOL programs

```python
# Line 134: Generate summary
response = self.llm.invoke(messages)

# Line 411: Generate detailed summary
response = self.llm.invoke(messages)
```

**Features:**
- ✅ Brief and detailed summaries
- ✅ Processing time tracking
- ✅ Dependency injection

**LLM Client:** Injected via constructor

---

### 📁 Helper Files (2 files)

---

#### 15. `helpers/extract_global_context_cobol.py`
**Purpose:** Format COBOL context for LLM

```python
# Line 24: Import utility function
from helpers.extract_global_context_cobol import format_global_context_for_llm
```

**Features:**
- ℹ️ No direct LLM calls
- ℹ️ Utility function only
- ℹ️ Formats data for LLM prompts

**LLM Client:** N/A (utility)

---

#### 16. `utils/generate_ast_versions.py`
**Purpose:** Simplify AST for LLM processing

```python
# Lines 36, 65, 82, 153: Simplify AST
simplified_ast = simplify_ast_for_llm(ast_node, max_depth=6)
```

**Features:**
- ℹ️ No direct LLM calls
- ℹ️ Reduces AST complexity
- ℹ️ Token limit optimization

**LLM Client:** N/A (utility)

---

### 📁 Main Application (1 file)

---

#### 17. `main.py`
**Purpose:** Application entry point

```python
# Line 33: Import display function
from utils.llm_info_display import print_llm_info_box

# Lines 75-79: Display LLM configuration
console.llm_info_box(llm_provider, llm_model, llm_endpoint)
```

**Features:**
- ℹ️ No direct LLM calls
- ℹ️ Configuration display only
- ℹ️ Shows provider, model, endpoint

**LLM Client:** N/A (display only)

---

## Usage Pattern Summary

### Pattern 1: Direct Initialization (3 files)
```python
def __init__(self):
    self.llm = get_gpt5_client()
```
**Used in:** `cobol_summary_service.py`, `cobol_optimization_service.py`, `cobol_linting_service.py`

### Pattern 2: Dependency Injection (8 files)
```python
def __init__(self, llm_client=None):
    self.llm = llm_client or get_gpt5_client()
```
**Used in:** `cobol_unit_test_generation_service.py`, `java_code_generator.py`, `java_design_agent.py`, `ir_llm_fixer.py`, `ir_based_code_reviewer.py`, `cobol_program_summarizer.py`, `ir_based_refinement_service.py`

### Pattern 3: Multiple Clients (1 file)
```python
def __init__(self):
    self.llm = get_gpt5_client()
    self.alt_llm = get_gpt4_dev_client()
```
**Used in:** `cobol_code_refinement_service.py`

### Pattern 4: Local Variable (1 file)
```python
llm = get_gpt5_client()
response = llm.invoke(messages)
```
**Used in:** `cobol_conversion_service.py`

### Pattern 5: Utility Only (2 files)
No LLM calls, just utility functions for formatting data
**Used in:** `extract_global_context_cobol.py`, `generate_ast_versions.py`

### Pattern 6: Display Only (1 file)
No LLM calls, just configuration display
**Used in:** `main.py`

## Client Function Usage

| Client Function | Files | Purpose |
|----------------|-------|---------|
| `get_gpt5_client()` | 8 | Primary LLM for complex tasks (uses configured provider) |
| `get_gpt4_dev_client()` | 4 | Faster client for simpler tasks (backward compatible) |
| Injected | 6 | Flexible dependency injection |
| None | 3 | Utility/display only |

## Centralization Strategy

### Current State ✅
- Well-structured LLM module
- Multiple provider support
- Logging infrastructure in place
- Configuration management working

### Future Improvements 🔮
1. **Create LLM Service Facade**
   - Single entry point for all LLM calls
   - Caching layer for repeated prompts
   - Rate limiting per service
   - Cost tracking

2. **Standardize Patterns**
   - Use dependency injection everywhere
   - Remove local variable pattern
   - Consolidate multiple client usage

3. **Enhanced Monitoring**
   - Cost tracking per service
   - Usage dashboards
   - Anomaly alerts

4. **Performance Optimization**
   - Prompt caching
   - Request batching
   - Streaming responses

## Migration Path (When Ready)

### Phase 1: Documentation ✅ COMPLETE
- Document all LLM usage
- Identify patterns
- Create migration plan

### Phase 2: Create Facade (Future)
- Build LLM service facade
- Implement caching layer
- Add monitoring hooks

### Phase 3: Gradual Migration (Future)
- Migrate one service at a time
- Maintain backward compatibility
- Run A/B tests

### Phase 4: Cleanup (Future)
- Remove direct LLM calls
- Consolidate patterns
- Update documentation

## Key Findings

### ✅ Strengths
- Well-organized LLM infrastructure
- Multiple provider support
- Comprehensive logging
- Flexible client functions

### ⚠️ Areas for Improvement
- Inconsistent initialization patterns
- No prompt caching
- Limited cost tracking
- Scattered configuration

### 📊 Statistics
- **17 files** use LLM functionality
- **25+ LLM calls** across codebase
- **4 providers** supported (Azure OpenAI, OpenAI, AWS Bedrock, Gemini)
- **6 patterns** identified

## Recommendations

### Immediate (No Code Changes)
1. ✅ Document current state (this document)
2. Review logs for usage patterns
3. Validate configuration
4. Test fallback mechanisms

### Future (Requires Code Changes)
1. Create LLM service facade
2. Implement caching layer
3. Standardize on dependency injection
4. Add cost tracking per service

## Related Documentation

- **Requirements:** `.kiro/specs/llm-centralization/requirements.md`
- **Design:** `.kiro/specs/llm-centralization/design.md`
- **Configuration:** `backend_engine_cbl_java/config/config.yaml`
- **LLM Module:** `backend_engine_cbl_java/utils/llm/`

---

**Document Status:** Complete  
**Last Updated:** 2026-02-19  
**Maintainer:** Development Team  
**Review Cycle:** Quarterly or when LLM usage changes significantly
