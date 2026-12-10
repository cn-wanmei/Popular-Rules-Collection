#!/usr/bin/env python3
"""Fail-closed equality gate for immutable Popular-Rules-Source provenance v2."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from functools import lru_cache
from pathlib import Path
from urllib.request import Request, urlopen

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.engine.collection.source_binding_policy import is_exact_phase2_lkg  # noqa: E402

SOURCE_ROOT = "https://raw.githubusercontent.com/cn-wanmei/Popular-Rules-Source"
SHA40 = re.compile(r"^[0-9a-f]{40}$")
SHA64 = re.compile(r"^[0-9a-f]{64}$")
PROVENANCE_FIELDS = (
    "evidence_digest", "policy_digest", "generator_digest",
    "release_digest", "release_identity_version",
)

def release_handoff_eligible(release: dict) -> bool:
    validation = release.get("validation")
    if not isinstance(validation, dict) or validation.get("release_state") != "CANDIDATE":
        return False
    return "handoff_eligible" not in validation or validation.get("handoff_eligible") is True


def phase2_eligibility(source_ref: str, service_id: str, binding: dict, lifecycle_state: str) -> bool:
    report = get_json(f"{SOURCE_ROOT}/{source_ref}/reports/generated/phase2_service_completion.json")
    if report.get("schema") != "phase2_service_completion_derived_v1":
        return False
    services = report.get("services") or {}
    record = services.get(service_id) if isinstance(services, dict) else None
    if not isinstance(record, dict):
        return False
    blockers = record.get("blockers")
    if not isinstance(blockers, list) or blockers or record.get("verified") is not True:
        return False
    if str(record.get("declared_state") or "") != lifecycle_state:
        return False
    if str(record.get("snapshot_id") or "") != str(binding.get("snapshot_id") or ""):
        return False
    if str(record.get("release_digest") or "") != str(binding.get("release_digest") or ""):
        return False
    if lifecycle_state == "production" and record.get("production_activated") is not True:
        return False
    if lifecycle_state == "verified" and record.get("production_activated") is True:
        return False
    return True


def load_registry(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return data if isinstance(data, dict) else {}


def get_text(url: str, timeout: int = 45) -> bytes:
    request = Request(
        url,
        headers={
            "User-Agent": "Popular-Rules-Collection/immutable-provenance-gate-v2",
            "Accept": "application/json,text/plain,*/*",
        },
    )
    with urlopen(request, timeout=timeout) as response:
        return response.read()


def get_json(url: str, timeout: int = 45) -> dict:
    value = json.loads(get_text(url, timeout).decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object: {url}")
    return value


@lru_cache(maxsize=16)
def get_source_lifecycle(source_ref: str) -> tuple[dict, dict, str]:
    """Load lifecycle SSOT from an exact immutable Source commit and cache by ref."""
    if not SHA40.fullmatch(str(source_ref)):
        raise ValueError("lifecycle source_ref must be a 40-character commit SHA")
    lifecycle_raw = get_text(f"{SOURCE_ROOT}/{source_ref}/config/source_canary_state.yaml")
    lifecycle_doc = yaml.safe_load(lifecycle_raw.decode("utf-8")) or {}
    if not isinstance(lifecycle_doc, dict) or lifecycle_doc.get("schema") != "popular_rules_source_lifecycle_v1":
        raise ValueError("Source lifecycle SSOT missing or unsupported at immutable source_ref")
    services = lifecycle_doc.get("services")
    if not isinstance(services, dict):
        raise ValueError("Source lifecycle services must be a mapping at immutable source_ref")
    return lifecycle_doc, services, hashlib.sha256(lifecycle_raw).hexdigest()


def verify_binding(service_id: str, binding: dict) -> dict:
    errors: list[str] = []
    source_ref = str(binding.get("source_ref") or "")
    verified_input = str(binding.get("verified_input_commit") or "")
    if not SHA40.fullmatch(source_ref):
        errors.append("source_ref must be a 40-char commit SHA")
    if not SHA40.fullmatch(verified_input):
        errors.append("verified_input_commit must be a 40-char commit SHA")
    if binding.get("source_id") != "popular-rules-source":
        errors.append("source_id mismatch")
    if binding.get("status") != "active":
        errors.append("binding must be active")

    release_path = str(binding.get("release_path") or "").lstrip("/")
    artifact_path = str(binding.get("artifact_path") or "").lstrip("/")
    if not release_path.startswith(f"releases/{service_id}/"):
        errors.append("release_path is outside the service release namespace")
    if artifact_path != f"generated/source/{service_id}/domains.txt":
        errors.append("artifact_path mismatch")

    for field in ("snapshot_id", "content_digest", "expected_sha256", *PROVENANCE_FIELDS):
        value = str(binding.get(field) or "")
        if field == "release_identity_version":
            if value != "2":
                errors.append("release_identity_version must be 2")
        elif field.endswith("_digest") or field == "expected_sha256":
            if not SHA64.fullmatch(value):
                errors.append(f"{field} must be a 64-char SHA256")
        elif not value:
            errors.append(f"{field} is required")

    if errors:
        return {"service_id": service_id, "status": "FAIL", "errors": errors}

    release_url = f"{SOURCE_ROOT}/{source_ref}/{release_path}"
    artifact_url = f"{SOURCE_ROOT}/{source_ref}/{artifact_path}"
    try:
        release = get_json(release_url)
        body = get_text(artifact_url)
    except Exception as exc:
        return {
            "service_id": service_id,
            "status": "FAIL",
            "errors": [f"upstream immutable artifact fetch failed: {type(exc).__name__}: {exc}"],
        }

    checks: dict[str, bool] = {}
    lifecycle_attestation = "LEGACY_LKG_UNATTESTED"
    lifecycle_state = ""
    lifecycle_digest = ""
    exact_lkg_hold = False
    legacy_lkg_hold = False
    runtime_eligible = False
    lifecycle_fields = ("lifecycle_ref", "lifecycle_state", "lifecycle_config_sha256")
    if any(binding.get(field) for field in lifecycle_fields):
        if not all(binding.get(field) for field in lifecycle_fields):
            return {"service_id": service_id, "status": "FAIL", "errors": ["incomplete lifecycle attestation"]}
        lifecycle_ref = str(binding.get("lifecycle_ref") or "")
        if lifecycle_ref != source_ref:
            return {"service_id": service_id, "status": "FAIL", "errors": ["lifecycle_ref must equal immutable source_ref"]}
        try:
            lifecycle_doc, lifecycle_services, lifecycle_digest = get_source_lifecycle(source_ref)
            lifecycle_record = lifecycle_services.get(service_id)
        except Exception as exc:
            return {"service_id": service_id, "status": "FAIL", "errors": [f"lifecycle SSOT fetch/parse failed: {type(exc).__name__}: {exc}"]}
        if not isinstance(lifecycle_record, dict):
            return {"service_id": service_id, "status": "FAIL", "errors": ["lifecycle service record missing at immutable source_ref"]}
        lifecycle_state = str(lifecycle_record.get("state") or "")
        lifecycle_ok = (
            lifecycle_record.get("enabled") is True
            and lifecycle_state in {"production", "verified"}
            and lifecycle_state == str(binding.get("lifecycle_state"))
            and lifecycle_digest == str(binding.get("lifecycle_config_sha256"))
        )
        checks["lifecycle_eligibility"] = lifecycle_ok
        exact_lkg_hold = is_exact_phase2_lkg(service_id, source_ref, binding)
        checks["release_handoff_eligibility"] = release_handoff_eligible(release) or exact_lkg_hold
        if exact_lkg_hold:
            checks["phase2_eligibility"] = True
            lifecycle_attestation = "LEGACY_LKG_PHASE2_HOLD"
        else:
            try:
                checks["phase2_eligibility"] = phase2_eligibility(
                    source_ref, service_id, binding, lifecycle_state
                )
            except Exception:
                checks["phase2_eligibility"] = False
            lifecycle_attestation = "ATTESTED"
    else:
        # Unattested historical rows may be audited only as held LKG. Resolve the
        # lifecycle record at the row's exact immutable Source ref; never infer
        # eligibility from a missing attestation or from the moving Source main.
        try:
            lifecycle_doc, lifecycle_services, lifecycle_digest = get_source_lifecycle(source_ref)
            lifecycle_record = lifecycle_services.get(service_id)
        except Exception as exc:
            return {"service_id": service_id, "status": "FAIL", "errors": [f"legacy LKG lifecycle SSOT fetch/parse failed: {type(exc).__name__}: {exc}"]}
        if not isinstance(lifecycle_record, dict):
            return {"service_id": service_id, "status": "FAIL", "errors": ["legacy LKG lifecycle service record missing at immutable source_ref"]}
        lifecycle_state = str(lifecycle_record.get("state") or "")
        legacy_lkg_hold = (
            lifecycle_record.get("enabled") is True
            and lifecycle_state in {"review", "canary"}
        )
        checks["legacy_lkg_exact_ref_record"] = True
        checks["legacy_lkg_enabled"] = lifecycle_record.get("enabled") is True
        checks["legacy_lkg_state_is_review_or_canary"] = legacy_lkg_hold
        lifecycle_attestation = (
            f"LEGACY_LKG_HELD_{lifecycle_state.upper()}"
            if legacy_lkg_hold else "LEGACY_LKG_UNQUALIFIED"
        )
    checks["release_service"] = release.get("service_id") == service_id
    checks["release_snapshot"] = str(release.get("snapshot_id")) == str(binding["snapshot_id"])
    checks["release_content"] = str(release.get("content_digest")) == str(binding["content_digest"])
    for field in PROVENANCE_FIELDS:
        checks[field] = str(release.get(field)) == str(binding[field])
    checks["artifact_sha256"] = hashlib.sha256(body).hexdigest() == str(binding["expected_sha256"])

    failed = [key for key, passed in checks.items() if not passed]
    runtime_eligible = (
        not legacy_lkg_hold
        and not exact_lkg_hold
        and lifecycle_attestation == "ATTESTED"
        and all(checks.get(key) is True for key in (
            "lifecycle_eligibility", "release_handoff_eligibility", "phase2_eligibility"
        ))
        and not failed
    )
    binding_disposition = (
        "LKG_HELD" if legacy_lkg_hold or exact_lkg_hold
        else "RUNTIME_ELIGIBLE" if runtime_eligible
        else "INELIGIBLE"
    )
    return {
        "service_id": service_id,
        "status": "PASS" if not failed else "FAIL",
        "source_ref": source_ref,
        "verified_input_commit": verified_input,
        "snapshot_id": binding["snapshot_id"],
        "lifecycle_ref": source_ref,
        "lifecycle_state": lifecycle_state,
        "lifecycle_config_sha256": lifecycle_digest,
        "lifecycle_attestation": lifecycle_attestation,
        "binding_disposition": binding_disposition,
        "runtime_eligible": runtime_eligible,
        "checks": checks,
        "failed_checks": failed,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--registry", type=Path, default=ROOT / "sources" / "immutable_registry.yaml")
    args = parser.parse_args()

    registry = load_registry(args.registry)
    schema = str(registry.get("schema") or "")
    if schema != "popular_rules_collection_immutable_source_registry_v2":
        print(json.dumps({"schema": "source_provenance_gate_v2", "status": "FAIL", "errors": [f"expected registry v2, got {schema!r}"]}, ensure_ascii=False, indent=2))
        return 1

    bindings = registry.get("bindings") or {}
    services = sorted(
        str(sid)
        for sid, binding in bindings.items()
        if isinstance(binding, dict) and binding.get("status") == "active"
    )
    if not services:
        print(json.dumps({
            "schema": "source_provenance_gate_v2",
            "status": "FAIL",
            "services": {},
            "error_count": 1,
            "errors": {"registry": ["no active immutable Source bindings"]},
        }, ensure_ascii=False, indent=2, sort_keys=True))
        return 1
    results = {sid: verify_binding(sid, bindings.get(sid) or {}) for sid in services}
    errors = {
        sid: item.get("errors") or item.get("failed_checks") or []
        for sid, item in results.items()
        if item.get("status") != "PASS"
    }
    result = {
        "schema": "source_provenance_gate_v2",
        "status": "PASS" if not errors else "FAIL",
        "services": results,
        "error_count": sum(len(items) for items in errors.values()),
        "errors": errors,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
