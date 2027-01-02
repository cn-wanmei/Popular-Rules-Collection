#!/usr/bin/env python3
"""CLI for building the human-facing rule distribution."""
# CI sparse-checkout contract: only the selected backup date is materialized; the full archive budget is enforced from Git tree metadata.
# The PR-head worktree must reuse the same sparse path set before human rule-tree materialization.
from src.engine.distribution.rule_tree import main

if __name__ == "__main__":
    raise SystemExit(main())