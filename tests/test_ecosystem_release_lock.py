from __future__ import annotations

import hashlib

from scripts.verify_ecosystem_release_lock import validate_pinned_release_lock


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _fixture():
    historical_index = b"schema: historical-published-index\nentries: [alpha]\n"
    current_index = b"schema: current-rule-projection\nentries: [alpha, beta]\n"
    contract_bytes = b'{"schema":"collection_service_identity_contract_v1","version":1}\n'
    historical_sha = _sha(historical_index)
    current_sha = _sha(current_index)
    contract_sha = _sha(contract_bytes)

    collection_commit = "a" * 40
    baseline_ref = "b" * 40
    contract_ref = "c" * 40
    current_projection_ref = "d" * 40
    snapshot = {
        "schema": "collection_icon_identity_snapshot_v1",
        "source": {
            "path": "config/service_identity/canonical_services.json",
            "ref": contract_ref,
            "file_sha256": contract_sha,
        },
        "identity_contract": {
            "schema": "collection_service_identity_contract_v1",
            "version": 1,
            "counts": {
                "canonical_services": 2,
                "icon_registry_required_services": 1,
            },
        },
        "canonical_service_count": 2,
        "icon_registry_service_count": 1,
        "service_count": 1,
        "canonical_services": {
            "alpha": {"identity_class": "service", "icon_registry_required": True},
            "beta": {"identity_class": "service", "icon_registry_required": False},
        },
        "services": {
            "alpha": {"identity_class": "service", "icon_registry_required": True},
        },
        "current_rule_projection": {
            "path": "rule/_index.yaml",
            "ref": current_projection_ref,
            "file_sha256": current_sha,
        },
        "published_identity_baseline": {
            "path": "rule/_index.yaml",
            "ref": baseline_ref,
            "file_sha256": historical_sha,
            "service_count": 1,
        },
    }
    legacy_lock = {
        "schema": "popular_rules_ecosystem_release_lock_v1",
        "collection": {
            "commit": collection_commit,
            "index_sha256": historical_sha,
        },
        "icon": {
            "collection_identity_ref": baseline_ref,
            "collection_identity_sha256": historical_sha,
            "identity_matches_index": True,
            "release_id": "production-pinned",
            "rollback_id": "rollback-pinned",
        },
    }
    upgraded_lock = {
        "schema": "popular_rules_ecosystem_release_lock_v1",
        "collection": {
            "commit": current_projection_ref,
            "index_sha256": current_sha,
        },
        "icon": {
            "collection_identity_ref": current_projection_ref,
            "collection_identity_sha256": current_sha,
            "identity_matches_index": True,
            "canonical_identity_ref": contract_ref,
            "canonical_identity_sha256": contract_sha,
            "canonical_service_count": 2,
            "icon_registry_service_count": 1,
            "published_identity_baseline_ref": baseline_ref,
            "published_identity_baseline_sha256": historical_sha,
            "published_identity_service_count": 1,
            "release_id": "production-pinned",
            "rollback_id": "rollback-pinned",
        },
    }
    common = {
        "current_index_bytes": current_index,
        "pinned_projection_bytes": current_index,
        "pinned_contract_bytes": contract_bytes,
        "pinned_baseline_bytes": historical_index,
        "icon_snapshot": snapshot,
    }
    return {
        "historical_index": historical_index,
        "current_index": current_index,
        "contract_bytes": contract_bytes,
        "snapshot": snapshot,
        "legacy_lock": legacy_lock,
        "upgraded_lock": upgraded_lock,
        "common": common,
    }


def test_strict_lock_validates_current_projection_contract_and_historical_baseline():
    data = _fixture()
    errors = validate_pinned_release_lock(
        data["upgraded_lock"],
        pinned_collection_index_bytes=data["current_index"],
        pinned_lock_icon_index_bytes=data["current_index"],
        **data["common"],
    )
    assert errors == []


def test_pr_migration_mode_accepts_only_the_unchanged_historical_lock_baseline():
    data = _fixture()
    common = dict(data["common"])
    common.pop("pinned_projection_bytes")
    common.pop("pinned_contract_bytes")
    common.pop("pinned_baseline_bytes")
    errors = validate_pinned_release_lock(
        data["legacy_lock"],
        pinned_collection_index_bytes=data["historical_index"],
        pinned_lock_icon_index_bytes=data["historical_index"],
        **common,
        allow_identity_contract_migration=True,
    )
    # The canonical snapshot still needs its exact identity/projection/baseline
    # bytes; migration is accepted only when those are supplied and verified.
    assert any("canonical identity contract bytes" in error for error in errors)


def test_pr_migration_mode_verifies_all_new_snapshot_pins_before_accepting_old_lock():
    data = _fixture()
    errors = validate_pinned_release_lock(
        data["legacy_lock"],
        pinned_collection_index_bytes=data["historical_index"],
        pinned_lock_icon_index_bytes=data["historical_index"],
        **data["common"],
        allow_identity_contract_migration=True,
    )
    assert errors == []


def test_strict_mode_rejects_old_lock_when_current_rule_projection_has_moved():
    data = _fixture()
    errors = validate_pinned_release_lock(
        data["legacy_lock"],
        pinned_collection_index_bytes=data["historical_index"],
        pinned_lock_icon_index_bytes=data["historical_index"],
        **data["common"],
        allow_identity_contract_migration=False,
    )
    assert any("ecosystem release lock is stale" in error for error in errors)


def test_strict_lock_rejects_modified_canonical_contract_bytes():
    data = _fixture()
    errors = validate_pinned_release_lock(
        data["upgraded_lock"],
        pinned_collection_index_bytes=data["current_index"],
        pinned_lock_icon_index_bytes=data["current_index"],
        **{**data["common"], "pinned_contract_bytes": data["contract_bytes"] + b"# changed"},
    )
    assert any("canonical identity contract bytes" in error for error in errors)


def test_strict_lock_rejects_modified_historical_baseline_bytes():
    data = _fixture()
    errors = validate_pinned_release_lock(
        data["upgraded_lock"],
        pinned_collection_index_bytes=data["current_index"],
        pinned_lock_icon_index_bytes=data["current_index"],
        **{**data["common"], "pinned_baseline_bytes": data["historical_index"] + b"# changed"},
    )
    assert any("historical published identity bytes" in error for error in errors)


def test_strict_lock_rejects_icon_authorization_projection_expansion():
    data = _fixture()
    data["snapshot"]["services"]["beta"] = data["snapshot"]["canonical_services"]["beta"]
    errors = validate_pinned_release_lock(
        data["upgraded_lock"],
        pinned_collection_index_bytes=data["current_index"],
        pinned_lock_icon_index_bytes=data["current_index"],
        **data["common"],
    )
    assert any("canonical Icon authorization projection" in error for error in errors)
