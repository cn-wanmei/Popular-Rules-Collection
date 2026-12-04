"""Runtime eligibility policy for immutable Popular-Rules-Source bindings.

An active registry row may be preserved as Last Known Good without being
eligible for a new Collection acquisition. Runtime consumption requires a
complete lifecycle attestation pinned to the same immutable Source commit.
"""
from __future__ import annotations

from typing import Any

RUNTIME_LIFECYCLE_STATES = frozenset({"production", "verified"})
LIFECYCLE_ATTESTATION_FIELDS = (
    "lifecycle_ref",
    "lifecycle_state",
    "lifecycle_config_sha256",
)


def _is_hex(value: Any, length: int) -> bool:
    text = str(value or "").strip()
    return len(text) == length and all(char in "0123456789abcdef" for char in text.lower())


def source_binding_runtime_eligibility(binding: Any) -> tuple[bool, str]:
    """Return whether an active immutable Source binding may enter a new collection.

    Missing lifecycle metadata is a legacy-LKG hold, not an implicit grant.
    Partial/malformed attestations fail closed. Only enabled lifecycle states
    (verified/production) pinned to the same immutable source_ref are eligible.
    The Source provenance gate separately verifies the referenced config digest.
    """
    if not isinstance(binding, dict):
        return False, "binding_not_mapping"
    if binding.get("status") != "active":
        return False, "binding_not_active"

    values = [str(binding.get(field) or "").strip() for field in LIFECYCLE_ATTESTATION_FIELDS]
    if not any(values):
        return False, "legacy_lkg_unattested"
    if not all(values):
        return False, "incomplete_lifecycle_attestation"

    source_ref = str(binding.get("source_ref") or "").strip()
    lifecycle_ref, lifecycle_state, lifecycle_digest = values
    if not _is_hex(source_ref, 40):
        return False, "invalid_source_ref"
    if lifecycle_ref != source_ref:
        return False, "lifecycle_ref_mismatch"
    if lifecycle_state not in RUNTIME_LIFECYCLE_STATES:
        return False, "lifecycle_not_eligible"
    if not _is_hex(lifecycle_digest, 64):
        return False, "invalid_lifecycle_config_sha256"
    return True, "eligible"
