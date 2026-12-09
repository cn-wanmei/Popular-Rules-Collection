# Ecosystem Release Status (Read Model)

> **STALE OBSERVATION** — observed_at `2026-12-09T01:10:13Z`  

> Not SSOT. See `docs/STATE_MODEL.md`.


## Summary

| Field | Value |
|-------|-------|
| observation_status | **STALE OBSERVATION** |
| handoff_state | `COMPLETE` |
| collection_head | `8d1e66b2025168c0b9edc3f8b646382635654f5e` |
| source run / seal | `COMPLETE` / `COMPLETE` |
| icon semantic | `error` |
| icon freeze | frozen=False freshness=`fresh` |
| readability | `ok` |
| semantic_consistency | `error` |

## Signal freshness

| Signal | freshness | age_seconds |
|--------|-----------|-------------|
| source_durable_bridge | aging | 328972 |
| icon_identity_snapshot | stale | 457 |

> ⚠️ **STALE OBSERVATION**: one or more underlying signals exceed hard SLA. Re-run Durable Bridge / Identity Freshness / Publish as appropriate.

