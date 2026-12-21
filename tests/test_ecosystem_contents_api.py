from __future__ import annotations

import json

from scripts import ensure_icon_identity as identity
from scripts import verify_ecosystem_release_lock as verifier
from scripts import write_ecosystem_release_lock as writer
from scripts import generate_ecosystem_release_status as status


class FakeResponse:
    def __init__(self, payload: bytes):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.payload


def install_api_response(monkeypatch, module, payload: bytes) -> dict:
    observed = {}

    def fake_urlopen(request, timeout=60):
        observed["url"] = request.full_url
        observed["accept"] = request.get_header("Accept")
        observed["authorization"] = request.get_header("Authorization")
        observed["cache_control"] = request.get_header("Cache-control")
        return FakeResponse(payload)

    monkeypatch.setattr(module.urllib.request, "urlopen", fake_urlopen)
    return observed


def test_identity_poll_reads_live_icon_snapshot_via_authenticated_contents_api(monkeypatch):
    expected = {
        "schema": "collection_icon_identity_snapshot_v1",
        "source": {"file_sha256": "a" * 64, "ref": "c" * 40},
    }
    monkeypatch.setenv("ICON_DISPATCH_TOKEN", "unit-test-token")
    observed = install_api_response(
        monkeypatch, identity, json.dumps(expected).encode("utf-8")
    )

    assert identity.fetch_snapshot() == expected
    assert observed["url"].startswith(
        "https://api.github.com/repos/cn-wanmei/Popular-Rules-Icon/contents/"
    )
    assert "ref=main" in observed["url"]
    assert "raw.githubusercontent.com" not in observed["url"]
    assert observed["accept"] == "application/vnd.github.raw+json"
    assert observed["authorization"] == "Bearer unit-test-token"
    assert observed["cache_control"] == "no-cache"


def test_writer_preserves_raw_json_file_returned_by_contents_api(monkeypatch):
    expected = {
        "schema": "collection_icon_identity_snapshot_v1",
        "source": {"file_sha256": "b" * 64},
    }
    raw = json.dumps(expected).encode("utf-8")
    observed = install_api_response(monkeypatch, writer, raw)

    result = writer.fetch_repo_file_bytes(
        "cn-wanmei/Popular-Rules-Icon", "config/collection_identity_snapshot.json"
    )

    assert json.loads(result.decode("utf-8")) == expected
    assert observed["url"].startswith(
        "https://api.github.com/repos/cn-wanmei/Popular-Rules-Icon/contents/"
    )
    assert "ref=main" in observed["url"]
    assert "raw.githubusercontent.com" not in observed["url"]


def test_strict_verifier_reads_live_icon_snapshot_from_commit_pinned_raw_content(monkeypatch):
    expected = {
        "schema": "collection_icon_identity_snapshot_v1",
        "source": {"file_sha256": "d" * 64, "ref": "e" * 40},
    }
    icon_sha = "a" * 40
    monkeypatch.setattr(
        verifier.subprocess,
        "run",
        lambda args, **kwargs: type(
            "Completed", (), {"stdout": f"{icon_sha}\\trefs/heads/main\\n"}
        )(),
    )
    observed = install_api_response(
        monkeypatch, verifier, json.dumps(expected).encode("utf-8")
    )

    assert verifier.read_live_icon_snapshot() == expected
    assert observed["url"] == (
        "https://raw.githubusercontent.com/cn-wanmei/Popular-Rules-Icon/"
        f"{icon_sha}/config/collection_identity_snapshot.json"
    )
    assert observed["cache_control"] == "no-cache"
    assert observed["authorization"] is None
    assert observed["accept"] is None



def test_status_read_model_uses_authenticated_uncached_contents_api(monkeypatch):
    expected = {
        "schema": "collection_icon_identity_snapshot_v1",
        "source": {"file_sha256": "f" * 64, "ref": "a" * 40},
    }
    raw = json.dumps(expected).encode("utf-8")
    monkeypatch.setenv("GITHUB_TOKEN", "read-model-test-token")
    observed = install_api_response(monkeypatch, status, raw)

    result, error = status.fetch_bytes(
        "https://api.github.com/repos/cn-wanmei/Popular-Rules-Icon/"
        "contents/config/collection_identity_snapshot.json?ref=main"
    )

    assert error is None
    assert result == raw  # Real JSON content is not mistaken for an API envelope.
    assert observed["url"].startswith(
        "https://api.github.com/repos/cn-wanmei/Popular-Rules-Icon/contents/"
    )
    assert "ref=main" in observed["url"]
    assert "v=" in observed["url"]
    assert "raw.githubusercontent.com" not in observed["url"]
    assert observed["accept"] == "application/vnd.github.raw+json"
    assert observed["authorization"] == "Bearer read-model-test-token"
    assert observed["cache_control"] == "no-cache"


def test_writer_falls_back_to_commit_pinned_raw_file_on_contents_rate_limit(monkeypatch):
    import urllib.error

    expected = b'{"schema":"collection_icon_identity_snapshot_v1","source":{"ref":"' + b"a" * 40 + b'"}}'
    observed = {"calls": []}
    commit = "a" * 40

    def fake_run(args, **kwargs):
        observed["git_args"] = args
        return type("Completed", (), {"stdout": f"{commit}\trefs/heads/main\n"})()

    class FakeResponse:
        def __init__(self, payload):
            self.payload = payload
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self):
            return self.payload

    def fake_urlopen(request, timeout=60):
        observed["calls"].append(request.full_url)
        if len(observed["calls"]) == 1:
            raise urllib.error.HTTPError(request.full_url, 403, "rate limit exceeded", {}, None)
        return FakeResponse(expected)

    monkeypatch.setattr(writer.subprocess, "run", fake_run)
    monkeypatch.setattr(writer.urllib.request, "urlopen", fake_urlopen)

    result = writer.fetch_repo_file_bytes(
        "cn-wanmei/Popular-Rules-Icon", "config/collection_identity_snapshot.json"
    )

    assert result == expected
    assert observed["calls"][0].startswith("https://api.github.com/repos/")
    assert observed["calls"][1] == (
        "https://raw.githubusercontent.com/cn-wanmei/Popular-Rules-Icon/"
        f"{commit}/config/collection_identity_snapshot.json"
    )
    assert observed["git_args"][-1] == "refs/heads/main"
