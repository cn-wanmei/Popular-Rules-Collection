#!/usr/bin/env python3
"""Validate the independent Collection service identity contract."""
from __future__ import annotations
import argparse, json
from pathlib import Path
from typing import Any

CONTRACT = Path("config/service_identity/canonical_services.json")
BUILD_REPORT = Path("data/runs/20261205T053100061042Z-run/artifacts/build_report.json")

def validate(contract: dict[str, Any], build_report: dict[str, Any] | None = None) -> list[str]:
    errors: list[str] = []
    if contract.get("schema") != "collection_service_identity_contract_v1": errors.append("unexpected contract schema")
    if contract.get("version") != 1: errors.append("unsupported contract version")
    if contract.get("authority", {}).get("rule_index_is_identity_authority") is not False: errors.append("rule index must not be the canonical identity authority")
    services, aliases = contract.get("services") or {}, contract.get("aliases") or {}
    aggregates, review = contract.get("aggregates") or {}, contract.get("review_required") or {}
    views = contract.get("build_report_service_views") or {}
    buckets = [set(services), set(aliases), set(aggregates), set(review)]
    for i, left in enumerate(buckets):
        for right in buckets[i + 1:]:
            if left & right: errors.append(f"classification buckets overlap: {sorted(left & right)[:10]}")
    classified, view_ids = set().union(*buckets), set(views)
    if classified != view_ids: errors.append(f"classification partition mismatch: missing={sorted(view_ids-classified)[:10]}, extra={sorted(classified-view_ids)[:10]}")
    icon_services = {sid for sid, item in services.items() if isinstance(item, dict) and item.get("icon_registry_required") is True}
    for sid, item in services.items():
        if not isinstance(item, dict) or item.get("identity_class") != "service": errors.append(f"{sid}: invalid canonical service record"); continue
        if item.get("canonical") is not True: errors.append(f"{sid}: canonical service must set canonical=true")
        if not isinstance(item.get("display_name"), str) or not item["display_name"].strip(): errors.append(f"{sid}: missing display_name")
        rule = item.get("rule_projection") or {}
        if rule.get("current_index_state") not in {"indexed_service", "not_in_current_index"}: errors.append(f"{sid}: invalid rule projection state")
        if rule.get("independent_rule_entry") is not (rule.get("current_index_state") == "indexed_service"): errors.append(f"{sid}: rule projection boolean disagrees with index state")
    for sid, item in aliases.items():
        if item.get("identity_class") != "alias" or not item.get("canonical_service_id"): errors.append(f"{sid}: alias must identify a canonical target")
        if item.get("icon_registry_required") is not False: errors.append(f"{sid}: alias cannot require independent Icon record")
    for sid, item in aggregates.items():
        if item.get("identity_class") not in {"provider_aggregate", "domestic_aggregate"}: errors.append(f"{sid}: invalid aggregate class")
        if item.get("icon_registry_required") is not False: errors.append(f"{sid}: aggregate cannot require Icon record")
    for sid, item in review.items():
        if item.get("identity_class") != "review_required" or item.get("canonical") is not False: errors.append(f"{sid}: unreviewed view must remain non-canonical")
        if item.get("icon_registry_required") is not False: errors.append(f"{sid}: unreviewed view cannot require Icon record")
    counts = contract.get("counts") or {}
    actual = {
        "build_report_service_views": len(views),
        "legacy_canonical_services": sum(1 for v in services.values() if v.get("identity_status") == "established_legacy"),
        "new_build_report_ids": len(aliases)+len(aggregates)+len(review)+sum(1 for v in services.values() if v.get("identity_status")=="declared_candidate"),
        "new_declared_service_ids": sum(1 for v in services.values() if v.get("identity_status")=="declared_candidate"),
        "new_alias_ids": len(aliases), "new_aggregate_ids": len(aggregates), "new_review_required_ids": len(review),
        "canonical_services": len(services), "icon_registry_required_services": len(icon_services),
    }
    for key, value in actual.items():
        if counts.get(key) != value: errors.append(f"count mismatch for {key}: contract={counts.get(key)!r}, actual={value}")
    if build_report is not None:
        report_ids=set((build_report.get("views") or {}).get("services") or [])
        if report_ids != view_ids: errors.append(f"pinned Build Report mismatch: missing={sorted(report_ids-view_ids)[:10]}, extra={sorted(view_ids-report_ids)[:10]}")
    return errors

def main() -> int:
    parser=argparse.ArgumentParser()
    parser.add_argument("--contract",type=Path,default=CONTRACT)
    parser.add_argument("--build-report",type=Path,default=BUILD_REPORT)
    args=parser.parse_args()
    contract=json.loads(args.contract.read_text(encoding="utf-8"))
    report=json.loads(args.build_report.read_text(encoding="utf-8")) if args.build_report.is_file() else None
    errors=validate(contract,report)
    result={"schema":"collection_service_identity_contract_validation_v1","status":"pass" if not errors else "fail","build_report_services":len(contract.get("build_report_service_views") or {}),"canonical_services":len(contract.get("services") or {}),"icon_registry_required_services":sum(1 for item in (contract.get("services") or {}).values() if item.get("icon_registry_required") is True),"errors":errors}
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0 if not errors else 1

if __name__ == "__main__": raise SystemExit(main())
