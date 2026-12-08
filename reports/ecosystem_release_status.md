# Ecosystem Release Status (Read Model)

> **STALE OBSERVATION** — observed_at `2026-12-08T20:10:26Z`  

> Not SSOT. See `docs/STATE_MODEL.md`.


## Summary

| Field | Value |
|-------|-------|
| observation_status | **STALE OBSERVATION** |
| handoff_state | `COMPLETE` |
| collection_head | `d6ed8ec5fee02aed4f1968875a95808285564c7b` |
| source run / seal | `COMPLETE` / `COMPLETE` |
| icon semantic | `error` |
| icon freeze | frozen=False freshness=`fresh` |
| readability | `ok` |
| semantic_consistency | `error` |

## Signal freshness

| Signal | freshness | age_seconds |
|--------|-----------|-------------|
| source_durable_bridge | aging | 310985 |
| icon_identity_snapshot | stale | 425114 |

> ⚠️ **STALE OBSERVATION**: one or more underlying signals exceed hard SLA. Re-run Durable Bridge / Identity Freshness / Publish as appropriate.

