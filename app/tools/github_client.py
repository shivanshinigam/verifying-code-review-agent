"""Thin wrapper over PyGithub: fetch a PR's diff and repo, post review comments back.
Kept separate from review logic so the CLI can run against a local diff/repo without
ever touching the GitHub API (useful for eval — replaying historical PRs offline)."""
from __future__ import annotations
import os
import tempfile

from github import Github
from git import Repo


def get_pr_diff_and_repo(repo_full_name: str, pr_number: int, token: str) -> tuple[str, str]:
    """Returns (diff_text, local_repo_path). Clones the PR's base branch locally so the
    agent can index the full repo, not just the diff — this is what enables cross-file
    breakage detection."""
    gh = Github(token)
    repo = gh.get_repo(repo_full_name)
    pr = repo.get_pull(pr_number)

    diff_parts = []
    for f in pr.get_files():
        diff_parts.append(f"--- {f.filename} ---\n{f.patch or '(binary or no textual diff)'}")
    diff_text = "\n\n".join(diff_parts)

    tmp_dir = tempfile.mkdtemp(prefix="review_agent_")
    clone_url = repo.clone_url.replace("https://", f"https://{token}@")
    local_repo = Repo.clone_from(clone_url, tmp_dir, branch=pr.base.ref, depth=1)

    return diff_text, tmp_dir


def post_review_comment(repo_full_name: str, pr_number: int, token: str, body: str):
    gh = Github(token)
    repo = gh.get_repo(repo_full_name)
    pr = repo.get_pull(pr_number)
    pr.create_issue_comment(body)


def format_findings_as_comment(review_result: dict) -> str:
    lines = ["## 🔍 Verifying Code Review Agent\n"]

    verified = review_result["verified_findings"]
    if verified:
        lines.append(f"### ✅ Verified findings ({len(verified)})\n")
        lines.append("_Each of these was confirmed by actually executing a repro, or by "
                      "confirming a real cross-file reference — not just an LLM guess._\n")
        for f in verified:
            lines.append(f"**{f['category']}** in `{f.get('file', '?')}`"
                          + (f":{f['line']}" if f.get("line") else "") + f"\n\n{f['description']}\n\n"
                          f"> {f['verification_note']}\n")
    else:
        lines.append("### ✅ No verified findings\n")

    unverified = review_result["unverified_findings"]
    if unverified:
        lines.append(f"\n### 💭 Unverified opinions ({len(unverified)})\n")
        lines.append("_Style/subjective notes that can't be mechanically checked — take with "
                      "a grain of salt._\n")
        for f in unverified:
            lines.append(f"- **{f['category']}** in `{f.get('file', '?')}`: {f['description']}")

    cost = review_result["cost"]
    lines.append(f"\n---\n_Review cost: {cost['input_tokens'] + cost['output_tokens']} tokens, "
                  f"${cost['estimated_cost_usd']:.4f}_")
    return "\n".join(lines)
