from __future__ import annotations

import hashlib

from scripts.verify_ecosystem_release_lock import validate_pinned_release_lock


def _fixture():
    historical_index = b"schema: old-published-index\nentries: []\n"
    digest = hashlib.sha256(historical_index).hexdigest()
    collection_commit = "a" * 40
    icon_ref = "b" * 40
    lock = {
        "schema": "popular_rules_ecosystem_release_lock_v1",
        "collection": {
            "commit": collection_commit,
            "index_sha256": digest,
        },
        "icon": {
            "collection_identity_ref": icon_ref,
            "collection_identity_sha256": digest,
            "identity_matches_index": True,
        },
    }
    snapshot = {
        "schema": "collection_icon_identity_snapshot_v1",
        "source": {
            "path": "config/service_identity/canonical_services.json",
            "ref": "c" * 40,
            "file_sha256": "d" * 64,
        },
        "published_identity_baseline": {
            "path": "rule/_index.yaml",
            "ref": icon_ref,
            "file_sha256": digest,
        },
    }
    return lock, historical_index, snapshot


def test_release_lock_validates_immutable_published_identity_pins():
    lock, historical_index, snapshot = _fixture()
    errors = validate_pinned_release_lock(
        lock,
        collection_index_at_lock_commit=historical_index,
        collection_index_at_icon_ref=historical_index,
        icon_snapshot=snapshot,
    )
    assert errors == []


def test_release_lock_rejects_changed_content_at_pinned_collection_commit():
    lock, historical_index, snapshot = _fixture()
    errors = validate_pinned_release_lock(
        lock,
        collection_index_at_lock_commit=historical_index + b"# changed\n",
        collection_index_at_icon_ref=historical_index,
        icon_snapshot=snapshot,
    )
    assert any("pinned Collection commit index SHA-256" in error for error in errors)


def test_release_lock_rejects_icon_snapshot_with_wrong_published_baseline():
    lock, historical_index, snapshot = _fixture()
    snapshot["published_identity_baseline"]["ref"] = "e" * 40
    errors = validate_pinned_release_lock(
        lock,
        collection_index_at_lock_commit=historical_index,
        collection_index_at_icon_ref=historical_index,
        icon_snapshot=snapshot,
    )
    assert any("published identity ref" in error for error in errors)
