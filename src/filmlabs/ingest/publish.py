# Publishing a processed submission as a pull request (plan 8.2 step 4):
# git for the branch and commit, the `gh` CLI (preinstalled on Actions
# runners) for the pull request. One PR per submission, title carries
# the Tally submission id so re-runs can skip it; flagged PRs get the
# `needs-follow-up` label. No email in the PR (plan 8.2.4).

from __future__ import annotations

import subprocess
from pathlib import Path


def _run(args: list[str], cwd: Path) -> None:
    result = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"{args[0]} {args[1]} failed: {result.stderr.strip()[:500]}")


def publish_pr(
    repo_root: Path,
    files: list[Path],
    branch: str,
    title: str,
    body: str,
    labels: list[str],
) -> str | None:
    """Commit `files` on `branch`, push, open a PR. Returns the PR URL."""
    _run(["git", "config", "user.name", "filmlabs-ingest"], repo_root)
    _run(["git", "config", "user.email", "ingest@filmlabs.invalid"], repo_root)
    _run(["git", "checkout", "-B", branch], repo_root)
    for path in files:
        _run(["git", "add", str(path.relative_to(repo_root))], repo_root)
    _run(["git", "commit", "-m", title], repo_root)
    _run(["git", "push", "-f", "origin", branch], repo_root)
    for label in labels:
        # A fork's fresh repo has no custom labels yet; create it if missing.
        subprocess.run(
            ["gh", "label", "create", label, "--force"],
            cwd=repo_root,
            capture_output=True,
            text=True,
        )
    cmd = ["gh", "pr", "create", "--title", title, "--body", body, "--head", branch]
    for label in labels:
        cmd += ["--label", label]
    result = subprocess.run(cmd, cwd=repo_root, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"gh pr create failed: {result.stderr.strip()[:500]}")
    url = result.stdout.strip().splitlines()[-1] if result.stdout.strip() else None
    return url


def branch_exists(branch: str, repo_root: Path) -> bool:
    result = subprocess.run(
        ["git", "ls-remote", "--heads", "origin", branch],
        cwd=repo_root,
        check=True,
        capture_output=True,
        text=True,
    )
    return bool(result.stdout.strip())
