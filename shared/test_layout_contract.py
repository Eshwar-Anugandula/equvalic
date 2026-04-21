"""Tests for layout_contract (analysis preview + conversion resolved)."""

from pathlib import Path

from shared.layout_contract import (
    LAYOUT_CONTRACT_VERSION,
    build_resolved_layout_document,
    project_folder_structure,
    target_preview_meta_layout_contract,
)


def test_project_folder_structure_shape():
    ua = {
        "base_package": "com.example.proj",
        "modules": [
            {"name": "shared-module", "type": "SHARED"},
        ],
    }
    fs = project_folder_structure(ua, "myproj")
    assert fs["root"] == "myproj_converted"
    assert len(fs["modules"]) == 1
    assert fs["modules"][0]["paths"]["srcMainJava"].endswith(
        "shared-module/src/main/java/com/example/proj/shared"
    )


def test_resolved_layout_from_files():
    files = [
        "shared-module/src/main/java/com/acme/shared/dto/Foo.java",
        "BANKCICS-module/src/main/java/com/acme/util/service/Svc.java",
    ]
    doc = build_resolved_layout_document(
        output_dir=Path("/out/repo"),
        project_name="p",
        base_package="com.acme",
        files_written=files,
    )
    assert doc["layout_contract_version"] == LAYOUT_CONTRACT_VERSION
    assert doc["layout_binding"] == "canonical"
    assert doc["produced_by"] == "conversion_engine"
    assert doc["base_package"] == "com.acme"
    names = {m["name"] for m in doc["modules"]}
    assert names == {"BANKCICS-module", "shared-module"}


def test_target_preview_meta():
    meta = target_preview_meta_layout_contract()
    assert meta["layout_contract_version"] == LAYOUT_CONTRACT_VERSION
    assert meta["layout_binding"] == "advisory"
    assert "resolved_layout.json" in meta["canonical_artifact"]
