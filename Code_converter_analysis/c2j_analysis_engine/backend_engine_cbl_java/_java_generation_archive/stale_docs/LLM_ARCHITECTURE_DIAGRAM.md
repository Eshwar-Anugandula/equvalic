# LLM Architecture Diagram

> **Visual representation of LLM usage across backend_engine_cbl_java**

## High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                     Application Layer                           │
│                                                                   │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐          │
│  │   Services   │  │     Core     │  │   Helpers    │          │
│  │   (8 files)  │  │  (5 files)   │  │  (2 files)   │          │
│  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘          │
│         │                  │                  │                   │
└─────────┼──────────────────┼──────────────────┼──────────────────┘
          │                  │                  │
          │ LLM Calls        │ LLM Calls        │ Utility Functions
          │                  │                  │
          ↓                  ↓                  ↓
┌─────────────────────────────────────────────────────────────────┐
│                    LLM Client Layer                              │
│                                                                   │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │  utils/llm/client.py                                      │  │
│  │  ┌────────────────┐  ┌────────────────┐  ┌─────────────┐│  │
│  │  │ get_client()   │  │get_gpt5_client()│  │get_gpt4_dev │││  │
│  │  │                │  │                 │  │  _client()  │││  │
│  │  └────────┬───────┘  └────────┬────────┘  └──────┬──────┘│  │
│  └───────────┼───────────────────┼──────────────────┼────────┘  │
│              │                   │                  │            │
└──────────────┼───────────────────┼──────────────────┼────────────┘
               │                   │                  │
               ↓                   ↓                  ↓
┌─────────────────────────────────────────────────────────────────┐
│                   Provider Layer                                 │
│                                                                   │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐          │
│  │Azure OpenAI  │  │   OpenAI     │  │ AWS Bedrock  │          │
│  │   (GPT-4o)   │  │(gpt-5.2-2025)│  │   (Claude)   │          │
│  └──────────────┘  └──────────────┘  └──────────────┘          │
│                                                                   │
│  ┌──────────────┐                                                │
│  │    Gemini    │                                                │
│  │ (gemini-pro) │                                                │
│  └──────────────┘                                                │
└─────────────────────────────────────────────────────────────────┘
```

## Services Layer Detail

```
Services Layer (8 files)
├── cobol_summary_service.py
│   ├── Client: get_gpt5_client()
│   ├── Pattern: Direct Init
│   ├── Calls: 4 (lines 22, 102, 175, 209)
│   └── Features: Fallback logic, timing, rate limiting
│
├── cobol_unit_test_generation_service.py
│   ├── Client: get_gpt5_client() or injected
│   ├── Pattern: Dependency Injection
│   ├── Calls: 3 (lines 96, 425, 613)
│   └── Features: Java & COBOL test generation
│
├── cobol_conversion_service.py
│   ├── Client: get_gpt5_client() (local var)
│   ├── Pattern: Local Variable
│   ├── Calls: 2 (lines 556, 1105)
│   └── Features: Retry logic, chunked conversion
│
├── cobol_code_refinement_service.py ⭐ COMPLEX
│   ├── Clients: get_gpt5_client() + get_gpt4_dev_client()
│   ├── Pattern: Multiple Clients
│   ├── Calls: 5 (lines 74, 167, 271, 353, 762)
│   └── Features: Dual client strategy, timing per call
│
├── cobol_optimization_service.py
│   ├── Client: get_gpt4_dev_client()
│   ├── Pattern: Direct Init
│   ├── Calls: 1 (line 78)
│   └── Features: Fast optimization
│
├── cobol_linting_service.py
│   ├── Client: get_gpt4_dev_client()
│   ├── Pattern: Direct Init
│   ├── Calls: 1 (line 79)
│   └── Features: Code quality checks
│
├── cobol_issues_analysis_service.py
│   ├── Client: get_gpt4_dev_client()
│   ├── Pattern: Direct Init
│   ├── Calls: 1 (line 107)
│   └── Features: Issue analysis
│
└── ir_based_refinement_service.py
    ├── Client: Injected
    ├── Pattern: Dependency Injection
    ├── Calls: 0 direct (passes to sub-components)
    └── Features: IR comparison refinement
```

## Core Layer Detail

```
Core Layer (5 files)
├── java_code_generator.py
│   ├── Client: Injected
│   ├── Pattern: Dependency Injection
│   ├── Calls: 1 (line 2261)
│   └── Features: Complete Java class generation
│
├── java_design_agent.py
│   ├── Client: Injected
│   ├── Pattern: Dependency Injection
│   ├── Calls: 1 (line 971)
│   └── Features: Architecture design
│
├── java_code_reviewer.py
│   ├── Client: get_gpt5_client()
│   ├── Pattern: Direct Init
│   ├── Calls: 3 (lines 504, 668, 872)
│   └── Features: Multiple review passes
│
├── ir_llm_fixer.py
│   ├── Client: Injected
│   ├── Pattern: Dependency Injection
│   ├── Calls: 1 (line 113)
│   └── Features: IR structural fixes
│
├── ir_based_code_reviewer.py
│   ├── Client: Injected
│   ├── Pattern: Dependency Injection
│   ├── Calls: 1 (line 244)
│   └── Features: IR comparison review
│
└── cobol_program_summarizer.py
    ├── Client: Injected
    ├── Pattern: Dependency Injection
    ├── Calls: 2 (lines 134, 411)
    └── Features: Brief & detailed summaries
```

## Client Function Flow

```
Application Code
      │
      ↓
┌─────────────────────────────────────┐
│  get_gpt5_client()                  │
│  get_gpt4_dev_client()              │
│  get_client(provider, model)        │
└─────────────┬───────────────────────┘
              │
              ↓
┌─────────────────────────────────────┐
│  get_provider(provider_name)        │
│  - Reads config                     │
│  - Returns provider instance        │
└─────────────┬───────────────────────┘
              │
              ↓
┌─────────────────────────────────────┐
│  Provider.get_client(model)         │
│  - Creates LangChain client         │
│  - Applies configuration            │
└─────────────┬───────────────────────┘
              │
              ↓
┌─────────────────────────────────────┐
│  LoggingLLMWrapper (optional)       │
│  - Wraps client with logging        │
│  - Tracks timing, tokens, errors    │
└─────────────┬───────────────────────┘
              │
              ↓
┌─────────────────────────────────────┐
│  LangChain Client                   │
│  - ChatOpenAI                       │
│  - AzureChatOpenAI                  │
│  - ChatBedrock                      │
│  - ChatGoogleGenerativeAI           │
└─────────────────────────────────────┘
```

## LLM Invocation Flow

```
Service/Core Module
      │
      ↓
┌─────────────────────────────────────┐
│  Prepare Messages                   │
│  - SystemMessage (role/instructions)│
│  - HumanMessage (task/code)         │
└─────────────┬───────────────────────┘
              │
              ↓
┌─────────────────────────────────────┐
│  self.llm.invoke(messages)          │
└─────────────┬───────────────────────┘
              │
              ↓
┌─────────────────────────────────────┐
│  LoggingLLMWrapper.invoke()         │
│  - Start timing                     │
│  - Log request                      │
└─────────────┬───────────────────────┘
              │
              ↓
┌─────────────────────────────────────┐
│  LangChain Client.invoke()          │
│  - Send to LLM provider             │
│  - Wait for response                │
└─────────────┬───────────────────────┘
              │
              ↓
┌─────────────────────────────────────┐
│  LoggingLLMWrapper (continued)      │
│  - Log response                     │
│  - Track tokens                     │
│  - Calculate timing                 │
└─────────────┬───────────────────────┘
              │
              ↓
┌─────────────────────────────────────┐
│  Return Response                    │
│  - response.content                 │
└─────────────────────────────────────┘
```

## Pattern Distribution

```
┌─────────────────────────────────────────────────────────┐
│                  Usage Patterns                         │
├─────────────────────────────────────────────────────────┤
│                                                          │
│  Direct Initialization (3 files)                        │
│  ████████████████░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░ 18%   │
│                                                          │
│  Dependency Injection (8 files)                         │
│  ████████████████████████████████████████████░░░ 47%   │
│                                                          │
│  Multiple Clients (1 file)                              │
│  ██████░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░ 6%    │
│                                                          │
│  Local Variable (1 file)                                │
│  ██████░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░ 6%    │
│                                                          │
│  Utility Only (2 files)                                 │
│  ████████████░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░ 12%   │
│                                                          │
│  Display Only (1 file)                                  │
│  ██████░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░ 6%    │
│                                                          │
└─────────────────────────────────────────────────────────┘
```

## Client Type Distribution

```
┌─────────────────────────────────────────────────────────┐
│              Client Function Usage                      │
├─────────────────────────────────────────────────────────┤
│                                                          │
│  get_gpt5_client() - 8 files                            │
│  ████████████████████████████████████████████░░░ 47%   │
│                                                          │
│  get_gpt4_dev_client() - 4 files                        │
│  ████████████████████████░░░░░░░░░░░░░░░░░░░░░░ 24%   │
│                                                          │
│  Injected - 6 files                                     │
│  ████████████████████████████████░░░░░░░░░░░░░░ 35%   │
│                                                          │
│  None (utility/display) - 3 files                       │
│  ██████████████░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░ 18%   │
│                                                          │
└─────────────────────────────────────────────────────────┘
```

## Layer Distribution

```
┌─────────────────────────────────────────────────────────┐
│              Files by Layer                             │
├─────────────────────────────────────────────────────────┤
│                                                          │
│  Services Layer - 8 files                               │
│  ████████████████████████████████████████████░░░ 47%   │
│                                                          │
│  Core Layer - 5 files                                   │
│  ██████████████████████████████░░░░░░░░░░░░░░░░ 29%   │
│                                                          │
│  Helpers - 2 files                                      │
│  ████████████░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░ 12%   │
│                                                          │
│  Main App - 1 file                                      │
│  ██████░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░ 6%    │
│                                                          │
└─────────────────────────────────────────────────────────┘
```

## Fallback Logic (cobol_summary_service.py)

```
┌─────────────────────────────────────┐
│  Primary LLM Call                   │
│  (Azure OpenAI / Configured)        │
└─────────────┬───────────────────────┘
              │
              ↓
         ┌────────┐
         │Success?│
         └───┬────┘
             │
      ┌──────┴──────┐
      │             │
     Yes            No
      │             │
      ↓             ↓
   Return      ┌─────────────────────┐
   Result      │ Check Error Type    │
               └─────────┬───────────┘
                         │
                    ┌────┴────┐
                    │         │
              Rate Limit   Connection
                    │         │
                    ↓         ↓
              ┌─────────────────────┐
              │ Fallback to OpenAI  │
              └─────────┬───────────┘
                        │
                        ↓
                   ┌────────┐
                   │Success?│
                   └───┬────┘
                       │
                ┌──────┴──────┐
                │             │
               Yes            No
                │             │
                ↓             ↓
             Return      Raise Error
             Result
```

## Dual Client Strategy (cobol_code_refinement_service.py)

```
┌─────────────────────────────────────────────────────────┐
│  cobol_code_refinement_service.py                       │
├─────────────────────────────────────────────────────────┤
│                                                          │
│  ┌────────────────────┐    ┌────────────────────┐     │
│  │  Primary Client    │    │   Alt Client       │     │
│  │  get_gpt5_client() │    │get_gpt4_dev_client()│     │
│  │                    │    │                    │     │
│  │  For complex tasks │    │  For fast analysis │     │
│  └─────────┬──────────┘    └─────────┬──────────┘     │
│            │                          │                 │
│            ↓                          ↓                 │
│  ┌──────────────────┐      ┌──────────────────┐       │
│  │ Fix compilation  │      │ Quick analysis   │       │
│  │ errors (line 167)│      │ (line 74)        │       │
│  └──────────────────┘      └──────────────────┘       │
│                                                          │
│  ┌──────────────────┐      ┌──────────────────┐       │
│  │ Apply custom     │      │ Fix Spring issues│       │
│  │ instructions     │      │ (line 271)       │       │
│  │ (line 762)       │      └──────────────────┘       │
│  └──────────────────┘                                   │
│                             ┌──────────────────┐       │
│                             │ Code review      │       │
│                             │ (line 353)       │       │
│                             └──────────────────┘       │
│                                                          │
└─────────────────────────────────────────────────────────┘
```

## Proposed Centralization Architecture (Future)

```
┌─────────────────────────────────────────────────────────────────┐
│                     Application Layer                           │
│  (Services, Core, Helpers - No direct LLM imports)              │
└─────────────┬───────────────────────────────────────────────────┘
              │
              ↓
┌─────────────────────────────────────────────────────────────────┐
│                  LLM Service Facade (NEW)                        │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐          │
│  │   Caching    │  │ Rate Limiting│  │Cost Tracking │          │
│  └──────────────┘  └──────────────┘  └──────────────┘          │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐          │
│  │   Routing    │  │  Monitoring  │  │Circuit Breaker│         │
│  └──────────────┘  └──────────────┘  └──────────────┘          │
└─────────────┬───────────────────────────────────────────────────┘
              │
              ↓
┌─────────────────────────────────────────────────────────────────┐
│                   Current LLM Module                             │
│  (Client management, Provider abstraction, Logging)              │
└─────────────────────────────────────────────────────────────────┘
```

## Key Metrics

```
┌─────────────────────────────────────────────────────────┐
│                    Statistics                           │
├─────────────────────────────────────────────────────────┤
│  Total Files:                    17                     │
│  Files with Direct Calls:        14                     │
│  Utility/Display Files:          3                      │
│  Total LLM Invocations:          25+                    │
│  Services Using LLM:             8                      │
│  Core Modules Using LLM:         5                      │
│  Supported Providers:            4                      │
│  Client Functions:               4                      │
│  Usage Patterns:                 6                      │
└─────────────────────────────────────────────────────────┘
```

## Related Documentation

- **Quick Reference:** `LLM_QUICK_REFERENCE.md`
- **Detailed Map:** `LLM_USAGE_MAP.md`
- **Requirements:** `.kiro/specs/llm-centralization/requirements.md`
- **Design:** `.kiro/specs/llm-centralization/design.md`

---

**Last Updated:** 2026-02-19  
**Purpose:** Visual reference for LLM architecture and usage patterns
