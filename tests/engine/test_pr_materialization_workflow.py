from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[2]


def test_hierarchy_pr_materialization_fetches_exact_head_with_single_scoped_auth():
    build_path = ROOT / ".github" / "workflows" / "build.yml"
    build_text = build_path.read_text(encoding="utf-8")
    workflow = yaml.safe_load(build_text)
    steps = workflow["jobs"]["build"]["steps"]

    checkout = next(step for step in steps if str(step.get("uses", "")).startswith("actions/checkout@"))
    assert checkout["with"]["persist-credentials"] is False

    fetch = next(step for step in steps if step.get("name") == "Fetch X/Twitter hierarchy PR branch for human rule materialization")
    assert fetch["env"]["PR_HEAD_SHA"] == "${{ github.event.pull_request.head.sha }}"
    assert fetch["env"]["PUSH_TOKEN"] == "${{ secrets.ICON_DISPATCH_TOKEN }}"
    assert 'fetch --no-tags --depth=1 origin "$PR_HEAD_SHA:refs/remotes/origin/pr-head"' in fetch["run"]
    assert 'git -c http.https://github.com/.extraheader=' in fetch["run"]
    assert 'test "$(git -C pr-head rev-parse HEAD)" = "$PR_HEAD_SHA"' in fetch["run"]
    assert "pr-400-head" not in build_text

    materialize = next(step for step in steps if step.get("name") == "Materialize complete human rule tree from exact candidate output")
    assert materialize["env"]["PUSH_TOKEN"] == "${{ secrets.ICON_DISPATCH_TOKEN }}"
    assert "git config --unset-all http.https://github.com/.extraheader" not in materialize["run"]


def test_hierarchy_pr_release_lock_projection_exception_is_branch_scoped():
    validate_text = (ROOT / ".github" / "workflows" / "validate.yml").read_text(encoding="utf-8")
    assert 'github.event.pull_request.head.ref }}" == reapply/xai-twitter-hierarchy-*' in validate_text
    assert "X/Twitter hierarchy PR:" in validate_text
    assert "--allow-pr-index-projection-diff" in validate_text
    assert 'github.event.pull_request.number }}" = "364"' in validate_text
