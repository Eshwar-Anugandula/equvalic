import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

sys.modules.setdefault("shared", MagicMock())
sys.modules.setdefault("shared.path_resolver", MagicMock())
sys.modules.setdefault("shared.platform_config", MagicMock())
sys.modules.setdefault("api", MagicMock())
sys.modules.setdefault("api.app", MagicMock())

from core.wave_plan_consumer import WavePlanConsumer


def _make_consumer(tmp_path: Path) -> WavePlanConsumer:
    wave_plan = tmp_path / "wave_plan.json"
    wave_plan.write_text(json.dumps({"waves": [], "conversion_statuses": {}}), encoding="utf-8")
    return WavePlanConsumer(
        wave_plan_path=str(wave_plan),
        artifacts_base_dir=str(tmp_path / "artifacts"),
        output_base_dir=str(tmp_path / "output"),
    )


def test_merge_compilation_status_updates_flat_and_nested_entries(tmp_path):
    consumer = _make_consumer(tmp_path)
    consumer._wave_plan = {
        "waves": [
            {
                "wave_id": "wave_1",
                "programs": [{"program_name": "PROGA", "status": "NOT_STARTED"}],
            }
        ],
        "conversion_statuses": {},
    }

    consumer._update_status("PROGA", "CONVERTED")
    consumer._merge_compilation_status(
        "PROGA",
        {
            "programs": {
                "PROGA": {
                    "compilation_status": "PASS",
                    "compilation_errors": 0,
                    "healing_attempts": 2,
                    "phase1_pass": True,
                    "phase2_pass": False,
                    "errors": [],
                }
            }
        },
    )

    flat = consumer._wave_plan["conversion_statuses"]["PROGA"]
    nested = consumer._wave_plan["waves"][0]["programs"][0]

    assert flat["status"] == "CONVERTED"
    assert flat["compilation_status"] == "PASS"
    assert flat["healing_attempts"] == 2
    assert flat["phase1_pass"] is True
    assert flat["phase2_pass"] is False

    assert nested["compilation_status"] == "PASS"
    assert nested["compilation_errors"] == 0
    assert nested["phase1_pass"] is True
    assert nested["phase2_pass"] is False


def test_record_module_install_status_updates_flat_and_nested_entries(tmp_path):
    consumer = _make_consumer(tmp_path)
    consumer._wave_plan = {
        "waves": [
            {
                "wave_id": "wave_1",
                "programs": [{"program_name": "PROGA", "status": "CONVERTED"}],
            }
        ],
        "conversion_statuses": {},
    }

    consumer._update_status("PROGA", "CONVERTED")
    consumer._record_module_install_status(
        "PROGA", False, "maven_executable_not_found"
    )

    flat = consumer._wave_plan["conversion_statuses"]["PROGA"]
    nested = consumer._wave_plan["waves"][0]["programs"][0]

    assert flat["module_install_ok"] is False
    assert flat["module_install_reason"] == "maven_executable_not_found"
    assert nested["module_install_ok"] is False
    assert nested["module_install_reason"] == "maven_executable_not_found"


def test_get_summary_failure_reason_detects_compile_failure():
    reason = WavePlanConsumer._get_summary_failure_reason(
        "PROGA",
        {
            "maven_compile_ok": False,
            "compilation_report": {},
        },
    )
    assert reason == "Gate D Maven compile failed for PROGA"


def test_get_summary_failure_reason_detects_test_failure():
    reason = WavePlanConsumer._get_summary_failure_reason(
        "PROGA",
        {
            "maven_compile_ok": True,
            "test_result": {"success": False, "return_code": 1},
        },
    )
    assert reason == "Gate E tests failed for PROGA (return_code=1)"
