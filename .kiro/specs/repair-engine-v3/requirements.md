# Requirements Document

## Introduction

Repair Engine V3 implements four accepted changes from the Retry Strategy V2 design review: (1) Error Root Cause Collapsing — collapse cascading compilation errors to their root causes before any fix attempt, reducing LLM usage by 60-70%; (2) Auto-Rollback on Regression — automatically restore the pre-retry snapshot when a retry increases error count; (3) Error Scope Guard — detect whether errors are method-local or class-level to decide whether to freeze working methods during retry; (4) Improved Stop Conditions — replace the current retry-count-only check with fix-rate-based stop logic.

## Glossary

- **Error_Collapser**: A new module (`core/error_collapser.py`) that groups cascading compilation errors by their root symbol and identifies primary vs derivative errors.
- **Error_Group**: A data structure representing a root cause symbol, its primary error, and all derivative errors caused by that root cause.
- **Root_Symbol**: The identifier (class name, package, variable) that a compilation error references. Multiple errors referencing the same Root_Symbol are derivatives of a single root cause.
- **Derivative_Error**: A compilation error that is a downstream consequence of a missing or broken Root_Symbol. Fixing the primary error eliminates Derivative_Errors without additional action.
- **Retry_Orchestrator**: The existing class in `core/retry_orchestrator.py` that coordinates the full retry lifecycle for a single failed program.
- **Snapshot_Manager**: The existing class in `core/snapshot_manager.py` that creates and restores disk-based snapshots of program module directories and reports.
- **Gate_D_Deep_Agent**: The existing class in `core/gate_d_deep_agent.py` that runs the observe-plan-act healing loop with compilation, error classification, and LLM-based repair.
- **Error_Family**: One of nine root-cause categories returned by `classify_error()`: IMPORT_POISON, TYPE_DRIFT, CONTRACT_MISMATCH, CONSTRUCTOR, ARITHMETIC, STUB_COLLISION, ANNOTATION, SYNTAX, OTHER.
- **Class_Level_Error**: An error with Error_Family IMPORT_POISON or MISSING_PACKAGE that affects the entire Java class, not a single method.
- **Method_Local_Error**: An error with Error_Family CONTRACT_MISMATCH, TYPE_DRIFT, CONSTRUCTOR, or ARITHMETIC that is scoped to a single method body.
- **Fix_Rate**: The ratio of errors fixed to total errors before a retry attempt, expressed as a percentage.
- **Retry_Strategy**: The existing module in `core/retry_strategy.py` that selects the optimal retry approach and captures pre-retry metrics.

## Requirements

### Requirement 1: Error Root Cause Collapsing

**User Story:** As a conversion operator, I want cascading compilation errors collapsed to their root causes before any fix attempt, so that the system fixes the fewest errors necessary and avoids wasting LLM calls on derivative errors.

#### Acceptance Criteria

1. WHEN a list of compilation errors is provided, THE Error_Collapser SHALL extract the Root_Symbol from each error message and group errors sharing the same Root_Symbol into a single Error_Group.
2. WHEN an Error_Group contains more than one error, THE Error_Collapser SHALL designate the first error as the primary error and all subsequent errors as Derivative_Errors.
3. THE Error_Collapser SHALL sort Error_Groups by derivative count in descending order, so that the root cause with the most cascading errors is fixed first.
4. WHEN the Error_Collapser receives an error message that does not contain a recognizable symbol reference, THE Error_Collapser SHALL place that error in its own Error_Group with zero Derivative_Errors.
5. WHEN the Error_Collapser receives an empty error list, THE Error_Collapser SHALL return an empty list of Error_Groups.
6. THE Error_Collapser SHALL produce a collapse summary containing the original error count, the collapsed root cause count, and the list of Root_Symbols with their derivative counts.
7. WHEN the Gate_D_Deep_Agent enters the observe phase, THE Gate_D_Deep_Agent SHALL invoke the Error_Collapser on the raw compilation errors before passing errors to the plan phase.
8. WHEN the Error_Collapser reduces the error count, THE Gate_D_Deep_Agent SHALL log the collapse ratio (e.g., "Collapsed 14 errors into 4 root causes").
9. THE Error_Collapser SHALL parse the Root_Symbol from "cannot find symbol" errors by extracting the symbol name from the "symbol:" portion of the javac message.
10. THE Error_Collapser SHALL parse the Root_Symbol from "package does not exist" errors by extracting the package name from the error message.
11. FOR ALL lists of compilation errors, collapsing then extracting all primary and derivative errors SHALL produce a set equal to the original error list (round-trip property — no errors lost or duplicated).

### Requirement 2: Auto-Rollback on Regression

**User Story:** As a conversion operator, I want the system to automatically rollback to the pre-retry snapshot when a retry increases the error count, so that I am never left with a worse result after a retry attempt.

#### Acceptance Criteria

1. WHEN the Retry_Orchestrator detects that the post-retry error count exceeds the pre-retry error count and a snapshot exists, THE Retry_Orchestrator SHALL invoke `Snapshot_Manager.restore_snapshot()` with the pre-retry snapshot ID.
2. WHEN an auto-rollback is performed, THE Retry_Orchestrator SHALL set `RetryResult.auto_rolled_back` to True and populate `RetryResult.rollback_reason` with a message containing the before and after error counts.
3. WHEN an auto-rollback is performed, THE Retry_Orchestrator SHALL log a warning message containing the program name, the before error count, and the after error count.
4. WHEN an auto-rollback is performed, THE Retry_Orchestrator SHALL set the wave plan status to the pre-retry status instead of marking the program as FAILED with the regressed error count.
5. IF the `Snapshot_Manager.restore_snapshot()` call fails during auto-rollback, THEN THE Retry_Orchestrator SHALL log the failure, set `RetryResult.auto_rolled_back` to False, and continue returning the RetryResult with `regression_detected` set to True.
6. WHEN the pre-retry error count is zero, THE Retry_Orchestrator SHALL skip auto-rollback logic regardless of the post-retry error count.
7. THE RetryResult dataclass SHALL include an `auto_rolled_back` field of type bool defaulting to False and a `rollback_reason` field of type Optional[str] defaulting to None.

### Requirement 3: Error Scope Guard

**User Story:** As a conversion operator, I want the system to detect whether compilation errors are method-local or class-level before freezing working methods, so that class-level errors trigger full regeneration instead of incorrectly freezing methods that depend on a broken import or package.

#### Acceptance Criteria

1. WHEN the Retry_Strategy `load_before_snapshot()` function captures pre-retry metrics, THE Retry_Strategy SHALL classify each error's Error_Family and determine whether the error set is class-level or method-local.
2. WHEN all errors in the error set have Error_Family IMPORT_POISON or Error_Family containing "package does not exist", THE Retry_Strategy SHALL set the scope field to "class_level" in the returned snapshot.
3. WHEN all errors in the error set have Error_Family CONTRACT_MISMATCH, TYPE_DRIFT, CONSTRUCTOR, or ARITHMETIC, THE Retry_Strategy SHALL set the scope field to "method_local" in the returned snapshot.
4. WHEN the error set contains a mix of class-level and method-local Error_Families, THE Retry_Strategy SHALL set the scope field to "class_level" (class-level errors take precedence).
5. WHEN the Retry_Orchestrator writes `retry_method_scope.json` and the error scope is "class_level", THE Retry_Orchestrator SHALL set `failed_methods` to an empty list and set `scope` to "class_level", signaling that all methods should be regenerated.
6. WHEN the Retry_Orchestrator writes `retry_method_scope.json` and the error scope is "method_local", THE Retry_Orchestrator SHALL populate `failed_methods` with only the methods that have errors and set `scope` to "method_local".
7. WHEN the error set is empty, THE Retry_Strategy SHALL set the scope field to "none".

### Requirement 4: Improved Stop Conditions

**User Story:** As a conversion operator, I want the retry system to stop when the fix rate drops below a meaningful threshold across consecutive retries, so that the system does not waste LLM credits on retries that produce negligible improvement.

#### Acceptance Criteria

1. THE Retry_Orchestrator SHALL track the fix rate for each retry attempt, computed as `(errors_before - errors_after) / errors_before` when `errors_before` is greater than zero.
2. WHEN the fix rate is below 10% for two consecutive retry attempts, THE Retry_Orchestrator SHALL raise a DiminishingReturnsWarning with a message containing the program name and the fix rates of the last two attempts.
3. WHEN the fix rate is 10% or above for the most recent retry attempt, THE Retry_Orchestrator SHALL allow the next retry to proceed.
4. THE Retry_Orchestrator SHALL persist fix rate history in the wave plan's retry history entries so that consecutive retry fix rates can be compared across separate `execute_retry()` invocations.
5. WHEN a retry results in a regression (negative fix rate), THE Retry_Orchestrator SHALL record a fix rate of 0% for that attempt in the retry history.
6. WHEN fewer than two retry attempts have been recorded for a program, THE Retry_Orchestrator SHALL skip the fix-rate-based stop condition check.
7. THE `_check_diminishing_returns()` method SHALL use fix rate history instead of only checking the retry count, replacing the current "if 3+ retries with errors remain: stop" logic.
