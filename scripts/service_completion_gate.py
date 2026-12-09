from __future__ import annotations

import json
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]


def y(path: str) -> dict:
    data = yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def main() -> int:
    failures: list[str] = []
    targets = y("config/company_targets.yaml").get("companies") or []
    matrix = y("config/service_completion_matrix.yaml")
    registry = y("config/service_registry.yaml")
    membership = y("config/service_membership.yaml")
    policy = y("config/service_domain_policy.yaml")
    services_model = y("config/service_model/services.yaml")

    if len(targets) != 200:
        failures.append(f"company target count != 200: {len(targets)}")
    ids = [str(x.get("company_id")) for x in targets]
    if len(set(ids)) != len(ids):
        failures.append("duplicate company_id")
    records = matrix.get("company_records") or []
    if len(records) != 200:
        failures.append(f"completion matrix company records != 200: {len(records)}")

    p0c = (
        "gmail", "google-calendar", "google-chat", "google-contacts", "google-docs",
        "googledrive", "google-forms", "google-groups", "google-meet", "google-sheets",
        "google-sites", "google-slides", "google-vids", "google-workspace-studio",
        "google-maps", "google-photos", "google-play", "google-news", "google-voice",
        "google-earth", "ms365-word", "ms365-excel", "ms365-powerpoint", "ms365-onenote",
        "ms365-planner", "ms365-loop", "ms365-mesh", "applepodcasts", "applebooks", "applemaps",
    )
    reg = registry.get("platforms") or {}
    for group, expected in {
        "google": p0c[:20],
        "microsoft": p0c[20:27],
        "apple": p0c[27:],
    }.items():
        actual = set((reg.get(group) or {}).get("concrete_p0c_services") or [])
        missing = [sid for sid in expected if sid not in actual]
        if missing:
            failures.append(f"{group} registry missing: {missing}")

    verified_domains = policy.get("verified_p0c") or {}
    priority_domains = policy.get("verified_priority_wave") or {}
    expected_priority = set("huawei-cloud mi-cloud jd-cloud kugou kuwo quanmin-k-ge amazonmusic audible goodreads messenger adobe-firefly adobe-stock adobe-fonts openai-api openai-platform chatgpt anthropic-claude anthropic-platform xai-grok stripe-dashboard venmo".split())
    missing_priority_domains = sorted(expected_priority - set(priority_domains))
    if missing_priority_domains:
        failures.append(f"priority wave domain policy missing: {missing_priority_domains}")
    model_services_text = str(services_model.get("services") or services_model.get("registry") or services_model)
    missing_priority_services = sorted(sid for sid in expected_priority if sid not in model_services_text)
    if missing_priority_services:
        failures.append(f"priority wave service model missing: {missing_priority_services}")

    # P1/P2 service identity closure: primary identity, Service Model and
    # aggregate membership must agree before a Source binding can be considered.
    p1p2_identity_services = (
        "huawei-iam-api", "huawei-ecs-api", "huawei-evs-api",
        "huawei-vpc-api", "huawei-ims-api", "huawei-dns-api",
        "huawei-obs-api", "mi-account",
    )
    primary_services = y("config/service_primary.yaml").get("services") or {}
    extra_config = y("config/service_primary_extra.yaml")
    extra_services = extra_config.get("services") or {}
    extra_aggregate_overrides = extra_config.get("aggregate_overrides") or {}
    declared_identity = dict(primary_services)
    declared_identity.update(extra_services)
    # Extra child-service identities are represented by aggregate_overrides,
    # not only by the top-level services mapping.
    declared_identity.update(extra_aggregate_overrides)
    missing_identity = [
        sid for sid in p1p2_identity_services
        if not isinstance(declared_identity.get(sid), dict)
        or declared_identity[sid].get("service_type") != "service"
    ]
    if missing_identity:
        failures.append(f"P1/P2 primary service identity missing or non-service: {missing_identity}")

    model_service_map = services_model.get("services") or {}
    missing_identity_model = [sid for sid in p1p2_identity_services if sid not in model_service_map]
    if missing_identity_model:
        failures.append(f"P1/P2 service model missing: {missing_identity_model}")

    service_memberships = y("config/service_model/memberships.yaml").get("aggregates") or {}
    expected_huawei_members = set(p1p2_identity_services[:7])
    actual_huawei_members = set((service_memberships.get("huawei") or {}).get("members") or [])
    missing_huawei_members = sorted(expected_huawei_members - actual_huawei_members)
    if missing_huawei_members:
        failures.append(f"Huawei aggregate membership missing: {missing_huawei_members}")
    actual_xiaomi_members = set((service_memberships.get("xiaomi") or {}).get("members") or [])
    if "mi-account" not in actual_xiaomi_members:
        failures.append("Xiaomi aggregate membership missing: mi-account")
    for sid in p0c:
        if sid not in verified_domains:
            failures.append(f"missing P0-C domain policy: {sid}")

    lineage = ["qqmail", "qqmusic", "taobao", "tencentcloud", "tmall"]
    if membership.get("principle") != "canonical_service_once_multiple_views":
        failures.append("membership model is not canonical-service-once")

    report = {
        "schema": "collection_service_completion_gate_v1",
        "pass": not failures,
        "company_count": len(targets),
        "completion_matrix_count": len(records),
        "p0c_verified_policy_count": len(verified_domains),
        "priority_wave_policy_count": len(priority_domains),
        "lineage_lock": lineage,
        "failures": failures,
    }
    out = ROOT / "reports"
    out.mkdir(exist_ok=True)
    (out / "service-completion-gate.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
