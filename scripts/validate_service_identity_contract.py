#!/usr/bin/env python3
"""Validate the independent Collection service identity contract."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

import yaml

CONTRACT = Path("config/service_identity/canonical_services.json")
BUILD_REPORT = Path(
    "data/runs/20261205T053100061042Z-run/artifacts/build_report.json"
)
ALIASES_CONFIG = Path("config/service_model/aliases.yaml")
P0_IDENTITY_CONFIG = Path("config/p0_service_identity.yaml")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
SHA1_RE = re.compile(r"^[0-9a-f]{40}$")
LEGACY_EVIDENCE = {
    "legacy_published_service_index",
    "existing_icon_registry",
}
CANDIDATE_EVIDENCE = {
    "config/service_primary.yaml",
    "config/service_primary_extra.yaml",
    "config/service_model/services.yaml",
    "config/p0_service_identity.yaml",
}



def git_blob_sha1(raw: bytes) -> str:
    header = f"blob {len(raw)}".encode("ascii") + bytes((0,))
    return hashlib.sha1(header + raw).hexdigest()


def validate_alias_evidence(
    contract: dict[str, Any],
) -> list[str]:
    """Verify alias targets against the exact, content-pinned configuration inputs."""
    errors: list[str] = []
    aliases = contract.get("aliases") or {}
    sources = contract.get("sources") or {}
    source_specs = (
        (
            "config/service_model/aliases.yaml",
            "aliases",
            ALIASES_CONFIG,
            "aliases",
            "canonical",
        ),
        (
            "config/p0_service_identity.yaml",
            "p0_identity_aliases",
            P0_IDENTITY_CONFIG,
            "services",
            "collection_service_id",
        ),
    )

    matched = {
        source_path: {
            alias_id: item
            for alias_id, item in aliases.items()
            if isinstance(item, dict)
            and source_path in (item.get("evidence") or [])
        }
        for source_path, *_ in source_specs
    }
    for alias_id, item in aliases.items():
        evidence = item.get("evidence") if isinstance(item, dict) else None
        known = set(evidence) & set(matched) if isinstance(evidence, list) else set()
        if not known:
            errors.append(
                f"{alias_id}: alias must cite an explicit aliases.yaml or p0 identity source"
            )

    for source_path, source_key, config_path, root_key, target_key in source_specs:
        source_aliases = matched[source_path]
        if not source_aliases:
            continue
        pin = sources.get(source_key)
        if not isinstance(pin, dict):
            errors.append(f"missing immutable source pin for {source_key}")
            continue
        if pin.get("repository") != "cn-wanmei/Popular-Rules-Collection":
            errors.append(f"{source_key}: source repository is not Collection")
        if pin.get("path") != source_path:
            errors.append(f"{source_key}: source path does not match {source_path}")
        if not COMMIT_RE.fullmatch(str(pin.get("ref") or "")):
            errors.append(f"{source_key}: source ref must be an immutable SHA40")
        expected_blob = str(pin.get("blob_sha1") or "").lower()
        if not SHA1_RE.fullmatch(expected_blob):
            errors.append(f"{source_key}: source blob_sha1 must be a Git blob SHA-1")
        if not config_path.is_file():
            errors.append(f"{source_key}: evidence file is missing: {config_path}")
            continue
        raw = config_path.read_bytes()
        actual_blob = git_blob_sha1(raw)
        if expected_blob != actual_blob:
            errors.append(
                f"{source_key}: pinned evidence blob mismatch: "
                f"contract={expected_blob or '<missing>'}, actual={actual_blob}"
            )
            continue
        try:
            document = yaml.safe_load(raw.decode("utf-8")) or {}
        except (UnicodeDecodeError, yaml.YAMLError) as exc:
            errors.append(f"{source_key}: could not parse evidence YAML: {exc}")
            continue
        rows = document.get(root_key) or {}
        if root_key == "services":
            if not isinstance(rows, list):
                errors.append(f"{source_key}: {root_key} must be a list")
                continue
            rows = {
                str(row.get("id")): row
                for row in rows
                if isinstance(row, dict) and row.get("id") is not None
            }
        if not isinstance(rows, dict):
            errors.append(f"{source_key}: {root_key} must be a mapping")
            continue
        for alias_id, item in source_aliases.items():
            row = rows.get(alias_id)
            if not isinstance(row, dict):
                errors.append(
                    f"{alias_id}: explicit alias is missing from pinned {source_path}"
                )
                continue
            actual_target = row.get(target_key)
            expected_target = item.get("canonical_service_id")
            if actual_target != expected_target:
                errors.append(
                    f"{alias_id}: canonical_service_id {expected_target!r} "
                    f"does not match {source_path} target {actual_target!r}"
                )
    return errors


def validate(
    contract: dict[str, Any],
    build_report: dict[str, Any] | None = None,
) -> list[str]:
    errors: list[str] = []
    errors.extend(validate_alias_evidence(contract))

    if contract.get("schema") != "collection_service_identity_contract_v1":
        errors.append("unexpected contract schema")
    if contract.get("version") != 1:
        errors.append("unsupported contract version")
    if contract.get("authority", {}).get("rule_index_is_identity_authority") is not False:
        errors.append("rule index must not be the canonical identity authority")

    services = contract.get("services") or {}
    aliases = contract.get("aliases") or {}
    aggregates = contract.get("aggregates") or {}
    review = contract.get("review_required") or {}
    views = contract.get("build_report_service_views") or {}

    buckets = [set(services), set(aliases), set(aggregates), set(review)]
    for i, left in enumerate(buckets):
        for right in buckets[i + 1:]:
            overlap = left & right
            if overlap:
                errors.append(
                    f"classification buckets overlap: {sorted(overlap)[:10]}"
                )

    classified = set().union(*buckets)
    view_ids = set(views)
    if classified != view_ids:
        errors.append(
            "classification partition mismatch: "
            f"missing={sorted(view_ids - classified)[:10]}, "
            f"extra={sorted(classified - view_ids)[:10]}"
        )

    icon_services: set[str] = set()
    for service_id, item in services.items():
        if not isinstance(item, dict):
            errors.append(f"{service_id}: invalid canonical service record")
            continue
        if item.get("identity_class") != "service":
            errors.append(f"{service_id}: invalid canonical service record")
        if item.get("canonical") is not True:
            errors.append(f"{service_id}: canonical service must set canonical=true")
        if not isinstance(item.get("display_name"), str) or not item["display_name"].strip():
            errors.append(f"{service_id}: missing display_name")
        if not isinstance(item.get("provider"), str) or not item["provider"].strip():
            errors.append(f"{service_id}: missing provider")

        identity_status = item.get("identity_status")
        evidence = item.get("evidence")
        evidence_set = set(evidence) if isinstance(evidence, list) else set()
        if identity_status == "established_legacy":
            if not LEGACY_EVIDENCE.issubset(evidence_set):
                errors.append(
                    f"{service_id}: established legacy identity lacks legacy publication/Registry evidence"
                )
            if item.get("icon_registry_required") is not True:
                errors.append(
                    f"{service_id}: established legacy identity must remain Icon Registry-required"
                )
        elif identity_status == "declared_candidate":
            if not (CANDIDATE_EVIDENCE & evidence_set):
                errors.append(
                    f"{service_id}: declared candidate lacks explicit identity evidence"
                )
            if item.get("icon_registry_required") is not False:
                errors.append(
                    f"{service_id}: declared candidate must remain Icon-deferred"
                )
        else:
            errors.append(f"{service_id}: unsupported identity_status {identity_status!r}")

        rule = item.get("rule_projection") or {}
        if rule.get("current_index_state") not in {
            "indexed_service",
            "not_in_current_index",
        }:
            errors.append(f"{service_id}: invalid rule projection state")
        if rule.get("independent_rule_entry") is not (
            rule.get("current_index_state") == "indexed_service"
        ):
            errors.append(
                f"{service_id}: rule projection boolean disagrees with index state"
            )
        if item.get("icon_registry_required") is True:
            icon_services.add(service_id)

    for alias_id, item in aliases.items():
        if not isinstance(item, dict):
            errors.append(f"{alias_id}: invalid alias record")
            continue
        if item.get("identity_class") != "alias" or not item.get("canonical_service_id"):
            errors.append(f"{alias_id}: alias must identify a canonical target")
        elif item.get("canonical_service_id") not in services:
            errors.append(
                f"{alias_id}: alias target {item.get('canonical_service_id')!r} is not a canonical service"
            )
        if item.get("icon_registry_required") is not False:
            errors.append(f"{alias_id}: alias cannot require independent Icon record")
        if item.get("canonical") is not False:
            errors.append(f"{alias_id}: alias cannot be canonical")
        view = views.get(alias_id)
        if not isinstance(view, dict):
            errors.append(f"{alias_id}: alias Build Report view classification is missing")
        else:
            if view.get("identity_class") != "alias":
                errors.append(f"{alias_id}: Build Report view identity_class differs from alias contract")
            if view.get("identity_status") != item.get("identity_status"):
                errors.append(f"{alias_id}: Build Report view identity_status differs from alias contract")
            if view.get("canonical_service_id") != item.get("canonical_service_id"):
                errors.append(f"{alias_id}: Build Report view canonical_service_id differs from alias contract")

    for aggregate_id, item in aggregates.items():
        if not isinstance(item, dict):
            errors.append(f"{aggregate_id}: invalid aggregate record")
            continue
        if item.get("identity_class") not in {
            "provider_aggregate",
            "domestic_aggregate",
        }:
            errors.append(f"{aggregate_id}: invalid aggregate class")
        if item.get("icon_registry_required") is not False:
            errors.append(f"{aggregate_id}: aggregate cannot require Icon record")
        if item.get("canonical") is not False:
            errors.append(f"{aggregate_id}: aggregate cannot be canonical service")

    for review_id, item in review.items():
        if not isinstance(item, dict):
            errors.append(f"{review_id}: invalid review-required record")
            continue
        if item.get("identity_class") != "review_required" or item.get("canonical") is not False:
            errors.append(f"{review_id}: unreviewed view must remain non-canonical")
        if item.get("icon_registry_required") is not False:
            errors.append(f"{review_id}: unreviewed view cannot require Icon record")

    counts = contract.get("counts") or {}
    indexed_services = sum(
        1 for value in services.values()
        if isinstance(value, dict)
        and (value.get("rule_projection") or {}).get("current_index_state") == "indexed_service"
    )
    legacy_indexed_services = sum(
        1 for value in services.values()
        if isinstance(value, dict)
        and value.get("identity_status") == "established_legacy"
        and (value.get("rule_projection") or {}).get("current_index_state") == "indexed_service"
    )
    actual = {
        "build_report_service_views": len(views),
        "current_index_direct_services": indexed_services,
        "legacy_services_still_in_current_index": legacy_indexed_services,
        "legacy_services_not_in_current_index": sum(
            1 for value in services.values()
            if isinstance(value, dict)
            and value.get("identity_status") == "established_legacy"
            and (value.get("rule_projection") or {}).get("current_index_state") == "not_in_current_index"
        ),
        "legacy_canonical_services": sum(
            1 for value in services.values()
            if isinstance(value, dict)
            and value.get("identity_status") == "established_legacy"
        ),
        "new_build_report_ids": (
            len(aliases)
            + len(aggregates)
            + len(review)
            + sum(
                1 for value in services.values()
                if isinstance(value, dict)
                and value.get("identity_status") == "declared_candidate"
            )
        ),
        "new_declared_service_ids": sum(
            1 for value in services.values()
            if isinstance(value, dict)
            and value.get("identity_status") == "declared_candidate"
        ),
        "new_alias_ids": len(aliases),
        "new_aggregate_ids": len(aggregates),
        "new_review_required_ids": len(review),
        "canonical_services": len(services),
        "icon_registry_required_services": len(icon_services),
    }
    for key, value in actual.items():
        if counts.get(key) != value:
            errors.append(
                f"count mismatch for {key}: contract={counts.get(key)!r}, actual={value}"
            )

    if build_report is not None:
        report_ids = set((build_report.get("views") or {}).get("services") or [])
        if report_ids != view_ids:
            errors.append(
                "pinned Build Report mismatch: "
                f"missing={sorted(report_ids - view_ids)[:10]}, "
                f"extra={sorted(view_ids - report_ids)[:10]}"
            )

    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--contract", type=Path, default=CONTRACT)
    parser.add_argument("--build-report", type=Path, default=BUILD_REPORT)
    args = parser.parse_args()

    contract = json.loads(args.contract.read_text(encoding="utf-8"))
    report = (
        json.loads(args.build_report.read_text(encoding="utf-8"))
        if args.build_report.is_file()
        else None
    )
    errors = validate(contract, report)
    result = {
        "schema": "collection_service_identity_contract_validation_v1",
        "status": "pass" if not errors else "fail",
        "build_report_services": len(contract.get("build_report_service_views") or {}),
        "canonical_services": len(contract.get("services") or {}),
        "icon_registry_required_services": sum(
            1 for item in (contract.get("services") or {}).values()
            if isinstance(item, dict) and item.get("icon_registry_required") is True
        ),
        "errors": errors,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
