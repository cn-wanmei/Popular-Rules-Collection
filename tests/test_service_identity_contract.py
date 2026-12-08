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



def test_contract_rejects_alias_to_noncanonical_target():
    contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
    alias_id = next(iter(contract["aliases"]))
    contract["aliases"][alias_id]["canonical_service_id"] = "missing-canonical-target"

    errors = validate(contract)
    assert any("is not a canonical service" in error for error in errors)


def test_contract_counts_legacy_rule_projection_without_retiring_missing_services():
    contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
    actual_indexed = sum(
        1 for item in contract["services"].values()
        if item["rule_projection"]["current_index_state"] == "indexed_service"
    )
    actual_legacy_not_indexed = sum(
        1 for item in contract["services"].values()
        if item["identity_status"] == "established_legacy"
        and item["rule_projection"]["current_index_state"] == "not_in_current_index"
    )
    assert actual_indexed == contract["counts"]["current_index_direct_services"]
    assert actual_legacy_not_indexed == contract["counts"]["legacy_services_not_in_current_index"]
    assert len(contract["services"]) == contract["counts"]["canonical_services"]


def test_alias_targets_match_the_exact_pinned_configuration_sources():
    contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
    assert validate(contract) == []

    contract["aliases"]["googlemaps"]["canonical_service_id"] = "google-core"
    errors = validate(contract)
    assert any(
        "googlemaps: canonical_service_id" in error
        and "does not match config/service_model/aliases.yaml target" in error
        for error in errors
    )


def test_alias_source_pin_must_match_the_checked_out_evidence_blob():
    contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
    contract["sources"]["aliases"]["blob_sha1"] = "0" * 40

    errors = validate(contract)
    assert any("aliases: pinned evidence blob mismatch" in error for error in errors)


def test_p0_alias_target_matches_collection_service_id():
    contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
    contract["aliases"]["grok"]["canonical_service_id"] = "grok"

    errors = validate(contract)
    assert any(
        "grok: canonical_service_id" in error
        and "does not match config/p0_service_identity.yaml target" in error
        for error in errors
    )



def test_alias_target_matches_the_partitioned_build_report_view():
    contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
    assert validate(contract) == []

    contract["build_report_service_views"]["googlemaps"]["canonical_service_id"] = "google-core"
    errors = validate(contract)
    assert any(
        "googlemaps: Build Report view canonical_service_id differs from alias contract" in error
        for error in errors
    )
