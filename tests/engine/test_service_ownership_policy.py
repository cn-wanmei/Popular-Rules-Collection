import json
from pathlib import Path

import yaml

from src.engine.audit.matcher import rule_matches
from src.engine.ingest.source_ingest import ingest_snapshot
from src.engine.service_semantics.ownership import apply_service_domain_policy

ROOT = Path(__file__).resolve().parents[2]
POLICY = ROOT / "config" / "service_domain_policy.yaml"


def test_aws_shared_namespaces_are_excluded_only_from_aws_suffix_membership():
    records = [
        {"service": "aws", "type": "domain_suffix", "value": "amazonaws.com"},
        {"service": "aws", "type": "domain_suffix", "value": "s3.amazonaws.com"},
        {"service": "aws", "type": "domain_suffix", "value": "awsglobalaccelerator.com"},
        {"service": "aws", "type": "domain_suffix", "value": "cloudfront.net"},
        {"service": "aws", "type": "domain_suffix", "value": "aws.amazon.com"},
        {"service": "aws", "type": "domain", "value": "tenant.cloudfront.net"},
        {"service": "netlify", "type": "domain_suffix", "value": "d33wubrfki0l68.cloudfront.net"},
        {"service": "canva", "type": "domain_suffix", "value": "affinity-beta.s3.amazonaws.com"},
    ]

    retained, audit = apply_service_domain_policy(records, policy_path=POLICY)

    excluded_values = {item["value"] for item in audit["excluded"]}
    assert excluded_values == {
        "amazonaws.com",
        "s3.amazonaws.com",
        "awsglobalaccelerator.com",
        "cloudfront.net",
    }
    assert audit["input_count"] == 8
    assert audit["retained_count"] == 4
    assert audit["excluded_count"] == 4
    assert len(audit["policy_sha256"]) == 64

    retained_aws = [row for row in retained if row["service"] == "aws"]
    assert {row["value"] for row in retained_aws} == {
        "aws.amazon.com",
        "tenant.cloudfront.net",
    }
    # The tenant's service membership remains authoritative; only AWS's broad
    # suffix claim is removed.
    netlify_rule = next(row for row in retained if row["service"] == "netlify")
    canva_rule = next(row for row in retained if row["service"] == "canva")
    assert rule_matches(netlify_rule, "d33wubrfki0l68.cloudfront.net")
    assert rule_matches(canva_rule, "affinity-beta.s3.amazonaws.com")
    assert not any(
        rule_matches(row, "d33wubrfki0l68.cloudfront.net")
        for row in retained_aws
        if row["type"].casefold().replace("_", "-") in {"domain-suffix", "host-suffix"}
    )


def test_policy_does_not_filter_exact_host_rules_or_unrelated_suffixes():
    records = [
        {"service": "aws", "type": "domain", "value": "api.s3.amazonaws.com"},
        {"service": "aws", "type": "domain_suffix", "value": "console.aws.amazon.com"},
        {"service": "aws", "type": "domain_suffix", "value": "example.net"},
    ]
    retained, audit = apply_service_domain_policy(records, policy_path=POLICY)

    assert retained == records
    assert audit["excluded_count"] == 0


def test_v3_source_ingest_applies_policy_and_persists_filter_evidence(tmp_path: Path):
    snapshot = tmp_path / "snapshot"
    sources = snapshot / "sources"
    sources.mkdir(parents=True)
    (snapshot / "manifest.json").write_text(
        json.dumps({"snapshot_id": "synthetic-ownership-test"}),
        encoding="utf-8",
    )
    (sources / "aws.yaml").write_text(
        yaml.safe_dump({
            "id": "aws",
            "rules": [
                {"type": "domain_suffix", "value": "amazonaws.com"},
                {"type": "domain_suffix", "value": "awsglobalaccelerator.com"},
                {"type": "domain_suffix", "value": "cloudfront.net"},
                {"type": "domain_suffix", "value": "aws.amazon.com"},
            ],
        }),
        encoding="utf-8",
    )
    (sources / "netlify.yaml").write_text(
        yaml.safe_dump({
            "id": "netlify",
            "rules": [
                {"type": "domain_suffix", "value": "d33wubrfki0l68.cloudfront.net"},
            ],
        }),
        encoding="utf-8",
    )

    result = ingest_snapshot(snapshot)

    aws_values = {
        row["value"] for row in result["records"] if row["service"] == "aws"
    }
    netlify_values = {
        row["value"] for row in result["records"] if row["service"] == "netlify"
    }
    assert aws_values == {"aws.amazon.com"}
    assert netlify_values == {"d33wubrfki0l68.cloudfront.net"}
    assert result["service_ownership_policy"]["excluded_count"] == 3
    assert result["stats"]["service_ownership_excluded_records"] == 3
