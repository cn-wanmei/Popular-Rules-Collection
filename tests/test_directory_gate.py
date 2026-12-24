from pathlib import Path
import json

import yaml

from scripts.directory_gate import validate_policy


def test_directory_policy_passes_bootstrap_tree() -> None:
    root = Path(__file__).resolve().parents[1]
    report = validate_policy(root)
    assert report["pass"], report["errors"]
    assert "alibaba" in report["china_excluded_independent_providers"]
    assert "tencent" in report["china_excluded_independent_providers"]
    assert "baidu" in report["china_excluded_independent_providers"]


def test_x_twitter_identity_is_declared_under_xai() -> None:
    root = Path(__file__).resolve().parents[1]
    hierarchy = yaml.safe_load((root / "config/ruleset_hierarchy.yaml").read_text(encoding="utf-8"))
    memberships = yaml.safe_load((root / "config/service_model/memberships.yaml").read_text(encoding="utf-8"))
    services = yaml.safe_load((root / "config/service_model/services.yaml").read_text(encoding="utf-8"))
    primary_extra = yaml.safe_load((root / "config/service_primary_extra.yaml").read_text(encoding="utf-8"))
    identity = json.loads((root / "config/service_identity/canonical_services.json").read_text(encoding="utf-8"))

    assert "twitter" in hierarchy["providers"]["xai"]["services"]
    assert "twitter" not in hierarchy["providers"]
    assert "twitter" in memberships["aggregates"]["xai"]["members"]
    assert services["services"]["twitter"]["provider"] == "xai"
    assert primary_extra["services"]["twitter"]["display_name"] == "X"
    assert primary_extra["services"]["twitter"]["parent"] == "xai"
    assert primary_extra["services"]["xai"]["children"][-1] == "twitter"

    twitter = identity["services"]["twitter"]
    assert twitter["display_name"] == "X"
    assert twitter["provider"] == "xai"
    assert twitter["rule_projection"]["aggregate_parent_id"] == "xai"
    assert twitter["rule_projection"]["aggregation_membership_status"] == "declared_parent"
