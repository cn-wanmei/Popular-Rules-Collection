from __future__ import annotations

from scripts import collect


def _binding(state: str = "verified", *, ref: str = "a" * 40) -> dict:
    return {
        "status": "active",
        "source_ref": ref,
        "lifecycle_ref": ref,
        "lifecycle_state": state,
        "lifecycle_config_sha256": "b" * 64,
    }


def test_prs_source_can_be_runtime_enabled_by_single_attested_service_entry(monkeypatch):
    monkeypatch.setattr(
        collect,
        "load_immutable_registry",
        lambda: {"bindings": {"dingding": _binding("production")}},
    )
    source = {
        "id": "popular-rules-source",
        "enabled": False,
        "rules": [
            {"service": "dingding", "path": "generated/source/dingding/domains.txt", "enabled": True},
            {"service": "qqmail", "path": "generated/source/qqmail/domains.txt", "enabled": False},
        ],
    }
    assert collect.source_runtime_enabled(source) is True


def test_prs_source_stays_disabled_when_all_service_entries_are_disabled():
    source = {
        "id": "popular-rules-source",
        "enabled": False,
        "rules": [
            {"service": "dingding", "path": "generated/source/dingding/domains.txt", "enabled": False},
        ],
    }
    assert collect.source_runtime_enabled(source) is False


def test_prs_source_stays_disabled_when_only_legacy_lkg_is_enabled(monkeypatch):
    monkeypatch.setattr(
        collect,
        "load_immutable_registry",
        lambda: {"bindings": {"qqmail": {"status": "active", "source_ref": "a" * 40}}},
    )
    source = {
        "id": "popular-rules-source",
        "enabled": False,
        "rules": [{"service": "qqmail", "path": "generated/source/qqmail/domains.txt", "enabled": True}],
    }
    assert collect.source_runtime_enabled(source) is False


def test_immutable_binding_requires_complete_exact_eligible_lifecycle_attestation(monkeypatch):
    verified = _binding("verified")
    production = _binding("production", ref="c" * 40)
    legacy = {"status": "active", "source_ref": "d" * 40}
    review = _binding("review", ref="e" * 40)
    canary = _binding("canary", ref="f" * 40)
    partial = {"status": "active", "source_ref": "1" * 40, "lifecycle_ref": "1" * 40}
    phase2_lkg = {
        **_binding("production", ref="4452ae321d306efef7cd45e67310adbd749195f9"),
        "snapshot_id": "snap-1688-222302f3a20ecb7c08c72ed0",
        "release_digest": "222302f3a20ecb7c08c72ed09a2942e0ae41aa83c1a0086b47ddd9c0679ac776",
    }
    monkeypatch.setattr(
        collect,
        "load_immutable_registry",
        lambda: {
            "bindings": {
                "verified": verified,
                "production": production,
                "legacy": legacy,
                "review": review,
                "canary": canary,
                "partial": partial,
                "1688": phase2_lkg,
            }
        },
    )

    assert collect.immutable_binding_for("verified") is verified
    assert collect.immutable_binding_for("production") is production
    assert collect.immutable_binding_for("legacy") is None
    assert collect.immutable_binding_for("review") is None
    assert collect.immutable_binding_for("canary") is None
    assert collect.immutable_binding_for("partial") is None
    # Exact Phase-2 LKG exceptions are preserved but never re-consumed as new input.
    assert collect.immutable_binding_for("1688") is None


def test_rules_for_excludes_legacy_and_nonproduction_lkg_bindings(monkeypatch):
    monkeypatch.setattr(
        collect,
        "load_immutable_registry",
        lambda: {
            "bindings": {
                "verified": _binding("verified"),
                "legacy": {"status": "active", "source_ref": "c" * 40},
                "review": _binding("review", ref="d" * 40),
                "canary": _binding("canary", ref="e" * 40),
            }
        },
    )
    source = {
        "id": "popular-rules-source",
        "rules": [
            {"service": "verified", "name": "verified", "path": "generated/source/verified/domains.txt", "enabled": True},
            {"service": "legacy", "name": "legacy", "path": "generated/source/legacy/domains.txt", "enabled": True},
            {"service": "review", "name": "review", "path": "generated/source/review/domains.txt", "enabled": True},
            {"service": "canary", "name": "canary", "path": "generated/source/canary/domains.txt", "enabled": True},
        ],
    }

    assert [item["service"] for item in collect.rules_for(source)] == ["verified"]


def test_other_global_sources_keep_global_enable_semantics():
    source = {
        "id": "other-source",
        "enabled": False,
        "rules": [{"path": "rule/example.txt", "enabled": True}],
    }
    assert collect.source_runtime_enabled(source) is False
    source["enabled"] = True
    assert collect.source_runtime_enabled(source) is True


def test_prs_production_failures_are_required_failures(tmp_path, monkeypatch):
    source = {
        "id": "popular-rules-source",
        "enabled": False,
        "fetch": {"type": "github_raw"},
        "rules": [
            {"service": "cainiao", "path": "generated/source/cainiao/domains.txt", "enabled": True},
        ],
    }
    monkeypatch.setattr(
        collect,
        "load_immutable_registry",
        lambda: {"bindings": {"cainiao": _binding("production")}},
    )

    def fake_fetch_entry(*args, **kwargs):
        return {
            "name": "domains.txt",
            "path": "generated/source/cainiao/domains.txt",
            "service": "cainiao",
            "status": "failed",
            "error": "simulated upstream failure",
        }

    monkeypatch.setattr(collect, "_fetch_entry", fake_fetch_entry)
    result = collect.collect_source(
        source,
        tmp_path / "day",
        {"sources": {}},
        collect.FetchStateStore(tmp_path / "state.json"),
        max_workers=1,
    )

    assert result["files_failed"] == 1
    assert result["required_failures"] == 1
