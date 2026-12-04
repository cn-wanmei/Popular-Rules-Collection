"""Runtime eligibility policy for immutable Popular-Rules-Source bindings.

An active registry row may be preserved as Last Known Good without being
eligible for a new Collection acquisition. Runtime consumption requires a
complete lifecycle attestation pinned to the same immutable Source commit.
"""
from __future__ import annotations

from typing import Any

RUNTIME_LIFECYCLE_STATES = frozenset({"production", "verified"})

# Exact immutable legacy-LKG tuples. These preserve only existing bindings and
# never qualify replacement snapshots or runtime acquisition.
PHASE2_LKG_EXCEPTIONS = {
    # Original pinned Source revision.
    ("1688", "f5a3291c5020368f886064bcca026c836801ba3d"): ("snap-1688-222302f3a20ecb7c08c72ed0", "222302f3a20ecb7c08c72ed09a2942e0ae41aa83c1a0086b47ddd9c0679ac776"),
    ("cainiao", "f5a3291c5020368f886064bcca026c836801ba3d"): ("snap-cainiao-a8a898392298ebaa644a783e", "a8a898392298ebaa644a783ed30f4f5dc994c4245e175974ad71a3552b9293d8"),
    ("dingding", "f5a3291c5020368f886064bcca026c836801ba3d"): ("snap-dingding-09ae1ecd000f1688f61e99a0", "09ae1ecd000f1688f61e99a07f7c36fae8ad0dbd7c9287f8857344ec6e3a70ad"),
    ("taobao", "f5a3291c5020368f886064bcca026c836801ba3d"): ("snap-taobao-834d549e8982036ce1438963", "834d549e8982036ce1438963983527791e70997603616758bac4fb8f7c29d38b"),
    ("tencentcloud", "f5a3291c5020368f886064bcca026c836801ba3d"): ("snap-tencentcloud-e55bc8c508e839813ae20cd0", "e55bc8c508e839813ae20cd04f7af034fd4b76745c5ee1efc49b14b3ca57a7b8"),
    ("tiktok", "f5a3291c5020368f886064bcca026c836801ba3d"): ("snap-tiktok-d7c408670d9f72fda616937c", "d7c408670d9f72fda616937c2419e8311119b1827bdb34848a2d6748e3a934e6"),
    ("tmall", "f5a3291c5020368f886064bcca026c836801ba3d"): ("snap-tmall-17de7049e2f7bf67cb88c785", "17de7049e2f7bf67cb88c7859d6d071375e89173e148cbceee484925843f8a90"),
    # Durable bridge commit used by Collection PR #331. The same seven
    # historical releases were verified at this immutable ref; their newer
    # Phase-2 report entries must not silently replace these LKG identities.
    ("1688", "4452ae321d306efef7cd45e67310adbd749195f9"): ("snap-1688-222302f3a20ecb7c08c72ed0", "222302f3a20ecb7c08c72ed09a2942e0ae41aa83c1a0086b47ddd9c0679ac776"),
    ("cainiao", "4452ae321d306efef7cd45e67310adbd749195f9"): ("snap-cainiao-a8a898392298ebaa644a783e", "a8a898392298ebaa644a783ed30f4f5dc994c4245e175974ad71a3552b9293d8"),
    ("dingding", "4452ae321d306efef7cd45e67310adbd749195f9"): ("snap-dingding-09ae1ecd000f1688f61e99a0", "09ae1ecd000f1688f61e99a07f7c36fae8ad0dbd7c9287f8857344ec6e3a70ad"),
    ("taobao", "4452ae321d306efef7cd45e67310adbd749195f9"): ("snap-taobao-834d549e8982036ce1438963", "834d549e8982036ce1438963983527791e70997603616758bac4fb8f7c29d38b"),
    ("tencentcloud", "4452ae321d306efef7cd45e67310adbd749195f9"): ("snap-tencentcloud-e55bc8c508e839813ae20cd0", "e55bc8c508e839813ae20cd04f7af034fd4b76745c5ee1efc49b14b3ca57a7b8"),
    ("tiktok", "4452ae321d306efef7cd45e67310adbd749195f9"): ("snap-tiktok-d7c408670d9f72fda616937c", "d7c408670d9f72fda616937c2419e8311119b1827bdb34848a2d6748e3a934e6"),
    ("tmall", "4452ae321d306efef7cd45e67310adbd749195f9"): ("snap-tmall-17de7049e2f7bf67cb88c785", "17de7049e2f7bf67cb88c7859d6d071375e89173e148cbceee484925843f8a90"),
}


def is_exact_phase2_lkg(service_id: str, source_ref: str, binding: dict[str, Any]) -> bool:
    expected = PHASE2_LKG_EXCEPTIONS.get((str(service_id), str(source_ref)))
    return bool(
        expected
        and str(binding.get("snapshot_id") or "") == expected[0]
        and str(binding.get("release_digest") or "") == expected[1]
    )

LIFECYCLE_ATTESTATION_FIELDS = (
    "lifecycle_ref",
    "lifecycle_state",
    "lifecycle_config_sha256",
)


def _is_hex(value: Any, length: int) -> bool:
    text = str(value or "").strip()
    return len(text) == length and all(char in "0123456789abcdef" for char in text.lower())


def source_binding_runtime_eligibility(binding: Any, service_id: str = "") -> tuple[bool, str]:
    """Return whether an active immutable Source binding may enter a new collection.

    Missing lifecycle metadata is a legacy-LKG hold, not an implicit grant.
    Partial/malformed attestations fail closed. Only enabled lifecycle states
    (verified/production) pinned to the same immutable source_ref are eligible.
    Exact Phase-2 LKG exceptions are also held: their pinned release tuple is
    preserved as rollback/LKG state, never fetched as a new runtime input.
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
    if is_exact_phase2_lkg(service_id, source_ref, binding):
        return False, "phase2_lkg_exception"
    return True, "eligible"
