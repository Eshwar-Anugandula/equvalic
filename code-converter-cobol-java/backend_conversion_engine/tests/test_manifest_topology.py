"""Tests for manifest-derived Spring / topology helpers."""

from core.manifest_topology import (
    derive_jpa_scan_packages,
    derive_scan_base_packages,
    effective_maven_topology,
)


def test_effective_topology_consolidated_wins():
    m = {"conversion_contract": {"maven_topology": "classic"}}
    assert effective_maven_topology(m, "BALQUERY") == "consolidated"


def test_effective_topology_from_manifest():
    m = {"conversion_contract": {"maven_topology": "consolidated"}}
    assert effective_maven_topology(m, None) == "consolidated"
    assert effective_maven_topology({}, None) == "classic"


def test_derive_scan_includes_manifest_service_package():
    manifest = {
        "classes": [
            {
                "name": "BalqueryService",
                "type": "SERVICE",
                "module": "util-module",
                "package": "com.company.util.service",
                "mapped_from": "BALQUERY",
            },
            {
                "name": "AccountRecord",
                "type": "DOMAIN",
                "module": "shared-module",
                "package": "com.company.shared.model",
                "mapped_from": "ACCOUNT",
            },
        ]
    }
    gid = "com.company.cobolconversion"
    pkgs = derive_scan_base_packages(manifest, gid, "BALQUERY")
    assert f"{gid}.main" in pkgs
    assert "com.company.util.service" in pkgs
    assert "com.company.shared.model" in pkgs
    assert f"{gid}.shared.model" in pkgs
    assert f"{gid}.shared.repository" in pkgs


def test_derive_jpa_defaults():
    manifest = {"classes": []}
    e, r = derive_jpa_scan_packages(manifest, "com.foo", None)
    assert e == ["com.foo.shared.model"]
    assert r == ["com.foo.shared.repository"]


def test_derive_jpa_scan_includes_canonical_shared_roots_alongside_manifest_packages():
    manifest = {
        "classes": [
            {
                "name": "Inventory",
                "type": "DOMAIN",
                "module": "shared-module",
                "package": "com.company.shared.model",
                "mapped_from": "ORDINV",
            },
            {
                "name": "InventoryRepository",
                "type": "REPOSITORY",
                "module": "shared-module",
                "package": "com.company.shared.repository",
                "mapped_from": "ORDINV",
            },
        ]
    }

    e, r = derive_jpa_scan_packages(manifest, "com.company.cobolconversion", "ORDINV")

    assert "com.company.shared.model" in e
    assert "com.company.shared.repository" in r
    assert "com.company.cobolconversion.shared.model" in e
    assert "com.company.cobolconversion.shared.repository" in r
