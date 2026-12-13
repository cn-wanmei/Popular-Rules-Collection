from __future__ import annotations

import copy

from scripts.sync_active_bindings_to_registry import (
    eligible_active_bindings,
    sync_documents,
)


def _binding(
    service_ref: str,
    *,
    state: str = "production",
    snapshot_id: str = "snap-example",
    release_digest: str = "c" * 64,
) -> dict[str, str]:
    return {
        "status": "active",
        "source_ref": service_ref,
        "lifecycle_ref": service_ref,
        "lifecycle_state": state,
        "lifecycle_config_sha256": "b" * 64,
        "snapshot_id": snapshot_id,
        "release_digest": release_digest,
    }


def _documents() -> tuple[dict, dict, dict]:
    registry = {
        "version": 3,
        "last_updated": "2026-10-03",
        "sources": [{
            "id": "popular-rules-source",
            "rules": [
                {"path": "generated/source/taobao/domains.txt", "name": "taobao",
                 "service": "taobao", "local": "PRS_taobao.domains.txt", "enabled": False},
                {"path": "generated/source/slack/domains.txt", "name": "slack",
                 "service": "slack", "local": "PRS_slack.domains.txt", "enabled": False},
            ],
        }],
    }
    primary = {
        "version": 2,
        "updated": "2026-10-03",
        "services": {},
    }
    hierarchy = {"providers": {}}
    return registry, primary, hierarchy


def test_only_runtime_eligible_bindings_are_synced() -> None:
    production_ref = "a" * 40
    lkg_ref = "4452ae321d306efef7cd45e67310adbd749195f9"
    immutable = {
        "bindings": {
            "new-service": _binding(production_ref, state="verified"),
            "slack": _binding("d" * 40, state="review"),
            # Exact Phase-2 LKG tuple remains preserved but must not be promoted.
            "taobao": _binding(
                lkg_ref,
                state="production",
                snapshot_id="snap-taobao-834d549e8982036ce1438963",
                release_digest="834d549e8982036ce1438963983527791e70997603616758bac4fb8f7c29d38b",
            ),
        }
    }
    registry, primary, hierarchy = _documents()

    eligible, skipped = eligible_active_bindings(immutable)
    assert eligible == ["new-service"]
    assert skipped["slack"] == "lifecycle_not_eligible"
    assert skipped["taobao"] == "phase2_lkg_exception"

    result = sync_documents(immutable, registry, primary, hierarchy, "2026-12-14")
    rules = {item["service"]: item for item in registry["sources"][0]["rules"]}

    assert result["changed"] is True
    assert rules["new-service"]["enabled"] is True
    assert rules["taobao"]["enabled"] is False
    assert rules["slack"]["enabled"] is False
    assert "new-service" in primary["services"]
    assert "taobao" not in primary["services"]
    assert "slack" not in primary["services"]
    assert "new-service" in hierarchy["providers"]


def test_already_aligned_documents_are_a_true_noop() -> None:
    service_ref = "a" * 40
    immutable = {"bindings": {"existing": _binding(service_ref)}}
    registry = {
        "version": 3,
        "last_updated": "2026-10-03",
        "sources": [{
            "id": "popular-rules-source",
            "rules": [{"path": "generated/source/existing/domains.txt",
                       "name": "existing", "service": "existing",
                       "local": "PRS_existing.domains.txt", "enabled": True}],
        }],
    }
    primary = {
        "version": 2,
        "updated": "2026-10-03",
        "services": {"existing": {"primary_category": "other"}},
    }
    hierarchy = {
        "providers": {"existing": {"display_name": "existing",
                                   "aggregate": "existing", "services": {}}}
    }
    before = copy.deepcopy((registry, primary, hierarchy))

    result = sync_documents(immutable, registry, primary, hierarchy, "2026-12-14")

    assert result["changed"] is False
    assert result["registry_changed"] is False
    assert result["primary_changed"] is False
    assert result["hierarchy_changed"] is False
    assert (registry, primary, hierarchy) == before


def test_review_only_bindings_do_not_create_registration_entries() -> None:
    immutable = {"bindings": {"bitbucket": _binding("e" * 40, state="review")}}
    registry, primary, hierarchy = _documents()

    result = sync_documents(immutable, registry, primary, hierarchy, "2026-12-14")

    assert result["changed"] is False
    assert "bitbucket" not in {item["service"] for item in registry["sources"][0]["rules"]}
    assert "bitbucket" not in primary["services"]
    assert "bitbucket" not in hierarchy["providers"]
