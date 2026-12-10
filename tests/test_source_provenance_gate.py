from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from scripts.source_provenance_gate import verify_binding


def test_provenance_gate_accepts_complete_v2_binding(monkeypatch):
    binding = {
        "status": "active",
        "source_id": "popular-rules-source",
        "source_ref": "a" * 40,
        "verified_input_commit": "b" * 40,
        "artifact_path": "generated/source/qqmail/domains.txt",
        "release_path": "releases/qqmail/snap-qqmail-test/release.json",
        "snapshot_id": "snap-qqmail-test",
        "content_digest": "c" * 64,
        "evidence_digest": "d" * 64,
        "policy_digest": "e" * 64,
        "generator_digest": "f" * 64,
        "release_digest": "0" * 64,
        "release_identity_version": "2",
        "expected_sha256": "1" * 64,
    }

    release = {
        "service_id": "qqmail",
        "snapshot_id": "snap-qqmail-test",
        "content_digest": "c" * 64,
        "evidence_digest": "d" * 64,
        "policy_digest": "e" * 64,
        "generator_digest": "f" * 64,
        "release_digest": "0" * 64,
        "release_identity_version": "2",
    }
    body = b"example.org\n"

    import json
    import scripts.source_provenance_gate as gate
    lifecycle_raw = json.dumps({
        "schema": "popular_rules_source_lifecycle_v1",
        "services": {"qqmail": {"state": "review", "enabled": True}},
    }, sort_keys=True).encode("utf-8")
    gate.get_source_lifecycle.cache_clear()
    monkeypatch.setattr(gate, "get_json", lambda *args, **kwargs: release)
    monkeypatch.setattr(
        gate, "get_text",
        lambda url, *args, **kwargs: lifecycle_raw if url.endswith("config/source_canary_state.yaml") else body,
    )
    binding["expected_sha256"] = __import__("hashlib").sha256(body).hexdigest()

    result = verify_binding("qqmail", binding)
    assert result["status"] == "PASS"
    assert all(result["checks"].values())


def test_provenance_gate_rejects_release_identity_drift(monkeypatch):
    binding = {
        "status": "active",
        "source_id": "popular-rules-source",
        "source_ref": "a" * 40,
        "verified_input_commit": "b" * 40,
        "artifact_path": "generated/source/qqmail/domains.txt",
        "release_path": "releases/qqmail/snap-qqmail-test/release.json",
        "snapshot_id": "snap-qqmail-test",
        "content_digest": "c" * 64,
        "evidence_digest": "d" * 64,
        "policy_digest": "e" * 64,
        "generator_digest": "f" * 64,
        "release_digest": "0" * 64,
        "release_identity_version": "2",
        "expected_sha256": "1" * 64,
    }

    import json
    import scripts.source_provenance_gate as gate
    lifecycle_raw = json.dumps({
        "schema": "popular_rules_source_lifecycle_v1",
        "services": {"qqmail": {"state": "review", "enabled": True}},
    }, sort_keys=True).encode("utf-8")
    gate.get_source_lifecycle.cache_clear()
    monkeypatch.setattr(gate, "get_json", lambda *args, **kwargs: {
        "service_id": "qqmail",
        "snapshot_id": "snap-qqmail-test",
        "content_digest": "c" * 64,
        "evidence_digest": "d" * 64,
        "policy_digest": "e" * 64,
        "generator_digest": "f" * 64,
        "release_digest": "9" * 64,
        "release_identity_version": "2",
    })
    monkeypatch.setattr(
        gate, "get_text",
        lambda url, *args, **kwargs: lifecycle_raw if url.endswith("config/source_canary_state.yaml") else b"example.org\n",
    )

    result = verify_binding("qqmail", binding)
    assert result["status"] == "FAIL"
    assert "release_digest" in result["failed_checks"]



def test_provenance_gate_verifies_exact_lifecycle_attestation(monkeypatch):
    import hashlib
    import json
    import scripts.source_provenance_gate as gate

    gate.get_source_lifecycle.cache_clear()
    source_ref = "a" * 40
    body = b"example.org\\n"
    lifecycle = {
        "schema": "popular_rules_source_lifecycle_v1",
        "services": {"qqmail": {"state": "verified", "enabled": True}},
    }
    lifecycle_raw = json.dumps(lifecycle, sort_keys=True).encode("utf-8")
    binding = {
        "status": "active",
        "source_id": "popular-rules-source",
        "source_ref": source_ref,
        "verified_input_commit": "b" * 40,
        "artifact_path": "generated/source/qqmail/domains.txt",
        "release_path": "releases/qqmail/snap-qqmail-test/release.json",
        "snapshot_id": "snap-qqmail-test",
        "content_digest": "c" * 64,
        "evidence_digest": "d" * 64,
        "policy_digest": "e" * 64,
        "generator_digest": "f" * 64,
        "release_digest": "0" * 64,
        "release_identity_version": "2",
        "expected_sha256": hashlib.sha256(body).hexdigest(),
        "lifecycle_ref": source_ref,
        "lifecycle_state": "verified",
        "lifecycle_config_sha256": hashlib.sha256(lifecycle_raw).hexdigest(),
    }
    release = {
        "validation": {"release_state": "CANDIDATE"},
        "service_id": "qqmail", "snapshot_id": "snap-qqmail-test",
        "content_digest": "c" * 64, "evidence_digest": "d" * 64,
        "policy_digest": "e" * 64, "generator_digest": "f" * 64,
        "release_digest": "0" * 64, "release_identity_version": "2",
    }
    phase2 = {
        "schema": "phase2_service_completion_derived_v1",
        "services": {"qqmail": {
            "blockers": [], "verified": True, "declared_state": "verified",
            "snapshot_id": "snap-qqmail-test", "release_digest": "0" * 64,
            "production_activated": False,
        }},
    }
    def fake_get_json(url, *args, **kwargs):
        return phase2 if url.endswith("phase2_service_completion.json") else release
    monkeypatch.setattr(gate, "get_json", fake_get_json)
    def fake_get_text(url, *args, **kwargs):
        if url.endswith("config/source_canary_state.yaml"):
            return lifecycle_raw
        return body
    monkeypatch.setattr(gate, "get_text", fake_get_text)

    result = gate.verify_binding("qqmail", binding)
    assert result["status"] == "PASS"
    assert result["lifecycle_attestation"] == "ATTESTED"
    assert result["checks"]["lifecycle_eligibility"] is True


def test_provenance_gate_rejects_review_lifecycle_attestation(monkeypatch):
    import hashlib
    import json
    import scripts.source_provenance_gate as gate

    gate.get_source_lifecycle.cache_clear()
    source_ref = "a" * 40
    body = b"example.org\\n"
    lifecycle = {
        "schema": "popular_rules_source_lifecycle_v1",
        "services": {"qqmail": {"state": "review", "enabled": True}},
    }
    lifecycle_raw = json.dumps(lifecycle, sort_keys=True).encode("utf-8")
    binding = {
        "status": "active", "source_id": "popular-rules-source",
        "source_ref": source_ref, "verified_input_commit": "b" * 40,
        "artifact_path": "generated/source/qqmail/domains.txt",
        "release_path": "releases/qqmail/snap-qqmail-test/release.json",
        "snapshot_id": "snap-qqmail-test", "content_digest": "c" * 64,
        "evidence_digest": "d" * 64, "policy_digest": "e" * 64,
        "generator_digest": "f" * 64, "release_digest": "0" * 64,
        "release_identity_version": "2",
        "expected_sha256": hashlib.sha256(body).hexdigest(),
        "lifecycle_ref": source_ref, "lifecycle_state": "review",
        "lifecycle_config_sha256": hashlib.sha256(lifecycle_raw).hexdigest(),
    }
    release = {
        "validation": {"release_state": "CANDIDATE"},
        "service_id": "qqmail", "snapshot_id": "snap-qqmail-test",
        "content_digest": "c" * 64, "evidence_digest": "d" * 64,
        "policy_digest": "e" * 64, "generator_digest": "f" * 64,
        "release_digest": "0" * 64, "release_identity_version": "2",
    }
    phase2 = {
        "schema": "phase2_service_completion_derived_v1",
        "services": {"qqmail": {
            "blockers": [], "verified": True, "declared_state": "review",
            "snapshot_id": "snap-qqmail-test", "release_digest": "0" * 64,
            "production_activated": False,
        }},
    }
    def fake_get_json(url, *args, **kwargs):
        return phase2 if url.endswith("phase2_service_completion.json") else release
    monkeypatch.setattr(gate, "get_json", fake_get_json)
    monkeypatch.setattr(gate, "get_text", lambda url, *args, **kwargs: lifecycle_raw if url.endswith("config/source_canary_state.yaml") else body)

    result = gate.verify_binding("qqmail", binding)
    assert result["status"] == "FAIL"
    assert "lifecycle_eligibility" in result["failed_checks"]




def test_legacy_lkg_review_and_canary_are_held_not_runtime_eligible(monkeypatch):
    import hashlib
    import json
    import scripts.source_provenance_gate as gate

    body = b"example.org\\n"
    release = {
        "service_id": "qqmail", "snapshot_id": "snap-qqmail-legacy",
        "content_digest": "c" * 64, "evidence_digest": "d" * 64,
        "policy_digest": "e" * 64, "generator_digest": "f" * 64,
        "release_digest": "0" * 64, "release_identity_version": "2",
    }
    for state, source_ref in (("review", "c" * 40), ("canary", "d" * 40)):
        lifecycle_raw = json.dumps({
            "schema": "popular_rules_source_lifecycle_v1",
            "services": {"qqmail": {"state": state, "enabled": True}},
        }, sort_keys=True).encode("utf-8")
        gate.get_source_lifecycle.cache_clear()
        binding = {
            "status": "active", "source_id": "popular-rules-source",
            "source_ref": source_ref, "verified_input_commit": "b" * 40,
            "artifact_path": "generated/source/qqmail/domains.txt",
            "release_path": "releases/qqmail/snap-qqmail-legacy/release.json",
            "snapshot_id": "snap-qqmail-legacy", "content_digest": "c" * 64,
            "evidence_digest": "d" * 64, "policy_digest": "e" * 64,
            "generator_digest": "f" * 64, "release_digest": "0" * 64,
            "release_identity_version": "2",
            "expected_sha256": hashlib.sha256(body).hexdigest(),
        }
        monkeypatch.setattr(gate, "get_json", lambda *args, **kwargs: release)
        monkeypatch.setattr(
            gate, "get_text",
            lambda url, *args, **kwargs: lifecycle_raw if url.endswith("config/source_canary_state.yaml") else body,
        )

        result = gate.verify_binding("qqmail", binding)
        assert result["status"] == "PASS"
        assert result["binding_disposition"] == "LKG_HELD"
        assert result["runtime_eligible"] is False
        assert result["lifecycle_attestation"] == f"LEGACY_LKG_HELD_{state.upper()}"
        assert result["lifecycle_ref"] == source_ref
        assert result["lifecycle_state"] == state
        assert all(result["checks"].values())


def test_legacy_lkg_without_attestation_rejects_production_state(monkeypatch):
    import hashlib
    import json
    import scripts.source_provenance_gate as gate

    source_ref = "e" * 40
    body = b"example.org\\n"
    lifecycle_raw = json.dumps({
        "schema": "popular_rules_source_lifecycle_v1",
        "services": {"qqmail": {"state": "production", "enabled": True}},
    }, sort_keys=True).encode("utf-8")
    release = {
        "service_id": "qqmail", "snapshot_id": "snap-qqmail-legacy",
        "content_digest": "c" * 64, "evidence_digest": "d" * 64,
        "policy_digest": "e" * 64, "generator_digest": "f" * 64,
        "release_digest": "0" * 64, "release_identity_version": "2",
    }
    binding = {
        "status": "active", "source_id": "popular-rules-source",
        "source_ref": source_ref, "verified_input_commit": "b" * 40,
        "artifact_path": "generated/source/qqmail/domains.txt",
        "release_path": "releases/qqmail/snap-qqmail-legacy/release.json",
        "snapshot_id": "snap-qqmail-legacy", "content_digest": "c" * 64,
        "evidence_digest": "d" * 64, "policy_digest": "e" * 64,
        "generator_digest": "f" * 64, "release_digest": "0" * 64,
        "release_identity_version": "2",
        "expected_sha256": hashlib.sha256(body).hexdigest(),
    }
    gate.get_source_lifecycle.cache_clear()
    monkeypatch.setattr(gate, "get_json", lambda *args, **kwargs: release)
    monkeypatch.setattr(
        gate, "get_text",
        lambda url, *args, **kwargs: lifecycle_raw if url.endswith("config/source_canary_state.yaml") else body,
    )

    result = gate.verify_binding("qqmail", binding)
    assert result["status"] == "FAIL"
    assert result["binding_disposition"] == "INELIGIBLE"
    assert result["runtime_eligible"] is False
    assert "legacy_lkg_state_is_review_or_canary" in result["failed_checks"]


def test_phase2_lkg_exceptions_are_exact_and_service_scoped():
    from scripts.source_provenance_gate import is_exact_phase2_lkg

    source_refs = [
        "f5a3291c5020368f886064bcca026c836801ba3d",
        "4452ae321d306efef7cd45e67310adbd749195f9",
    ]
    pinned = {
        "1688": ("snap-1688-222302f3a20ecb7c08c72ed0", "222302f3a20ecb7c08c72ed09a2942e0ae41aa83c1a0086b47ddd9c0679ac776"),
        "cainiao": ("snap-cainiao-a8a898392298ebaa644a783e", "a8a898392298ebaa644a783ed30f4f5dc994c4245e175974ad71a3552b9293d8"),
        "dingding": ("snap-dingding-09ae1ecd000f1688f61e99a0", "09ae1ecd000f1688f61e99a07f7c36fae8ad0dbd7c9287f8857344ec6e3a70ad"),
        "taobao": ("snap-taobao-834d549e8982036ce1438963", "834d549e8982036ce1438963983527791e70997603616758bac4fb8f7c29d38b"),
        "tencentcloud": ("snap-tencentcloud-e55bc8c508e839813ae20cd0", "e55bc8c508e839813ae20cd04f7af034fd4b76745c5ee1efc49b14b3ca57a7b8"),
        "tiktok": ("snap-tiktok-d7c408670d9f72fda616937c", "d7c408670d9f72fda616937c2419e8311119b1827bdb34848a2d6748e3a934e6"),
        "tmall": ("snap-tmall-17de7049e2f7bf67cb88c785", "17de7049e2f7bf67cb88c7859d6d071375e89173e148cbceee484925843f8a90"),
    }
    for sid, (snapshot_id, release_digest) in pinned.items():
        binding = {"snapshot_id": snapshot_id, "release_digest": release_digest}
        for source_ref in source_refs:
            assert is_exact_phase2_lkg(sid, source_ref, binding)
            assert not is_exact_phase2_lkg(sid, source_ref, {**binding, "snapshot_id": snapshot_id + "-changed"})
            assert not is_exact_phase2_lkg(sid, source_ref, {**binding, "release_digest": "0" * 64})
        assert not is_exact_phase2_lkg(sid, "a" * 40, binding)


def test_release_handoff_qualification_is_candidate_only():
    from scripts.source_provenance_gate import release_handoff_eligible

    assert release_handoff_eligible({"validation": {"release_state": "CANDIDATE"}})
    assert release_handoff_eligible({"validation": {"release_state": "CANDIDATE", "handoff_eligible": True}})
    assert not release_handoff_eligible({"validation": {"release_state": "REVIEW"}})
    assert not release_handoff_eligible({"validation": {"release_state": "CANDIDATE", "handoff_eligible": False}})
    assert not release_handoff_eligible({})


def test_provenance_gate_direct_script_entrypoint_imports_shared_policy() -> None:
    repository_root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [
            sys.executable,
            str(repository_root / "scripts" / "source_provenance_gate.py"),
            "--help",
        ],
        cwd=repository_root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "registry" in result.stdout.lower()


def _legacy_lkg_test_binding(source_ref: str, body: bytes) -> dict:
    import hashlib

    return {
        "status": "active",
        "source_id": "popular-rules-source",
        "source_ref": source_ref,
        "verified_input_commit": "b" * 40,
        "artifact_path": "generated/source/qqmail/domains.txt",
        "release_path": "releases/qqmail/snap-qqmail-legacy/release.json",
        "snapshot_id": "snap-qqmail-legacy",
        "content_digest": "c" * 64,
        "evidence_digest": "d" * 64,
        "policy_digest": "e" * 64,
        "generator_digest": "f" * 64,
        "release_digest": "0" * 64,
        "release_identity_version": "2",
        "expected_sha256": hashlib.sha256(body).hexdigest(),
    }


def _legacy_lkg_test_release() -> dict:
    return {
        "service_id": "qqmail",
        "snapshot_id": "snap-qqmail-legacy",
        "content_digest": "c" * 64,
        "evidence_digest": "d" * 64,
        "policy_digest": "e" * 64,
        "generator_digest": "f" * 64,
        "release_digest": "0" * 64,
        "release_identity_version": "2",
    }


def test_legacy_lkg_without_exact_ref_lifecycle_record_fails_closed(monkeypatch):
    import json
    import scripts.source_provenance_gate as gate

    source_ref = "f" * 40
    body = b"example.org\\n"
    lifecycle_raw = json.dumps({
        "schema": "popular_rules_source_lifecycle_v1",
        "services": {},
    }, sort_keys=True).encode("utf-8")
    gate.get_source_lifecycle.cache_clear()
    monkeypatch.setattr(gate, "get_json", lambda *args, **kwargs: _legacy_lkg_test_release())
    monkeypatch.setattr(
        gate,
        "get_text",
        lambda url, *args, **kwargs: (
            lifecycle_raw if url.endswith("config/source_canary_state.yaml") else body
        ),
    )

    result = gate.verify_binding(
        "qqmail", _legacy_lkg_test_binding(source_ref, body)
    )

    assert result["status"] == "FAIL"
    assert any(
        "lifecycle service record missing at immutable source_ref" in error
        for error in result["errors"]
    )


def test_legacy_lkg_when_exact_ref_lifecycle_cannot_be_read_fails_closed(monkeypatch):
    import scripts.source_provenance_gate as gate

    source_ref = "g" * 40
    body = b"example.org\\n"
    gate.get_source_lifecycle.cache_clear()

    def fake_get_text(url, *args, **kwargs):
        if url.endswith("config/source_canary_state.yaml"):
            raise OSError("simulated exact-ref Source lifecycle read failure")
        return body

    monkeypatch.setattr(gate, "get_json", lambda *args, **kwargs: _legacy_lkg_test_release())
    monkeypatch.setattr(gate, "get_text", fake_get_text)

    result = gate.verify_binding(
        "qqmail", _legacy_lkg_test_binding(source_ref, body)
    )

    assert result["status"] == "FAIL"
    assert any(
        "legacy LKG lifecycle SSOT fetch/parse failed" in error
        and "simulated exact-ref Source lifecycle read failure" in error
        for error in result["errors"]
    )


def test_legacy_lkg_without_attestation_rejects_verified_state(monkeypatch):
    import json
    import scripts.source_provenance_gate as gate

    source_ref = "h" * 40
    body = b"example.org\\n"
    lifecycle_raw = json.dumps({
        "schema": "popular_rules_source_lifecycle_v1",
        "services": {"qqmail": {"state": "verified", "enabled": True}},
    }, sort_keys=True).encode("utf-8")
    gate.get_source_lifecycle.cache_clear()
    monkeypatch.setattr(gate, "get_json", lambda *args, **kwargs: _legacy_lkg_test_release())
    monkeypatch.setattr(
        gate,
        "get_text",
        lambda url, *args, **kwargs: (
            lifecycle_raw if url.endswith("config/source_canary_state.yaml") else body
        ),
    )

    result = gate.verify_binding(
        "qqmail", _legacy_lkg_test_binding(source_ref, body)
    )

    assert result["status"] == "FAIL"
    assert result["binding_disposition"] == "INELIGIBLE"
    assert result["runtime_eligible"] is False
    assert "legacy_lkg_state_is_review_or_canary" in result["failed_checks"]
