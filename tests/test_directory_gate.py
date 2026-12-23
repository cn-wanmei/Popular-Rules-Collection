from pathlib import Path

import yaml

from scripts.directory_gate import validate_policy


def test_directory_policy_passes_bootstrap_tree() -> None:
    root = Path(__file__).resolve().parents[1]
    report = validate_policy(root)
    assert report["pass"], report["errors"]
    assert "alibaba" in report["china_excluded_independent_providers"]
    assert "tencent" in report["china_excluded_independent_providers"]
    assert "baidu" in report["china_excluded_independent_providers"]


def test_x_twitter_is_materialized_under_xai_without_legacy_aggregate() -> None:
    root = Path(__file__).resolve().parents[1]
    twitter_path = root / "rule" / "xai" / "twitter" / "twitter.yaml"
    xai_path = root / "rule" / "xai" / "xai" / "xai.yaml"
    legacy_aggregate = root / "rule" / "twitter" / "twitter_aggregate" / "twitter_aggregate.yaml"

    twitter = yaml.safe_load(twitter_path.read_text(encoding="utf-8"))
    xai = yaml.safe_load(xai_path.read_text(encoding="utf-8"))

    assert twitter["entity"] == "service"
    assert twitter["id"] == "twitter"
    assert twitter["display_name"] == "X"
    assert twitter["provider"] == "xai"
    assert twitter["stats"]["total"] == len(twitter["rules"])

    assert xai["entity"] == "provider_aggregate"
    assert xai["id"] == "xai"
    assert xai["provider"] == "xai"
    assert xai["stats"]["total"] == len(xai["rules"])
    twitter_rule_ids = {rule["id"] for rule in twitter["rules"]}
    xai_rule_ids = {rule["id"] for rule in xai["rules"]}
    assert twitter_rule_ids <= xai_rule_ids

    assert not legacy_aggregate.exists()
