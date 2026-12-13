from __future__ import annotations

import pytest

from scripts.source_auto_handoff import (
    LINEAGE_SERVICES,
    _validate_source_seal_report,
    _lifecycle_eligible,
    _source_report_ref,
    _source_report_url,
)


SOURCE_REF = "a" * 40
VERIFIED_INPUT = "b" * 40


def _service_record(service_id: str, *, schema: str) -> dict:
    item = {
        "status": "PERSISTED",
        "snapshot_id": f"snap-{service_id}-test",
        "content_digest": "c" * 64,
        "evidence_digest": "d" * 64,
        "policy_digest": "e" * 64,
        "generator_digest": "f" * 64,
        "release_digest": "0" * 64,
        "release_identity_version": "2",
        "release_path": f"releases/{service_id}/snap-{service_id}-test/release.json",
        "expected_sha256": "1" * 64,
    }
    if schema == "popular_rules_source_durable_bridge_v3":
        item["source_ref"] = SOURCE_REF
    return item


def _report(schema: str = "popular_rules_source_durable_bridge_v3") -> dict:
    services = {
        service_id: _service_record(service_id, schema=schema)
        for service_id in LINEAGE_SERVICES
    }
    report = {
        "schema": schema,
        "persistence_commit": SOURCE_REF,
        "verified_input_commit": VERIFIED_INPUT,
        "services": services,
    }
    if schema == "popular_rules_source_durable_bridge_v3":
        report.update({
            "seal_completeness": "COMPLETE",
            "batch_completeness": "COMPLETE",
            "run_completeness": "COMPLETE",
            "persisted_count": len(services),
            "missing_from_execution": [],
            "incomplete": [],
        })
    return report



def test_source_report_ref_defaults_to_main(monkeypatch) -> None:
    monkeypatch.delenv("SOURCE_AUTO_HANDOFF_REPORT_REF", raising=False)
    assert _source_report_ref() == "main"
    assert _source_report_url() == (
        "https://raw.githubusercontent.com/cn-wanmei/Popular-Rules-Source/"
        "main/reports/durable-bridge/latest.json"
    )


def test_source_report_ref_accepts_exact_commit_sha() -> None:
    assert _source_report_ref(SOURCE_REF) == SOURCE_REF
    assert _source_report_url(SOURCE_REF).endswith(
        f"/{SOURCE_REF}/reports/durable-bridge/latest.json"
    )


@pytest.mark.parametrize("invalid_ref", ["develop", "refs/heads/main", "a" * 39, "g" * 40, "../main"])
def test_source_report_ref_rejects_non_immutable_refs(invalid_ref: str) -> None:
    with pytest.raises(RuntimeError, match="exact 40-character Source commit SHA"):
        _source_report_ref(invalid_ref)


def test_get_source_seal_uses_the_selected_report_commit(monkeypatch) -> None:
    import scripts.source_auto_handoff as handoff

    seen = {}
    monkeypatch.setattr(handoff, "_get_json", lambda url: (seen.update(url=url), _report())[1])
    assert handoff._get_source_seal(SOURCE_REF)["persistence_commit"] == SOURCE_REF
    assert seen["url"] == _source_report_url(SOURCE_REF)


def test_source_handoff_accepts_complete_durable_bridge_v2() -> None:
    report = _report("popular_rules_source_durable_bridge_v2")
    assert _validate_source_seal_report(report) is report


def test_source_handoff_accepts_complete_durable_bridge_v3() -> None:
    report = _report()
    assert _validate_source_seal_report(report) is report


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("seal_completeness", "PARTIAL"),
        ("batch_completeness", "PARTIAL"),
        ("run_completeness", "PARTIAL"),
    ],
)
def test_source_handoff_rejects_incomplete_v3_report(field: str, value: str) -> None:
    report = _report()
    report[field] = value
    with pytest.raises(RuntimeError, match="not complete"):
        _validate_source_seal_report(report)


def test_source_handoff_rejects_missing_v3_execution_services() -> None:
    report = _report()
    report["missing_from_execution"] = ["new-service"]
    with pytest.raises(RuntimeError, match="missing or incomplete"):
        _validate_source_seal_report(report)


def test_source_handoff_rejects_v3_persisted_count_drift() -> None:
    report = _report()
    report["persisted_count"] -= 1
    with pytest.raises(RuntimeError, match="persisted_count"):
        _validate_source_seal_report(report)


def test_source_handoff_rejects_service_source_ref_drift() -> None:
    report = _report()
    report["services"]["qqmail"]["source_ref"] = "9" * 40
    with pytest.raises(RuntimeError, match="source_ref"):
        _validate_source_seal_report(report)


def test_source_handoff_rejects_unknown_report_schema() -> None:
    report = _report()
    report["schema"] = "popular_rules_source_durable_bridge_v4"
    with pytest.raises(RuntimeError, match="unsupported Source durable report schema"):
        _validate_source_seal_report(report)


def test_handoff_workflow_propagates_python_pipeline_failures() -> None:
    from pathlib import Path

    import yaml

    root = Path(__file__).resolve().parents[1]
    workflow = yaml.safe_load(
        (root / ".github" / "workflows" / "source-auto-handoff.yml").read_text(encoding="utf-8")
    )
    triggers = workflow.get("on", workflow.get(True, {}))
    push = triggers.get("push", {})
    assert push.get("branches") == ["main"]
    assert {
        "scripts/source_auto_handoff.py",
        ".github/workflows/source-auto-handoff.yml",
        "sources/registry.yaml",
        "sources/immutable_registry.yaml",
    } <= set(push.get("paths", []))

    assert triggers.get("schedule", []) == [{"cron": "7,22,37,52 * * * *"}]
    dispatch = triggers.get("workflow_dispatch", {})
    assert dispatch["inputs"]["source_report_ref"]["default"] == "main"
    assert dispatch["inputs"]["source_report_ref"]["required"] is False
    assert dispatch["inputs"]["source_report_ref"]["type"] == "string"
    concurrency = workflow["concurrency"]
    assert concurrency["group"] == "source-auto-handoff-main"
    assert concurrency["cancel-in-progress"] is False

    jobs = workflow["jobs"]
    steps = jobs["handoff"]["steps"]
    checkout = next(item for item in steps if str(item.get("uses", "")).startswith("actions/checkout@"))
    checkout_with = checkout.get("with", {})
    assert checkout_with.get("fetch-depth") == 1
    assert {"config", "scripts", "sources", "src"} <= set(str(checkout_with.get("sparse-checkout", "")).split())

    step = next(item for item in steps if item.get("name") == "Materialize and verify current Source durable seal")
    assert step.get("shell") == "bash"
    assert "set -euo pipefail" in step.get("run", "")


def test_post_handoff_binding_sync_uses_shallow_sparse_checkout() -> None:
    from pathlib import Path

    import yaml

    root = Path(__file__).resolve().parents[1]
    workflow = yaml.safe_load(
        (root / ".github" / "workflows" / "post-handoff-binding-sync.yml").read_text(encoding="utf-8")
    )
    steps = workflow["jobs"]["sync"]["steps"]
    checkout = next(item for item in steps if str(item.get("uses", "")).startswith("actions/checkout@"))
    checkout_with = checkout.get("with", {})
    assert checkout_with.get("fetch-depth") == 1
    assert {"config", "scripts", "sources"} <= set(str(checkout_with.get("sparse-checkout", "")).split())



def test_phase2_handoff_requires_exact_snapshot_and_release_tuple() -> None:
    from scripts.source_auto_handoff import _phase2_handoff_eligibility

    item = {"snapshot_id": "snap-service-exact", "release_digest": "a" * 64}
    record = {
        "verified": True, "blockers": [], "declared_state": "production",
        "snapshot_id": "snap-service-exact", "release_digest": "a" * 64,
        "production_activated": True,
    }
    assert _phase2_handoff_eligibility(record, item, "production") == (True, "")


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("verified", False, "phase2_not_verified"),
        ("blockers", ["release_state:REVIEW"], "phase2_blockers"),
        ("declared_state", "review", "phase2_declared_state_mismatch"),
        ("snapshot_id", "snap-newer-candidate", "phase2_snapshot_id_mismatch"),
        ("release_digest", "b" * 64, "phase2_release_digest_mismatch"),
        ("production_activated", False, "phase2_production_not_activated"),
    ],
)
def test_phase2_handoff_skips_mismatched_candidate_tuple(field, value, reason) -> None:
    from scripts.source_auto_handoff import _phase2_handoff_eligibility

    item = {"snapshot_id": "snap-service-exact", "release_digest": "a" * 64}
    record = {
        "verified": True, "blockers": [], "declared_state": "production",
        "snapshot_id": "snap-service-exact", "release_digest": "a" * 64,
        "production_activated": True,
    }
    record[field] = value
    ok, why = _phase2_handoff_eligibility(record, item, "production")
    assert not ok
    assert why == reason


def test_phase2_handoff_skips_missing_record() -> None:
    from scripts.source_auto_handoff import _phase2_handoff_eligibility

    ok, reason = _phase2_handoff_eligibility(
        None, {"snapshot_id": "snap-service-exact", "release_digest": "a" * 64}, "verified"
    )
    assert not ok
    assert reason == "phase2_record_missing"


@pytest.mark.parametrize(("state", "activated"), [("verified", False), ("production", True)])
def test_phase2_handoff_accepts_correct_activation_semantics(state, activated) -> None:
    from scripts.source_auto_handoff import _phase2_handoff_eligibility

    item = {"snapshot_id": "snap-service-exact", "release_digest": "a" * 64}
    record = {
        "verified": True, "blockers": [], "declared_state": state,
        "snapshot_id": "snap-service-exact", "release_digest": "a" * 64,
        "production_activated": activated,
    }
    assert _phase2_handoff_eligibility(record, item, state) == (True, "")


def test_lifecycle_handoff_allows_only_enabled_verified_or_production() -> None:
    assert _lifecycle_eligible({"state": "production", "enabled": True})
    assert _lifecycle_eligible({"state": "verified", "enabled": True})
    assert not _lifecycle_eligible({"state": "canary", "enabled": True})
    assert not _lifecycle_eligible({"state": "review", "enabled": True})
    assert not _lifecycle_eligible({"state": "production", "enabled": False})
    assert not _lifecycle_eligible({})



def test_release_handoff_qualification_is_candidate_only():
    from scripts.source_auto_handoff import _release_handoff_eligible

    assert _release_handoff_eligible({"validation": {"release_state": "CANDIDATE"}})
    assert _release_handoff_eligible({"validation": {"release_state": "CANDIDATE", "handoff_eligible": True}})
    assert not _release_handoff_eligible({"validation": {"release_state": "REVIEW"}})
    assert not _release_handoff_eligible({"validation": {"release_state": "CANDIDATE", "handoff_eligible": False}})
    assert not _release_handoff_eligible({})
