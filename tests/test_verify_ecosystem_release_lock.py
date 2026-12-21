from __future__ import annotations

import hashlib
import io
import json
import sys
import urllib.error

import pytest

from scripts import verify_ecosystem_release_lock as verifier


COLLECTION_SHA = "a" * 40
INDEX_BYTES = b"entries:\n  - id: example\n    entity: service\n"


class FakeResponse:
    def __init__(self, body: bytes):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.body


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def make_lock(index_sha: str, *, matches: bool = True, icon_sha: str | None = None) -> dict:
    return {
        "schema": "popular_rules_ecosystem_release_lock_v1",
        "collection": {
            "commit": COLLECTION_SHA,
            "index_sha256": index_sha,
        },
        "icon": {
            "collection_identity_ref": COLLECTION_SHA,
            "identity_matches_index": matches,
            "collection_identity_sha256": (
                icon_sha if icon_sha is not None else index_sha
            ),
            "release_id": "production-pinned",
            "rollback_id": "rollback-pinned",
        },
    }


def legacy_snapshot(index_sha: str, *, ref: str = COLLECTION_SHA) -> dict:
    return {
        "schema": "collection_icon_identity_snapshot_v1",
        "source": {
            "repository": "cn-wanmei/Popular-Rules-Collection",
            "path": "rule/_index.yaml",
            "ref": ref,
            "file_sha256": index_sha,
        },
    }


def setup_lock(tmp_path, monkeypatch, lock_data: dict, index_bytes: bytes):
    lock_path = tmp_path / "reports" / "ecosystem-release-lock.json"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.write_text(json.dumps(lock_data), encoding="utf-8")
    index_path = tmp_path / "rule" / "_index.yaml"
    index_path.parent.mkdir(parents=True, exist_ok=True)
    index_path.write_bytes(index_bytes)
    monkeypatch.setattr(verifier, "LOCK", lock_path)
    monkeypatch.setattr(verifier, "INDEX", index_path)
    monkeypatch.setattr(sys, "argv", ["verify_ecosystem_release_lock.py"])
    monkeypatch.setattr(
        verifier,
        "fetch_exact_collection_file",
        lambda ref, path, timeout=60: index_bytes,
    )


def test_verify_passes_only_when_lock_index_and_live_icon_projection_match(
    tmp_path, monkeypatch, capsys
):
    digest = _sha(INDEX_BYTES)
    setup_lock(tmp_path, monkeypatch, make_lock(digest), INDEX_BYTES)
    monkeypatch.setattr(
        verifier, "read_live_icon_snapshot", lambda: legacy_snapshot(digest)
    )

    assert verifier.main() == 0
    assert "OK: ecosystem-release-lock verified (strict current projection + canonical identity + historical baseline)" in capsys.readouterr().out


def test_verify_fails_when_live_icon_projection_drifted_even_if_old_lock_claims_match(
    tmp_path, monkeypatch, capsys
):
    digest = _sha(INDEX_BYTES)
    setup_lock(tmp_path, monkeypatch, make_lock(digest), INDEX_BYTES)
    monkeypatch.setattr(
        verifier,
        "read_live_icon_snapshot",
        lambda: legacy_snapshot("0" * 64, ref="b" * 40),
    )

    assert verifier.main() == 1
    assert "legacy Icon snapshot source does not match lock" in capsys.readouterr().out


def test_verify_fails_when_lock_icon_hash_does_not_match_index(
    tmp_path, monkeypatch, capsys
):
    digest = _sha(INDEX_BYTES)
    setup_lock(
        tmp_path,
        monkeypatch,
        make_lock(digest, matches=False, icon_sha="0" * 64),
        INDEX_BYTES,
    )
    monkeypatch.setattr(
        verifier, "read_live_icon_snapshot", lambda: legacy_snapshot(digest)
    )

    assert verifier.main() == 1
    output = capsys.readouterr().out
    assert "lock icon.identity_matches_index is not true" in output
    assert "pinned Icon identity ref index does not match" in output


def test_verify_fails_closed_when_live_icon_snapshot_is_unavailable(
    tmp_path, monkeypatch, capsys
):
    digest = _sha(INDEX_BYTES)
    setup_lock(tmp_path, monkeypatch, make_lock(digest), INDEX_BYTES)

    def unavailable():
        raise OSError("network unavailable")

    monkeypatch.setattr(verifier, "read_live_icon_snapshot", unavailable)
    assert verifier.main() == 1
    assert "could not read pinned ecosystem release-lock inputs" in capsys.readouterr().out


def test_read_live_icon_snapshot_uses_commit_pinned_public_raw_file(monkeypatch):
    expected = {"source": {"file_sha256": "a" * 64, "ref": COLLECTION_SHA}}
    icon_sha = "b" * 40

    monkeypatch.setattr(
        verifier.subprocess,
        "run",
        lambda args, **kwargs: type(
            "Completed", (), {"stdout": f"{icon_sha}\\trefs/heads/main\\n"}
        )(),
    )

    def capture(request, timeout=60):
        assert request.full_url == (
            "https://raw.githubusercontent.com/cn-wanmei/Popular-Rules-Icon/"
            f"{icon_sha}/config/collection_identity_snapshot.json"
        )
        assert request.get_header("Cache-control") == "no-cache"
        return FakeResponse(json.dumps(expected).encode("utf-8"))

    monkeypatch.setattr(verifier.urllib.request, "urlopen", capture)

    assert verifier.read_live_icon_snapshot() == expected


def test_read_live_icon_snapshot_retries_transient_remote_503(monkeypatch):
    expected = {"source": {"file_sha256": "a" * 64, "ref": COLLECTION_SHA}}
    attempts = {"count": 0}

    def flaky(*args, **kwargs):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise urllib.error.HTTPError(
                "https://api.github.com/icon",
                503,
                "Service Unavailable",
                {},
                None,
            )
        return FakeResponse(json.dumps(expected).encode("utf-8"))

    monkeypatch.setattr(verifier.urllib.request, "urlopen", flaky)
    monkeypatch.setattr(verifier.time, "sleep", lambda *_: None)

    assert verifier.read_live_icon_snapshot() == expected
    assert attempts["count"] == 2


def test_read_live_icon_snapshot_does_not_retry_permanent_remote_404(monkeypatch):
    attempts = {"count": 0}

    def missing(*args, **kwargs):
        attempts["count"] += 1
        raise urllib.error.HTTPError(
            "https://api.github.com/icon",
            404,
            "Not Found",
            {},
            None,
        )

    monkeypatch.setattr(verifier.urllib.request, "urlopen", missing)

    with pytest.raises(urllib.error.HTTPError) as exc:
        verifier.read_live_icon_snapshot()

    assert exc.value.code == 404
    assert attempts["count"] == 1


def test_read_live_icon_snapshot_waits_for_exact_collection_commit(monkeypatch):
    expected = {
        "source": {
            "path": "config/service_identity/canonical_services.json",
            "ref": COLLECTION_SHA,
        },
        "current_rule_projection": {
            "path": "rule/_index.yaml",
            "ref": COLLECTION_SHA,
        },
    }
    stale = {
        "source": {
            "path": "config/service_identity/canonical_services.json",
            "ref": "b" * 40,
        },
        "current_rule_projection": {
            "path": "rule/_index.yaml",
            "ref": "b" * 40,
        },
    }
    responses = iter([stale, expected])
    attempts = {"count": 0}

    def fetch(*args, **kwargs):
        attempts["count"] += 1
        return FakeResponse(json.dumps(next(responses)).encode("utf-8"))

    monkeypatch.setattr(verifier.urllib.request, "urlopen", fetch)
    monkeypatch.setattr(verifier.time, "sleep", lambda *_: None)

    result = verifier.read_live_icon_snapshot(
        max_attempts=3,
        expected_collection_ref=COLLECTION_SHA,
        poll_interval_seconds=0,
    )
    assert result == expected
    assert attempts["count"] == 2


def test_read_live_icon_snapshot_fails_closed_when_exact_ref_never_propagates(monkeypatch):
    stale = {
        "source": {
            "path": "config/service_identity/canonical_services.json",
            "ref": "b" * 40,
        },
        "current_rule_projection": {
            "path": "rule/_index.yaml",
            "ref": "b" * 40,
        },
    }
    attempts = {"count": 0}

    def fetch(*args, **kwargs):
        attempts["count"] += 1
        return FakeResponse(json.dumps(stale).encode("utf-8"))

    monkeypatch.setattr(verifier.urllib.request, "urlopen", fetch)
    monkeypatch.setattr(verifier.time, "sleep", lambda *_: None)

    with pytest.raises(RuntimeError, match="has not propagated"):
        verifier.read_live_icon_snapshot(
            max_attempts=2,
            expected_collection_ref=COLLECTION_SHA,
            poll_interval_seconds=0,
        )
    assert attempts["count"] == 2


def test_main_wait_for_icon_ref_uses_the_lock_collection_commit(tmp_path, monkeypatch, capsys):
    digest = _sha(INDEX_BYTES)
    setup_lock(tmp_path, monkeypatch, make_lock(digest), INDEX_BYTES)
    monkeypatch.setattr(
        sys,
        "argv",
        ["verify_ecosystem_release_lock.py", "--wait-for-icon-ref"],
    )
    calls = {}

    def read_snapshot(**kwargs):
        calls.update(kwargs)
        return legacy_snapshot(digest)

    monkeypatch.setattr(verifier, "read_live_icon_snapshot", read_snapshot)
    assert verifier.main() == 0
    assert calls == {
        "max_attempts": 30,
        "expected_collection_ref": COLLECTION_SHA,
        "poll_interval_seconds": 5.0,
    }
