# LLM Usage Centralization - Design Document

## 1. Executive Summary

This document provides a comprehensive analysis of LLM usage across the `backend_engine_cbl_java` codebase and proposes a strategy for centralizing LLM management. Currently, 17 files directly use LLM functionality through various patterns. The goal is to document this usage and provide a clear path toward centralization without breaking existing functionality.

## 2. Current Architecture

### 2.1 LLM Infrastructure Overview

```
backend_engine_cbl_java/
├── utils/llm/                    # Core LLM module
│   ├── client.py                 # Main client wrapper
│   ├── providers.py              # Provider implementations
│   ├── logging_wrapper.py        # Logging wrapper
│   ├── errors.py                 # Error handling
│   └── __init__.py               # Public API
├── utils/
│   ├── llm_logging.py            # LLM call logging
│   └── llm_info_display.py       # Configuration display
└── config/
    └── config_loader.py          # Configuration management
```

### 2.2 LLM Client Functions

The system provides several client functions:

1. **`get_client(provider, model, enable_logging)`** - Generic client getter
2. **`get_gpt5_client(enable_logging)`** - Primary client (uses configured provider)
3. **`get_gpt4_dev_client(enable_logging)`** - Development client (backward compatible)
4. **`get_gpt4_test_client(enable_logging)`** - Test client (backward compatible)

### 2.3 Supported Providers

- **Azure OpenAI** - Primary provider, uses GPT-4o
- **OpenAI** - Direct OpenAI API, uses gpt-5.2-2025-12-11
- **AWS Bedrock** - AWS managed service, uses Claude models
- **Gemini** - Google's Gemini models

## 3. Detailed LLM Usage Mapping

### 3.1 Services Layer (7 files)

#### File 1: `services/cobol_summary_service.py`
**Purpose:** Generate summaries of COBOL programs

| Line | Code | LLM Client | Purpose |
|------|------|------------|---------|
| 22 | `self.llm = get_gpt5_client()` | Primary | Initialize main client |
| 102 | `response = self.llm.invoke(messages)` | Primary | Generate summary |
| 175 | `response = self._fallback_llm.invoke(messages)` | Fallback | Retry on failure |
| 209 | `response = self._fallback_llm.invoke(messages)` | Fallback | OpenAI fallback |

**Key Features:**
- Implements fallback logic (Azure → OpenAI)
- Tracks LLM timing
- Handles rate limiting and connection errors
- Logs all LLM interactions

**Prompt Pattern:**
```python
system_prompt = "You are a COBOL code analyzer..."
user_prompt = f"Analyze this COBOL program:\n{cobol_code}"
messages = [SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)]
```

---

#### File 2: `services/cobol_unit_test_generation_service.py`
**Purpose:** Generate JUnit tests for converted Java classes

| Line | Code | LLM Client | Purpose |
|------|------|------------|---------|
| 96 | `self.llm = llm_client or get_gpt5_client()` | Primary | Initialize with DI |
| 425 | `response = self.llm.invoke(messages)` | Primary | Generate Java tests |
| 613 | `cobol_response = self.llm.invoke(cobol_messages)` | Primary | Generate COBOL tests |

**Key Features:**
- Supports dependency injection
- Generates both Java and COBOL tests
- Tracks token usage and timing
- Validates generated test code

**Prompt Pattern:**
```python
system_prompt = "You are a Java test generation expert..."
user_prompt = f"Generate JUnit tests for:\n{java_code}"
messages = [SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)]
```

---

#### File 3: `services/cobol_conversion_service.py`
**Purpose:** Convert COBOL code to Java

| Line | Code | LLM Client | Purpose |
|------|------|------------|---------|
| 556 | `response = llm.invoke(messages)` | Local var | Convert COBOL block |
| 1105 | `response = llm.invoke(messages)` | Local var | Generate Java code |

**Key Features:**
- Uses local LLM variable (not instance variable)
- Implements retry logic for rate limits
- Handles chunked conversion for large files
- Tracks conversion metrics

**Prompt Pattern:**
```python
system_prompt = "You are a COBOL to Java conversion expert..."
user_prompt = f"Convert this COBOL:\n{cobol_code}\nContext:\n{context}"
messages = [SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)]
```

---

#### File 4: `services/cobol_code_refinement_service.py`
**Purpose:** Refine and fix generated Java code

| Line | Code | LLM Client | Purpose |
|------|------|------------|---------|
| 74 | `response = self.alt_llm.invoke(messages)` | GPT-4 Dev | Quick analysis |
| 167 | `response = self.llm.invoke(messages)` | Primary | Fix compilation errors |
| 271 | `response = self.alt_llm.invoke(messages)` | GPT-4 Dev | Fix Spring issues |
| 353 | `response = self.alt_llm.invoke(messages)` | GPT-4 Dev | Review code |
| 762 | `response = self.llm.invoke(messages)` | Primary | Apply instructions |

**Key Features:**
- Uses TWO different LLM clients (primary + alt)
- `self.llm` = `get_gpt5_client()` for complex tasks
- `self.alt_llm` = `get_gpt4_dev_client()` for faster analysis
- Tracks timing for each call
- Handles JSON parsing from responses

**Prompt Patterns:**
- Compilation fix: "Fix these compilation errors..."
- Spring fix: "Fix Spring Boot issues..."
- Code review: "Review this Java code..."

---

#### File 5: `services/cobol_optimization_service.py`
**Purpose:** Optimize generated Java code

| Line | Code | LLM Client | Purpose |
|------|------|------------|---------|
| 78 | `response = self.llm.invoke(messages)` | GPT-4 Dev | Optimize code |

**Key Features:**
- Uses GPT-4 Dev client for faster responses
- Focuses on performance optimization
- Returns JSON with optimization suggestions

**Prompt Pattern:**
```python
system_prompt = "You are a Java optimization expert..."
user_prompt = f"Optimize this code:\n{java_code}"
```

---

#### File 6: `services/cobol_linting_service.py`
**Purpose:** Lint and validate Java code

| Line | Code | LLM Client | Purpose |
|------|------|------------|---------|
| 79 | `response = self.llm.invoke(messages)` | GPT-4 Dev | Lint code |

**Key Features:**
- Uses GPT-4 Dev client
- Returns JSON with linting issues
- Categorizes issues by severity

**Prompt Pattern:**
```python
system_prompt = "You are a Java code linter..."
user_prompt = f"Lint this code:\n{java_code}"
```

---

#### File 7: `services/cobol_issues_analysis_service.py`
**Purpose:** Analyze code issues and suggest fixes

| Line | Code | LLM Client | Purpose |
|------|------|------------|---------|
| 107 | `response = self.llm.invoke(messages)` | GPT-4 Dev | Analyze issues |

**Key Features:**
- Uses GPT-4 Dev client
- Analyzes compilation and runtime issues
- Suggests fixes with explanations

---

#### File 8: `services/ir_based_refinement_service.py`
**Purpose:** Refine code based on IR (Intermediate Representation) comparison

| Line | Code | LLM Client | Purpose |
|------|------|------------|---------|
| 39-40 | `self.llm_client = llm_client` | Injected | Store client |
| 43 | `IRDifferenceFixer(llm_client=llm_client)` | Injected | Pass to fixer |

**Key Features:**
- Uses dependency injection pattern
- Passes LLM client to sub-components
- No direct LLM calls in this file

---

### 3.2 Core Layer (5 files)

#### File 9: `core/java_code_generator.py`
**Purpose:** Generate Java code from COBOL IR

| Line | Code | LLM Client | Purpose |
|------|------|------------|---------|
| 2261 | `response = self.llm.invoke(messages)` | Injected | Generate Java class |

**Key Features:**
- Accepts LLM client via constructor
- Generates complete Java classes
- Handles imports and package structure
- Fixes common LLM mistakes (wrong imports)

**Prompt Pattern:**
```python
system_prompt = "You are a Java code generator..."
user_prompt = f"Generate Java class from IR:\n{ir_json}"
```

---

#### File 10: `core/java_design_agent.py`
**Purpose:** Design Java architecture from COBOL

| Line | Code | LLM Client | Purpose |
|------|------|------------|---------|
| 971 | `response = self.llm.invoke(messages)` | Injected | Design architecture |

**Key Features:**
- Accepts LLM client via constructor
- Designs package structure
- Determines class relationships
- Creates architectural blueprints

---

#### File 11: `core/java_code_reviewer.py`
**Purpose:** Review generated Java code for quality

| Line | Code | LLM Client | Purpose |
|------|------|------------|---------|
| 504 | `response = self.llm.invoke(messages)` | Primary | Review code quality |
| 668 | `response = self.llm.invoke(messages)` | Primary | Check Spring annotations |
| 872 | `response = self.llm.invoke(messages)` | Primary | Validate structure |

**Key Features:**
- Uses `get_gpt5_client()` directly
- Multiple review passes
- Returns JSON with issues and suggestions

---

#### File 12: `core/ir_llm_fixer.py`
**Purpose:** Fix IR (Intermediate Representation) issues using LLM

| Line | Code | LLM Client | Purpose |
|------|------|------------|---------|
| 113 | `response = self.llm.invoke(messages)` | Injected | Fix IR issues |

**Key Features:**
- Accepts LLM client via constructor
- Fixes structural IR problems
- Tracks timing and token usage

---

#### File 13: `core/ir_based_code_reviewer.py`
**Purpose:** Review code based on IR comparison

| Line | Code | LLM Client | Purpose |
|------|------|------------|---------|
| 244 | `response = self.llm.invoke(messages)` | Injected | Review IR-based code |

**Key Features:**
- Accepts LLM client via constructor
- Compares generated code with IR
- Identifies semantic differences

---

#### File 14: `core/cobol_program_summarizer.py`
**Purpose:** Summarize COBOL programs

| Line | Code | LLM Client | Purpose |
|------|------|------------|---------|
| 134 | `response = self.llm.invoke(messages)` | Injected | Generate summary |
| 411 | `response = self.llm.invoke(messages)` | Injected | Generate detailed summary |

**Key Features:**
- Accepts LLM client via constructor
- Generates both brief and detailed summaries
- Tracks processing time

---

### 3.3 Helper Files (2 files)

#### File 15: `helpers/extract_global_context_cobol.py`
**Purpose:** Format COBOL context for LLM consumption

| Line | Code | LLM Client | Purpose |
|------|------|------------|---------|
| 24 | `format_global_context_for_llm()` | N/A | Utility function |

**Key Features:**
- No direct LLM calls
- Formats data for LLM prompts
- Utility function only

---

#### File 16: `utils/generate_ast_versions.py`
**Purpose:** Simplify AST for LLM processing

| Line | Code | LLM Client | Purpose |
|------|------|------------|---------|
| 36, 65, 82, 153 | `simplify_ast_for_llm()` | N/A | Utility function |

**Key Features:**
- No direct LLM calls
- Reduces AST complexity for token limits
- Utility function only

---

### 3.4 Main Application (1 file)

#### File 17: `main.py`
**Purpose:** Application entry point

| Line | Code | LLM Client | Purpose |
|------|------|------------|---------|
| 33 | `from utils.llm_info_display import print_llm_info_box` | N/A | Display only |
| 75-79 | `console.llm_info_box(...)` | N/A | Show config |

**Key Features:**
- No direct LLM calls
- Displays LLM configuration at startup
- Shows provider, model, endpoint info

---

## 4. LLM Usage Patterns Analysis

### 4.1 Pattern Distribution

| Pattern | Count | Files |
|---------|-------|-------|
| Direct Initialization | 3 | `cobol_summary_service.py`, `cobol_optimization_service.py`, `cobol_linting_service.py` |
| Dependency Injection | 8 | `cobol_unit_test_generation_service.py`, `java_code_generator.py`, `java_design_agent.py`, etc. |
| Multiple Clients | 1 | `cobol_code_refinement_service.py` |
| Local Variable | 1 | `cobol_conversion_service.py` |
| Utility Only | 2 | `extract_global_context_cobol.py`, `generate_ast_versions.py` |
| Display Only | 1 | `main.py` |

### 4.2 Client Usage Distribution

| Client Function | Count | Purpose |
|----------------|-------|---------|
| `get_gpt5_client()` | 8 | Primary LLM for complex tasks |
| `get_gpt4_dev_client()` | 4 | Faster client for simpler tasks |
| Injected | 6 | Flexible dependency injection |
| None (utility) | 3 | No LLM calls |

## 5. Centralization Strategy

### 5.1 Proposed Architecture

```
┌─────────────────────────────────────────┐
│         Application Layer               │
│  (Services, Core, Helpers)              │
└──────────────┬──────────────────────────┘
               │
               ↓
┌─────────────────────────────────────────┐
│      LLM Service Facade (NEW)           │
│  - Unified interface                    │
│  - Request routing                      │
│  - Caching layer                        │
│  - Rate limiting                        │
│  - Cost tracking                        │
└──────────────┬──────────────────────────┘
               │
               ↓
┌─────────────────────────────────────────┐
│      Current LLM Module                 │
│  - Client management                    │
│  - Provider abstraction                 │
│  - Logging wrapper                      │
└─────────────────────────────────────────┘
```

### 5.2 Centralization Benefits

1. **Single Point of Control**
   - All LLM calls go through one service
   - Easy to implement cross-cutting concerns
   - Consistent error handling

2. **Enhanced Monitoring**
   - Track all LLM usage in one place
   - Aggregate metrics and costs
   - Identify optimization opportunities

3. **Improved Testability**
   - Mock LLM service for testing
   - Consistent test patterns
   - Easier to write unit tests

4. **Better Resource Management**
   - Implement caching strategies
   - Rate limiting per service
   - Connection pooling

### 5.3 Migration Strategy

**Phase 1: Documentation (Current)**
- Document all LLM usage ✓
- Identify patterns ✓
- Create migration plan ✓

**Phase 2: Create Facade (Future)**
- Build LLM service facade
- Implement caching layer
- Add monitoring hooks

**Phase 3: Gradual Migration (Future)**
- Migrate one service at a time
- Maintain backward compatibility
- Run A/B tests

**Phase 4: Cleanup (Future)**
- Remove direct LLM calls
- Consolidate patterns
- Update documentation

## 6. Recommendations

### 6.1 Immediate Actions (No Code Changes)

1. **Document Current State** ✓
   - This document serves as the complete reference
   - Share with team for review
   - Use as basis for future decisions

2. **Establish Monitoring Baseline**
   - Current logging is already in place
   - Review logs to understand usage patterns
   - Identify high-cost operations

3. **Review Configuration**
   - Ensure all services use correct providers
   - Validate API keys and endpoints
   - Test fallback mechanisms

### 6.2 Future Improvements (Requires Code Changes)

1. **Create LLM Service Facade**
   - Single entry point for all LLM calls
   - Implement caching for repeated prompts
   - Add rate limiting per service

2. **Standardize Patterns**
   - Use dependency injection everywhere
   - Remove local variable pattern
   - Consolidate multiple client usage

3. **Enhance Monitoring**
   - Add cost tracking per service
   - Implement usage dashboards
   - Set up alerts for anomalies

4. **Optimize Performance**
   - Cache common prompts
   - Batch similar requests
   - Use streaming for long responses

## 7. Technical Debt

### 7.1 Current Issues

1. **Inconsistent Patterns**
   - Mix of initialization styles
   - Some services use multiple clients
   - Local variables vs instance variables

2. **Limited Caching**
   - No prompt caching
   - Repeated calls for same input
   - Opportunity for cost savings

3. **Scattered Configuration**
   - LLM settings in multiple places
   - Hard to change provider globally
   - Inconsistent timeout handling

### 7.2 Proposed Solutions

1. **Standardize on Dependency Injection**
   - All services accept `llm_client` parameter
   - Default to `get_gpt5_client()` if not provided
   - Easy to mock for testing

2. **Implement Caching Layer**
   - Cache based on prompt hash
   - TTL-based expiration
   - Configurable per service

3. **Centralize Configuration**
   - All LLM settings in `config.yaml`
   - Single source of truth
   - Easy to update

## 8. Conclusion

The codebase has a well-structured LLM infrastructure with 17 files using LLM functionality. The current implementation is functional but could benefit from centralization. This document provides a complete map of LLM usage and a clear strategy for future improvements.

**Key Takeaways:**
- 17 files use LLM functionality
- 4 different client functions in use
- 4 distinct usage patterns identified
- Clear path to centralization defined
- No immediate code changes required

**Next Steps:**
1. Review this document with stakeholders
2. Decide on centralization timeline
3. Prioritize improvements based on business value
4. Begin implementation when ready
