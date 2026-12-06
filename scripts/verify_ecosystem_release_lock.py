#!/usr/bin/env python3
"""Verify the immutable ecosystem release lock against its pinned identity inputs.

The release lock describes the published Collection/ Icon identity baseline.
It must be checked against the exact commits recorded in the lock, not against
the current rule/_index.yaml projection, which is allowed to evolve independently.
"""
from __future__ import annotations

import base64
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
RAW_INDEX_URL = (
    "https://raw.githubusercontent.com/cn-wanmei/Popular-Rules-Collection/"
    "{ref}/rule/_index.yaml"
)
ICON_SNAPSHOT_API_URL = (
    "https://api.github.com/repos/cn-wanmei/Popular-Rules-Icon/"
    "contents/config/collection_identity_snapshot.json"
)
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def fail(message: str) -> int:
    print(f"FAIL: {message}")
    return 1


def read_pinned_collection_index(ref: str, max_attempts: int = 5) -> bytes:
    """Read the rule index at an immutable commit SHA, retrying transient failures."""
    if not COMMIT_RE.fullmatch(ref):
        raise ValueError(f"invalid pinned Collection commit SHA: {ref!r}")

    last_error: Exception | None = None
    retryable_statuses = {408, 425, 429, 500, 502, 503, 504}
    url = RAW_INDEX_URL.format(ref=ref)
    for attempt in range(max_attempts):
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Popular-Rules-Collection-release-lock-verifier",
                "Cache-Control": "no-cache",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code not in retryable_statuses:
                raise
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_error = exc
        if attempt + 1 < max_attempts:
            time.sleep(min(2 ** attempt, 8))

    if last_error is not None:
        raise last_error
    raise RuntimeError("pinned Collection index fetch failed without an error detail")


def read_live_icon_snapshot(max_attempts: int = 5) -> dict[str, Any]:
    """Read the live Icon identity snapshot, retrying transient GitHub failures."""
    last_error: Exception | None = None
    retryable_statuses = {408, 425, 429, 500, 502, 503, 504}
    for attempt in range(max_attempts):
        url = f"{ICON_SNAPSHOT_API_URL}?ref=main&v={time.time_ns()}"
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Popular-Rules-Collection-release-lock-verifier",
                "Accept": "application/vnd.github.raw+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "Cache-Control": "no-cache",
                "Pragma": "no-cache",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as response:
                raw = response.read()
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
                    raw = base64.b64decode(envelope["content"])
            snapshot = json.loads(raw.decode("utf-8"))
            if not isinstance(snapshot, dict):
                raise ValueError("Icon snapshot root is not an object")
            return snapshot
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code not in retryable_statuses:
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
    raise RuntimeError("Icon identity snapshot fetch failed without an error detail")


def validate_pinned_release_lock(
    lock: dict[str, Any],
    collection_index_at_lock_commit: bytes,
    collection_index_at_icon_ref: bytes,
    icon_snapshot: dict[str, Any],
) -> list[str]:
    """Validate lock/index/snapshot closure without consulting the moving live index."""
    errors: list[str] = []
    if lock.get("schema") != "popular_rules_ecosystem_release_lock_v1":
        errors.append("bad ecosystem release lock schema")
        return errors

    collection = lock.get("collection") if isinstance(lock.get("collection"), dict) else {}
    icon = lock.get("icon") if isinstance(lock.get("icon"), dict) else {}

    collection_commit = str(collection.get("commit") or "").strip().lower()
    icon_ref = str(icon.get("collection_identity_ref") or "").strip().lower()
    collection_sha = str(collection.get("index_sha256") or "").strip().lower()
    icon_sha = str(icon.get("collection_identity_sha256") or "").strip().lower()

    if not COMMIT_RE.fullmatch(collection_commit):
        errors.append("lock collection.commit must be an immutable 40-character SHA")
    if not COMMIT_RE.fullmatch(icon_ref):
        errors.append("lock icon.collection_identity_ref must be an immutable 40-character SHA")
    if not SHA256_RE.fullmatch(collection_sha):
        errors.append("lock collection.index_sha256 must be a SHA-256 digest")
    if not SHA256_RE.fullmatch(icon_sha):
        errors.append("lock icon.collection_identity_sha256 must be a SHA-256 digest")
    if icon.get("identity_matches_index") is not True:
        errors.append("lock icon.identity_matches_index is not true")
    if collection_sha and icon_sha and collection_sha != icon_sha:
        errors.append("Collection and Icon release-lock SHA-256 values disagree")

    if SHA256_RE.fullmatch(collection_sha):
        actual = hashlib.sha256(collection_index_at_lock_commit).hexdigest()
        if actual != collection_sha:
            errors.append(
                f"pinned Collection commit index SHA-256 {actual} != lock {collection_sha}"
            )
        actual_icon_ref = hashlib.sha256(collection_index_at_icon_ref).hexdigest()
        if actual_icon_ref != collection_sha:
            errors.append(
                f"Icon identity ref index SHA-256 {actual_icon_ref} != lock {collection_sha}"
            )

    published_baseline = icon_snapshot.get("published_identity_baseline")
    if not isinstance(published_baseline, dict):
        # Backward compatibility for the pre-contract snapshot, whose source
        # was itself the released rule-index identity baseline.
        legacy_source = icon_snapshot.get("source")
        if (
            isinstance(legacy_source, dict)
            and legacy_source.get("path") == "rule/_index.yaml"
        ):
            published_baseline = legacy_source
        else:
            published_baseline = {}

    snapshot_ref = str(published_baseline.get("ref") or "").strip().lower()
    snapshot_sha = str(
        published_baseline.get("file_sha256")
        or published_baseline.get("file_sha")
        or ""
    ).strip().lower()
    if not snapshot_ref:
        errors.append("live Icon snapshot has no published_identity_baseline.ref")
    elif icon_ref and snapshot_ref != icon_ref:
        errors.append(
            f"live Icon published identity ref {snapshot_ref} != lock {icon_ref}"
        )
    if not snapshot_sha:
        errors.append("live Icon published identity baseline has no file_sha256/file_sha")
    elif icon_sha and snapshot_sha != icon_sha:
        errors.append(
            f"live Icon published identity SHA-256 {snapshot_sha} != lock {icon_sha}"
        )

    baseline_path = str(published_baseline.get("path") or "")
    if baseline_path != "rule/_index.yaml":
        errors.append(
            f"live Icon published identity baseline path must be rule/_index.yaml, got {baseline_path!r}"
        )

    return errors


def main() -> int:
    if not LOCK.is_file():
        return fail("missing reports/ecosystem-release-lock.json")

    try:
        lock = json.loads(LOCK.read_text(encoding="utf-8"))
    except Exception as exc:
        return fail(f"could not parse ecosystem-release-lock.json: {exc}")

    collection = lock.get("collection") if isinstance(lock, dict) and isinstance(lock.get("collection"), dict) else {}
    icon = lock.get("icon") if isinstance(lock, dict) and isinstance(lock.get("icon"), dict) else {}
    collection_commit = str(collection.get("commit") or "").strip().lower()
    icon_ref = str(icon.get("collection_identity_ref") or "").strip().lower()

    try:
        collection_index = read_pinned_collection_index(collection_commit)
        icon_index = read_pinned_collection_index(icon_ref)
        snapshot = read_live_icon_snapshot()
    except Exception as exc:
        return fail(f"could not read a pinned release-lock input: {exc}")

    errors = validate_pinned_release_lock(
        lock,
        collection_index_at_lock_commit=collection_index,
        collection_index_at_icon_ref=icon_index,
        icon_snapshot=snapshot,
    )
    if errors:
        for error in errors:
            print(f"FAIL: {error}")
        return 1

    locked_sha = str(collection.get("index_sha256") or "")
    baseline = snapshot.get("published_identity_baseline")
    if not isinstance(baseline, dict):
        baseline = snapshot.get("source") or {}
    print(
        "OK: ecosystem-release-lock verifies against immutable published identity pins "
        f"(index_sha256={locked_sha}, collection_commit={collection_commit}, "
        f"icon_identity_ref={baseline.get('ref')!r}); current rule-index projection is independent"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
