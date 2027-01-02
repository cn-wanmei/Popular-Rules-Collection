import json
from pathlib import Path

import pytest

from scripts.size_gate import measure_archive_manifest, measure_roots


def test_measure_roots_keeps_active_and_archive_totals_separate(tmp_path: Path) -> None:
    database = tmp_path / "database"
    backup = tmp_path / "backup"
    database.mkdir()
    backup.mkdir()
    (database / "active.txt").write_bytes(b"a" * 1024)
    (backup / "snapshot.bin").write_bytes(b"b" * 4096)

    active_total, _ = measure_roots([database])
    archive_total, _ = measure_roots([backup])

    assert active_total == 1024
    assert archive_total == 4096
    assert active_total + archive_total == 5120


def test_measure_archive_manifest_preserves_full_archive_and_file_limits(tmp_path: Path) -> None:
    manifest = tmp_path / "backup-archive-index.json"
    manifest.write_text(
        json.dumps(
            {
                "schema": "github_backup_tree_index_v1",
                "commit_sha": "abc123",
                "tree_sha": "tree123",
                "truncated": False,
                "files": [
                    {"path": "2026-12-16/sources/current.txt", "size": 1024},
                    {"path": "2026-09-09/sources/oversized.bin", "size": 8192},
                ],
            }
        ),
        encoding="utf-8",
    )

    total, oversized = measure_archive_manifest(
        manifest, file_limit=4096, expected_commit="abc123"
    )

    assert total == 9216
    assert len(oversized) == 1
    assert oversized[0][0].name == "oversized.bin"
    assert oversized[0][1] == 8192
    with pytest.raises(ValueError, match="does not match"):
        measure_archive_manifest(manifest, expected_commit="different-commit")


def test_measure_archive_manifest_fails_closed_on_truncated_tree(tmp_path: Path) -> None:
    manifest = tmp_path / "backup-archive-index.json"
    manifest.write_text(
        json.dumps(
            {
                "schema": "github_backup_tree_index_v1",
                "commit_sha": "abc123",
                "tree_sha": "tree123",
                "truncated": True,
                "files": [{"path": "2026-12-16/file.txt", "size": 1}],
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="truncated"):
        measure_archive_manifest(manifest, expected_commit="abc123")
