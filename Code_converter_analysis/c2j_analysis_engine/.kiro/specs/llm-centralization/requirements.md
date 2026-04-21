# LLM Usage Centralization - Requirements

## 1. Overview

This specification documents all LLM usage across the `backend_engine_cbl_java` codebase and provides a strategy for centralizing LLM calls to a single, manageable location.

## 2. Current State Analysis

### 2.1 LLM Infrastructure Files

**Core LLM Module** (`backend_engine_cbl_java/utils/llm/`)
- `client.py` - Main client wrapper providing `get_client()`, `get_gpt5_client()`, etc.
- `providers.py` - Provider implementations (Azure OpenAI, OpenAI, AWS Bedrock, Gemini)
- `logging_wrapper.py` - Wraps LLM calls with logging functionality
- `errors.py` - Error handling and classification
- `__init__.py` - Public API exports

**Supporting Files**
- `utils/llm_logging.py` - LLM call logging infrastructure
- `utils/llm_info_display.py` - Display LLM configuration info
- `config/config_loader.py` - Configuration management

### 2.2 Files Using LLM (17 files total)

#### Services Layer (7 files)
1. **`services/cobol_summary_service.py`**
   - Lines: 22, 102, 175, 209
   - Usage: `self.llm.invoke(messages)` with fallback logic
   - Purpose: Generate COBOL program summaries
   - LLM Client: `get_gpt5_client()`

2. **`services/cobol_unit_test_generation_service.py`**
   - Lines: 96, 425, 613
   - Usage: `self.llm.invoke(messages)`
   - Purpose: Generate JUnit tests for Java classes
   - LLM Client: `get_gpt5_client()`

3. **`services/cobol_conversion_service.py`**
   - Lines: 556, 1105
   - Usage: `llm.invoke(messages)` with retry logic
   - Purpose: Convert COBOL to Java code
   - LLM Client: Local variable from `get_gpt5_client()`

4. **`services/cobol_code_refinement_service.py`**
   - Lines: 74, 167, 271, 353, 762
   - Usage: `self.llm.invoke()` and `self.alt_llm.invoke()`
   - Purpose: Refine and fix Java code
   - LLM Clients: Both `get_gpt5_client()` and `get_gpt4_dev_client()`

5. **`services/cobol_optimization_service.py`**
   - Lines: 78
   - Usage: `self.llm.invoke(messages)`
   - Purpose: Optimize Java code
   - LLM Client: `get_gpt4_dev_client()`

6. **`services/cobol_linting_service.py`**
   - Lines: 79
   - Usage: `self.llm.invoke(messages)`
   - Purpose: Lint and validate Java code
   - LLM Client: `get_gpt4_dev_client()`

7. **`services/cobol_issues_analysis_service.py`**
   - Lines: 107
   - Usage: `self.llm.invoke(messages)`
   - Purpose: Analyze code issues
   - LLM Client: `get_gpt4_dev_client()`

8. **`services/ir_based_refinement_service.py`**
   - Lines: 39-40, 43
   - Usage: Passes `llm_client` to `IRDifferenceFixer`
   - Purpose: Refine code based on IR comparison
   - LLM Client: Injected dependency

#### Core Layer (5 files)
9. **`core/java_code_generator.py`**
   - Lines: 2261
   - Usage: `self.llm.invoke(messages)`
   - Purpose: Generate Java code from COBOL
   - LLM Client: Injected via constructor

10. **`core/java_design_agent.py`**
    - Lines: 971
    - Usage: `self.llm.invoke(messages)`
    - Purpose: Design Java architecture
    - LLM Client: Injected via constructor

11. **`core/java_code_reviewer.py`**
    - Lines: 504, 668, 872
    - Usage: `self.llm.invoke(messages)`
    - Purpose: Review generated Java code
    - LLM Client: `get_gpt5_client()`

12. **`core/ir_llm_fixer.py`**
    - Lines: 113
    - Usage: `self.llm.invoke(messages)`
    - Purpose: Fix IR (Intermediate Representation) issues
    - LLM Client: Injected via constructor

13. **`core/ir_based_code_reviewer.py`**
    - Lines: 244
    - Usage: `self.llm.invoke(messages)`
    - Purpose: Review code based on IR
    - LLM Client: Injected via constructor

14. **`core/cobol_program_summarizer.py`**
    - Lines: 134, 411
    - Usage: `self.llm.invoke(messages)`
    - Purpose: Summarize COBOL programs
    - LLM Client: Injected via constructor

#### Helper Files (2 files)
15. **`helpers/extract_global_context_cobol.py`**
    - Lines: 24
    - Usage: Import only - `format_global_context_for_llm()`
    - Purpose: Format context for LLM consumption
    - LLM Client: N/A (utility function)

16. **`utils/generate_ast_versions.py`**
    - Lines: 36, 65, 82, 153
    - Usage: `simplify_ast_for_llm()` function
    - Purpose: Simplify AST for LLM processing
    - LLM Client: N/A (utility function)

#### Main Application (1 file)
17. **`main.py`**
    - Lines: 33, 75-79
    - Usage: Display LLM info only, no actual calls
    - Purpose: Show LLM configuration at startup
    - LLM Client: N/A (display only)

## 3. User Stories

### 3.1 As a Developer
**I want** to understand where and how LLMs are being used in the codebase
**So that** I can maintain, debug, and optimize LLM usage effectively

**Acceptance Criteria:**
- Complete documentation of all LLM usage locations
- Clear mapping of which files use which LLM clients
- Understanding of the purpose of each LLM call

### 3.2 As a System Architect
**I want** to centralize LLM calls to a single management layer
**So that** I can:
- Switch LLM providers easily
- Monitor and log all LLM usage
- Implement rate limiting and cost controls
- Apply consistent error handling

**Acceptance Criteria:**
- All LLM calls go through a centralized service
- Configuration changes affect all LLM usage
- Consistent logging and monitoring
- Single point for implementing cross-cutting concerns

### 3.3 As a DevOps Engineer
**I want** to track LLM costs and usage patterns
**So that** I can optimize spending and performance

**Acceptance Criteria:**
- All LLM calls are logged with metadata
- Usage statistics are easily accessible
- Cost tracking is implemented
- Performance metrics are captured

## 4. Functional Requirements

### 4.1 Documentation Requirements
- **FR-1.1**: Document all 17 files that use LLM functionality
- **FR-1.2**: Map each LLM call to its line number and purpose
- **FR-1.3**: Identify which LLM client is used in each location
- **FR-1.4**: Document the prompt patterns used in each service

### 4.2 Centralization Strategy Requirements
- **FR-2.1**: Design a centralized LLM service layer
- **FR-2.2**: Define standard interfaces for LLM operations
- **FR-2.3**: Create migration path from current to centralized approach
- **FR-2.4**: Ensure backward compatibility during migration

### 4.3 Monitoring Requirements
- **FR-3.1**: Log all LLM calls with context (file, line, purpose)
- **FR-3.2**: Track token usage per call
- **FR-3.3**: Measure response times
- **FR-3.4**: Capture error rates and types

## 5. Non-Functional Requirements

### 5.1 Performance
- **NFR-1.1**: LLM centralization should not add >50ms overhead per call
- **NFR-1.2**: Logging should be asynchronous to avoid blocking

### 5.2 Maintainability
- **NFR-2.1**: Code should follow DRY principles
- **NFR-2.2**: Clear separation of concerns
- **NFR-2.3**: Easy to add new LLM providers

### 5.3 Reliability
- **NFR-3.1**: Graceful fallback when LLM is unavailable
- **NFR-3.2**: Retry logic for transient failures
- **NFR-3.3**: Circuit breaker pattern for repeated failures

## 6. Current LLM Usage Patterns

### 6.1 Pattern 1: Direct Initialization
```python
def __init__(self):
    self.llm = get_gpt5_client()
```
**Used in:** `cobol_summary_service.py`

### 6.2 Pattern 2: Dependency Injection
```python
def __init__(self, llm_client=None):
    self.llm = llm_client or get_gpt5_client()
```
**Used in:** `cobol_unit_test_generation_service.py`, `java_code_generator.py`

### 6.3 Pattern 3: Multiple Clients
```python
def __init__(self):
    self.llm = get_gpt5_client()
    self.alt_llm = get_gpt4_dev_client()
```
**Used in:** `cobol_code_refinement_service.py`

### 6.4 Pattern 4: Local Variable
```python
llm = get_gpt5_client()
response = llm.invoke(messages)
```
**Used in:** `cobol_conversion_service.py`

## 7. Constraints

### 7.1 Technical Constraints
- Must maintain existing API contracts
- Cannot break existing functionality
- Must support multiple LLM providers (Azure OpenAI, OpenAI, AWS Bedrock, Gemini)

### 7.2 Business Constraints
- No downtime during migration
- Gradual rollout preferred over big-bang approach
- Must maintain audit trail of all changes

## 8. Dependencies

### 8.1 External Dependencies
- `langchain_openai` - Azure OpenAI and OpenAI clients
- `langchain_aws` - AWS Bedrock client
- `langchain_google_genai` - Gemini client
- `langchain_core` - Message types and base classes

### 8.2 Internal Dependencies
- `config/config_loader.py` - Configuration management
- `utils/system_logging.py` - System logging
- `utils/llm_logging.py` - LLM-specific logging

## 9. Out of Scope

The following are explicitly out of scope for this specification:
- Changing LLM providers or models
- Optimizing prompt engineering
- Implementing new LLM features
- Performance tuning of individual services
- Changing business logic of services

## 10. Success Criteria

This specification is successful when:
1. Complete documentation exists showing all LLM usage
2. Clear strategy is defined for centralization
3. Migration path is documented
4. No existing functionality is broken
5. All stakeholders understand the current state and future direction
