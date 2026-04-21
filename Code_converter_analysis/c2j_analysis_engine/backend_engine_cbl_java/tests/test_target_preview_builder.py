import json
import tempfile
from pathlib import Path
import sys


# Ensure the backend root is on PYTHONPATH when pytest rootdir differs.
BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


def test_target_preview_builder_endpoints_and_types():
    from modules.analysis.target_preview import build_target_preview

    with tempfile.TemporaryDirectory() as td:
        out = Path(td)
        (out / "analysis" / "unified").mkdir(parents=True, exist_ok=True)

        classification_report = {
            "programs_by_environment": {
                "Batch": ["batch-job-1"],
                "CICS": ["ACCTINQ"],
            },
            "control_flow_patterns": {
                "batch_jobs": [
                    {
                        "job_name": "batch-job-1",
                        "program": "batch-job-1",
                    }
                ]
            },
        }
        (out / "analysis" / "classification_report.json").write_text(
            json.dumps(classification_report), encoding="utf-8"
        )

        unified_architecture = {
            "base_package": "com.company.cobol",
            "modules": [
                {"name": "shared-module", "type": "SHARED"},
                {"name": "main-module", "type": "MAIN"},
            ],
        }
        (out / "analysis" / "unified" / "unified_architecture.json").write_text(
            json.dumps(unified_architecture), encoding="utf-8"
        )

        cics_resources = {
            "transactions": [
                {"name": "ACCT", "program": "ACCTINQ", "inferred": True}
            ],
        }
        (out / "analysis" / "unified" / "cics_resources.json").write_text(
            json.dumps(cics_resources), encoding="utf-8"
        )

        bms_maps = {
            "mapsets": [
                {
                    "mapset": "ACCTMAP",
                    "maps": [
                        {
                            "name": "ACCTSCR",
                            "fields": [
                                {"name": "F1", "pic": "X(10)", "java_name": "f1"}
                            ],
                            "programs": ["ACCTINQ"],
                        }
                    ],
                }
            ]
        }
        (out / "analysis" / "unified" / "bms_maps.json").write_text(
            json.dumps(bms_maps), encoding="utf-8"
        )

        preview = build_target_preview(output_dir=out, project_name="testproj")
        assert preview["meta"]["project_name"] == "testproj"
        assert preview["meta"].get("preview_schema_version") == "1.2"
        lc = preview["meta"].get("layout_contract") or {}
        assert lc.get("layout_binding") == "advisory"
        assert lc.get("canonical_artifact") == "resolved_layout.json"
        assert "javaScaffoldDryRun" in preview
        assert preview["javaScaffoldDryRun"].get("unit_count", 0) >= 0
        assert "rest_controller" in (preview["meta"].get("generator_templates") or {})

        assert isinstance(preview.get("not_projected"), list)

        endpoints = preview["endpoints"]
        paths = {(e.get("http") or {}).get("path") for e in endpoints if e.get("http")}

        # CICS gateway
        assert "/api/cics/acct" in paths
        # Online execute + health
        assert "/api/acctinq/execute" in paths
        assert "/api/acctinq/health" in paths

        # Ensure BMS DTO typing is selected for execute()
        exec_ep = next(
            e for e in endpoints
            if (e.get("http") or {}).get("path") == "/api/acctinq/execute"
        )
        assert exec_ep["requestType"]
        assert exec_ep["requestType"].endswith("MapDto")
        assert exec_ep["responseType"] == exec_ep["requestType"]
        assert exec_ep.get("confidence") in ("high", "medium")
        assert isinstance(exec_ep.get("evidence"), list) and exec_ep["evidence"]

        # Batch jobs should be surfaced as disabled documentation entries
        batch_eps = [e for e in endpoints if e.get("category") == "BATCH"]
        assert len(batch_eps) == 1
        assert batch_eps[0]["enabled"] is False
        assert batch_eps[0].get("confidence") == "high"
        assert isinstance(batch_eps[0].get("evidence"), list) and batch_eps[0]["evidence"]

        mods = (preview.get("folderStructure") or {}).get("modules") or []
        assert mods and mods[0].get("evidence")

