from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_ecosystem_release_lock_refresh_returns_failures_to_bounded_retry_loop() -> None:
    workflow = (ROOT / ".github" / "workflows" / "ecosystem-release-lock.yml").read_text(
        encoding="utf-8"
    )

    assert "refresh_attempt() {" in workflow
    for command in (
        "git fetch --prune origin main --depth=1 || return 1",
        "git reset --hard origin/main || return 1",
        "scripts/ensure_icon_identity.py" + " \\",
        "scripts/write_ecosystem_release_lock.py --require-icon-identity || return 1",
        "scripts/verify_ecosystem_release_lock.py --wait-for-icon-ref || return 1",
        "git add -f reports/ecosystem-release-lock.json || return 1",
        'git commit -m "chore(lock): refresh ecosystem-release-lock [skip ci]" || return 1',
        "git push origin HEAD:main || return 1",
    ):
        assert command in workflow

    assert "if refresh_attempt; then" in workflow
    assert "Could not refresh and verify ecosystem release lock after 5 attempts." in workflow
    assert "allow-rule-projection-migration" not in workflow
    assert "force" not in workflow.lower()
