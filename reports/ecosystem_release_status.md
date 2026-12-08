# Ecosystem Release Status (Read Model)

> **STALE OBSERVATION** — observed_at `2026-12-08T17:05:15Z`  

> Not SSOT. See `docs/STATE_MODEL.md`.


## Summary

| Field | Value |
|-------|-------|
| observation_status | **STALE OBSERVATION** |
| handoff_state | `COMPLETE` |
| collection_head | `e7765ad6f91b3b65193e72b8089b3769f2fa62c6` |
| source run / seal | `COMPLETE` / `COMPLETE` |
| icon semantic | `error` |
| icon freeze | frozen=False freshness=`fresh` |
| readability | `ok` |
| semantic_consistency | `error` |

## Signal freshness

| Signal | freshness | age_seconds |
|--------|-----------|-------------|
| source_durable_bridge | aging | 299874 |
| icon_identity_snapshot | stale | 414003 |

> ⚠️ **STALE OBSERVATION**: one or more underlying signals exceed hard SLA. Re-run Durable Bridge / Identity Freshness / Publish as appropriate.

