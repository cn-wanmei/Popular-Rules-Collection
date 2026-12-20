from __future__ import annotations

from types import SimpleNamespace

import pytest

from scripts import write_ecosystem_release_lock as lock_writer
from scripts import verify_ecosystem_release_lock as lock_verifier
from scripts.verify_ecosystem_release_lock import validate_pinned_release_lock

HISTORICAL_INDEX = b"schema: historical-published-index\nentries: [alpha]\n"
CURRENT_INDEX = b"schema: current-rule-projection\nentries: [alpha, beta]\n"
CONTRACT = (
    b'{"schema":"collection_service_identity_contract_v1","version":1,'
    b'"source_snapshot":{"commit":"ffffffffffffffffffffffffffffffffffffffff"},'
    b'"counts":{"canonical_services":2,"icon_registry_required_services":1,'
    b'"build_report_service_views":2,"new_alias_ids":0,"new_aggregate_ids":0,'
    b'"new_review_required_ids":0},'
    b'"services":{"alpha":{"id":"alpha","identity_class":"service",'
    b'"identity_status":"established_legacy","canonical":true,'
    b'"icon_registry_required":true,"display_name":"Alpha",'
    b'"provider":"alpha-provider","evidence":["legacy_published_service_index",'
    b'"existing_icon_registry"]},"beta":{"id":"beta","identity_class":"service",'
    b'"identity_status":"declared_candidate","canonical":true,'
    b'"icon_registry_required":false,"display_name":"Beta",'
    b'"provider":"beta-provider","evidence":["config/service_primary.yaml"]}},'
    b'"aliases":{},"aggregates":{},"review_required":{},'
    b'"build_report_service_views":{"alpha":{},"beta":{}},'
    b'"sources":{"legacy_identity_baseline":{"ref":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",'
    b'"path":"rule/_index.yaml","blob_sha1":"ef510fcd6f1b12e8d94c3be5438c4daec877ee16",'
    b'"repository":"cn-wanmei/Popular-Rules-Collection"}}}\n'
)
HISTORICAL_SHA = "8647825f2c236eba7ae11450172642e7b2dcabbd93a64952de61c46acda49a36"
CURRENT_SHA = "eab58129d38d814f534c98768ac6724190123626296ca710eb72cfdbe9a7dfdd"
CONTRACT_SHA = "40cadb2f97a5d68d12e23a53ab990110d2ca2418e59f1a04f4a0e53019068247"


def _fixture():
    # The exact byte digests are asserted below to keep the fixture deterministic.
    import hashlib
    assert hashlib.sha256(CONTRACT).hexdigest() == CONTRACT_SHA
    assert hashlib.sha256(HISTORICAL_INDEX).hexdigest() == HISTORICAL_SHA
    assert hashlib.sha256(CURRENT_INDEX).hexdigest() == CURRENT_SHA

    baseline_ref = "b" * 40
    contract_ref = "d" * 40
    projection_ref = "d" * 40
    canonical = {
        "alpha": {
            "id": "alpha", "identity_class": "service",
            "identity_status": "established_legacy", "canonical": True,
            "icon_registry_required": True, "display_name": "Alpha",
            "provider": "alpha-provider",
            "evidence": ["legacy_published_service_index", "existing_icon_registry"],
        },
        "beta": {
            "id": "beta", "identity_class": "service",
            "identity_status": "declared_candidate", "canonical": True,
            "icon_registry_required": False, "display_name": "Beta",
            "provider": "beta-provider", "evidence": ["config/service_primary.yaml"],
        },
    }
    views = {"alpha": {}, "beta": {}}
    counts = {
        "canonical_services": 2,
        "icon_registry_required_services": 1,
        "build_report_service_views": 2,
        "new_alias_ids": 0,
        "new_aggregate_ids": 0,
        "new_review_required_ids": 0,
    }
    snapshot = {
        "schema": "collection_icon_identity_snapshot_v1",
        "source": {
            "path": "config/service_identity/canonical_services.json",
            "ref": contract_ref,
            "file_sha256": CONTRACT_SHA,
            "git_blob_sha1": "78b8d6cb69433c225f72dabf053b275ba82a0787",
        },
        "identity_contract": {
            "schema": "collection_service_identity_contract_v1",
            "version": 1,
            "source_snapshot": {"commit": "f" * 40},
            "counts": counts,
        },
        "canonical_service_count": 2,
        "icon_registry_service_count": 1,
        "service_count": 1,
        "canonical_services": canonical,
        "services": {"alpha": canonical["alpha"]},
        "aliases": {},
        "aggregates": {},
        "review_required": {},
        "build_report_service_views": views,
        "current_rule_projection": {
            "path": "rule/_index.yaml", "ref": projection_ref,
            "file_sha256": CURRENT_SHA,
            "git_blob_sha1": "153da7d86383c2da5d43c71a7c1064e1afb57a81",
        },
        "published_identity_baseline": {
            "path": "rule/_index.yaml", "ref": baseline_ref,
            "file_sha256": HISTORICAL_SHA,
            "git_blob_sha1": "ef510fcd6f1b12e8d94c3be5438c4daec877ee16",
            "service_count": 1,
        },
    }
    legacy_lock = {
        "schema": "popular_rules_ecosystem_release_lock_v1",
        "collection": {"commit": "a" * 40, "index_sha256": HISTORICAL_SHA},
        "icon": {
            "collection_identity_ref": baseline_ref,
            "collection_identity_sha256": HISTORICAL_SHA,
            "identity_matches_index": True,
            "release_id": "production-pinned",
            "rollback_id": "rollback-pinned",
        },
    }
    upgraded_lock = {
        "schema": "popular_rules_ecosystem_release_lock_v1",
        "collection": {"commit": projection_ref, "index_sha256": CURRENT_SHA},
        "icon": {
            "collection_identity_ref": projection_ref,
            "collection_identity_sha256": CURRENT_SHA,
            "identity_matches_index": True,
            "canonical_identity_ref": contract_ref,
            "canonical_identity_sha256": CONTRACT_SHA,
            "canonical_service_count": 2,
            "icon_registry_service_count": 1,
            "published_identity_baseline_ref": baseline_ref,
            "published_identity_baseline_sha256": HISTORICAL_SHA,
            "published_identity_service_count": 1,
            "release_id": "production-pinned",
            "rollback_id": "rollback-pinned",
        },
    }
    common = {
        "current_index_bytes": CURRENT_INDEX,
        "pinned_projection_bytes": CURRENT_INDEX,
        "pinned_contract_bytes": CONTRACT,
        "pinned_lock_contract_bytes": CONTRACT,
        "pinned_baseline_bytes": HISTORICAL_INDEX,
        "icon_snapshot": snapshot,
    }
    return {
        "snapshot": snapshot,
        "legacy_lock": legacy_lock,
        "upgraded_lock": upgraded_lock,
        "common": common,
    }


def _validate(data, lock, *, migration=False, projection_migration=False, changes=None):
    args = dict(data["common"])
    if changes:
        args.update(changes)
    historical = lock is data["legacy_lock"]
    old_index = HISTORICAL_INDEX if historical else CURRENT_INDEX
    return validate_pinned_release_lock(
        lock,
        pinned_collection_index_bytes=old_index,
        pinned_lock_icon_index_bytes=(HISTORICAL_INDEX if historical else CURRENT_INDEX),
        allow_identity_contract_migration=migration,
        allow_rule_projection_migration=projection_migration,
        **args,
    )


def test_strict_lock_validates_current_projection_contract_and_historical_baseline():
    data = _fixture()
    assert _validate(data, data["upgraded_lock"]) == []


def test_pr_migration_mode_accepts_only_the_unchanged_historical_lock_baseline():
    data = _fixture()
    assert _validate(data, data["legacy_lock"], migration=True) == []


def test_strict_mode_rejects_old_lock_when_current_rule_projection_has_moved():
    data = _fixture()
    errors = _validate(data, data["legacy_lock"])
    assert any("stale" in error or "stale or missing" in error for error in errors)


def test_pr_migration_mode_rejects_a_lock_that_no_longer_matches_historical_baseline():
    data = _fixture()
    data["legacy_lock"]["icon"]["collection_identity_sha256"] = "f" * 64
    errors = _validate(data, data["legacy_lock"], migration=True)
    assert any("pinned Icon identity ref index" in error for error in errors)


def test_strict_lock_rejects_modified_canonical_contract_bytes():
    data = _fixture()
    errors = _validate(
        data,
        data["upgraded_lock"],
        changes={"pinned_contract_bytes": CONTRACT + b"# changed"},
    )
    assert any("canonical identity contract bytes" in error for error in errors)


def test_strict_lock_rejects_modified_historical_baseline_bytes():
    data = _fixture()
    errors = _validate(
        data,
        data["upgraded_lock"],
        changes={"pinned_baseline_bytes": HISTORICAL_INDEX + b"# changed"},
    )
    assert any("historical published identity bytes" in error for error in errors)


def test_strict_lock_rejects_icon_authorization_projection_expansion():
    data = _fixture()
    data["snapshot"]["services"]["beta"] = data["snapshot"]["canonical_services"]["beta"]
    errors = _validate(data, data["upgraded_lock"])
    assert any("canonical Icon authorization projection" in error for error in errors)



def test_strict_lock_rejects_snapshot_pins_from_different_collection_commits():
    data = _fixture()
    data["snapshot"]["source"]["ref"] = "e" * 40
    errors = _validate(data, data["upgraded_lock"])
    assert any("stale or missing current projection" in error for error in errors)


def test_strict_lock_rejects_wrong_historical_production_population_count():
    data = _fixture()
    data["upgraded_lock"]["icon"]["published_identity_service_count"] = 999
    errors = _validate(data, data["upgraded_lock"])
    assert any("stale or missing current projection" in error for error in errors)



def test_lock_writer_resolves_head_using_git_rev_parse(monkeypatch):
    expected = "a" * 40
    observed = {}

    def fake_run(command, **kwargs):
        observed["command"] = command
        observed["kwargs"] = kwargs
        return SimpleNamespace(stdout=expected + "\n")

    monkeypatch.setattr(lock_writer.subprocess, "run", fake_run)

    assert lock_writer.git_head() == expected
    assert observed["command"] == [
        "git",
        "-C",
        str(lock_writer.ROOT),
        "rev-parse",
        "--verify",
        "HEAD^{commit}",
    ]
    assert observed["kwargs"]["check"] is True


def test_lock_writer_rejects_invalid_git_head(monkeypatch):
    monkeypatch.setattr(
        lock_writer.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(stdout="not-a-commit\n"),
    )

    with pytest.raises(RuntimeError, match="invalid HEAD commit"):
        lock_writer.git_head()


def test_pr_rule_projection_migration_accepts_candidate_index_only_when_base_pins_match():
    data = _fixture()
    candidate_index = b"schema: candidate-rule-projection\nentries: [alpha, beta, gamma]\n"
    errors = _validate(
        data,
        data["upgraded_lock"],
        projection_migration=True,
        changes={"current_index_bytes": candidate_index},
    )
    assert errors == []


def test_pr_rule_projection_migration_rejects_changed_base_projection_pin():
    data = _fixture()
    data["upgraded_lock"]["icon"]["collection_identity_sha256"] = "f" * 64
    errors = _validate(
        data,
        data["upgraded_lock"],
        projection_migration=True,
    )
    assert any("pinned Icon identity ref index" in error for error in errors)


def test_live_icon_snapshot_fetch_uses_commit_pinned_raw_url(monkeypatch):
    icon_sha = "a" * 40
    observed = {}

    def fake_run(command, **kwargs):
        observed["command"] = command
        return SimpleNamespace(stdout=f"{icon_sha}\trefs/heads/main\n")

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'{"source":{"ref":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}}'

    def fake_urlopen(request, timeout=60):
        observed["url"] = request.full_url
        return FakeResponse()

    monkeypatch.setattr(lock_verifier.subprocess, "run", fake_run)
    monkeypatch.setattr(lock_verifier.urllib.request, "urlopen", fake_urlopen)

    result = lock_verifier.read_live_icon_snapshot()

    assert result["source"]["ref"] == "b" * 40
    assert icon_sha in observed["url"]
    assert "raw.githubusercontent.com/cn-wanmei/Popular-Rules-Icon/main/" not in observed["url"]
    assert observed["command"][-1] == "refs/heads/main"


def test_pr_rule_projection_migration_accepts_content_equivalent_older_refs():
    data = _fixture()
    lock = data["upgraded_lock"]
    old_ref = "c" * 40
    lock["collection"]["commit"] = old_ref
    lock["icon"]["collection_identity_ref"] = old_ref
    lock["icon"]["canonical_identity_ref"] = old_ref
    errors = _validate(data, lock, projection_migration=True)
    assert errors == []


def test_pr_rule_projection_migration_rejects_non_equivalent_base_bytes():
    data = _fixture()
    lock = data["upgraded_lock"]
    old_ref = "c" * 40
    lock["collection"]["commit"] = old_ref
    lock["icon"]["collection_identity_ref"] = old_ref
    lock["icon"]["canonical_identity_ref"] = old_ref
    errors = _validate(
        data,
        lock,
        projection_migration=True,
        changes={"pinned_lock_contract_bytes": b'{"different":true}'},
    )
    assert errors
