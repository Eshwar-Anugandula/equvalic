"""Tests for shared java_scaffold_preview (dry-run FQN planning)."""

from shared.java_scaffold_preview import build_java_scaffold_preview


def test_build_java_scaffold_detects_duplicate_fqn():
    manifest = {
        "classes": [
            {
                "name": "DupService",
                "type": "SERVICE",
                "package": "com.x.util.service",
                "mapped_from": "P1",
            },
            {
                "name": "DupService",
                "type": "SERVICE",
                "package": "com.x.util.service",
                "mapped_from": "P2",
            },
        ]
    }
    out = build_java_scaffold_preview(
        manifest,
        group_id="com.x",
        ir_program_names=["P1", "P2"],
        classification_report=None,
        cics_resources=None,
        batch_schedule=None,
    )
    assert out["collision_count"] >= 1
    fqns = {c["fqn"] for c in out["collisions"]}
    assert "com.x.util.service.DupService" in fqns


def test_service_from_manifest_not_duplicated_with_convention():
    manifest = {
        "classes": [
            {
                "name": "HelloService",
                "type": "SERVICE",
                "package": "com.example.hello",
                "mapped_from": "HELLO",
            }
        ]
    }
    out = build_java_scaffold_preview(
        manifest,
        group_id="com.example",
        ir_program_names=["HELLO"],
        classification_report=None,
        cics_resources=None,
        batch_schedule=None,
    )
    svc = [u for u in out["units"] if u.get("kind") == "SERVICE"]
    assert len(svc) == 1
    assert svc[0]["fqn"] == "com.example.hello.HelloService"
