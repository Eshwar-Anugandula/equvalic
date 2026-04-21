# Batch / JCL orchestration (generated)

This file summarizes how the **original JCL job** relates to generated Java.

## Design note

- **`JclBatchRunner`** (when generated) invokes program services in **batch_schedule** order inside **one** Spring Boot application for programs present in IR.
- **Per-program `CommandLineRunner`** classes may still exist for programs **not** folded into the consolidated JCL sequence, or when only a subset of steps is converted.
- For operations that need **strict OS/JCL semantics** (COND=, DD DISP=, …), chain processes externally (shell, Kubernetes steps, Spring Batch) using this order as the contract.

## Steps from `unified/batch_schedule.json` (raw)

1. `ORDVAL`
2. `ORDINV`

## Steps wired into `JclBatchRunner` (IR-backed)

1. **ORDINV** → program `ORDINV`

## JCL metadata keys (from analysis)

- `EXECUTE`
