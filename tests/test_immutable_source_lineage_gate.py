from __future__ import annotations

import hashlib
import json
from pathlib import Path

import yaml

from scripts.immutable_source_lineage_gate import main


def test_lineage_gate_accepts_exact_immutable_artifact(tmp_path: Path, monkeypatch) -> None:
    repo = tmp_path / "repo"
    (repo / "sources").mkdir(parents=True)
    (repo / "backup/2026-09-21/manifests").mkdir(parents=True)
    (repo / "backup/2026-09-21/sources/popular-rules-source").mkdir(parents=True)

    body = b"example.org\n"
    digest = hashlib.sha256(body).hexdigest()
    (repo / "backup/2026-09-21/sources/popular-rules-source/PRS_qqmail.domains.txt").write_bytes(body)

    (repo / "sources/immutable_registry.yaml").write_text(
        yaml.safe_dump({
            "bindings": {"qqmail": {
                "status": "active",
                "source_ref": "a" * 40,
                "artifact_path": "generated/source/qqmail/domains.txt",
                "release_path": "releases/qqmail/snap/release.json",
                "snapshot_id": "snap-qqmail-test",
                "content_digest": "b" * 64,
                "expected_sha256": digest,
                "lifecycle_ref": "a" * 40,
                "lifecycle_state": "verified",
                "lifecycle_config_sha256": "c" * 64,
            }}
        }, sort_keys=False),
        encoding="utf-8",
    )
    (repo / "sources/registry.yaml").write_text(
        yaml.safe_dump({
            "sources": [{
                "id": "popular-rules-source",
                "rules": [{"service": "qqmail", "name": "qqmail", "path": "generated/source/qqmail/domains.txt", "enabled": True}],
            }]
        }, sort_keys=False),
        encoding="utf-8",
    )
    item = {
        "service": "qqmail",
        "path": "generated/source/qqmail/domains.txt",
        "status": "skipped",
        "sha256": digest,
        "cas_sha256": digest,
        "local": "sources/popular-rules-source/PRS_qqmail.domains.txt",
        "immutable": {
            "source_ref": "a" * 40,
            "release_path": "releases/qqmail/snap/release.json",
            "snapshot_id": "snap-qqmail-test",
            "content_digest": "b" * 64,
            "expected_sha256": digest,
        },
    }
    (repo / "backup/2026-09-21/manifests/popular-rules-source.json").write_text(
        json.dumps({"files": [item]}), encoding="utf-8"
    )
    (repo / "backup/2026-09-21/manifests/_collection.json").write_text(
        json.dumps({"status": "ok"}), encoding="utf-8"
    )

    import scripts.immutable_source_lineage_gate as gate
    monkeypatch.setattr(gate, "ROOT", repo)
    monkeypatch.setattr(gate, "REGISTRY", repo / "sources/registry.yaml")
    monkeypatch.setattr(gate, "IMMUTABLE", repo / "sources/immutable_registry.yaml")
    monkeypatch.setattr("sys.argv", ["gate", "--collection-root", "backup/2026-09-21"])
    assert main() == 0


def test_lineage_gate_rejects_digest_drift(tmp_path: Path, monkeypatch) -> None:
    repo = tmp_path / "repo"
    (repo / "sources").mkdir(parents=True)
    (repo / "backup/2026-09-21/manifests").mkdir(parents=True)
    (repo / "backup/2026-09-21/sources/popular-rules-source").mkdir(parents=True)
    body = b"stale.example.org\n"
    actual = hashlib.sha256(body).hexdigest()
    expected = "a" * 64
    (repo / "backup/2026-09-21/sources/popular-rules-source/PRS_qqmail.domains.txt").write_bytes(body)

    (repo / "sources/immutable_registry.yaml").write_text(
        yaml.safe_dump({"bindings": {"qqmail": {
            "status": "active", "source_ref": "a"*40, "release_path": "r",
            "snapshot_id": "s", "content_digest": "b"*64, "expected_sha256": expected,
            "lifecycle_ref": "a"*40, "lifecycle_state": "verified", "lifecycle_config_sha256": "c"*64
        }}}, sort_keys=False), encoding="utf-8"
    )
    (repo / "sources/registry.yaml").write_text(
        yaml.safe_dump({"sources": [{"id":"popular-rules-source","rules":[{"service":"qqmail","name":"qqmail","path":"generated/source/qqmail/domains.txt","enabled":True}]}]}, sort_keys=False), encoding="utf-8"
    )
    (repo / "backup/2026-09-21/manifests/popular-rules-source.json").write_text(
        json.dumps({"files": [{"service":"qqmail","path":"generated/source/qqmail/domains.txt","status":"skipped","sha256":actual,"local":"sources/popular-rules-source/PRS_qqmail.domains.txt","immutable":{"source_ref":"a"*40,"release_path":"r","snapshot_id":"s","content_digest":"b"*64,"expected_sha256":expected}}]}),
        encoding="utf-8"
    )
    (repo / "backup/2026-09-21/manifests/_collection.json").write_text(json.dumps({"status":"ok"}), encoding="utf-8")
    import scripts.immutable_source_lineage_gate as gate
    monkeypatch.setattr(gate, "ROOT", repo)
    monkeypatch.setattr(gate, "REGISTRY", repo / "sources/registry.yaml")
    monkeypatch.setattr(gate, "IMMUTABLE", repo / "sources/immutable_registry.yaml")
    monkeypatch.setattr("sys.argv", ["gate", "--collection-root", "backup/2026-09-21"])
    assert main() == 1


def test_lineage_gate_rejects_main_branch_acquisition_url(tmp_path: Path, monkeypatch) -> None:
    repo = tmp_path / "repo"
    (repo / "sources").mkdir(parents=True)
    (repo / "backup/2026-09-21/manifests").mkdir(parents=True)
    (repo / "backup/2026-09-21/sources/popular-rules-source").mkdir(parents=True)
    body = b"example.org\\n"
    digest = hashlib.sha256(body).hexdigest()
    (repo / "backup/2026-09-21/sources/popular-rules-source/PRS_qqmail.domains.txt").write_bytes(body)
    ref = "a" * 40
    (repo / "sources/immutable_registry.yaml").write_text(
        yaml.safe_dump({"bindings": {"qqmail": {
            "status": "active", "source_ref": ref, "release_path": "r",
            "snapshot_id": "s", "content_digest": "b"*64, "expected_sha256": digest,
            "lifecycle_ref": ref, "lifecycle_state": "verified", "lifecycle_config_sha256": "c"*64
        }}}, sort_keys=False), encoding="utf-8"
    )
    (repo / "sources/registry.yaml").write_text(
        yaml.safe_dump({"sources": [{"id":"popular-rules-source","rules":[{"service":"qqmail","name":"qqmail","path":"generated/source/qqmail/domains.txt","enabled":True}]}]}, sort_keys=False), encoding="utf-8"
    )
    item = {
        "service":"qqmail","path":"generated/source/qqmail/domains.txt","status":"ok","sha256":digest,
        "local":"sources/popular-rules-source/PRS_qqmail.domains.txt",
        "url":"https://raw.githubusercontent.com/cn-wanmei/Popular-Rules-Source/main/generated/source/qqmail/domains.txt",
        "immutable":{"source_ref":ref,"release_path":"r","snapshot_id":"s","content_digest":"b"*64,"expected_sha256":digest}
    }
    (repo / "backup/2026-09-21/manifests/popular-rules-source.json").write_text(json.dumps({"files":[item]}),encoding="utf-8")
    (repo / "backup/2026-09-21/manifests/_collection.json").write_text(json.dumps({"status":"ok"}),encoding="utf-8")
    import scripts.immutable_source_lineage_gate as gate
    monkeypatch.setattr(gate,"ROOT",repo)
    monkeypatch.setattr(gate,"REGISTRY",repo/"sources/registry.yaml")
    monkeypatch.setattr(gate,"IMMUTABLE",repo/"sources/immutable_registry.yaml")
    monkeypatch.setattr("sys.argv",["gate","--collection-root","backup/2026-09-21"])
    assert main() == 1


def test_lineage_gate_allows_integral_historical_backup_when_active_binding_is_newer(tmp_path: Path, monkeypatch) -> None:
    repo = tmp_path / "repo"
    (repo / "sources").mkdir(parents=True)
    (repo / "backup/2026-09-21/manifests").mkdir(parents=True)
    (repo / "backup/2026-09-21/sources/popular-rules-source").mkdir(parents=True)

    body = b"example.org\n"
    digest = hashlib.sha256(body).hexdigest()
    (repo / "backup/2026-09-21/sources/popular-rules-source/PRS_qqmail.domains.txt").write_bytes(body)

    old_ref = "a" * 40
    new_ref = "b" * 40
    historical = {
        "source_ref": old_ref,
        "release_path": "releases/qqmail/snap-qqmail-old/release.json",
        "snapshot_id": "snap-qqmail-old",
        "content_digest": "c" * 64,
        "expected_sha256": digest,
    }
    (repo / "sources/immutable_registry.yaml").write_text(
        yaml.safe_dump({
            "bindings": {"qqmail": {
                "status": "active",
                "source_ref": new_ref,
                "release_path": "releases/qqmail/snap-qqmail-new/release.json",
                "snapshot_id": "snap-qqmail-new",
                "content_digest": "d" * 64,
                "expected_sha256": digest,
                "lifecycle_ref": new_ref,
                "lifecycle_state": "verified",
                "lifecycle_config_sha256": "e" * 64,
            }}
        }, sort_keys=False),
        encoding="utf-8",
    )
    (repo / "sources/registry.yaml").write_text(
        yaml.safe_dump({
            "sources": [{
                "id": "popular-rules-source",
                "rules": [{
                    "service": "qqmail",
                    "name": "qqmail",
                    "path": "generated/source/qqmail/domains.txt",
                    "enabled": True,
                }],
            }]
        }, sort_keys=False),
        encoding="utf-8",
    )
    item = {
        "service": "qqmail",
        "path": "generated/source/qqmail/domains.txt",
        "status": "ok",
        "sha256": digest,
        "local": "sources/popular-rules-source/PRS_qqmail.domains.txt",
        "url": f"https://raw.githubusercontent.com/cn-wanmei/Popular-Rules-Source/{old_ref}/generated/source/qqmail/domains.txt",
        "immutable": historical,
    }
    (repo / "backup/2026-09-21/manifests/popular-rules-source.json").write_text(
        json.dumps({"files": [item]}), encoding="utf-8"
    )
    (repo / "backup/2026-09-21/manifests/_collection.json").write_text(
        json.dumps({"status": "ok"}), encoding="utf-8"
    )

    import scripts.immutable_source_lineage_gate as gate
    monkeypatch.setattr(gate, "ROOT", repo)
    monkeypatch.setattr(gate, "REGISTRY", repo / "sources/registry.yaml")
    monkeypatch.setattr(gate, "IMMUTABLE", repo / "sources/immutable_registry.yaml")
    monkeypatch.setattr("sys.argv", ["gate", "--collection-root", "backup/2026-09-21"])
    assert main() == 0



def test_lineage_gate_holds_unattested_lkg_when_not_collected(tmp_path: Path, monkeypatch) -> None:
    repo = tmp_path / "repo"
    (repo / "sources").mkdir(parents=True)
    (repo / "backup/2026-12-04/manifests").mkdir(parents=True)
    (repo / "backup/2026-12-04/sources/popular-rules-source").mkdir(parents=True)
    (repo / "sources/immutable_registry.yaml").write_text(
        yaml.safe_dump({"bindings": {"qq": {
            "status": "active", "source_ref": "a" * 40,
            "release_path": "releases/qq/snap/release.json",
            "snapshot_id": "snap-qq-legacy", "content_digest": "b" * 64,
            "expected_sha256": "c" * 64,
        }}}, sort_keys=False),
        encoding="utf-8",
    )
    (repo / "sources/registry.yaml").write_text(
        yaml.safe_dump({"sources": [{"id": "popular-rules-source", "rules": [
            {"service": "qq", "name": "qq", "path": "generated/source/qq/domains.txt", "enabled": True}
        ]}]}, sort_keys=False),
        encoding="utf-8",
    )
    (repo / "backup/2026-12-04/manifests/popular-rules-source.json").write_text(
        json.dumps({"files": []}), encoding="utf-8"
    )
    (repo / "backup/2026-12-04/manifests/_collection.json").write_text(
        json.dumps({"status": "ok"}), encoding="utf-8"
    )

    import scripts.immutable_source_lineage_gate as gate
    monkeypatch.setattr(gate, "ROOT", repo)
    monkeypatch.setattr(gate, "REGISTRY", repo / "sources/registry.yaml")
    monkeypatch.setattr(gate, "IMMUTABLE", repo / "sources/immutable_registry.yaml")
    monkeypatch.setattr("sys.argv", [
        "gate", "--collection-root", "backup/2026-12-04",
        "--json-out", "backup/2026-12-04/manifests/lineage.json",
    ])
    assert main() == 0
    report = json.loads((repo / "backup/2026-12-04/manifests/lineage.json").read_text(encoding="utf-8"))
    assert report["held_lkg_count"] == 1
    assert report["held_lkg_services"] == ["qq"]
    assert report["services"]["qq"]["status"] == "held_lkg_not_consumed"


def test_lineage_gate_rejects_unattested_lkg_if_acquired(tmp_path: Path, monkeypatch) -> None:
    repo = tmp_path / "repo"
    (repo / "sources").mkdir(parents=True)
    (repo / "backup/2026-12-04/manifests").mkdir(parents=True)
    (repo / "sources/immutable_registry.yaml").write_text(
        yaml.safe_dump({"bindings": {"qq": {
            "status": "active", "source_ref": "a" * 40,
            "release_path": "releases/qq/snap/release.json",
            "snapshot_id": "snap-qq-legacy", "content_digest": "b" * 64,
            "expected_sha256": "c" * 64,
        }}}, sort_keys=False),
        encoding="utf-8",
    )
    (repo / "sources/registry.yaml").write_text(
        yaml.safe_dump({"sources": [{"id": "popular-rules-source", "rules": [
            {"service": "qq", "name": "qq", "path": "generated/source/qq/domains.txt", "enabled": True}
        ]}]}, sort_keys=False),
        encoding="utf-8",
    )
    (repo / "backup/2026-12-04/manifests/popular-rules-source.json").write_text(
        json.dumps({"files": [{"service": "qq"}]}), encoding="utf-8"
    )
    (repo / "backup/2026-12-04/manifests/_collection.json").write_text(
        json.dumps({"status": "ok"}), encoding="utf-8"
    )

    import scripts.immutable_source_lineage_gate as gate
    monkeypatch.setattr(gate, "ROOT", repo)
    monkeypatch.setattr(gate, "REGISTRY", repo / "sources/registry.yaml")
    monkeypatch.setattr(gate, "IMMUTABLE", repo / "sources/immutable_registry.yaml")
    monkeypatch.setattr("sys.argv", ["gate", "--collection-root", "backup/2026-12-04"])
    assert main() == 1


def test_lineage_gate_rejects_partial_lifecycle_attestation(tmp_path: Path, monkeypatch) -> None:
    repo = tmp_path / "repo"
    (repo / "sources").mkdir(parents=True)
    (repo / "backup/2026-12-04/manifests").mkdir(parents=True)
    (repo / "sources/immutable_registry.yaml").write_text(
        yaml.safe_dump({"bindings": {"qq": {
            "status": "active", "source_ref": "a" * 40,
            "lifecycle_ref": "a" * 40,
            "release_path": "releases/qq/snap/release.json",
            "snapshot_id": "snap-qq-partial", "content_digest": "b" * 64,
            "expected_sha256": "c" * 64,
        }}}, sort_keys=False),
        encoding="utf-8",
    )
    (repo / "sources/registry.yaml").write_text(
        yaml.safe_dump({"sources": [{"id": "popular-rules-source", "rules": [
            {"service": "qq", "name": "qq", "path": "generated/source/qq/domains.txt", "enabled": True}
        ]}]}, sort_keys=False),
        encoding="utf-8",
    )
    (repo / "backup/2026-12-04/manifests/popular-rules-source.json").write_text(
        json.dumps({"files": []}), encoding="utf-8"
    )
    (repo / "backup/2026-12-04/manifests/_collection.json").write_text(
        json.dumps({"status": "ok"}), encoding="utf-8"
    )

    import scripts.immutable_source_lineage_gate as gate
    monkeypatch.setattr(gate, "ROOT", repo)
    monkeypatch.setattr(gate, "REGISTRY", repo / "sources/registry.yaml")
    monkeypatch.setattr(gate, "IMMUTABLE", repo / "sources/immutable_registry.yaml")
    monkeypatch.setattr("sys.argv", ["gate", "--collection-root", "backup/2026-12-04"])
    assert main() == 1



def test_lineage_gate_pr_mode_validates_preexisting_legacy_lkg_snapshot(tmp_path: Path, monkeypatch) -> None:
    repo = tmp_path / "repo"
    (repo / "sources").mkdir(parents=True)
    (repo / "backup/2026-12-04/manifests").mkdir(parents=True)
    (repo / "backup/2026-12-04/sources/popular-rules-source").mkdir(parents=True)
    body = b"legacy-lkg.example.org\n"
    digest = hashlib.sha256(body).hexdigest()
    local = "sources/popular-rules-source/PRS_qq.domains.txt"
    (repo / "backup/2026-12-04" / local).write_bytes(body)
    historical = {
        "source_ref": "a" * 40,
        "release_path": "releases/qq/snap-qq-legacy/release.json",
        "snapshot_id": "snap-qq-legacy",
        "content_digest": "b" * 64,
        "expected_sha256": digest,
    }
    (repo / "sources/immutable_registry.yaml").write_text(
        yaml.safe_dump({"bindings": {"qq": {
            "status": "active", "source_ref": "a" * 40,
            "release_path": historical["release_path"],
            "snapshot_id": historical["snapshot_id"],
            "content_digest": historical["content_digest"],
            "expected_sha256": digest,
        }}}, sort_keys=False),
        encoding="utf-8",
    )
    (repo / "sources/registry.yaml").write_text(
        yaml.safe_dump({"sources": [{"id": "popular-rules-source", "rules": [
            {"service": "qq", "name": "qq", "path": "generated/source/qq/domains.txt", "enabled": True}
        ]}]}, sort_keys=False),
        encoding="utf-8",
    )
    item = {
        "service": "qq",
        "path": "generated/source/qq/domains.txt",
        "status": "ok",
        "sha256": digest,
        "local": local,
        "url": f"https://raw.githubusercontent.com/cn-wanmei/Popular-Rules-Source/{historical['source_ref']}/generated/source/qq/domains.txt",
        "immutable": historical,
    }
    (repo / "backup/2026-12-04/manifests/popular-rules-source.json").write_text(
        json.dumps({"files": [item]}), encoding="utf-8"
    )
    (repo / "backup/2026-12-04/manifests/_collection.json").write_text(
        json.dumps({"status": "ok"}), encoding="utf-8"
    )

    import scripts.immutable_source_lineage_gate as gate
    monkeypatch.setattr(gate, "ROOT", repo)
    monkeypatch.setattr(gate, "REGISTRY", repo / "sources/registry.yaml")
    monkeypatch.setattr(gate, "IMMUTABLE", repo / "sources/immutable_registry.yaml")
    monkeypatch.setattr("sys.argv", [
        "gate", "--collection-root", "backup/2026-12-04", "--allow-missing-current",
    ])
    assert main() == 0



def test_lineage_gate_holds_exact_phase2_lkg_exception_and_rejects_new_acquisition(tmp_path: Path, monkeypatch) -> None:
    repo = tmp_path / "repo"
    (repo / "sources").mkdir(parents=True)
    (repo / "backup/2026-12-04/manifests").mkdir(parents=True)
    source_ref = "4452ae321d306efef7cd45e67310adbd749195f9"
    snapshot_id = "snap-1688-222302f3a20ecb7c08c72ed0"
    release_digest = "222302f3a20ecb7c08c72ed09a2942e0ae41aa83c1a0086b47ddd9c0679ac776"
    binding = {
        "status": "active",
        "source_ref": source_ref,
        "lifecycle_ref": source_ref,
        "lifecycle_state": "production",
        "lifecycle_config_sha256": "d" * 64,
        "release_path": "releases/1688/snap-1688-legacy/release.json",
        "snapshot_id": snapshot_id,
        "release_digest": release_digest,
        "content_digest": "e" * 64,
        "expected_sha256": "f" * 64,
    }
    (repo / "sources/immutable_registry.yaml").write_text(
        yaml.safe_dump({"bindings": {"1688": binding}}, sort_keys=False),
        encoding="utf-8",
    )
    (repo / "sources/registry.yaml").write_text(
        yaml.safe_dump({"sources": [{"id": "popular-rules-source", "rules": [
            {"service": "1688", "name": "1688", "path": "generated/source/1688/domains.txt", "enabled": True}
        ]}]}, sort_keys=False),
        encoding="utf-8",
    )
    manifest = repo / "backup/2026-12-04/manifests/popular-rules-source.json"
    manifest.write_text(json.dumps({"files": []}), encoding="utf-8")
    (repo / "backup/2026-12-04/manifests/_collection.json").write_text(
        json.dumps({"status": "ok"}), encoding="utf-8"
    )

    import scripts.immutable_source_lineage_gate as gate
    monkeypatch.setattr(gate, "ROOT", repo)
    monkeypatch.setattr(gate, "REGISTRY", repo / "sources/registry.yaml")
    monkeypatch.setattr(gate, "IMMUTABLE", repo / "sources/immutable_registry.yaml")
    monkeypatch.setattr("sys.argv", [
        "gate", "--collection-root", "backup/2026-12-04",
        "--json-out", "backup/2026-12-04/manifests/lineage.json",
    ])
    assert main() == 0
    report = json.loads((repo / "backup/2026-12-04/manifests/lineage.json").read_text(encoding="utf-8"))
    assert report["held_lkg_count"] == 1
    assert report["services"]["1688"]["hold_reason"] == "phase2_lkg_exception"

    # The exact legacy tuple remains valid LKG, but a scheduled collection may not
    # include it as a newly acquired Source artifact.
    manifest.write_text(json.dumps({"files": [{"service": "1688"}]}), encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["gate", "--collection-root", "backup/2026-12-04"])
    assert main() == 1
