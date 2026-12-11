from pathlib import Path

from src.engine.audit.matcher import rule_matches
from scripts.phase_j_p0_service_evidence import canonical_service_rules

ROOT = Path(__file__).resolve().parents[2]
POLICY = ROOT / "config" / "service_domain_policy.yaml"


def test_p0_audit_separates_shared_roots_from_aws_exclusive_membership():
    source = (
        "+.amazonaws.com\n"
        "+.awsglobalaccelerator.com\n"
        "+.cloudfront.net\n"
        "+.sts.amazonaws.com\n"
        "+.ec2.amazonaws.com\n"
        "+.aws.amazon.com\n"
    )
    rules, audit = canonical_service_rules("aws", source, POLICY)

    assert audit["input_count"] == 6
    assert audit["shared_namespace_rule_count"] == 3
    assert audit["ownership_excluded_rule_count"] == 3
    assert {rule["value"] for rule in rules} == {
        "sts.amazonaws.com", "ec2.amazonaws.com", "aws.amazon.com",
    }
    assert audit["policy_path"] == "config/service_domain_policy.yaml"
    assert {item["namespace"] for item in audit["shared_namespace_rules"]} == {
        "amazonaws.com", "awsglobalaccelerator.com", "cloudfront.net",
    }


def test_p0_aws_exclusive_rules_do_not_capture_any_shared_tenant_probe():
    aws_source = (
        "+.amazonaws.com\n"
        "+.awsglobalaccelerator.com\n"
        "+.cloudfront.net\n"
        "+.sts.amazonaws.com\n"
        "+.ec2.amazonaws.com\n"
        "+.aws.amazon.com\n"
    )
    aws_rules, audit = canonical_service_rules("aws", aws_source, POLICY)
    assert audit["ownership_excluded_rule_count"] == 3

    tenant_probes = [
        "acd89244c803f7181.awsglobalaccelerator.com",
        "afa7f374f51cc8991.awsglobalaccelerator.com",
        "d33wubrfki0l68.cloudfront.net",
        "affinity-beta.s3.amazonaws.com",
        "affinity-lessons.s3.amazonaws.com",
        "impala-media-production.s3.amazonaws.com",
        "d1unuk07s6td74.cloudfront.net",
    ]
    for host in tenant_probes:
        assert not any(rule_matches(rule, host) for rule in aws_rules), host


def test_p0_tenant_probes_remain_in_their_own_exclusive_service_memberships():
    tenant_sources = {
        "netlify": "d33wubrfki0l68.cloudfront.net\n",
        "canva": "affinity-beta.s3.amazonaws.com\n",
        "snapchat": "impala-media-production.s3.amazonaws.com\n",
        "roblox": "d1unuk07s6td74.cloudfront.net\n",
    }
    probes = {
        "netlify": "d33wubrfki0l68.cloudfront.net",
        "canva": "affinity-beta.s3.amazonaws.com",
        "snapchat": "impala-media-production.s3.amazonaws.com",
        "roblox": "d1unuk07s6td74.cloudfront.net",
    }
    for service, source in tenant_sources.items():
        rules, audit = canonical_service_rules(service, source, POLICY)
        assert audit["shared_namespace_rule_count"] == 0
        assert audit["ownership_excluded_rule_count"] == 0
        assert any(rule_matches(rule, probes[service]) for rule in rules)
