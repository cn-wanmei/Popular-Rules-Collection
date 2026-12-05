# Ecosystem Release Status (Read Model)

> **STALE OBSERVATION** — observed_at `2026-12-05T16:58:13Z`  

> Not SSOT. See `docs/STATE_MODEL.md`.


## Summary

| Field | Value |
|-------|-------|
| observation_status | **STALE OBSERVATION** |
| handoff_state | `COMPLETE` |
| collection_head | `37e2f99b189efe0640ccbed2cc137fdaae9d9b7f` |
| source run / seal | `COMPLETE` / `COMPLETE` |
| icon semantic | `error` |
| icon freeze | frozen=False freshness=`fresh` |
| readability | `ok` |
| semantic_consistency | `error` |

## Signal freshness

| Signal | freshness | age_seconds |
|--------|-----------|-------------|
| source_durable_bridge | fresh | 40252 |
| icon_identity_snapshot | stale | 154381 |

> ⚠️ **STALE OBSERVATION**: one or more underlying signals exceed hard SLA. Re-run Durable Bridge / Identity Freshness / Publish as appropriate.

