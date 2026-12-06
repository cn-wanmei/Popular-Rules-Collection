# Canonical Service Identity Contract

**Status:** Reviewable contract, version 1  
**Evidence build:** `20261205T053100061042Z-run`  
**Evidence commit:** `7358128faceebd9ae12000f58a46879adf590cc0`

## Authority boundary

`config/service_identity/canonical_services.json` is the identity contract. It defines stable service IDs independently from the human rule directory and from generated client views.

- `rule/_index.yaml` is a rule-directory projection. A service missing from this index is not retired.
- Build Report `views.services` is a generated view inventory. Presence there is not, by itself, proof that an ID is a canonical service.
- `service_primary.yaml`, `service_primary_extra.yaml`, service-model data, and explicit alias mappings provide classification evidence.
- Icon Registry consumes canonical identities. It does not create, rename, or merge them.

## Audited populations

| Population | Count | Meaning |
|---|---:|---|
| Legacy canonical services | 394 | Previously published as `entity: service`; all 394 remain in the evidence Build Report and in Icon Registry |
| Current direct index service entries | 179 | Legacy services still directly listed as `entity: service` |
| Legacy services absent from current index | 215 | Index-projection change only; not retirement |
| New Build Report view IDs | 62 | IDs absent from the 394-item legacy set |
| New declared service candidates | 16 | Explicit `service_type: service` in primary identity configuration |
| Explicit aliases | 2 | `googlemaps → google-core`; `grok → xai-grok` |
| Domestic aggregate | 1 | `china`, not a service |
| Identity review required | 43 | Present only in Build Report service views; no explicit service/alias/aggregate classification found |
| Canonical services in contract | 410 | 394 established + 16 declared candidates |
| Icon Registry required now | 394 | The 394 existing production Registry identities; 16 candidates remain icon-deferred |

The 215 legacy identities absent from the current index split into 83 with an explicit aggregate-parent mapping and 132 without a current parent mapping. The contract preserves all of them and records the index state instead of deleting them.

## The 387 / 394 / 456 discrepancy

- **394** is reproducible: the previous published `rule/_index.yaml` contains 394 `entity: service` entries, and the Icon Registry contains the same 394 service IDs.
- **456** is reproducible: the Build Report `views.services` list contains 456 IDs, exactly 394 legacy IDs plus 62 additional view IDs. Those 62 are classified rather than blindly promoted.
- **387** is the count recorded in Collection Issue #362 for `config/service_primary.yaml`, but it does not reproduce against the immutable evidence revision. The exact current file contains 389 unique top-level records: 362 service entries and 27 aggregate entries. Its pre-2026-11-15 revision contained 382; commit `469cc94` added seven Huawei Cloud API service entries, bringing it to 389. Therefore 387 is a stale or miscounted intermediate figure, not an authoritative service-universe count.

## Rule projection semantics

Each canonical service records whether it has a direct `entity: service` entry in the current index. For the 215 absent entries, the contract retains the legacy index path/rule count and any known aggregate parent. This is deliberately named `not_in_current_index`; it does not claim that the service has no rule coverage anywhere in generated output.

The 16 declared candidates have identity records but no direct current index entry and are not yet Icon-registry-required. The 43 unresolved IDs remain `review_required`, outside the canonical service set and outside Icon promotion.

## Promotion policy

A reviewed candidate becomes an Icon-required service only after its identity evidence, provider mapping, registry record, assets, and release gates are approved. Do not delete legacy identity records, silently reclassify aliases, or change Icon production/rollback pointers as part of this contract migration.
