#!/usr/bin/env python3
"""Align Collection service metadata only with runtime-eligible immutable Source bindings.

Legacy LKG and lifecycle REVIEW/CANARY records are preserved, but are never
promoted into new Collection acquisition by this metadata synchronization.
"""
from __future__ import annotations

import io
import sys
from datetime import date
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.engine.collection.source_binding_policy import source_binding_runtime_eligibility  # noqa: E402

try:
    from ruamel.yaml import YAML as RuamelYAML
except ImportError:  # Unit-test fallback; the workflow installs the round-trip writer.
    RuamelYAML = None

IM = ROOT / "sources" / "immutable_registry.yaml"
REG = ROOT / "sources" / "registry.yaml"
PRI = ROOT / "config" / "service_primary.yaml"
HIER = ROOT / "config" / "ruleset_hierarchy.yaml"


def eligible_active_bindings(immutable_registry: dict[str, Any]) -> tuple[list[str], dict[str, str]]:
    """Return only active bindings that pass the Collection runtime eligibility policy."""
    eligible: list[str] = []
    skipped: dict[str, str] = {}
    bindings = immutable_registry.get("bindings") or {}
    for raw_service_id, binding in bindings.items():
        service_id = str(raw_service_id)
        if not isinstance(binding, dict) or binding.get("status") != "active":
            continue
        allowed, reason = source_binding_runtime_eligibility(binding, service_id)
        if allowed:
            eligible.append(service_id)
        else:
            skipped[service_id] = reason
    return sorted(eligible), skipped


def sync_documents(
    immutable_registry: dict[str, Any],
    registry: dict[str, Any],
    primary: dict[str, Any],
    hierarchy: dict[str, Any],
    updated: str,
) -> dict[str, Any]:
    """Mutate parsed documents in memory and report exactly which files changed."""
    active, skipped = eligible_active_bindings(immutable_registry)

    sources = registry.get("sources") or []
    source = next((item for item in sources if item.get("id") == "popular-rules-source"), None)
    if source is None:
        raise RuntimeError("popular-rules-source is missing from sources/registry.yaml")

    rules = source.setdefault("rules", [])
    by_service = {
        str(rule.get("service")): rule
        for rule in rules
        if isinstance(rule, dict) and rule.get("service") is not None
    }
    registry_enabled = registry_added = 0
    for service_id in active:
        if service_id in by_service:
            if by_service[service_id].get("enabled") is not True:
                by_service[service_id]["enabled"] = True
                registry_enabled += 1
        else:
            rules.append(
                {
                    "path": f"generated/source/{service_id}/domains.txt",
                    "name": service_id,
                    "service": service_id,
                    "local": f"PRS_{service_id}.domains.txt",
                    "enabled": True,
                }
            )
            registry_added += 1

    registry_changed = bool(registry_enabled or registry_added)
    if registry_changed:
        registry["last_updated"] = updated

    services = primary.setdefault("services", {})
    primary_added = 0
    for service_id in active:
        if service_id not in services:
            services[service_id] = {
                "primary_category": "other",
                "display_name": service_id,
                "categories": ["other"],
                "service_type": "service",
            }
            primary_added += 1

    primary_changed = bool(primary_added)
    if primary_changed:
        primary["updated"] = updated

    providers = hierarchy.setdefault("providers", {})
    hierarchy_ids: set[str] = set()
    for provider in providers.values():
        if not isinstance(provider, dict):
            continue
        if provider.get("aggregate"):
            hierarchy_ids.add(str(provider["aggregate"]))
        for service_id in (provider.get("services") or {}):
            hierarchy_ids.add(str(service_id))

    hierarchy_added = 0
    for service_id in active:
        if service_id in hierarchy_ids:
            continue
        providers[service_id] = {
            "display_name": service_id,
            "aggregate": service_id,
            "services": {},
        }
        hierarchy_ids.add(service_id)
        hierarchy_added += 1

    hierarchy_changed = bool(hierarchy_added)
    return {
        "eligible_active": len(active),
        "skipped_ineligible": skipped,
        "registry_enabled": registry_enabled,
        "registry_added": registry_added,
        "primary_added": primary_added,
        "hierarchy_added": hierarchy_added,
        "registry_changed": registry_changed,
        "primary_changed": primary_changed,
        "hierarchy_changed": hierarchy_changed,
        "changed": registry_changed or primary_changed or hierarchy_changed,
    }


def load_yaml(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if RuamelYAML is not None:
        value = RuamelYAML().load(text)
    else:
        value = yaml.safe_load(text)
    return value or {}


def write_yaml(path: Path, document: dict[str, Any]) -> None:
    """Write with comment-preserving round-trip YAML when available."""
    if RuamelYAML is not None:
        stream = io.StringIO()
        writer = RuamelYAML()
        writer.preserve_quotes = True
        writer.width = 4096
        writer.dump(document, stream)
        content = stream.getvalue()
    else:
        content = yaml.safe_dump(document, allow_unicode=True, sort_keys=False)
    path.write_text(content, encoding="utf-8")


def main() -> int:
    immutable = load_yaml(IM)
    registry = load_yaml(REG)
    primary = load_yaml(PRI)
    hierarchy = load_yaml(HIER)

    result = sync_documents(
        immutable,
        registry,
        primary,
        hierarchy,
        date.today().isoformat(),
    )

    # No logical changes means no write, no timestamp churn, and no bot PR.
    if result["registry_changed"]:
        write_yaml(REG, registry)
    if result["primary_changed"]:
        write_yaml(PRI, primary)
    if result["hierarchy_changed"]:
        write_yaml(HIER, hierarchy)

    print(
        "sync_active_bindings: "
        f"eligible_active={result['eligible_active']} "
        f"skipped_ineligible={len(result['skipped_ineligible'])} "
        f"reg_enabled={result['registry_enabled']} "
        f"reg_added={result['registry_added']} "
        f"primary_added={result['primary_added']} "
        f"hierarchy_added={result['hierarchy_added']} "
        f"changed={str(result['changed']).lower()}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
