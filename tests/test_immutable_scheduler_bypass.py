from __future__ import annotations

from pathlib import Path
import scripts.collect as collect



def test_immutable_binding_is_active_only_with_exact_lifecycle_attestation(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "immutable.yaml"
    path.write_text(
        "bindings:\\n  1688:\\n"
        "    status: active\\n"
        "    source_ref: %s\\n"
        "    lifecycle_ref: %s\\n"
        "    lifecycle_state: verified\\n"
        "    lifecycle_config_sha256: %s\\n"
        "    expected_sha256: %s\\n"
        % ("a" * 40, "a" * 40, "b" * 64, "c" * 64),
        encoding="utf-8",
    )
    monkeypatch.setattr(collect, "IMMUTABLE_REGISTRY_PATH", path)
    binding = collect.immutable_binding_for("1688")
    assert binding is not None
    assert binding["status"] == "active"
    assert binding["lifecycle_state"] == "verified"


def test_immutable_binding_rejects_unattested_legacy_entry(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "immutable.yaml"
    path.write_text(
        "bindings:\\n  1688:\\n    status: active\\n    expected_sha256: %s\\n" % ("a" * 64),
        encoding="utf-8",
    )
    monkeypatch.setattr(collect, "IMMUTABLE_REGISTRY_PATH", path)
    assert collect.immutable_binding_for("1688") is None
