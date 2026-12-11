from __future__ import annotations

from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]


def test_bitbucket_source_registration_is_disabled_and_non_production():
    registry = yaml.safe_load(
        (ROOT / "sources" / "registry.yaml").read_text(encoding="utf-8")
    )
    source = next(
        item for item in registry["sources"]
        if item.get("id") == "popular-rules-source"
    )
    assert source["enabled"] is False

    matches = [
        item for item in source.get("rules", [])
        if (item.get("service") or item.get("name")) == "bitbucket"
    ]
    assert len(matches) == 1
    assert matches[0] == {
        "path": "generated/source/bitbucket/domains.txt",
        "name": "bitbucket",
        "service": "bitbucket",
        "local": "PRS_bitbucket.domains.txt",
        "enabled": False,
    }

    immutable = yaml.safe_load(
        (ROOT / "sources" / "immutable_registry.yaml").read_text(encoding="utf-8")
    )
    assert "bitbucket" not in immutable["bindings"]

    canonical = yaml.safe_load(
        (ROOT / "rule" / "_index.yaml").read_text(encoding="utf-8")
    )
    assert "bitbucket" not in (canonical.get("services") or {})
