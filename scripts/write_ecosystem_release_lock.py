#!/usr/bin/env python3
"""Write reports/ecosystem-release-lock.json (v1).

The lock keeps the current rule-index projection pin and canonical identity
contract pin separate. Icon production/rollback pointers are copied unchanged.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import subprocess
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CONTRACT_PATH = ROOT / "config" / "service_identity" / "canonical_services.json"
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git_head() -> str:
    """Resolve the checked-out commit through Git, including symbolic and packed refs."""
    result = subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", "--verify", "HEAD^{commit}"],
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )
    commit = result.stdout.strip().lower()
    if not COMMIT_RE.fullmatch(commit):
        raise RuntimeError(f"git rev-parse returned an invalid HEAD commit: {commit!r}")
    return commit


def resolve_repo_ref_sha(
    repository_full_name: str, ref: str = "main", timeout: int = 30
) -> str:
    """Resolve a public branch to one immutable SHA without the REST Contents API."""
    if not ref or "/" in ref or not re.fullmatch(r"[A-Za-z0-9._-]+", ref):
        raise ValueError(f"unsupported remote branch ref: {ref!r}")
    repository_url = f"https://github.com/{repository_full_name}.git"
    result = subprocess.run(
        [
            "git",
            "ls-remote",
            "--exit-code",
            "--refs",
            repository_url,
            f"refs/heads/{ref}",
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    matches = [
        fields[0].lower()
        for line in result.stdout.splitlines()
        if len(fields := line.split()) == 2 and fields[1] == f"refs/heads/{ref}"
    ]
    if len(matches) != 1 or not COMMIT_RE.fullmatch(matches[0]):
        raise RuntimeError(
            f"git ls-remote did not return exactly one valid SHA40 for {repository_full_name}:{ref}"
        )
    return matches[0]


def fetch_repo_file_bytes(
    repository_full_name: str, path: str, ref: str = "main", timeout: int = 60
) -> bytes:
    url = (
        f"https://api.github.com/repos/{repository_full_name}/contents/{path}"
        f"?ref={ref}&v={time.time_ns()}"
    )
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Popular-Rules-Collection-release-lock-writer",
            "Accept": "application/vnd.github.raw+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        if exc.code not in (403, 429):
            raise
        # Public immutable content remains readable when the REST Contents API
        # is rate-limited. Resolve the branch once, then fetch by exact commit
        # SHA so the fallback cannot observe a moving branch or stale main CDN.
        commit = resolve_repo_ref_sha(repository_full_name, ref, timeout=min(timeout, 30))
        raw_url = f"https://raw.githubusercontent.com/{repository_full_name}/{commit}/{path}"
        raw_request = urllib.request.Request(
            raw_url,
            headers={
                "User-Agent": "Popular-Rules-Collection-release-lock-writer",
                "Cache-Control": "no-cache",
            },
        )
        with urllib.request.urlopen(raw_request, timeout=timeout) as response:
            raw = response.read()
        if not raw:
            raise ValueError(
                f"empty raw file after Contents API HTTP {exc.code} fallback: "
                f"{repository_full_name}@{commit}:{path}"
            ) from None
    if raw.lstrip().startswith(b"{"):
        try:
            envelope = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            envelope = None
        if (
            isinstance(envelope, dict)
            and envelope.get("encoding") == "base64"
            and isinstance(envelope.get("content"), str)
        ):
            return base64.b64decode(envelope["content"])
    return raw


def fetch_repo_json(repository_full_name: str, path: str, ref: str = "main") -> dict[str, Any]:
    data = json.loads(fetch_repo_file_bytes(repository_full_name, path, ref=ref).decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"expected JSON object from {repository_full_name}/{path}")
    return data


def read_identity_inputs(index_path: Path) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
    index_sha = sha256_file(index_path)
    snapshot = fetch_repo_json(
        "cn-wanmei/Popular-Rules-Icon",
        "config/collection_identity_snapshot.json",
    )
    source = snapshot.get("source") if isinstance(snapshot.get("source"), dict) else {}
    projection = snapshot.get("current_rule_projection")
    if not isinstance(projection, dict):
        # Backward compatibility for the pre-contract snapshot schema.
        projection = source if source.get("path") == "rule/_index.yaml" else {}

    projection_sha = str(
        projection.get("file_sha256") or projection.get("file_sha") or ""
    ).strip().lower()
    projection_ref = str(projection.get("ref") or "").strip().lower()
    if not projection_sha or not projection_ref:
        raise ValueError("Icon snapshot is missing a current rule-index projection pin")

    contract_sha = str(source.get("file_sha256") or source.get("file_sha") or "").strip().lower()
    contract_ref = str(source.get("ref") or "").strip().lower()
    if source.get("path") == "config/service_identity/canonical_services.json":
        if not SHA256_RE.fullmatch(contract_sha) or not COMMIT_RE.fullmatch(contract_ref):
            raise ValueError("Icon snapshot has an invalid canonical identity contract pin")
        if not CONTRACT_PATH.is_file():
            raise ValueError("local Collection canonical identity contract is missing")
        local_contract_sha = sha256_file(CONTRACT_PATH)
        if contract_sha != local_contract_sha:
            raise ValueError(
                f"Icon canonical contract SHA {contract_sha} != local Collection contract {local_contract_sha}"
            )

        contract = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
        baseline = snapshot.get("published_identity_baseline")
        expected_baseline = (contract.get("sources") or {}).get("legacy_identity_baseline") or {}
        if not isinstance(baseline, dict):
            raise ValueError("Icon snapshot is missing its historical published identity baseline")
        if (
            baseline.get("ref") != expected_baseline.get("ref")
            or baseline.get("path") != expected_baseline.get("path")
            or baseline.get("git_blob_sha1") != expected_baseline.get("blob_sha1")
        ):
            raise ValueError("Icon published identity baseline differs from Collection contract evidence")

        counts = contract.get("counts") or {}
        if snapshot.get("canonical_service_count") != counts.get("canonical_services"):
            raise ValueError("Icon canonical service count differs from Collection contract")
        if snapshot.get("icon_registry_service_count") != counts.get("icon_registry_required_services"):
            raise ValueError("Icon authorization count differs from Collection contract")
        if len(snapshot.get("canonical_services") or {}) != counts.get("canonical_services"):
            raise ValueError("Icon canonical_services map does not match contract count")
        if len(snapshot.get("services") or {}) != counts.get("icon_registry_required_services"):
            raise ValueError("Icon services authorization map does not match contract count")
    else:
        contract = {}

    return index_sha, projection_sha, projection, {
        "snapshot": snapshot,
        "source": source,
        "contract_sha": contract_sha,
        "contract_ref": contract_ref,
        "contract": contract,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", default="")
    ap.add_argument("--require-icon-identity", action="store_true")
    ap.add_argument("--out", default="reports/ecosystem-release-lock.json")
    args = ap.parse_args()

    index_path = ROOT / "rule" / "_index.yaml"
    if not index_path.is_file():
        print("missing rule/_index.yaml")
        return 1

    index_sha = sha256_file(index_path)
    commit = git_head()
    try:
        index_sha, projection_sha, projection, identity = read_identity_inputs(index_path)
    except Exception as exc:
        if args.require_icon_identity:
            print(f"FAIL: Icon identity snapshot: {exc}")
            return 1
        print(f"WARN: Icon identity snapshot: {exc}")
        projection_sha = ""
        projection = {}
        identity = {"snapshot": {}, "source": {}, "contract_sha": "", "contract_ref": "", "contract": {}}

    snapshot = identity["snapshot"]
    source = identity["source"]
    contract = identity["contract"]
    contract_sha = identity["contract_sha"]
    contract_ref = identity["contract_ref"]
    projection_ref = str(projection.get("ref") or "").strip()
    projection_matches_index = bool(projection_sha and projection_sha == index_sha)

    if args.require_icon_identity:
        if source.get("path") != "config/service_identity/canonical_services.json":
            print("FAIL: Icon snapshot does not consume the Collection canonical identity contract")
            return 1
        if not projection_matches_index:
            print(
                f"FAIL: Icon current rule projection sha256 {projection_sha or '<missing>'} "
                f"!= Collection index {index_sha}"
            )
            return 1
        if not COMMIT_RE.fullmatch(contract_ref) or not SHA256_RE.fullmatch(contract_sha):
            print("FAIL: Icon canonical identity contract pin is incomplete")
            return 1

    baseline = snapshot.get("published_identity_baseline")
    if not isinstance(baseline, dict):
        baseline = {}
    pointers: dict[str, Any] = {}
    try:
        import yaml

        pointers = yaml.safe_load(
            fetch_repo_file_bytes("cn-wanmei/Popular-Rules-Icon", "config/release-pointers.yaml")
        ) or {}
    except Exception as exc:
        print(f"WARN: Icon release-pointers: {exc}")

    durable: dict[str, Any] = {}
    try:
        durable = fetch_repo_json(
            "cn-wanmei/Popular-Rules-Source", "reports/durable-bridge/latest.json"
        )
    except Exception as exc:
        print(f"WARN: Source durable-bridge: {exc}")

    clients: dict[str, Any] = {}
    manifest = ROOT / "generated" / "manifest.json"
    if manifest.is_file():
        try:
            parsed = json.loads(manifest.read_text(encoding="utf-8"))
            if isinstance(parsed, dict):
                for key in ("clients", "client_digests", "artifacts", "by_client"):
                    if isinstance(parsed.get(key), dict):
                        clients.update({str(client_key): value for client_key, value in parsed[key].items()})
                        break
                if not clients and "digest" in parsed:
                    clients["manifest_digest"] = parsed.get("digest")
        except Exception as exc:
            print(f"WARN: local manifest: {exc}")

    counts = contract.get("counts") or {}
    lock = {
        "schema": "popular_rules_ecosystem_release_lock_v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "collection": {
            "commit": commit,
            "index_sha256": index_sha,
            "run_id": args.run_id or None,
        },
        "source": {
            "repository": "cn-wanmei/Popular-Rules-Source",
            "persistence_commit": durable.get("persistence_commit"),
            "run_completeness": durable.get("run_completeness"),
            "seal_completeness": durable.get("seal_completeness"),
            "persisted_count": durable.get("persisted_count"),
        },
        "icon": {
            "repository": "cn-wanmei/Popular-Rules-Icon",
            "branch": "dist",
            "release_id": pointers.get("production"),
            "rollback_id": pointers.get("rollback"),
            "frozen": pointers.get("frozen"),
            # Backward-compatible field names continue to represent the current
            # rule-index projection, not the canonical identity contract file.
            "collection_identity_ref": projection_ref or None,
            "collection_identity_sha256": projection_sha or None,
            "identity_matches_index": projection_matches_index,
            # New independent canonical identity pin.
            "canonical_identity_ref": contract_ref or None,
            "canonical_identity_sha256": contract_sha or None,
            "canonical_service_count": snapshot.get("canonical_service_count"),
            "icon_registry_service_count": snapshot.get("icon_registry_service_count"),
            # Historical production/rollback baseline remains explicit and immutable.
            "published_identity_baseline_ref": baseline.get("ref"),
            "published_identity_baseline_sha256": (
                baseline.get("file_sha256") or baseline.get("file_sha")
            ),
            "published_identity_service_count": baseline.get("service_count"),
        },
        "clients": clients,
    }

    output = ROOT / args.out
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(lock, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"wrote {output} collection_commit={commit} "
        f"projection_ref={projection_ref or '<missing>'} "
        f"canonical_identity_ref={contract_ref or '<missing>'} "
        f"identity_ok={lock['icon']['identity_matches_index']} "
        f"canonical_identity_sha256={contract_sha or '<legacy>'} "
        f"source_persist={lock['source']['persistence_commit']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
