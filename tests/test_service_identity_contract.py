from __future__ import annotations

import json
from pathlib import Path

from scripts.validate_service_identity_contract import validate

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "config/service_identity/canonical_services.json"


def test_canonical_identity_contract_partitions_all_build_views():
    contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
    report_path = ROOT / "data/runs/20261205T053100061042Z-run/artifacts/build_report.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.is_file() else None
    assert validate(contract, report) == []


def test_contract_does_not_promote_unreviewed_views_to_services():
    contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
    service_id = next(iter(contract["review_required"]))
    contract["review_required"].pop(service_id)
    contract["services"][service_id] = {
        "id": service_id,
        "identity_class": "service",
        "identity_status": "declared_candidate",
        "canonical": True,
        "icon_registry_required": False,
        "display_name": service_id,
        "provider": "unverified",
        "rule_projection": {
            "current_index_state": "not_in_current_index",
            "independent_rule_entry": False,
        },
        "evidence": ["build_report_views.services"],
    }

    errors = validate(contract)
    assert any(
        f"{service_id}: declared candidate lacks explicit identity evidence" in error
        for error in errors
    )
    assert any("count mismatch for canonical_services" in error for error in errors)
