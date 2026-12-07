# Ecosystem Release Status (Read Model)

> **STALE OBSERVATION** — observed_at `2026-12-07T17:29:16Z`  

> Not SSOT. See `docs/STATE_MODEL.md`.


## Summary

| Field | Value |
|-------|-------|
| observation_status | **STALE OBSERVATION** |
| handoff_state | `COMPLETE` |
| collection_head | `509884664f734ed0073795108c310942ec69f00a` |
| source run / seal | `COMPLETE` / `COMPLETE` |
| icon semantic | `error` |
| icon freeze | frozen=False freshness=`fresh` |
| readability | `ok` |
| semantic_consistency | `error` |

## Signal freshness

| Signal | freshness | age_seconds |
|--------|-----------|-------------|
| source_durable_bridge | aging | 214915 |
| icon_identity_snapshot | stale | 329044 |

> ⚠️ **STALE OBSERVATION**: one or more underlying signals exceed hard SLA. Re-run Durable Bridge / Identity Freshness / Publish as appropriate.

