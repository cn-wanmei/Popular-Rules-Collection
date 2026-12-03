from pathlib import Path

from scripts.phase_j_p0_service_evidence import find_source, service_token_match


def test_service_source_alias_matches_geosite_file_name_only_when_explicit():
    assert service_token_match("geosite_snap.list", "snapchat", ["snap"])
    assert not service_token_match("geosite_snap.list", "snapchat")
    assert not service_token_match("geosite_snapshot_backup.list", "snapchat", ["snap"])


def test_find_source_uses_explicit_alias_in_latest_backup(tmp_path: Path):
    source = (
        tmp_path
        / "backup"
        / "2026-12-03"
        / "sources"
        / "metacubex"
        / "geosite_snap.list"
    )
    source.parent.mkdir(parents=True)
    source.write_text(
        "impala-media-production.s3.amazonaws.com\n"
        "+.sc-cdn.net\n"
        "+.sc-gw.com\n"
        "+.sc-static.net\n"
        "+.snap-dev.net\n"
        "+.snap.com\n"
        "+.snapchat.com\n"
        "+.snapkit.co\n"
        "+.snapads.com\n",
        encoding="utf-8",
    )

    assert find_source(tmp_path, "snapchat", ["metacubex"]) is None
    assert find_source(
        tmp_path, "snapchat", ["metacubex"], ["snap"]
    ) == source


def test_explicit_source_alias_respects_provider_hint_order(tmp_path: Path):
    first = (
        tmp_path / "backup" / "2026-12-03" / "sources"
        / "metacubex" / "geosite_snap.list"
    )
    second = (
        tmp_path / "backup" / "2026-12-03" / "sources"
        / "blackmatrix7" / "geosite_snap.list"
    )
    first.parent.mkdir(parents=True)
    second.parent.mkdir(parents=True)
    first.write_text("+.snapchat.com\n", encoding="utf-8")
    second.write_text("+.snapchat.com\n", encoding="utf-8")

    found = find_source(
        tmp_path, "snapchat", ["metacubex", "blackmatrix7"], ["snap"]
    )
    assert found == first
