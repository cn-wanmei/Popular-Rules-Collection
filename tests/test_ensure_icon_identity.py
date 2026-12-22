from __future__ import annotations

import hashlib
import json
import sys

import pytest

from scripts import ensure_icon_identity as identity


COLLECTION_SHA = "a" * 40
BASELINE_REF = "b" * 40


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _blob_sha1(raw: bytes) -> str:
    header = f"blob {len(raw)}".encode("ascii") + bytes((0,))
    return hashlib.sha1(header + raw).hexdigest()


def build_inputs(tmp_path, *, index_raw: bytes | None = None):
    index_raw = index_raw or b"entries:\n  - id: example\n    entity: service\n"
    baseline_raw = b"historical published index\n"
    contract = {
        "schema": "collection_service_identity_contract_v1",
        "version": 1,
        "sources": {
            "legacy_identity_baseline": {
                "repository": "cn-wanmei/Popular-Rules-Collection",
                "ref": BASELINE_REF,
                "path": "rule/_index.yaml",
                "blob_sha1": _blob_sha1(baseline_raw),
            }
        },
        "counts": {
            "canonical_services": 1,
            "icon_registry_required_services": 1,
            "build_report_service_views": 1,
            "new_alias_ids": 0,
            "new_aggregate_ids": 0,
            "new_review_required_ids": 0,
        },
        "services": {},
        "aliases": {},
        "aggregates": {},
        "review_required": {},
        "build_report_service_views": {},
    }
    record = {
        "id": "example",
        "display_name": "Example",
        "provider": "example-provider",
        "identity_class": "service",
        "identity_status": "established_legacy",
        "canonical": True,
        "icon_registry_required": True,
        "evidence": ["legacy_published_service_index", "existing_icon_registry"],
    }
    contract["services"] = {"example": record}
    contract["build_report_service_views"] = {"example": {}}
    contract_raw = (json.dumps(contract, sort_keys=True) + "\n").encode("utf-8")
    contract_sha = _sha256(contract_raw)
    index_sha = _sha256(index_raw)
    snapshot = {
        "schema": "collection_icon_identity_snapshot_v1",
        "source": {
            "repository": "cn-wanmei/Popular-Rules-Collection",
            "ref": COLLECTION_SHA,
            "path": "config/service_identity/canonical_services.json",
            "file_sha256": contract_sha,
            "file_sha": contract_sha,
        },
        "identity_contract": {
            "schema": contract["schema"],
            "version": contract["version"],
            "counts": contract["counts"],
        },
        "canonical_service_count": 1,
        "icon_registry_service_count": 1,
        "service_count": 1,
        "canonical_services": {"example": record},
        "services": {"example": record},
        "aliases": {},
        "aggregates": {},
        "review_required": {},
        "build_report_service_views": {"example": {}},
        "current_rule_projection": {
            "repository": "cn-wanmei/Popular-Rules-Collection",
            "ref": COLLECTION_SHA,
            "path": "rule/_index.yaml",
            "file_sha256": index_sha,
            "file_sha": index_sha,
        },
        "published_identity_baseline": {
            "repository": "cn-wanmei/Popular-Rules-Collection",
            "ref": BASELINE_REF,
            "path": "rule/_index.yaml",
            "git_blob_sha1": _blob_sha1(baseline_raw),
            "file_sha256": _sha256(baseline_raw),
            "service_count": 1,
        },
    }

    index_path = tmp_path / "_index.yaml"
    index_path.write_bytes(index_raw)
    contract_path = tmp_path / "canonical_services.json"
    contract_path.write_bytes(contract_raw)
    return index_path, contract_path, contract, contract_raw, snapshot, index_raw


def invoke_main(
    monkeypatch,
    index_path,
    contract_path,
    snapshot,
    *,
    token="",
    extra_args=None,
):
    monkeypatch.setattr(identity, "fetch_snapshot", lambda: snapshot)
    monkeypatch.setattr(identity, "current_git_sha", lambda: COLLECTION_SHA)
    monkeypatch.setenv("ICON_DISPATCH_TOKEN", token)
    args = [
        "ensure_icon_identity.py",
        "--index-path",
        str(index_path),
        "--contract-path",
        str(contract_path),
        "--timeout-seconds",
        "5",
        "--poll-interval-seconds",
        "1",
    ]
    args.extend(extra_args or [])
    monkeypatch.setattr(sys, "argv", args)
    return identity.main()


def test_matching_contract_and_projection_do_not_require_dispatch_token(tmp_path, monkeypatch):
    index_path, contract_path, _, _, snapshot, _ = build_inputs(tmp_path)

    assert invoke_main(
        monkeypatch,
        index_path,
        contract_path,
        snapshot,
    ) == 0


def test_stale_projection_without_token_fails_closed(tmp_path, monkeypatch):
    index_path, contract_path, _, _, snapshot, _ = build_inputs(tmp_path)
    snapshot["current_rule_projection"]["file_sha256"] = "0" * 64

    with pytest.raises(SystemExit, match="ICON_DISPATCH_TOKEN is not configured"):
        invoke_main(
            monkeypatch,
            index_path,
            contract_path,
            snapshot,
        )


def test_dispatches_once_and_waits_for_both_exact_pins(tmp_path, monkeypatch):
    index_path, contract_path, _, _, current_snapshot, index_raw = build_inputs(tmp_path)
    expected_index_sha = _sha256(index_raw)
    expected_contract_sha = _sha256(contract_path.read_bytes())
    stale_snapshot = json.loads(json.dumps(current_snapshot))
    stale_snapshot["current_rule_projection"]["file_sha256"] = "0" * 64
    responses = iter([stale_snapshot, current_snapshot])
    calls = []

    monkeypatch.setattr(identity, "fetch_snapshot", lambda: next(responses))
    monkeypatch.setattr(identity, "current_git_sha", lambda: COLLECTION_SHA)
    monkeypatch.setattr(
        identity, "dispatch_identity_refresh", lambda *args: calls.append(args)
    )
    monkeypatch.setattr(identity.time, "sleep", lambda _: None)
    monkeypatch.setenv("ICON_DISPATCH_TOKEN", "test-token")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "ensure_icon_identity.py",
            "--index-path",
            str(index_path),
            "--contract-path",
            str(contract_path),
            "--source",
            "test",
            "--timeout-seconds",
            "5",
            "--poll-interval-seconds",
            "1",
        ],
    )

    assert identity.main() == 0
    assert len(calls) == 1
    assert calls[0] == (
        "test-token",
        "test",
        COLLECTION_SHA,
        expected_contract_sha,
        expected_index_sha,
    )


def test_pinned_accessors_support_file_sha_transition_alias():
    assert identity.pinned_sha({"source": {"file_sha": "abc"}}) == "abc"
    assert identity.pinned_sha(
        {"source": {"file_sha256": "def", "file_sha": "abc"}}
    ) == "def"
    assert identity.pinned_sha({}) == ""
    assert identity.pinned_ref({"source": {"ref": "a" * 40}}) == "a" * 40
    assert identity.pinned_ref({}) == ""


def test_publish_preflight_refuses_stale_build_index_or_contract(tmp_path, monkeypatch):
    index_path, contract_path, _, contract_raw, _, _ = build_inputs(
        tmp_path, index_raw=b"stale build index"
    )
    main_index = b"newer current main index"
    monkeypatch.setattr(
        identity,
        "fetch_current_collection_inputs",
        lambda: (COLLECTION_SHA, main_index, contract_raw),
    )

    with pytest.raises(SystemExit, match="build rule index is stale relative to current Collection main"):
        invoke_main(
            monkeypatch,
            index_path,
            contract_path,
            {},
            token="test-token",
            extra_args=["--require-current-main-index"],
        )


def test_publish_preflight_refuses_stale_canonical_contract(tmp_path, monkeypatch):
    index_path, contract_path, _, contract_raw, _, index_raw = build_inputs(tmp_path)
    newer_contract = contract_raw + b" "
    monkeypatch.setattr(
        identity,
        "fetch_current_collection_inputs",
        lambda: (COLLECTION_SHA, index_raw, newer_contract),
    )

    with pytest.raises(SystemExit, match="build canonical identity contract is stale"):
        invoke_main(
            monkeypatch,
            index_path,
            contract_path,
            {},
            token="test-token",
            extra_args=["--require-current-main-index"],
        )


def test_current_main_index_uses_git_sha_and_commit_pinned_raw_file(monkeypatch):
    expected = b"entries:\n  - id: current\n    entity: service\n"
    collection_sha = "a" * 40
    observed = {}

    def fake_run(args, **kwargs):
        observed["git_args"] = args
        observed["git_kwargs"] = kwargs
        return type("Completed", (), {"stdout": f"{collection_sha}\trefs/heads/main\n"})()

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return expected

    def fake_urlopen(request, timeout=30):
        observed["url"] = request.full_url
        observed["user_agent"] = request.get_header("User-agent")
        observed["cache_control"] = request.get_header("Cache-control")
        observed["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr(identity.subprocess, "run", fake_run)
    monkeypatch.setattr(identity.urllib.request, "urlopen", fake_urlopen)

    assert identity.fetch_current_collection_index() == expected
    assert observed["git_args"] == [
        "git",
        "ls-remote",
        "--exit-code",
        "--refs",
        identity.COLLECTION_REPO_GIT_URL,
        "refs/heads/main",
    ]
    assert observed["url"] == (
        "https://raw.githubusercontent.com/cn-wanmei/Popular-Rules-Collection/"
        f"{collection_sha}/rule/_index.yaml"
    )
    assert observed["user_agent"] == "Popular-Rules-Collection-identity-coordinator"
    assert observed["cache_control"] == "no-cache"


def test_current_main_index_rejects_invalid_git_sha(monkeypatch):
    def fake_run(args, **kwargs):
        return type("Completed", (), {"stdout": "not-a-sha\trefs/heads/main\n"})()

    monkeypatch.setattr(identity.subprocess, "run", fake_run)

    with pytest.raises(RuntimeError, match="exactly one valid SHA40"):
        identity.fetch_current_collection_index()


def test_same_population_with_mutated_identity_record_is_not_considered_current(tmp_path, monkeypatch):
    index_path, contract_path, _, _, snapshot, _ = build_inputs(tmp_path)
    snapshot["canonical_services"]["example"]["provider"] = "unapproved-provider"

    with pytest.raises(SystemExit, match="ICON_DISPATCH_TOKEN is not configured"):
        invoke_main(
            monkeypatch,
            index_path,
            contract_path,
            snapshot,
        )


def test_publish_preflight_accepts_matching_content_and_exact_main_refs(tmp_path, monkeypatch):
    index_path, contract_path, contract, contract_raw, snapshot, index_raw = build_inputs(tmp_path)
    monkeypatch.setattr(
        identity,
        "fetch_current_collection_inputs",
        lambda: (COLLECTION_SHA, index_raw, contract_raw),
    )

    assert invoke_main(
        monkeypatch,
        index_path,
        contract_path,
        snapshot,
        extra_args=["--require-current-main-index"],
    ) == 0


def test_publish_preflight_rejects_old_immutable_refs_even_when_file_hashes_match(tmp_path, monkeypatch):
    index_path, contract_path, _, contract_raw, snapshot, index_raw = build_inputs(tmp_path)
    snapshot["source"]["ref"] = "c" * 40
    snapshot["current_rule_projection"]["ref"] = "c" * 40
    monkeypatch.setattr(
        identity,
        "fetch_current_collection_inputs",
        lambda: (COLLECTION_SHA, index_raw, contract_raw),
    )

    with pytest.raises(SystemExit, match="snapshot immutable refs do not target current Collection main commit"):
        invoke_main(
            monkeypatch,
            index_path,
            contract_path,
            snapshot,
            extra_args=["--require-current-main-index"],
        )


@pytest.mark.parametrize("status", [403, 429])
def test_icon_snapshot_contents_rate_limit_falls_back_to_exact_commit_pinned_raw(monkeypatch, status):
    import io
    import urllib.error

    icon_sha = "d" * 40
    expected = b'{"schema":"collection_icon_identity_snapshot_v1"}'
    calls = []

    def fake_run(args, **kwargs):
        assert args[-1] == "refs/heads/main"
        return type("Completed", (), {"stdout": f"{icon_sha}\\trefs/heads/main\\n"})()

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return expected

    def fake_urlopen(request, timeout=30):
        calls.append(request.full_url)
        if request.full_url.startswith("https://api.github.com/"):
            raise urllib.error.HTTPError(
                request.full_url, status, "rate limit exceeded", None, io.BytesIO(b"rate limit")
            )
        return FakeResponse()

    monkeypatch.setattr(identity.subprocess, "run", fake_run)
    monkeypatch.setattr(identity.urllib.request, "urlopen", fake_urlopen)

    assert identity.fetch_contents_api_bytes(identity.ICON_SNAPSHOT_API_URL) == expected
    assert len(calls) == 2
    assert calls[1] == (
        "https://raw.githubusercontent.com/cn-wanmei/Popular-Rules-Icon/"
        f"{icon_sha}/config/collection_identity_snapshot.json"
    )


def test_icon_snapshot_contents_non_rate_limit_error_does_not_fallback(monkeypatch):
    import urllib.error

    def fake_urlopen(request, timeout=30):
        raise urllib.error.HTTPError(request.full_url, 404, "not found", None, None)

    def unexpected_run(*args, **kwargs):
        raise AssertionError("git ls-remote must not run for non-rate-limit errors")

    monkeypatch.setattr(identity.subprocess, "run", unexpected_run)
    monkeypatch.setattr(identity.urllib.request, "urlopen", fake_urlopen)

    with pytest.raises(urllib.error.HTTPError):
        identity.fetch_contents_api_bytes(identity.ICON_SNAPSHOT_API_URL)
