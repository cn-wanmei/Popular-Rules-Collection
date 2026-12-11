import json
from pathlib import Path

import yaml

from src.engine.audit.matcher import rule_matches
from src.engine.canonical.store import build_canonical, load_rules
from src.engine.ingest.source_ingest import ingest_snapshot
from src.engine.service_semantics.ownership import apply_service_domain_policy

ROOT = Path(__file__).resolve().parents[2]
POLICY = ROOT / "config" / "service_domain_policy.yaml"


def test_shared_root_rules_are_retained_for_routing_but_not_exclusive_ownership():
    records = [
        {"service": "aws", "type": "domain_suffix", "value": "amazonaws.com"},
        {"service": "aws", "type": "domain_suffix", "value": "awsglobalaccelerator.com"},
        {"service": "aws", "type": "domain_suffix", "value": "cloudfront.net"},
        {"service": "aws", "type": "domain_suffix", "value": "sts.amazonaws.com"},
        {"service": "aws", "type": "domain_suffix", "value": "ec2.amazonaws.com"},
        {"service": "aws", "type": "domain_suffix", "value": "aws.amazon.com"},
        {"service": "aws", "type": "domain_suffix", "value": "amazonaws.com.cn"},
        {"service": "netlify", "type": "domain_suffix", "value": "d33wubrfki0l68.cloudfront.net"},
        {"service": "canva", "type": "domain_suffix", "value": "affinity-beta.s3.amazonaws.com"},
    ]

    routed, route_audit = apply_service_domain_policy(records, policy_path=POLICY)
    assert {row["value"] for row in routed} == {row["value"] for row in records}
    assert route_audit["input_count"] == 9
    assert route_audit["retained_count"] == 9
    assert route_audit["shared_namespace_rule_count"] == 3
    assert route_audit["ownership_excluded_rule_count"] == 0

    shared = {(item["service"], item["value"], item["exclusive"]) for item in route_audit["shared_namespace_rules"]}
    assert shared == {
        ("aws", "amazonaws.com", False),
        ("aws", "awsglobalaccelerator.com", False),
        ("aws", "cloudfront.net", False),
    }
    for row in routed:
        if row["value"] in {"amazonaws.com", "awsglobalaccelerator.com", "cloudfront.net"}:
            assert row["provenance"]["ownership"]["exclusive"] is False

    exclusive, ownership_audit = apply_service_domain_policy(
        routed, policy_path=POLICY, ownership_only=True
    )
    exclusive_aws_values = {row["value"] for row in exclusive if row["service"] == "aws"}
    assert exclusive_aws_values == {
        "sts.amazonaws.com", "ec2.amazonaws.com", "aws.amazon.com", "amazonaws.com.cn",
    }
    assert ownership_audit["ownership_excluded_rule_count"] == 3
    assert ownership_audit["shared_namespace_rule_count"] == 3

    broad_rule = next(row for row in routed if row["service"] == "aws" and row["value"] == "amazonaws.com")
    assert rule_matches(broad_rule, "affinity-beta.s3.amazonaws.com")
    assert not any(
        rule_matches(row, "affinity-beta.s3.amazonaws.com")
        for row in exclusive if row["service"] == "aws"
    )
    assert any(rule_matches(row, "sts.amazonaws.com") for row in exclusive if row["service"] == "aws")


def test_shared_ownership_is_preserved_in_canonical_rule_provenance(tmp_path: Path):
    records = [{
        "service": "aws",
        "type": "domain_suffix",
        "value": "amazonaws.com",
        "category": "other",
        "provenance": {"ownership": {
            "scope": "shared_infrastructure", "exclusive": False,
            "namespace": "amazonaws.com", "classification": "generic-cloud",
            "reason": "multi-tenant namespace",
            "evidence": {"run_id": "synthetic-test"},
        }},
    }]
    out_dir = tmp_path / "canonical"
    build_canonical({"records": records, "snapshot_id": "ownership-test"}, out_dir)
    shared = next(iter(load_rules(out_dir).values()))
    assert shared["provenance"]["ownership"]["exclusive"] is False
    assert shared["provenance"]["ownership"]["scope"] == "shared_infrastructure"


def test_v3_source_ingest_preserves_shared_suffix_rules_and_audits_them(tmp_path: Path):
    snapshot = tmp_path / "snapshot"
    sources = snapshot / "sources"
    sources.mkdir(parents=True)
    (snapshot / "manifest.json").write_text(
        json.dumps({"snapshot_id": "synthetic-ownership-test"}), encoding="utf-8"
    )
    (sources / "aws.yaml").write_text(
        yaml.safe_dump({"id": "aws", "rules": [
            {"type": "domain_suffix", "value": "amazonaws.com"},
            {"type": "domain_suffix", "value": "awsglobalaccelerator.com"},
            {"type": "domain_suffix", "value": "cloudfront.net"},
            {"type": "domain_suffix", "value": "sts.amazonaws.com"},
        ]}), encoding="utf-8"
    )
    result = ingest_snapshot(snapshot)
    aws_records = [row for row in result["records"] if row["service"] == "aws"]
    assert {row["value"] for row in aws_records} == {
        "amazonaws.com", "awsglobalaccelerator.com", "cloudfront.net", "sts.amazonaws.com"
    }
    assert result["service_ownership_policy"]["shared_namespace_rule_count"] == 3
    shared_record = next(row for row in aws_records if row["value"] == "amazonaws.com")
    assert shared_record["provenance"]["ownership"]["exclusive"] is False
    assert result["stats"]["shared_namespace_rule_count"] == 3
