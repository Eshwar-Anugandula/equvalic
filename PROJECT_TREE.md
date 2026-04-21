# Project Tree - code_converter

```
code_converter/
├── Root scripts (_*.py)
│   ├── _append_models.py
│   ├── _check_unknown.py
│   ├── _fix_enum.py
│   ├── _fix_models.py
│   ├── _fix_serialization.py
│   ├── _fix_to_dict.py
│   ├── _insert_exec_classes.py
│   ├── _insert_placeholder.py
│   ├── _patch_models.py
│   ├── _redefines_methods.py
│   ├── _test_platform_config.py
│   ├── _verify_serialization.py
│   ├── _verify_task32.py
│   ├── _write_b8.py
│   ├── _write_gate_b_tests.py
│   └── _write_test.py
│
├── .kiro/specs/          # Spec/design docs (12 subdirs)
├── .pytest_cache/        # Pytest cache
├── .hypothesis/          # Hypothesis testing cache
│
├── Code_converter_analysis/
│   ├── buff/
│   └── c2j_analysis_engine/
│       ├── .git/         # Nested git repo
│       ├── .kiro/
│       ├── .vscode/
│       ├── backend_engine_cbl_java/
│       │   ├── .env
│       │   ├── api/, config/, core/, generators/, modules/, parsers/, etc.
│       │   └── logs/
│       ├── samples_for_testing/
│       └── (test scripts, reports, etc.)
│
├── code-converter-cobol-java/
│   ├── .git/             # Nested git repo
│   ├── architecture/
│   ├── backend_conversion_engine/
│   │   ├── .env
│   │   ├── api/, core/, generators/, modules/, reviewer_agent/, etc.
│   │   ├── logs/
│   │   └── output/
│   ├── frontend/
│   └── samples_for_testing/
│
├── ir-schema/
│   ├── ir_schema/
│   ├── ir_schema.egg-info/
│   └── tests/
│
├── shared/
│   ├── cobol_platform_shared.egg-info/
│   ├── schemas/
│   └── (platform_config, artifact_validator, etc.)
│
├── test_fixtures/
│   └── analysis/
│
├── tests/
│   ├── integration/
│   └── (unit tests)
│
├── platform_config.json
├── pyproject.toml
├── README.md
└── (design docs: *.md)
```

**Approximate:** 81+ directories, 244+ files
