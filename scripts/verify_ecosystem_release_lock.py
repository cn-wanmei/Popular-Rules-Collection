#!/usr/bin/env python3
"""Verify ecosystem lock: current rule projection + canonical identity + release baseline.

The lock's existing collection_identity_* fields remain the current rule-index
projection pin for compatibility with the publishing pipeline. New canonical and
historical-baseline fields are verified independently. A temporary PR-only
migration mode accepts the existing pre-contract lock only when its immutable
394-service production baseline is proven byte-for-byte.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "reports" / "ecosystem-release-lock.json"
INDEX = ROOT / "rule" / "_index.yaml"
ICON_SNAPSHOT_RAW_URL = (
    "https://raw.githubusercontent.com/cn-wanmei/Popular-Rules-Icon/main/"
    "config/collection_identity_snapshot.json"
)
RAW_URL = "https://raw.githubusercontent.com/cn-wanmei/Popular-Rules-Collection/"
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def git_blob_sha1(raw: bytes) -> str:
    header = f"blob {len(raw)}".encode("ascii") + bytes((0,))
    return hashlib.sha1(header + raw).hexdigest()


def pr_base_projection_is_locked(
    expected_base_commit: str | None,
    *,
    collection_commit: str,
    projection_ref: str,
    contract_ref: str,
    locked_index_sha: str,
    lock_projection_sha: str,
    contract_sha: str,
    lock_contract_sha: str,
    pinned_base_index_bytes: bytes | None,
    pinned_base_contract_bytes: bytes | None,
) -> bool:
    """Allow a PR-only index delta only when the exact trusted base remains lock-pinned."""
    return bool(
        expected_base_commit
        and COMMIT_RE.fullmatch(expected_base_commit.strip().lower())
        and pinned_base_index_bytes is not None
        and pinned_base_contract_bytes is not None
        and sha256(pinned_base_index_bytes) == locked_index_sha == lock_projection_sha
        and sha256(pinned_base_contract_bytes) == contract_sha == lock_contract_sha
        and collection_commit == projection_ref == contract_ref
    )


def fail(message: str) -> int:
    print(f"FAIL: {message}")
    return 1


def fetch_exact_collection_file(ref: str, path: str, timeout: int = 60) -> bytes:
    if not COMMIT_RE.fullmatch(ref):
        raise ValueError(f"invalid immutable Collection commit SHA: {ref!r}")
    req = urllib.request.Request(
        f"{RAW_URL}{ref}/{path}",
        headers={
            "User-Agent": "Popular-Rules-Collection-release-lock-verifier",
            "Cache-Control": "no-cache",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        raw = response.read()
    if not raw:
        raise ValueError(f"pinned Collection file is empty: {ref}:{path}")
    return raw


def read_live_icon_snapshot(
    max_attempts: int = 5,
    *,
    expected_collection_ref: str | None = None,
    poll_interval_seconds: float = 5.0,
) -> dict[str, Any]:
    """Read the public Icon snapshot, optionally waiting for exact-ref propagation.

    The lock writer consumes the Icon Contents API after the Icon workflow has
    synchronized its snapshot. The raw.githubusercontent.com verifier endpoint
    can briefly lag that API. Lock-refresh mode supplies the exact Collection
    commit and waits a bounded number of times for both immutable refs to match.
    This never relaxes validation: timeout remains fail-closed.
    """
    if max_attempts < 1:
        raise ValueError("max_attempts must be positive")
    if poll_interval_seconds < 0:
        raise ValueError("poll_interval_seconds must be non-negative")
    if expected_collection_ref and not COMMIT_RE.fullmatch(expected_collection_ref):
        raise ValueError("expected Collection ref must be an immutable SHA40")

    last_error: Exception | None = None
    retryable = {408, 425, 429, 500, 502, 503, 504}
    for attempt in range(max_attempts):
        url = f"{ICON_SNAPSHOT_RAW_URL}?v={time.time_ns()}"
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Popular-Rules-Collection-release-lock-verifier",
                "Cache-Control": "no-cache",
                "Pragma": "no-cache",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as response:
                raw = response.read()
            snapshot = json.loads(raw.decode("utf-8"))
            if not isinstance(snapshot, dict):
                raise ValueError("Icon snapshot root is not an object")

            if expected_collection_ref:
                source = snapshot.get("source") if isinstance(snapshot.get("source"), dict) else {}
                projection = (
                    snapshot.get("current_rule_projection")
                    if isinstance(snapshot.get("current_rule_projection"), dict)
                    else {}
                )
                source_ref = str(source.get("ref") or "").strip().lower()
                source_path = str(source.get("path") or "").strip()
                projection_ref = (
                    str(projection.get("ref") or "").strip().lower()
                    if projection
                    else (source_ref if source_path == "rule/_index.yaml" else "")
                )
                refs_match = (
                    source_ref == expected_collection_ref
                    and (
                        source_path != "config/service_identity/canonical_services.json"
                        or projection_ref == expected_collection_ref
                    )
                    and (
                        source_path != "rule/_index.yaml"
                        or source_ref == expected_collection_ref
                    )
                )
                if not refs_match:
                    last_error = RuntimeError(
                        "Icon identity snapshot has not propagated to the expected Collection ref: "
                        f"contract_ref={source_ref or '<missing>'}, "
                        f"projection_ref={projection_ref or '<missing>'}, "
                        f"expected={expected_collection_ref}"
                    )
                    if attempt + 1 < max_attempts:
                        print(
                            f"Icon snapshot ref propagation pending "
                            f"({attempt + 1}/{max_attempts}): {last_error}",
                            flush=True,
                        )
                        time.sleep(poll_interval_seconds)
                        continue
                    raise last_error
            return snapshot
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code not in retryable:
                raise
        except (
            urllib.error.URLError,
            TimeoutError,
            OSError,
            UnicodeDecodeError,
            json.JSONDecodeError,
            ValueError,
        ) as exc:
            last_error = exc
        if attempt + 1 < max_attempts:
            time.sleep(min(2 ** attempt, 8))
    if last_error is not None:
        raise last_error
    raise RuntimeError("Icon snapshot fetch failed without an error detail")


def validate_pinned_release_lock(
    lock: dict[str, Any],
    *,
    current_index_bytes: bytes,
    pinned_collection_index_bytes: bytes,
    pinned_lock_icon_index_bytes: bytes,
    icon_snapshot: dict[str, Any],
    pinned_projection_bytes: bytes | None = None,
    pinned_contract_bytes: bytes | None = None,
    pinned_baseline_bytes: bytes | None = None,
    allow_identity_contract_migration: bool = False,
    allow_pr_index_projection_diff: bool = False,
    expected_base_commit: str | None = None,
    pinned_base_index_bytes: bytes | None = None,
    pinned_base_contract_bytes: bytes | None = None,
) -> list[str]:
    errors: list[str] = []
    pr_base_projection_matches = False
    if lock.get("schema") != "popular_rules_ecosystem_release_lock_v1":
        return ["bad ecosystem release lock schema"]

    collection = lock.get("collection") if isinstance(lock.get("collection"), dict) else {}
    icon = lock.get("icon") if isinstance(lock.get("icon"), dict) else {}
    collection_commit = str(collection.get("commit") or "").strip().lower()
    locked_index_sha = str(collection.get("index_sha256") or "").strip().lower()
    lock_projection_ref = str(icon.get("collection_identity_ref") or "").strip().lower()
    lock_projection_sha = str(icon.get("collection_identity_sha256") or "").strip().lower()

    if not COMMIT_RE.fullmatch(collection_commit):
        errors.append("lock collection.commit must be an immutable SHA40")
    if not SHA256_RE.fullmatch(locked_index_sha):
        errors.append("lock collection.index_sha256 must be a SHA-256 digest")
    if not COMMIT_RE.fullmatch(lock_projection_ref):
        errors.append("lock icon.collection_identity_ref must be an immutable SHA40")
    if not SHA256_RE.fullmatch(lock_projection_sha):
        errors.append("lock icon.collection_identity_sha256 must be a SHA-256 digest")

    if sha256(pinned_collection_index_bytes) != locked_index_sha:
        errors.append("pinned Collection commit index does not match lock.collection.index_sha256")
    if sha256(pinned_lock_icon_index_bytes) != lock_projection_sha:
        errors.append("pinned Icon identity ref index does not match lock.icon.collection_identity_sha256")
    if icon.get("identity_matches_index") is not True:
        errors.append("lock icon.identity_matches_index is not true")

    live_index_sha = sha256(current_index_bytes)
    lock_is_current = locked_index_sha == live_index_sha and lock_projection_sha == live_index_sha

    source = icon_snapshot.get("source") if isinstance(icon_snapshot.get("source"), dict) else {}
    is_contract_snapshot = source.get("path") == "config/service_identity/canonical_services.json"
    is_legacy_snapshot = source.get("path") == "rule/_index.yaml"

    if is_legacy_snapshot:
        legacy_ref = str(source.get("ref") or "").strip().lower()
        legacy_sha = str(source.get("file_sha256") or source.get("file_sha") or "").strip().lower()
        if legacy_ref != lock_projection_ref or legacy_sha != lock_projection_sha:
            errors.append("legacy Icon snapshot source does not match lock's current-projection fields")
        if sha256(pinned_lock_icon_index_bytes) != legacy_sha:
            errors.append("legacy Icon snapshot content does not match its immutable source ref")
        if not lock_is_current and not allow_identity_contract_migration:
            errors.append(
                f"legacy lock/index is stale: lock={locked_index_sha}, current={live_index_sha}"
            )
        if allow_identity_contract_migration and not (legacy_ref == lock_projection_ref and legacy_sha == lock_projection_sha):
            errors.append("legacy migration pin does not match the existing published lock")

    elif is_contract_snapshot:
        contract_ref = str(source.get("ref") or "").strip().lower()
        contract_sha = str(source.get("file_sha256") or source.get("file_sha") or "").strip().lower()
        if not COMMIT_RE.fullmatch(contract_ref):
            errors.append("canonical identity contract source.ref must be an immutable SHA40")
        if not SHA256_RE.fullmatch(contract_sha):
            errors.append("canonical identity contract source.file_sha256 must be SHA-256")
        contract_doc: dict[str, Any] | None = None
        if pinned_contract_bytes is None:
            errors.append("canonical identity contract bytes were not verified")
        else:
            if sha256(pinned_contract_bytes) != contract_sha:
                errors.append("pinned canonical identity contract bytes differ from Icon snapshot")
            if git_blob_sha1(pinned_contract_bytes) != str(source.get("git_blob_sha1") or ""):
                errors.append("canonical identity contract Git blob SHA-1 differs from Icon snapshot")
            try:
                parsed_contract = json.loads(pinned_contract_bytes.decode("utf-8"))
                if isinstance(parsed_contract, dict):
                    contract_doc = parsed_contract
                else:
                    errors.append("pinned canonical identity contract root is not an object")
            except (UnicodeDecodeError, json.JSONDecodeError):
                errors.append("pinned canonical identity contract is not valid UTF-8 JSON")

        projection = icon_snapshot.get("current_rule_projection")
        if not isinstance(projection, dict):
            errors.append("Icon snapshot is missing current_rule_projection")
            projection = {}
        projection_ref = str(projection.get("ref") or "").strip().lower()
        projection_sha = str(projection.get("file_sha256") or projection.get("file_sha") or "").strip().lower()
        if projection.get("path") != "rule/_index.yaml":
            errors.append("current_rule_projection must pin rule/_index.yaml")
        if not COMMIT_RE.fullmatch(projection_ref):
            errors.append("current_rule_projection.ref must be an immutable SHA40")
        if not SHA256_RE.fullmatch(projection_sha):
            errors.append("current_rule_projection.file_sha256 must be a SHA-256 digest")
        if allow_pr_index_projection_diff:
            lock_contract_sha_for_pr = str(icon.get("canonical_identity_sha256") or "").strip().lower()
            pr_base_projection_matches = pr_base_projection_is_locked(
                expected_base_commit,
                collection_commit=collection_commit,
                projection_ref=projection_ref,
                contract_ref=contract_ref,
                locked_index_sha=locked_index_sha,
                lock_projection_sha=lock_projection_sha,
                contract_sha=contract_sha,
                lock_contract_sha=lock_contract_sha_for_pr,
                pinned_base_index_bytes=pinned_base_index_bytes,
                pinned_base_contract_bytes=pinned_base_contract_bytes,
            )
            if not pr_base_projection_matches:
                errors.append(
                    "PR base index/canonical contract does not match the exact Icon and Release Lock pins"
                )
        if projection_sha != live_index_sha and not pr_base_projection_matches:
            errors.append("Icon current_rule_projection does not match the live Collection rule index")
        if pinned_projection_bytes is None:
            errors.append("current rule projection bytes were not verified")
        elif sha256(pinned_projection_bytes) != projection_sha:
            errors.append("pinned current_rule_projection bytes differ from snapshot")
        elif projection.get("git_blob_sha1") and git_blob_sha1(pinned_projection_bytes) != projection.get("git_blob_sha1"):
            errors.append("pinned current_rule_projection Git blob SHA-1 differs from snapshot")

        baseline = icon_snapshot.get("published_identity_baseline")
        if not isinstance(baseline, dict):
            errors.append("Icon snapshot is missing published_identity_baseline")
            baseline = {}
        baseline_ref = str(baseline.get("ref") or "").strip().lower()
        baseline_sha = str(baseline.get("file_sha256") or baseline.get("file_sha") or "").strip().lower()
        if baseline.get("path") != "rule/_index.yaml":
            errors.append("published_identity_baseline must pin rule/_index.yaml")
        if not COMMIT_RE.fullmatch(baseline_ref):
            errors.append("published_identity_baseline.ref must be an immutable SHA40")
        if not SHA256_RE.fullmatch(baseline_sha):
            errors.append("published_identity_baseline.file_sha256 must be a SHA-256 digest")
        if pinned_baseline_bytes is None:
            errors.append("published identity baseline bytes were not verified")
        elif sha256(pinned_baseline_bytes) != baseline_sha:
            errors.append("pinned historical published identity bytes differ from snapshot")
        elif baseline.get("git_blob_sha1") and git_blob_sha1(pinned_baseline_bytes) != baseline.get("git_blob_sha1"):
            errors.append("pinned historical published identity Git blob SHA-1 differs from snapshot")

        if contract_doc is not None:
            expected_maps = {
                "canonical_services": contract_doc.get("services"),
                "aliases": contract_doc.get("aliases"),
                "aggregates": contract_doc.get("aggregates"),
                "review_required": contract_doc.get("review_required"),
                "build_report_service_views": contract_doc.get("build_report_service_views"),
            }
            for snapshot_key, expected_map in expected_maps.items():
                if icon_snapshot.get(snapshot_key) != expected_map:
                    errors.append(f"Icon snapshot {snapshot_key} differs from the pinned Collection contract")
            expected_source = (contract_doc.get("sources") or {}).get("legacy_identity_baseline") or {}
            if (
                baseline.get("ref") != expected_source.get("ref")
                or baseline.get("path") != expected_source.get("path")
                or baseline.get("git_blob_sha1") != expected_source.get("blob_sha1")
            ):
                errors.append("Icon published identity baseline does not match Collection contract evidence")
            expected_legacy_count = (contract_doc.get("counts") or {}).get("legacy_canonical_services")
            if (
                expected_legacy_count is not None
                and baseline.get("service_count") != expected_legacy_count
            ):
                errors.append("Icon published identity baseline service_count differs from Collection contract")
            snapshot_contract = icon_snapshot.get("identity_contract") or {}
            if (
                snapshot_contract.get("schema") != contract_doc.get("schema")
                or snapshot_contract.get("version") != contract_doc.get("version")
                or snapshot_contract.get("source_snapshot") != contract_doc.get("source_snapshot")
                or snapshot_contract.get("counts") != contract_doc.get("counts")
            ):
                errors.append("Icon identity_contract metadata differs from the pinned Collection contract")

        canonical = icon_snapshot.get("canonical_services")
        authorized = icon_snapshot.get("services")
        counts = (icon_snapshot.get("identity_contract") or {}).get("counts") or {}
        if not isinstance(canonical, dict) or not isinstance(authorized, dict):
            errors.append("Icon snapshot must expose canonical_services and services maps")
            canonical = canonical if isinstance(canonical, dict) else {}
            authorized = authorized if isinstance(authorized, dict) else {}
        expected_services = {
            sid: item for sid, item in canonical.items()
            if isinstance(item, dict) and item.get("icon_registry_required") is True
        }
        expected_authorized = set(expected_services)
        if expected_authorized != set(authorized):
            errors.append("Icon services map does not equal canonical Icon authorization projection")
        elif authorized != expected_services:
            errors.append("Icon services records differ from canonical Icon-authorized records")
        if icon_snapshot.get("canonical_service_count") != len(canonical):
            errors.append("canonical_service_count differs from canonical_services map")
        if icon_snapshot.get("icon_registry_service_count") != len(expected_authorized):
            errors.append("icon_registry_service_count differs from authorization projection")
        if icon_snapshot.get("service_count") != len(authorized):
            errors.append("service_count differs from Icon services projection")
        if counts.get("canonical_services") != len(canonical):
            errors.append("identity contract canonical count differs from canonical_services map")
        if counts.get("icon_registry_required_services") != len(expected_authorized):
            errors.append("identity contract Icon authorization count differs from services projection")

        lock_contract_ref = str(icon.get("canonical_identity_ref") or "").strip().lower()
        lock_contract_sha = str(icon.get("canonical_identity_sha256") or "").strip().lower()
        lock_baseline_ref = str(icon.get("published_identity_baseline_ref") or "").strip().lower()
        lock_baseline_sha = str(icon.get("published_identity_baseline_sha256") or "").strip().lower()
        lock_counts_match = (
            icon.get("canonical_service_count") == len(canonical)
            and icon.get("icon_registry_service_count") == len(authorized)
        )
        lock_contract_match = (
            lock_contract_ref == contract_ref
            and lock_contract_sha == contract_sha
        )
        lock_baseline_match = (
            lock_baseline_ref == baseline_ref
            and lock_baseline_sha == baseline_sha
            and icon.get("published_identity_service_count") == baseline.get("service_count")
        )
        lock_projection_match = (
            lock_projection_ref == projection_ref
            and lock_projection_sha == projection_sha
        )
        lock_source_refs_match = (
            collection_commit == contract_ref == projection_ref
        )

        old_lock_matches_baseline = (
            lock_projection_ref == baseline_ref
            and lock_projection_sha == baseline_sha
            and locked_index_sha == baseline_sha
            and icon.get("identity_matches_index") is True
        )
        fully_upgraded_lock = (
            lock_is_current
            and lock_projection_match
            and lock_contract_match
            and lock_baseline_match
            and lock_source_refs_match
            and lock_counts_match
        )
        if not fully_upgraded_lock:
            if (
                allow_pr_index_projection_diff
                and pr_base_projection_matches
                and lock_projection_match
                and lock_contract_match
                and lock_baseline_match
                and lock_source_refs_match
                and lock_counts_match
            ):
                # A scoped hierarchy PR may change the candidate rule projection, but only while
                # the exact PR base index and canonical contract remain byte-pinned
                # by the current Icon snapshot and Release Lock. Main/Publish stay strict.
                pass
            elif allow_identity_contract_migration and old_lock_matches_baseline:
                # Only the one-time PR validation may bridge from the old lock.
                # Contract, projection, and historical baseline bytes are still
                # verified above; main Publish and lock-refresh use strict mode.
                pass
            else:
                errors.append(
                    "ecosystem release lock is stale or missing current projection, "
                    "canonical contract, or published-baseline pins"
                )
    else:
        errors.append("Icon snapshot source path is neither canonical contract nor legacy rule index")

    if (
        is_contract_snapshot
        and not lock_is_current
        and not allow_identity_contract_migration
        and not pr_base_projection_matches
    ):
        errors.append(
            f"lock current rule projection is stale: lock={locked_index_sha}, current={live_index_sha}"
        )
    if is_legacy_snapshot and not lock_is_current and not allow_identity_contract_migration:
        errors.append(
            f"lock current rule projection is stale: lock={locked_index_sha}, current={live_index_sha}"
        )

    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--allow-identity-contract-migration",
        action="store_true",
        help="PR-only bridge for the existing lock while the Icon canonical snapshot is rolled out",
    )
    parser.add_argument(
        "--allow-pr-index-projection-diff",
        action="store_true",
        help="Scoped hierarchy PR only: permit a candidate index delta when the exact PR base remains byte-pinned by Icon and the Release Lock",
    )
    parser.add_argument(
        "--expected-base-commit",
        help="Exact GitHub pull_request.base.sha used with --allow-pr-index-projection-diff",
    )
    parser.add_argument(
        "--wait-for-icon-ref",
        action="store_true",
        help="Lock-refresh only: wait for the live Icon snapshot to expose this lock's exact Collection commit",
    )
    args = parser.parse_args()

    if not LOCK.is_file():
        return fail("missing reports/ecosystem-release-lock.json")
    if not INDEX.is_file():
        return fail("missing rule/_index.yaml")
    try:
        lock = json.loads(LOCK.read_text(encoding="utf-8"))
        if not isinstance(lock, dict):
            raise ValueError("lock root is not an object")
    except Exception as exc:
        return fail(f"could not parse ecosystem-release-lock.json: {exc}")

    collection = lock.get("collection") if isinstance(lock.get("collection"), dict) else {}
    icon = lock.get("icon") if isinstance(lock.get("icon"), dict) else {}
    try:
        if args.wait_for_icon_ref:
            expected_ref = str(collection.get("commit") or "").strip().lower()
            snapshot = read_live_icon_snapshot(
                max_attempts=30,
                expected_collection_ref=expected_ref,
                poll_interval_seconds=5.0,
            )
        else:
            snapshot = read_live_icon_snapshot()
        collection_index = fetch_exact_collection_file(
            str(collection.get("commit") or ""),
            "rule/_index.yaml",
        )
        icon_lock_index = fetch_exact_collection_file(
            str(icon.get("collection_identity_ref") or ""),
            "rule/_index.yaml",
        )
        projection_bytes = contract_bytes = baseline_bytes = None
        base_index_bytes = base_contract_bytes = None
        if args.allow_pr_index_projection_diff:
            if not args.expected_base_commit or not COMMIT_RE.fullmatch(args.expected_base_commit.strip().lower()):
                return fail("--allow-pr-index-projection-diff requires an exact --expected-base-commit SHA40")
            base_index_bytes = fetch_exact_collection_file(
                args.expected_base_commit.strip().lower(),
                "rule/_index.yaml",
            )
            base_contract_bytes = fetch_exact_collection_file(
                args.expected_base_commit.strip().lower(),
                "config/service_identity/canonical_services.json",
            )
        elif args.expected_base_commit:
            return fail("--expected-base-commit requires --allow-pr-index-projection-diff")
        source = snapshot.get("source") if isinstance(snapshot.get("source"), dict) else {}
        if source.get("path") == "config/service_identity/canonical_services.json":
            contract_bytes = fetch_exact_collection_file(
                str(source.get("ref") or ""),
                "config/service_identity/canonical_services.json",
            )
            projection = snapshot.get("current_rule_projection") or {}
            projection_bytes = fetch_exact_collection_file(
                str(projection.get("ref") or ""),
                "rule/_index.yaml",
            )
            baseline = snapshot.get("published_identity_baseline") or {}
            baseline_bytes = fetch_exact_collection_file(
                str(baseline.get("ref") or ""),
                "rule/_index.yaml",
            )

        errors = validate_pinned_release_lock(
            lock,
            current_index_bytes=INDEX.read_bytes(),
            pinned_collection_index_bytes=collection_index,
            pinned_lock_icon_index_bytes=icon_lock_index,
            icon_snapshot=snapshot,
            pinned_projection_bytes=projection_bytes,
            pinned_contract_bytes=contract_bytes,
            pinned_baseline_bytes=baseline_bytes,
            allow_identity_contract_migration=args.allow_identity_contract_migration,
            allow_pr_index_projection_diff=args.allow_pr_index_projection_diff,
            expected_base_commit=args.expected_base_commit,
            pinned_base_index_bytes=base_index_bytes,
            pinned_base_contract_bytes=base_contract_bytes,
        )
    except Exception as exc:
        return fail(f"could not read pinned ecosystem release-lock inputs: {exc}")

    if errors:
        for error in errors:
            print(f"FAIL: {error}")
        return 1

    if args.allow_pr_index_projection_diff:
        mode = "PR-only candidate projection delta anchored to exact base index and canonical contract"
    elif args.allow_identity_contract_migration:
        mode = "PR-only identity-contract migration compatibility"
    else:
        mode = "strict current projection + canonical identity + historical baseline"
    print(
        f"OK: ecosystem-release-lock verified ({mode}); "
        f"live_index_sha256={sha256(INDEX.read_bytes())}; "
        f"production={icon.get('release_id')!r}; rollback={icon.get('rollback_id')!r}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
