# LLM Centralization - Implementation Plan

> **Status:** Ready for Implementation  
> **Date:** 2026-02-19  
> **Goal:** Centralize all LLM configuration and usage into `llm_config/` folder

## ⚠️ IMPORTANT NOTICE

This is a **MAJOR REFACTORING** that will:
- Move all LLM files to a new location
- Change imports in 17+ files
- Consolidate configuration
- Remove dead code

**Recommendation:** Implement this in a **separate branch** and test thoroughly before merging to production.

## 📋 What Needs to Be Done

### Phase 1: Create New Structure ✅ STARTED
- [x] Create `backend_engine_cbl_java/llm_config/` folder
- [x] Create `llm_config/__init__.py` with single export: `get_llm`
- [x] Create `llm_config/llm_config.yaml` with all LLM configuration
- [ ] Copy and adapt existing LLM files to new location
- [ ] Create `llm_config/llm_factory.py` with unified `get_llm()` function

### Phase 2: Update Configuration Loading
- [ ] Create `llm_config/config_loader.py` to load from `llm_config.yaml`
- [ ] Update all provider files to use new config loader
- [ ] Remove LLM configuration from `config/config.yaml`
- [ ] Add reference in `config/config.yaml` pointing to new location

### Phase 3: Create Unified LLM Factory
- [ ] Implement `get_llm()` function with:
  - Client caching (avoid recreating clients)
  - Configuration validation
  - Error handling
  - Fallback logic
  - Logging integration
- [ ] Support for dependency injection (optional `llm_client` parameter)
- [ ] Backward compatibility with existing patterns

### Phase 4: Update All Files (17 files)

#### Services Layer (8 files)
- [ ] `services/cobol_summary_service.py`
  - Change: `from utils.llm import get_gpt5_client` → `from llm_config import get_llm`
  - Change: `self.llm = get_gpt5_client()` → `self.llm = get_llm()`
  
- [ ] `services/cobol_unit_test_generation_service.py`
  - Change: `from utils.llm import get_gpt5_client` → `from llm_config import get_llm`
  - Change: `self.llm = llm_client or get_gpt5_client()` → `self.llm = llm_client or get_llm()`
  
- [ ] `services/cobol_conversion_service.py`
  - Change: Local variable `llm = get_gpt5_client()` → `llm = get_llm()`
  
- [ ] `services/cobol_code_refinement_service.py` ⚠️ COMPLEX
  - Currently uses TWO clients: `get_gpt5_client()` and `get_gpt4_dev_client()`
  - Strategy: Use `get_llm()` for primary, `get_llm(fast=True)` for alt
  
- [ ] `services/cobol_optimization_service.py`
  - Change: `from utils.llm import get_gpt4_dev_client` → `from llm_config import get_llm`
  - Change: `self.llm = get_gpt4_dev_client()` → `self.llm = get_llm(fast=True)`
  
- [ ] `services/cobol_linting_service.py`
  - Change: `from utils.llm import get_gpt4_dev_client` → `from llm_config import get_llm`
  - Change: `self.llm = get_gpt4_dev_client()` → `self.llm = get_llm(fast=True)`
  
- [ ] `services/cobol_issues_analysis_service.py`
  - Change: `from utils.llm import get_gpt4_dev_client` → `from llm_config import get_llm`
  - Change: `self.llm = get_gpt4_dev_client()` → `self.llm = get_llm(fast=True)`
  
- [ ] `services/ir_based_refinement_service.py`
  - Change: Pass `get_llm()` to sub-components

#### Core Layer (5 files)
- [ ] `core/java_code_generator.py`
  - Update imports and use `get_llm()` if client not injected
  
- [ ] `core/java_design_agent.py`
  - Update imports and use `get_llm()` if client not injected
  
- [ ] `core/java_code_reviewer.py`
  - Change: `from utils.llm import get_gpt5_client` → `from llm_config import get_llm`
  - Change: `self.llm = get_gpt5_client()` → `self.llm = get_llm()`
  
- [ ] `core/ir_llm_fixer.py`
  - Update to use `get_llm()` if client not injected
  
- [ ] `core/ir_based_code_reviewer.py`
  - Update to use `get_llm()` if client not injected
  
- [ ] `core/cobol_program_summarizer.py`
  - Update to use `get_llm()` if client not injected

#### Supporting Files (3 files)
- [ ] `main.py`
  - Update: `from utils.llm_info_display import print_llm_info_box` → `from llm_config.display import print_llm_info`
  
- [ ] `utils/llm_logging.py`
  - No changes needed (used by llm_config internally)
  
- [ ] `utils/llm_info_display.py`
  - Move to `llm_config/display.py`
  - Update to read from `llm_config.yaml`

### Phase 5: Remove Dead Code
- [ ] Scan all files for unused LLM imports
- [ ] Remove: `from utils.llm import ...` if not used
- [ ] Remove: `from langchain_core.messages import ...` if not used
- [ ] Delete old `utils/llm/` folder (after confirming all migrations)
- [ ] Clean up any orphaned configuration

### Phase 6: Testing
- [ ] Test each service individually
- [ ] Test provider switching (Azure OpenAI, OpenAI, AWS Bedrock, Gemini)
- [ ] Test fallback logic
- [ ] Test with missing configuration
- [ ] Test with invalid API keys
- [ ] Run full integration tests

### Phase 7: Documentation
- [ ] Update all LLM documentation files
- [ ] Create migration guide for developers
- [ ] Update README with new import pattern
- [ ] Document `get_llm()` function API

## 🎯 New API Design

### Single Function: `get_llm()`

```python
from llm_config import get_llm

# Basic usage (uses configured provider)
llm = get_llm()

# Fast mode (for simple tasks)
llm = get_llm(fast=True)

# Specific provider
llm = get_llm(provider="openai")

# Specific model
llm = get_llm(model="gpt-4o")

# Disable logging
llm = get_llm(enable_logging=False)

# Dependency injection support
def __init__(self, llm_client=None):
    self.llm = llm_client or get_llm()
```

### Configuration Structure

```
backend_engine_cbl_java/
├── llm_config/                    # NEW: Centralized LLM configuration
│   ├── __init__.py                # Exports: get_llm
│   ├── llm_config.yaml            # All LLM configuration
│   ├── config_loader.py           # Load llm_config.yaml
│   ├── llm_factory.py             # Main get_llm() function
│   ├── client.py                  # Client wrapper (from utils/llm)
│   ├── providers.py               # Provider implementations
│   ├── logging_wrapper.py         # Logging wrapper
│   ├── errors.py                  # Error handling
│   └── display.py                 # LLM info display (from utils)
│
├── config/
│   └── config.yaml                # Main config (LLM section removed)
│
└── utils/
    ├── llm/                       # TO BE DELETED after migration
    └── llm_logging.py             # Keep (used by llm_config)
```

## 🔄 Migration Strategy

### Option 1: Big Bang (Not Recommended)
- Implement all changes at once
- High risk of breaking things
- Difficult to debug if issues arise

### Option 2: Gradual Migration (Recommended)
1. Create new `llm_config/` structure
2. Keep old `utils/llm/` working
3. Migrate one service at a time
4. Test after each migration
5. Remove old structure when all migrations complete

### Option 3: Parallel Running (Safest)
1. Create new `llm_config/` structure
2. Make `utils/llm/` import from `llm_config/` internally
3. Both old and new imports work
4. Gradually update imports
5. Remove old structure when ready

## ⚠️ Risks and Mitigation

### Risk 1: Breaking Existing Functionality
**Mitigation:**
- Implement in separate branch
- Comprehensive testing before merge
- Keep old structure until fully migrated

### Risk 2: Import Errors
**Mitigation:**
- Update all imports systematically
- Use IDE find/replace for consistency
- Test imports in each file

### Risk 3: Configuration Issues
**Mitigation:**
- Validate configuration loading
- Test with different providers
- Provide clear error messages

### Risk 4: Performance Degradation
**Mitigation:**
- Implement client caching
- Benchmark before and after
- Monitor LLM call times

## 📝 Implementation Checklist

Before starting:
- [ ] Create backup branch
- [ ] Review all 17 files that need updates
- [ ] Understand current LLM usage patterns
- [ ] Plan testing strategy

During implementation:
- [ ] Follow phases in order
- [ ] Test after each phase
- [ ] Document any issues encountered
- [ ] Keep track of files updated

After implementation:
- [ ] Run full test suite
- [ ] Test all LLM providers
- [ ] Update documentation
- [ ] Create migration guide
- [ ] Merge to main branch

## 🚀 Next Steps

1. **Review this plan** with team
2. **Create implementation branch**
3. **Start with Phase 1** (create new structure)
4. **Implement `get_llm()` function** (Phase 3)
5. **Migrate one service** as proof of concept
6. **Test thoroughly**
7. **Continue with remaining files**
8. **Clean up and document**

## 📞 Questions to Answer

1. **When to implement?** - Needs dedicated time, not during active development
2. **Who will implement?** - Needs someone familiar with the codebase
3. **How to test?** - Need comprehensive test plan
4. **Rollback plan?** - Keep old structure until fully validated

## 💡 Benefits After Implementation

- ✅ Single import: `from llm_config import get_llm`
- ✅ All configuration in one place
- ✅ Easy to switch providers
- ✅ Client caching for performance
- ✅ Consistent error handling
- ✅ No dead code
- ✅ Production-ready structure

---

**Status:** Plan Complete - Ready for Implementation  
**Estimated Effort:** 4-8 hours (depending on testing thoroughness)  
**Risk Level:** Medium (major refactoring, but well-documented)  
**Recommendation:** Implement in separate branch with thorough testing
