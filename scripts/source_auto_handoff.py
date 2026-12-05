from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from urllib.request import Request, urlopen

import yaml

SOURCE_ROOT = "https://raw.githubusercontent.com/cn-wanmei/Popular-Rules-Source"
SOURCE_REPORT_PATH = "reports/durable-bridge/latest.json"
SOURCE_REPORT_REF_ENV = "SOURCE_AUTO_HANDOFF_REPORT_REF"
REGISTRY_PATH = Path("sources/immutable_registry.yaml")
# Lineage-protected services that must always be present in durable seal.
LINEAGE_SERVICES = (
    "1688", "cainiao", "dingding", "qqmail",
    "qqmusic", "taobao", "tencentcloud", "tmall",
)
# Back-compat alias: required minimum set for seal validation.
SERVICES = LINEAGE_SERVICES
PROVENANCE_FIELDS = (
    "evidence_digest",
    "policy_digest",
    "generator_digest",
    "release_digest",
    "release_identity_version",
)
SHA40 = re.compile(r"^[0-9a-f]{40}$")
SHA64 = re.compile(r"^[0-9a-f]{64}$")


def _get_bytes(url: str, timeout: int = 45) -> bytes:
    request = Request(
        url,
        headers={"User-Agent": "Popular-Rules-Collection/source-auto-handoff-v2"},
    )
    with urlopen(request, timeout=timeout) as response:
        return response.read()


def _get_json(url: str, timeout: int = 45) -> dict:
    value = json.loads(_get_bytes(url, timeout).decode("utf-8"))
    if not isinstance(value, dict):
        raise RuntimeError(f"expected JSON object: {url}")
    return value


def _source_report_ref(value: str | None = None) -> str:
    """Resolve the Source repository commit that contains the durable-seal report.

    Scheduled and ordinary push runs default to the current Source main branch.
    Manual runs may pin an exact 40-character Source commit for reproducibility.
    The report's own persistence_commit remains the separate exact ref used for
    Lifecycle, Phase-2, Release, and artifact verification.
    """
    candidate = value if value is not None else os.environ.get(SOURCE_REPORT_REF_ENV, "main")
    candidate = str(candidate or "main").strip()
    if candidate != "main" and not SHA40.fullmatch(candidate):
        raise RuntimeError(
            f"{SOURCE_REPORT_REF_ENV} must be 'main' or an exact 40-character Source commit SHA"
        )
    return candidate


def _source_report_url(source_report_ref: str | None = None) -> str:
    ref = _source_report_ref(source_report_ref)
    return f"{SOURCE_ROOT}/{ref}/{SOURCE_REPORT_PATH}"


def _validate_source_seal_report(report: dict) -> dict:
    schema = str(report.get("schema") or "")
    if schema not in {
        "popular_rules_source_durable_bridge_v2",
        "popular_rules_source_durable_bridge_v3",
    }:
        raise RuntimeError(f"unsupported Source durable report schema: {schema!r}")

    source_ref = str(report.get("persistence_commit") or "")
    verified_input = str(report.get("verified_input_commit") or "")
    if not SHA40.fullmatch(source_ref) or not SHA40.fullmatch(verified_input):
        raise RuntimeError("Source durable report must contain exact SHA40 persistence and verified input commits")

    services = report.get("services") or {}
    if not isinstance(services, dict):
        raise RuntimeError("Source durable report services must be a mapping")

    if schema == "popular_rules_source_durable_bridge_v3":
        # V3 distinguishes the full durable seal from the most recent execution batch.
        # Handoff is permitted only when both are complete and every persisted service
        # points at the same immutable persistence commit.
        for field in ("seal_completeness", "batch_completeness", "run_completeness"):
            if report.get(field) != "COMPLETE":
                raise RuntimeError(f"Source durable v3 report is not complete: {field}={report.get(field)!r}")
        if report.get("missing_from_execution") or report.get("incomplete"):
            raise RuntimeError("Source durable v3 report contains missing or incomplete services")

        persisted = {
            sid: item for sid, item in services.items()
            if isinstance(item, dict) and item.get("status") == "PERSISTED"
        }
        try:
            persisted_count = int(report.get("persisted_count"))
        except (TypeError, ValueError) as exc:
            raise RuntimeError("Source durable v3 report persisted_count must be an integer") from exc
        if persisted_count != len(persisted) or persisted_count != len(services):
            raise RuntimeError(
                "Source durable v3 persisted_count does not match the complete persisted service map"
            )
        for sid, item in persisted.items():
            if str(item.get("source_ref") or "") != source_ref:
                raise RuntimeError(f"{sid}: Source durable service source_ref does not match persistence_commit")

    missing = sorted(set(SERVICES) - set(services))
    if missing:
        raise RuntimeError(f"Source durable service set missing required services: {missing}")
    for sid in SERVICES:
        item = services[sid]
        if not isinstance(item, dict) or item.get("status") != "PERSISTED":
            raise RuntimeError(f"{sid}: Source durable status is not PERSISTED")
        for field in ("snapshot_id", "content_digest", *PROVENANCE_FIELDS, "release_path", "expected_sha256"):
            value = str(item.get(field) or "")
            if not value:
                raise RuntimeError(f"{sid}: Source durable report missing {field}")
        if str(item.get("release_identity_version")) != "2":
            raise RuntimeError(f"{sid}: release_identity_version must be 2")
    return report


def _get_source_seal(source_report_ref: str | None = None) -> dict:
    return _validate_source_seal_report(_get_json(_source_report_url(source_report_ref)))


def _get_source_lifecycle(source_ref: str) -> tuple[dict, str]:
    raw = _get_bytes(f"{SOURCE_ROOT}/{source_ref}/config/source_canary_state.yaml")
    value = yaml.safe_load(raw.decode("utf-8")) or {}
    if not isinstance(value, dict) or value.get("schema") != "popular_rules_source_lifecycle_v1":
        raise RuntimeError("Source lifecycle SSOT missing or unsupported at immutable source_ref")
    services = value.get("services") or {}
    if not isinstance(services, dict):
        raise RuntimeError("Source lifecycle services must be a mapping")
    return services, hashlib.sha256(raw).hexdigest()


def _lifecycle_eligible(record: dict) -> bool:
    return (
        isinstance(record, dict)
        and record.get("enabled") is True
        and str(record.get("state") or "") in {"production", "verified"}
    )


def _release_handoff_eligible(release: dict) -> bool:
    validation = release.get("validation")
    if not isinstance(validation, dict) or validation.get("release_state") != "CANDIDATE":
        return False
    return "handoff_eligible" not in validation or validation.get("handoff_eligible") is True


def _phase2_handoff_eligibility(
    record: dict | None, item: dict, lifecycle_state: str
) -> tuple[bool, str]:
    """Require exact Source-ref Phase-2 identity before replacing any binding."""
    if not isinstance(record, dict):
        return False, "phase2_record_missing"
    blockers = record.get("blockers")
    if record.get("verified") is not True:
        return False, "phase2_not_verified"
    if not isinstance(blockers, list) or blockers:
        return False, "phase2_blockers"
    if str(record.get("declared_state") or "") != lifecycle_state:
        return False, "phase2_declared_state_mismatch"
    if str(record.get("snapshot_id") or "") != str(item.get("snapshot_id") or ""):
        return False, "phase2_snapshot_id_mismatch"
    if str(record.get("release_digest") or "") != str(item.get("release_digest") or ""):
        return False, "phase2_release_digest_mismatch"
    activated = record.get("production_activated")
    if lifecycle_state == "production" and activated is not True:
        return False, "phase2_production_not_activated"
    if lifecycle_state == "verified" and activated is True:
        return False, "phase2_verified_state_has_production_activation"
    return True, ""


def _get_source_phase2(source_ref: str) -> dict:
    report = _get_json(
        f"{SOURCE_ROOT}/{source_ref}/reports/generated/phase2_service_completion.json"
    )
    if report.get("schema") != "phase2_service_completion_derived_v1":
        raise RuntimeError("Source Phase-2 report missing or unsupported at immutable source_ref")
    services = report.get("services")
    if not isinstance(services, dict):
        raise RuntimeError("Source Phase-2 services must be a mapping at immutable source_ref")
    return services


def _load_registry() -> dict:
    value = yaml.safe_load(REGISTRY_PATH.read_text(encoding="utf-8")) or {}
    if not isinstance(value, dict):
        raise RuntimeError("immutable registry must be a YAML mapping")
    return value


def _build_binding(source_ref: str, verified_input: str, sid: str, item: dict, lifecycle: dict, lifecycle_digest: str) -> dict:
    lifecycle_record = lifecycle.get(sid)
    if not _lifecycle_eligible(lifecycle_record):
        state = (lifecycle_record or {}).get("state", "MISSING") if isinstance(lifecycle_record, dict) else "MISSING"
        raise RuntimeError(f"{sid}: lifecycle state {state!r} is not eligible for production handoff")
    release_path = str(item["release_path"])
    if not release_path.startswith(f"releases/{sid}/"):
        raise RuntimeError(f"{sid}: unsafe release_path {release_path}")

    release = _get_json(f"{SOURCE_ROOT}/{source_ref}/{release_path}")
    if not _release_handoff_eligible(release):
        raise RuntimeError(f"{sid}: Source release is not qualified for Collection handoff")
    expected_release = {
        "service_id": sid,
        "snapshot_id": str(item["snapshot_id"]),
        "content_digest": str(item["content_digest"]),
        **{field: str(item[field]) for field in PROVENANCE_FIELDS},
    }
    for field, value in expected_release.items():
        if str(release.get(field)) != value:
            raise RuntimeError(f"{sid}: Source release {field} mismatch")

    domains = _get_bytes(
        f"{SOURCE_ROOT}/{source_ref}/generated/source/{sid}/domains.txt"
    )
    actual_sha = hashlib.sha256(domains).hexdigest()
    if actual_sha != str(item["expected_sha256"]):
        raise RuntimeError(
            f"{sid}: Source domains checksum mismatch: "
            f"expected={item['expected_sha256']} actual={actual_sha}"
        )

    return {
        "status": "active",
        "source_id": "popular-rules-source",
        "source_ref": source_ref,
        "verified_input_commit": verified_input,
        "lifecycle_ref": source_ref,
        "lifecycle_state": str(lifecycle_record["state"]),
        "lifecycle_config_sha256": lifecycle_digest,
        "artifact_path": f"generated/source/{sid}/domains.txt",
        "release_path": release_path,
        "snapshot_id": str(item["snapshot_id"]),
        "content_digest": str(item["content_digest"]),
        "evidence_digest": str(item["evidence_digest"]),
        "policy_digest": str(item["policy_digest"]),
        "generator_digest": str(item["generator_digest"]),
        "release_digest": str(item["release_digest"]),
        "release_identity_version": str(item["release_identity_version"]),
        "expected_sha256": actual_sha,
    }


def main() -> None:
    source_report_ref = _source_report_ref()
    report = _get_source_seal(source_report_ref)
    source_ref = str(report["persistence_commit"])
    verified_input = str(report["verified_input_commit"])
    lifecycle, lifecycle_digest = _get_source_lifecycle(source_ref)
    phase2_services = _get_source_phase2(source_ref)
    durable_services = set(report.get("services") or {})

    registry = _load_registry()
    bindings = registry.setdefault("bindings", {})
    if not isinstance(bindings, dict):
        raise RuntimeError("immutable registry bindings must be a mapping")

    changed_services: list[str] = []
    skipped_ineligible: dict[str, str] = {}
    skipped_phase2_ineligible: dict[str, str] = {}
    retired_services: list[str] = []
    # Bind only PERSISTED services whose lifecycle SSOT at the same immutable
    # Source commit is enabled and explicitly production/verified. Preserve all
    # existing bindings for review/canary/missing lifecycle states as Last Known Good.
    for sid, item in sorted((report.get("services") or {}).items()):
        if not isinstance(item, dict):
            continue
        if item.get("status") != "PERSISTED":
            continue
        lifecycle_record = lifecycle.get(sid)
        if not _lifecycle_eligible(lifecycle_record):
            state = lifecycle_record.get("state", "MISSING") if isinstance(lifecycle_record, dict) else "MISSING"
            skipped_ineligible[sid] = str(state)
            continue
        lifecycle_state = str(lifecycle_record.get("state") or "")
        phase2_ok, phase2_reason = _phase2_handoff_eligibility(
            phase2_services.get(sid), item, lifecycle_state
        )
        if not phase2_ok:
            # Preserve an existing binding byte-for-byte as Last Known Good.
            # A candidate without an exact Phase-2 tuple must never replace it.
            skipped_phase2_ineligible[sid] = phase2_reason
            continue
        binding = _build_binding(source_ref, verified_input, sid, item, lifecycle, lifecycle_digest)
        if bindings.get(sid) != binding:
            bindings[sid] = binding
            changed_services.append(sid)

    # Only retire active bindings that were previously durable-managed and have
    # disappeared from the current seal. Never retire lineage services.
    durable_persisted = {
        sid for sid, item in (report.get("services") or {}).items()
        if isinstance(item, dict) and item.get("status") == "PERSISTED"
    }
    for sid, binding in list(bindings.items()):
        if not isinstance(binding, dict):
            continue
        if sid in LINEAGE_SERVICES:
            continue
        # Historical bindings outside current seal stay active unless already marked durable-managed
        if binding.get("status") == "active" and binding.get("source_id") == "popular-rules-source":
            # keep active if seal still incomplete relative to historical releases
            if sid not in durable_persisted and sid in durable_services and (report.get("services") or {}).get(sid, {}).get("status") not in {None, "PERSISTED"}:
                binding = dict(binding)
                binding["status"] = "retired"
                bindings[sid] = binding
                retired_services.append(str(sid))

    if registry.get("schema") != "popular_rules_collection_immutable_source_registry_v2":
        registry["schema"] = "popular_rules_collection_immutable_source_registry_v2"
    if registry.get("version") != 2:
        registry["version"] = 2

    REGISTRY_PATH.write_text(
        yaml.safe_dump(registry, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    print(json.dumps({
        "schema": "source_auto_handoff_v2",
        "source_report_ref": source_report_ref,
        "source_ref": source_ref,
        "verified_input_commit": verified_input,
        "changed": bool(changed_services or retired_services),
        "changed_services": changed_services,
        "retired_services": retired_services,
        "skipped_ineligible": skipped_ineligible,
        "skipped_phase2_ineligible": skipped_phase2_ineligible,
        "phase2_report_ref": source_ref,
        "lifecycle_config_sha256": lifecycle_digest,
        "services": sorted(durable_persisted),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
