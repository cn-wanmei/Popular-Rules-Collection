"""Semantic IR 2.1 — stable semantic contract between Canonical and adapters."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.engine import __version__
from src.engine.canonical.store import load_membership_ownership, load_memberships, load_rules
from src.engine.decision.engine import decide_batch
from src.engine.hierarchy.resolver import load_hierarchy
from src.engine.ir.contract import CONTRACT_VERSION, ir_digest, validate_ir
from src.engine.semantic_intent import apply_semantic_intent


def build_ir(canonical_dir: Path, hierarchy_dir: Path, out_dir: Path) -> dict[str, Any]:
    canonical_dir = Path(canonical_dir)
    hierarchy_dir = Path(hierarchy_dir)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    source_rules = list(load_rules(canonical_dir).values())
    memberships = load_memberships(canonical_dir)
    membership_ownership = load_membership_ownership(canonical_dir)
    rules, semantic_intent = apply_semantic_intent(source_rules, memberships)
    hier = load_hierarchy(hierarchy_dir)
    decisions = decide_batch(rules, memberships)
    rules_by_id = {r["id"]: r for r in rules}

    # Category aggregates are decision-bearing hierarchy nodes as well.
    # The published IR schema intentionally has only services/groups/aggregates,
    # so category nodes are represented in the aggregate universe instead of
    # introducing a fourth top-level entity class.
    aggregate_views = dict(hier.get("aggregates", {}))
    aggregate_views.update(hier.get("categories", {}))
    entities = {
        "services": sorted(hier.get("services", {}).keys()),
        "groups": sorted(hier.get("groups", {}).keys()),
        "aggregates": sorted(aggregate_views.keys()),
    }
    service_rules = {
        entity: [rules_by_id[rid]["id"] for rid in memberships.get(entity, []) if rid in rules_by_id]
        for entity in sorted(memberships)
    }
    ir = {
        "schema": "semantic_ir_v2",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "engine_version": __version__,
        "v2_runtime_dependency": 0,
        "entities": entities,
        # Deprecated read-only aliases retained during IR v2 migration.
        "entity": entities,
        "views": {
            "services": hier.get("services", {}),
            "groups": hier.get("groups", {}),
            "aggregates": aggregate_views,
        },
        "view": {
            "services": hier.get("services", {}),
            "groups": hier.get("groups", {}),
            "aggregates": aggregate_views,
        },
        "memberships": service_rules,
        # Optional additive extension: ownership evidence belongs to the
        # service↔rule membership edge, not only to the globally de-duplicated
        # Rule record. Existing consumers of memberships keep the same shape.
        "membership_ownership": membership_ownership,
        "rules": [
            {
                "id": r["id"],
                "type": r["type"],
                "value": r["value"],
                "identity_key": r.get("identity_key"),
                "classification": r.get("classification"),
                "provenance": r.get("provenance"),
            }
            for r in sorted(rules, key=lambda x: x["id"])
        ],
        "decisions": decisions,
        "semantic_intent": semantic_intent,
        "stats": {
            "rules": len(rules),
            "services": len(entities["services"]),
            "groups": len(entities["groups"]),
            "aggregates": len(entities["aggregates"]),
            "decisions": len(decisions),
            "semantic_intent_applied": semantic_intent["applied_count"],
            "membership_ownership_records": sum(
                len(records)
                for rule_map in membership_ownership.values()
                for records in rule_map.values()
            ),
        },
    }
    validate_ir(ir)
    digest = ir_digest(ir)
    (out_dir / "ir.json").write_text(json.dumps(ir, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    with (out_dir / "decisions.jsonl").open("w", encoding="utf-8") as f:
        for d in decisions:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    manifest = {
        "schema": "semantic_ir_manifest_v2",
        "ir_schema": "semantic_ir_v2",
        "contract_version": CONTRACT_VERSION,
        "generated_at": ir["generated_at"],
        "ir_digest": digest,
        "stats": ir["stats"],
        "semantic_intent": semantic_intent,
        "v2_runtime_dependency": 0,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest
