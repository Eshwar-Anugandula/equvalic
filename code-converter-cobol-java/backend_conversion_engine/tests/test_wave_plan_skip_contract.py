from core.wave_plan_consumer import _skip_standalone_cobol_ir_wave


def test_skip_uses_requires_ir_false():
    assert _skip_standalone_cobol_ir_wave(
        {"execution_env": "BATCH", "requires_ir": False, "conversion_mode": "cobol_ir"}
    )


def test_skip_uses_conversion_mode():
    assert _skip_standalone_cobol_ir_wave({"execution_env": "BATCH", "conversion_mode": "jcl_dialect"})


def test_skip_legacy_execution_env_jcl():
    assert _skip_standalone_cobol_ir_wave({"execution_env": "JCL"})


def test_no_skip_cobol_ir_batch():
    assert not _skip_standalone_cobol_ir_wave(
        {"execution_env": "BATCH", "requires_ir": True, "conversion_mode": "cobol_ir"}
    )


def test_no_skip_legacy_online_without_new_fields():
    assert not _skip_standalone_cobol_ir_wave({"execution_env": "ONLINE"})
