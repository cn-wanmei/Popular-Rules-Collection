from __future__ import annotations

from pathlib import Path

import yaml


def test_post_handoff_binding_sync_installs_round_trip_yaml_writer() -> None:
    root = Path(__file__).resolve().parents[1]
    workflow = yaml.safe_load(
        (root / ".github" / "workflows" / "post-handoff-binding-sync.yml").read_text(encoding="utf-8")
    )
    steps = workflow["jobs"]["sync"]["steps"]
    install = next(item for item in steps if item.get("name") == "Install comment-preserving YAML dependencies")
    assert "ruamel.yaml==0.18.17" in install.get("run", "")


def test_post_handoff_sync_checkout_is_shallow_and_sparse() -> None:
    root = Path(__file__).resolve().parents[1]
    workflow = yaml.safe_load(
        (root / ".github" / "workflows" / "post-handoff-binding-sync.yml").read_text(encoding="utf-8")
    )
    steps = workflow["jobs"]["sync"]["steps"]
    checkout = next(item for item in steps if str(item.get("uses", "")).startswith("actions/checkout@"))
    with_config = checkout.get("with", {})
    sparse_paths = set(str(with_config.get("sparse-checkout", "")).split())
    assert with_config.get("fetch-depth") == 1
    assert {"config", "scripts", "sources", "src"} <= sparse_paths
