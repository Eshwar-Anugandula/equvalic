# Gate C (`core/gate_c/`)

## Scope

**Gate C** (`AutomaticTypeConsistencyEngine`) fixes **deterministic** compilation problems in generated Java: type alignment, imports, PIC X, structural issues, and a **fast javac → final Maven** convergence loop. It does **not** run the Gate D LLM governor, field discovery, or `PostCompilationHealingModule` semantic regeneration.

## Gate C vs Gate D

| Concern | Gate C | Gate D |
|--------|--------|--------|
| Primary goal | Compile-clean via pattern fixers + convergence | Semantic healing, IR-grounded LLM fixes, governor |
| LLM | Optional RCA only inside Gate C convergence | Core path (field discovery, RCA, deep agent) |
| Invocation | Phase 8 optional (`full_engine_in_phase8`), and inside `GateDIntegration` before Gate D steps | Phase 9 / `GateDIntegration` / `GateDDeepAgent` |
| Post-compilation healing module | **Not** called here (see `engine.py` note) | **Yes** |

Logs: Gate C lines are prefixed with `[GATE-C]`; Gate D uses `[Gate D]` / deep-agent tags. If both run, Gate C should finish deterministic passes before Gate D adds LLM-driven edits.

## Legacy mixin

`_method_library.py` remains a **deprecated** bucket of delegated methods. **New** fix logic should live in `type_fixers`, `structural_fixers`, `cics_fixers`, `compatibility_fixers`, or `convergence.py` — not new methods in `_method_library.py`.

## Configuration

See `config_resolver.py` and `generation.gate_c` in `generation_config.yaml`.
