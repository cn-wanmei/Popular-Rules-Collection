#!/usr/bin/env python3
"""Reconcile Icon with Collection's canonical contract and current rule projection.

The canonical service identity contract and the rule index are independent inputs.
The first controls identity classification; the second is a current rule-directory
projection that must remain content-pinned for release-lock consistency.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ICON_SNAPSHOT_API_URL = (
    "https://api.github.com/repos/cn-wanmei/Popular-Rules-Icon/"
    "contents/config/collection_identity_snapshot.json"
)
ICON_REPO_GIT_URL = "https://github.com/cn-wanmei/Popular-Rules-Icon.git"
ICON_SNAPSHOT_PATH = "config/collection_identity_snapshot.json"
ICON_RAW_URL = "https://raw.githubusercontent.com/cn-wanmei/Popular-Rules-Icon/"
COLLECTION_REPO_GIT_URL = "https://github.com/cn-wanmei/Popular-Rules-Collection.git"
COLLECTION_RAW_URL = "https://raw.githubusercontent.com/cn-wanmei/Popular-Rules-Collection/"
COLLECTION_CONTRACT_PATH = "config/service_identity/canonical_services.json"
COLLECTION_INDEX_PATH = "rule/_index.yaml"
ICON_DISPATCH_URL = "https://api.github.com/repos/cn-wanmei/Popular-Rules-Icon/dispatches"
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")


def fetch_snapshot(timeout: int = 20) -> dict[str, Any]:
    raw = fetch_contents_api_bytes(
        ICON_SNAPSHOT_API_URL,
        timeout=timeout,
        token=os.environ.get("ICON_DISPATCH_TOKEN", "").strip() or None,
    )
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Icon identity snapshot root is not an object")
    return data


def resolve_icon_main_sha(timeout: int = 30) -> str:
    """Resolve Icon main once so a rate-limit fallback reads immutable content."""
    result = subprocess.run(
        [
            "git",
            "ls-remote",
            "--exit-code",
            "--refs",
            ICON_REPO_GIT_URL,
            "refs/heads/main",
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    matches = [
        fields[0].lower()
        for line in result.stdout.splitlines()
        if len(fields := line.split()) == 2 and fields[1] == "refs/heads/main"
    ]
    if len(matches) != 1 or not COMMIT_RE.fullmatch(matches[0]):
        raise RuntimeError("git ls-remote did not return exactly one valid Icon main SHA40")
    return matches[0]


def fetch_contents_api_bytes(
    api_file_url: str, timeout: int = 30, *, token: str | None = None
) -> bytes:
    url = f"{api_file_url}?ref=main&v={time.time_ns()}"
    headers = {
        "User-Agent": "Popular-Rules-Collection-identity-coordinator",
        "Accept": "application/vnd.github.raw+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        if api_file_url != ICON_SNAPSHOT_API_URL or exc.code not in (403, 429):
            raise
        # GitHub's Contents API may rate-limit the authenticated preflight.
        # Resolve Icon main once and fetch by immutable SHA; never fall back to
        # an unpinned raw/main URL or hide non-rate-limit HTTP errors.
        icon_sha = resolve_icon_main_sha(timeout=min(timeout, 30))
        raw_url = f"{ICON_RAW_URL}{icon_sha}/{ICON_SNAPSHOT_PATH}"
        raw_request = urllib.request.Request(
            raw_url,
            headers={
                "User-Agent": "Popular-Rules-Collection-identity-coordinator",
                "Cache-Control": "no-cache",
                "Pragma": "no-cache",
            },
        )
        with urllib.request.urlopen(raw_request, timeout=timeout) as response:
            raw = response.read()
        if not raw:
            raise ValueError(
                f"empty Icon identity snapshot after Contents API HTTP {exc.code} fallback: "
                f"Icon@{icon_sha}:{ICON_SNAPSHOT_PATH}"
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


def fetch_exact_collection_file(ref: str, path: str, timeout: int = 60) -> bytes:
    if not COMMIT_RE.fullmatch(ref):
        raise ValueError(f"invalid immutable Collection commit SHA: {ref!r}")
    request = urllib.request.Request(
        f"{COLLECTION_RAW_URL}{ref}/{path}",
        headers={
            "User-Agent": "Popular-Rules-Collection-identity-coordinator",
            "Cache-Control": "no-cache",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read()
    if not raw:
        raise ValueError(f"Collection file is empty at {ref}:{path}")
    return raw


def resolve_collection_main_sha(timeout: int = 30) -> str:
    result = subprocess.run(
        [
            "git",
            "ls-remote",
            "--exit-code",
            "--refs",
            COLLECTION_REPO_GIT_URL,
            "refs/heads/main",
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    matches = [
        fields[0].lower()
        for line in result.stdout.splitlines()
        if len(fields := line.split()) == 2 and fields[1] == "refs/heads/main"
    ]
    if len(matches) != 1 or not COMMIT_RE.fullmatch(matches[0]):
        raise RuntimeError(
            "git ls-remote did not return exactly one valid SHA40 for Collection main"
        )
    return matches[0]


def fetch_current_collection_inputs(timeout: int = 60) -> tuple[str, bytes, bytes]:
    """Fetch the rule projection and canonical contract at the same immutable main commit."""
    collection_sha = resolve_collection_main_sha(timeout=min(timeout, 30))
    index_raw = fetch_exact_collection_file(collection_sha, COLLECTION_INDEX_PATH, timeout)
    contract_raw = fetch_exact_collection_file(collection_sha, COLLECTION_CONTRACT_PATH, timeout)
    return collection_sha, index_raw, contract_raw


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def current_git_sha() -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
        return result.stdout.strip()
    except Exception:
        return os.environ.get("GITHUB_SHA", "unknown")


def pinned_sha(snapshot: dict[str, Any]) -> str:
    """Backward-compatible accessor for the canonical contract content digest."""
    source = snapshot.get("source")
    if not isinstance(source, dict):
        return ""
    return str(source.get("file_sha256") or source.get("file_sha") or "").strip().lower()


def pinned_ref(snapshot: dict[str, Any]) -> str:
    """Backward-compatible accessor for the canonical contract immutable ref."""
    source = snapshot.get("source")
    return str(source.get("ref") or "") if isinstance(source, dict) else ""


def fetch_current_collection_index(timeout: int = 30) -> bytes:
    """Backward-compatible index-only reader; strict paths use both identity inputs."""
    collection_sha = resolve_collection_main_sha(timeout=min(timeout, 30))
    return fetch_exact_collection_file(collection_sha, COLLECTION_INDEX_PATH, timeout)


def snapshot_pins(snapshot: dict[str, Any]) -> tuple[str, str, bool]:
    source = snapshot.get("source") if isinstance(snapshot.get("source"), dict) else {}
    projection = (
        snapshot.get("current_rule_projection")
        if isinstance(snapshot.get("current_rule_projection"), dict)
        else {}
    )
    contract_sha = str(source.get("file_sha256") or source.get("file_sha") or "").strip().lower()
    projection_sha = str(
        projection.get("file_sha256") or projection.get("file_sha") or ""
    ).strip().lower()
    contract_source_ok = (
        source.get("path") == COLLECTION_CONTRACT_PATH
        and bool(COMMIT_RE.fullmatch(str(source.get("ref") or "")))
        and bool(SHA_RE.fullmatch(contract_sha))
    )
    projection_source_ok = (
        projection.get("path") == COLLECTION_INDEX_PATH
        and bool(COMMIT_RE.fullmatch(str(projection.get("ref") or "")))
        and bool(SHA_RE.fullmatch(projection_sha))
    )
    return contract_sha, projection_sha, bool(contract_source_ok and projection_source_ok)


def baseline_matches_contract(snapshot: dict[str, Any], contract: dict[str, Any]) -> bool:
    expected = (contract.get("sources") or {}).get("legacy_identity_baseline") or {}
    actual = snapshot.get("published_identity_baseline")
    if not isinstance(actual, dict):
        return False
    return (
        actual.get("repository") == expected.get("repository", "cn-wanmei/Popular-Rules-Collection")
        and actual.get("ref") == expected.get("ref")
        and actual.get("path") == expected.get("path") == COLLECTION_INDEX_PATH
        and actual.get("git_blob_sha1") == expected.get("blob_sha1")
        and bool(SHA_RE.fullmatch(str(actual.get("file_sha256") or actual.get("file_sha") or "")))
    )


def identity_matches(
    snapshot: dict[str, Any],
    expected_contract_sha: str,
    expected_index_sha: str,
    contract: dict[str, Any],
    expected_collection_sha: str | None = None,
) -> tuple[bool, str]:
    pinned_contract_sha, pinned_index_sha, pin_shapes_ok = snapshot_pins(snapshot)
    if not pin_shapes_ok:
        return False, "snapshot does not contain canonical-contract and current-projection pins"
    if pinned_contract_sha != expected_contract_sha:
        return False, (
            f"canonical contract SHA mismatch: pinned={pinned_contract_sha or '<missing>'}, "
            f"expected={expected_contract_sha}"
        )
    if pinned_index_sha != expected_index_sha:
        return False, (
            f"current rule projection SHA mismatch: pinned={pinned_index_sha or '<missing>'}, "
            f"expected={expected_index_sha}"
        )
    if expected_collection_sha:
        source = snapshot.get("source") if isinstance(snapshot.get("source"), dict) else {}
        projection = snapshot.get("current_rule_projection") if isinstance(snapshot.get("current_rule_projection"), dict) else {}
        if source.get("ref") != expected_collection_sha or projection.get("ref") != expected_collection_sha:
            return False, (
                "snapshot immutable refs do not target current Collection main commit: "
                f"contract_ref={source.get('ref')!r}, projection_ref={projection.get('ref')!r}, "
                f"expected={expected_collection_sha}"
            )
    if not baseline_matches_contract(snapshot, contract):
        return False, "published identity baseline no longer matches Collection contract evidence"

    counts = contract.get("counts") or {}
    if snapshot.get("canonical_service_count") != counts.get("canonical_services"):
        return False, "snapshot canonical service count differs from the Collection contract"
    if snapshot.get("icon_registry_service_count") != counts.get("icon_registry_required_services"):
        return False, "snapshot Icon authorization count differs from the Collection contract"
    if snapshot.get("service_count") != counts.get("icon_registry_required_services"):
        return False, "snapshot services projection count differs from Icon authorization"
    expected_icon_services = {
        service_id: item
        for service_id, item in (contract.get("services") or {}).items()
        if isinstance(item, dict) and item.get("icon_registry_required") is True
    }
    expected_maps = {
        "canonical_services": contract.get("services") or {},
        "services": expected_icon_services,
        "aliases": contract.get("aliases") or {},
        "aggregates": contract.get("aggregates") or {},
        "review_required": contract.get("review_required") or {},
        "build_report_service_views": contract.get("build_report_service_views") or {},
    }
    for name, expected in expected_maps.items():
        if snapshot.get(name) != expected:
            return False, f"snapshot {name} differs from the pinned Collection identity contract"
    return True, "canonical contract, authorization projection and current rule projection both match"


def dispatch_identity_refresh(
    token: str,
    source: str,
    collection_sha: str,
    contract_sha: str,
    index_sha: str,
) -> None:
    payload = {
        "event_type": "collection-identity-changed",
        "client_payload": {
            "source": source,
            "collection_sha": collection_sha,
            "contract_sha256": contract_sha,
            "index_sha256": index_sha,
        },
    }
    req = urllib.request.Request(
        ICON_DISPATCH_URL,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "Popular-Rules-Collection-identity-coordinator",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            if response.status not in (200, 201, 202, 204):
                raise RuntimeError(f"GitHub dispatch returned HTTP {response.status}")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(
            f"GitHub rejected Icon identity dispatch (HTTP {exc.code}); verify "
            "ICON_DISPATCH_TOKEN repository secret and cross-repository permission"
        ) from None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--index-path", type=Path, default=Path(COLLECTION_INDEX_PATH))
    parser.add_argument(
        "--contract-path",
        type=Path,
        default=Path(COLLECTION_CONTRACT_PATH),
    )
    parser.add_argument("--source", default="ecosystem-release-lock")
    parser.add_argument(
        "--require-current-main-index",
        action="store_true",
        help="refuse synchronization unless both local identity inputs equal current Collection main",
    )
    parser.add_argument("--timeout-seconds", type=int, default=900)
    parser.add_argument("--poll-interval-seconds", type=int, default=10)
    args = parser.parse_args()

    if args.timeout_seconds < 1 or args.poll_interval_seconds < 1:
        parser.error("timeout and poll interval must be positive")
    if not args.index_path.is_file():
        raise SystemExit(f"Collection rule index not found: {args.index_path}")
    if not args.contract_path.is_file():
        raise SystemExit(f"Collection canonical identity contract not found: {args.contract_path}")

    index_raw = args.index_path.read_bytes()
    contract_raw = args.contract_path.read_bytes()
    expected_index_sha = sha256(index_raw)
    expected_contract_sha = sha256(contract_raw)
    try:
        contract = json.loads(contract_raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SystemExit(f"cannot parse Collection canonical identity contract: {exc}") from None
    if (
        contract.get("schema") != "collection_service_identity_contract_v1"
        or contract.get("version") != 1
    ):
        raise SystemExit("unsupported Collection canonical identity contract")

    collection_sha = current_git_sha()
    print(
        f"Collection identity inputs: commit={collection_sha}; "
        f"contract_sha256={expected_contract_sha}; index_sha256={expected_index_sha}",
        flush=True,
    )

    if args.require_current_main_index:
        try:
            main_sha, main_index_raw, main_contract_raw = fetch_current_collection_inputs()
        except Exception as exc:
            raise SystemExit(
                f"cannot read current Collection main identity inputs; refusing stale-build sync: {exc}"
            ) from None
        if sha256(main_index_raw) != expected_index_sha:
            raise SystemExit(
                "build rule index is stale relative to current Collection main; refusing to publish "
                f"(build_sha256={expected_index_sha}, main_sha256={sha256(main_index_raw)})"
            )
        if sha256(main_contract_raw) != expected_contract_sha:
            raise SystemExit(
                "build canonical identity contract is stale relative to current Collection main; "
                f"(build_sha256={expected_contract_sha}, main_sha256={sha256(main_contract_raw)})"
            )
        collection_sha = main_sha

    try:
        snapshot = fetch_snapshot()
    except Exception as exc:
        raise SystemExit(f"cannot read Icon identity snapshot: {exc}") from None

    matches, reason = identity_matches(
        snapshot,
        expected_contract_sha,
        expected_index_sha,
        contract,
        expected_collection_sha=collection_sha if args.require_current_main_index else None,
    )
    if matches:
        print(f"Icon identity is current: {reason}.", flush=True)
        return 0

    token = os.environ.get("ICON_DISPATCH_TOKEN", "").strip()
    if not token:
        raise SystemExit(
            "Icon identity is stale and ICON_DISPATCH_TOKEN is not configured. "
            f"Expected contract={expected_contract_sha}, projection={expected_index_sha}; "
            f"found {reason}. Refusing lock/publish promotion."
        )

    print(f"Icon identity is stale ({reason}); dispatching an exact-content refresh.", flush=True)
    try:
        dispatch_identity_refresh(
            token,
            args.source,
            collection_sha,
            expected_contract_sha,
            expected_index_sha,
        )
    except Exception as exc:
        raise SystemExit(str(exc)) from None

    deadline = time.monotonic() + args.timeout_seconds
    last_reported = None
    while time.monotonic() < deadline:
        time.sleep(min(args.poll_interval_seconds, max(0, deadline - time.monotonic())))
        try:
            snapshot = fetch_snapshot()
            matches, reason = identity_matches(
                snapshot,
                expected_contract_sha,
                expected_index_sha,
                contract,
                expected_collection_sha=collection_sha if args.require_current_main_index else None,
            )
            if matches:
                source = snapshot.get("source") or {}
                projection = snapshot.get("current_rule_projection") or {}
                print(
                    "Icon identity synchronized: "
                    f"contract_ref={source.get('ref')}, projection_ref={projection.get('ref')}.",
                    flush=True,
                )
                return 0
            if reason != last_reported:
                print(f"Waiting for Icon CI + merge: {reason}.", flush=True)
                last_reported = reason
        except Exception as exc:
            print(f"Warning: transient Icon snapshot read failed: {exc}", flush=True)

    raise SystemExit(
        f"timed out after {args.timeout_seconds}s waiting for Icon identity; "
        f"expected contract_sha256={expected_contract_sha}, index_sha256={expected_index_sha}. "
        "No lock or publish promotion was performed."
    )


if __name__ == "__main__":
    sys.exit(main())
