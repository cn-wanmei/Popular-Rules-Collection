"""Evidence-backed shared namespace ownership annotations for V3 and P0.

Shared tenant namespaces remain in the routing rule set. P0 exclusive-ownership
audits may omit the annotated root rule from the owning service's exclusive
membership, while retaining a complete audit record of that shared rule.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any, Iterable, Mapping

import yaml

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_POLICY_PATH = ROOT / "config" / "service_domain_policy.yaml"
_SUFFIX_RULE_TYPES = {"domain-suffix", "host-suffix"}
_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def _normalize_suffix(value: Any) -> str:
    suffix = str(value or "").strip().lower().strip(".")
    labels = suffix.split(".")
    if len(labels) < 2 or any(not _LABEL_RE.fullmatch(label) for label in labels):
        raise ValueError(f"invalid shared namespace suffix: {value!r}")
    return suffix


def _load_policy(path: Path) -> tuple[dict[str, Any], dict[str, list[dict[str, Any]]], str]:
    path = Path(path)
    raw = path.read_bytes()
    document = yaml.safe_load(raw.decode("utf-8")) or {}
    if not isinstance(document, dict) or document.get("schema") != "service_domain_policy_v1":
        raise ValueError(f"unsupported service domain policy: {path}")

    classifications = {
        str(value).strip()
        for value in document.get("classification") or []
        if str(value).strip()
    }
    service_config = document.get("service_ownership") or {}
    if not isinstance(service_config, dict):
        raise ValueError("service_ownership must be a mapping")

    compiled: dict[str, list[dict[str, Any]]] = {}
    for service, config in service_config.items():
        service_id = str(service).strip().casefold()
        if not service_id or not isinstance(config, dict):
            raise ValueError(f"invalid service ownership policy entry: {service!r}")
        entries = config.get("shared_suffixes") or []
        if not isinstance(entries, list):
            raise ValueError(f"shared_suffixes must be a list for {service_id}")
        normalized: list[dict[str, Any]] = []
        seen: set[str] = set()
        for entry in entries:
            if not isinstance(entry, dict):
                raise ValueError(f"invalid shared suffix entry for {service_id}: {entry!r}")
            suffix = _normalize_suffix(entry.get("suffix"))
            classification = str(entry.get("classification") or "").strip()
            reason = str(entry.get("reason") or "").strip()
            evidence = entry.get("evidence")
            if suffix in seen:
                raise ValueError(f"duplicate shared suffix for {service_id}: {suffix}")
            if classification not in classifications:
                raise ValueError(f"unknown classification {classification!r} for {service_id}:{suffix}")
            if not reason or not isinstance(evidence, dict) or not evidence.get("run_id"):
                raise ValueError(f"shared suffix requires reason and run evidence: {service_id}:{suffix}")
            seen.add(suffix)
            normalized.append({
                "suffix": suffix,
                "classification": classification,
                "reason": reason,
                "evidence": evidence,
            })
        compiled[service_id] = normalized

    return document, compiled, hashlib.sha256(raw).hexdigest()


def apply_service_domain_policy(
    records: Iterable[Mapping[str, Any]],
    *,
    policy_path: Path | str = DEFAULT_POLICY_PATH,
    ownership_only: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Annotate shared namespace roots; optionally separate them from exclusivity.

    Matching is exact against the configured suffix root. A more-specific rule
    like sts.amazonaws.com is deliberately retained as an AWS service endpoint.
    With ownership_only=False (V3 routing), shared rules remain available.
    With ownership_only=True (P0 ownership audit), they are reported separately.
    """
    path = Path(policy_path)
    _document, policy, policy_sha256 = _load_policy(path)
    included: list[dict[str, Any]] = []
    shared_rules: list[dict[str, Any]] = []
    input_count = 0
    ownership_excluded = 0

    for raw_record in records:
        if not isinstance(raw_record, Mapping):
            raise TypeError(f"service rule record must be a mapping: {raw_record!r}")
        input_count += 1
        record = dict(raw_record)
        service_id = str(record.get("service") or record.get("service_id") or "").strip().casefold()
        rule_type = str(record.get("type") or "").strip().casefold().replace("_", "-")
        value = str(record.get("value") or "").strip().lower().strip(".")
        matched_policy = None

        if service_id and rule_type in _SUFFIX_RULE_TYPES and value:
            for entry in policy.get(service_id, []):
                if value == entry["suffix"]:
                    matched_policy = entry
                    break

        if matched_policy is not None:
            ownership = {
                "scope": "shared_infrastructure",
                "exclusive": False,
                "namespace": matched_policy["suffix"],
                "classification": matched_policy["classification"],
                "reason": matched_policy["reason"],
                "evidence": matched_policy["evidence"],
            }
            provenance = dict(record.get("provenance") or {})
            provenance["ownership"] = ownership
            record["provenance"] = provenance
            shared_rules.append({
                "service": service_id,
                "type": str(record.get("type") or ""),
                "value": str(record.get("value") or ""),
                **ownership,
            })
            if ownership_only:
                ownership_excluded += 1
                continue

        included.append(record)

    try:
        label = path.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        label = str(path)

    return included, {
        "schema": "service_ownership_policy_application_v2",
        "policy_path": label,
        "policy_sha256": policy_sha256,
        "ownership_only": ownership_only,
        "input_count": input_count,
        "retained_count": len(included),
        "shared_namespace_rule_count": len(shared_rules),
        "ownership_excluded_rule_count": ownership_excluded,
        "shared_namespace_rules": shared_rules,
    }
