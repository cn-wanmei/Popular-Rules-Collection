# Bitbucket Source registration placeholder — 2026-12-12

This change adds a disabled service mapping under the existing disabled `popular-rules-source` registry input so Source's verified-lifecycle reconciliation can recognize the service.

## Scope

- Registry source `popular-rules-source` remains `enabled: false`.
- New Bitbucket rule mapping remains `enabled: false`.
- Path is `generated/source/bitbucket/domains.txt`; local materialization name is `PRS_bitbucket.domains.txt`.
- No Bitbucket canonical service identity is added to `rule/_index.yaml`.
- No Bitbucket immutable binding is added to `sources/immutable_registry.yaml`.
- No client rule file, LKG pointer, active binding, Canary or Production state is changed.

This is a registration prerequisite only. The Source lifecycle remains `review` until the separate Source qualification PR is merged after this registration reaches Collection main. Handoff, immutable acquisition, Collection reconciliation, overlap and client output remain separate gates.
