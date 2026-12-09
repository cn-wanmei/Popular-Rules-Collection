from __future__ import annotations

import pytest

from scripts import collect
from src.engine.collection.source_binding_policy import source_binding_runtime_eligibility


SOURCE_REF = "a" * 40
OTHER_SOURCE_REF = "b" * 40
LIFECYCLE_DIGEST = "c" * 64


def binding(
    state: str | None = None,
    *,
    source_ref: str = SOURCE_REF,
    lifecycle_ref: str | None = None,
    status: str = "active",
) -> dict:
    value = {
        "status": status,
        "source_ref": source_ref,
        "snapshot_id": "snap-service-test",
        "release_digest": "d" * 64,
    }
    if state is not None:
        value.update(
            {
                "lifecycle_ref": lifecycle_ref or source_ref,
                "lifecycle_state": state,
                "lifecycle_config_sha256": LIFECYCLE_DIGEST,
            }
        )
    return value


@pytest.mark.parametrize("state", ["verified", "production"])
def test_runtime_eligibility_accepts_exact_attested_states(state: str) -> None:
    assert source_binding_runtime_eligibility(binding(state), "sample") == (
        True,
        "eligible",
    )


@pytest.mark.parametrize("state", ["review", "canary"])
def test_runtime_eligibility_rejects_review_and_canary(state: str) -> None:
    assert source_binding_runtime_eligibility(binding(state), "sample") == (
        False,
        "lifecycle_not_eligible",
    )


def test_runtime_eligibility_rejects_legacy_lkg_without_lifecycle_attestation() -> None:
    assert source_binding_runtime_eligibility(binding(), "sample") == (
        False,
        "legacy_lkg_unattested",
    )


def test_runtime_eligibility_rejects_partial_lifecycle_attestation() -> None:
    value = binding()
    value["lifecycle_ref"] = SOURCE_REF

    assert source_binding_runtime_eligibility(value, "sample") == (
        False,
        "incomplete_lifecycle_attestation",
    )


def test_runtime_eligibility_requires_lifecycle_ref_to_match_source_ref() -> None:
    assert source_binding_runtime_eligibility(
        binding("verified", lifecycle_ref=OTHER_SOURCE_REF),
        "sample",
    ) == (False, "lifecycle_ref_mismatch")


def test_runtime_eligibility_rejects_non_active_bindings() -> None:
    assert source_binding_runtime_eligibility(
        binding("verified", status="pending"),
        "sample",
    ) == (False, "binding_not_active")


def test_exact_phase2_lkg_tuple_is_preserved_but_not_runtime_eligible() -> None:
    source_ref = "4452ae321d306efef7cd45e67310adbd749195f9"
    legacy_lkg = {
        "status": "active",
        "source_ref": source_ref,
        "lifecycle_ref": source_ref,
        "lifecycle_state": "production",
        "lifecycle_config_sha256": LIFECYCLE_DIGEST,
        "snapshot_id": "snap-1688-222302f3a20ecb7c08c72ed0",
        "release_digest": (
            "222302f3a20ecb7c08c72ed09a2942e0ae41aa83c1a0086b47ddd9c0679ac776"
        ),
    }

    assert source_binding_runtime_eligibility(legacy_lkg, "1688") == (
        False,
        "phase2_lkg_exception",
    )


def _rule(service: str) -> dict[str, str]:
    return {
        "path": f"generated/source/{service}/domains.txt",
        "name": service,
        "service": service,
        "enabled": True,
    }


def test_collection_runtime_acquires_only_verified_or_production_bindings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry = {
        "bindings": {
            "legacy": binding(),
            "review": binding("review"),
            "canary": binding("canary"),
            "verified": binding("verified"),
            "production": binding("production"),
        }
    }
    monkeypatch.setattr(collect, "load_immutable_registry", lambda: registry)
    source = {
        "id": "popular-rules-source",
        "rules": [
            _rule("legacy"),
            _rule("review"),
            _rule("canary"),
            _rule("verified"),
            _rule("production"),
        ],
    }

    assert collect.source_runtime_enabled(source) is True
    assert [item["service"] for item in collect.rules_for(source)] == [
        "verified",
        "production",
    ]


def test_collection_runtime_stays_disabled_when_only_lkg_or_ineligible_bindings_exist(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry = {
        "bindings": {
            "legacy": binding(),
            "review": binding("review"),
            "canary": binding("canary"),
        }
    }
    monkeypatch.setattr(collect, "load_immutable_registry", lambda: registry)
    source = {
        "id": "popular-rules-source",
        "rules": [_rule("legacy"), _rule("review"), _rule("canary")],
    }

    assert collect.source_runtime_enabled(source) is False
    assert collect.rules_for(source) == []
