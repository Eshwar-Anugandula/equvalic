import json


def test_load_gate_d_feedback_prompt_is_run_scoped_by_default(tmp_path):
    from core.gate_d_feedback import (
        GATE_D_FEEDBACK_FILENAME,
        load_gate_d_feedback_prompt,
    )

    artifacts_dir = tmp_path / "artifacts"
    output_dir = tmp_path / "output"
    artifacts_dir.mkdir()
    output_dir.mkdir()

    (artifacts_dir / GATE_D_FEEDBACK_FILENAME).write_text(
        json.dumps({"prompt_text": "old-artifact-feedback"}),
        encoding="utf-8",
    )

    assert load_gate_d_feedback_prompt(
        output_dir=output_dir,
        artifacts_dir=artifacts_dir,
    ) == ""

    (output_dir / GATE_D_FEEDBACK_FILENAME).write_text(
        json.dumps({"prompt_text": "current-run-feedback"}),
        encoding="utf-8",
    )

    assert load_gate_d_feedback_prompt(
        output_dir=output_dir,
        artifacts_dir=artifacts_dir,
    ) == "current-run-feedback"

    assert load_gate_d_feedback_prompt(
        output_dir=output_dir,
        artifacts_dir=artifacts_dir,
        include_artifacts_dir=True,
    ) == "current-run-feedback"


def test_gate_d_integration_threads_scoped_governor_files(monkeypatch, tmp_path):
    import core.gate_d_integration as gate_d_integration

    captured = {}

    class FakeGovernor:
        def __init__(self, max_iterations, max_llm_attempts_per_error, persistence_file=None):
            captured["gate_d_persistence"] = persistence_file

    class FakeFieldDiscovery:
        def __init__(self, *args, **kwargs):
            pass

    class FakeSemanticHealer:
        def __init__(self, *args, **kwargs):
            pass

    class FakeResolver:
        def __init__(self, *args, **kwargs):
            pass

    class FakeHealingModule:
        def __init__(self, *args, **kwargs):
            pass

    class FakeTypeEngine:
        def __init__(self, *args, **kwargs):
            captured["gate_c_persistence"] = kwargs.get("llm_governor_persistence_file")

    monkeypatch.setattr(gate_d_integration, "GateDLLMGovernor", FakeGovernor)
    monkeypatch.setattr(gate_d_integration, "LLMFieldDiscovery", FakeFieldDiscovery)
    monkeypatch.setattr(gate_d_integration, "SemanticLogicHealer", FakeSemanticHealer)
    monkeypatch.setattr(gate_d_integration, "LLMErrorResolver", FakeResolver)
    monkeypatch.setattr(gate_d_integration, "PostCompilationHealingModule", FakeHealingModule)
    monkeypatch.setattr(gate_d_integration, "AutomaticTypeConsistencyEngine", FakeTypeEngine)
    monkeypatch.setattr(gate_d_integration, "_check_maven_mode", lambda preference=None: ("local", True))

    gate_d_path = str(tmp_path / "run-state" / "gate_d_llm_governor_data.json")
    gate_c_path = str(tmp_path / "run-state" / "gate_d_llm_usage_data.json")

    gate_d_integration.GateDIntegration(
        config={},
        llm_governor_persistence_file=gate_d_path,
        gate_c_llm_governor_persistence_file=gate_c_path,
    )

    assert captured["gate_d_persistence"] == gate_d_path
    assert captured["gate_c_persistence"] == gate_c_path
