from __future__ import annotations

from pathlib import Path

import yaml


def test_stale_watchdog_freshness_counts_only_successful_schedule_events() -> None:
    root = Path(__file__).resolve().parents[1]
    workflow = yaml.safe_load(
        (root / ".github" / "workflows" / "source-auto-handoff-stale-watchdog.yml").read_text(encoding="utf-8")
    )
    steps = workflow["jobs"]["check-freshness"]["steps"]
    script = next(item for item in steps if item.get("name") == "Check latest successful handoff and update the tracking issue")["run"]

    assert 'select(.event == "schedule" and .conclusion == "success")' in script
    assert "last successful scheduled run:" in script
    assert "no successful Source Auto Handoff schedule run is recorded" in script
    assert "STALE_SECONDS=1800" in script
