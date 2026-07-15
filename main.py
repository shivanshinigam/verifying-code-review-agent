"""CLI entry point.

Local mode (no GitHub, no cost beyond LLM calls) — review a diff against a local repo:
    python main.py --repo path/to/repo --diff path/to/change.diff

GitHub mode — review a real PR and optionally post the findings as a comment:
    python main.py --github owner/repo --pr 123 [--post-comment]
"""
from __future__ import annotations
import argparse
import json
import os

from dotenv import load_dotenv

load_dotenv()

from app.core.review_agent import ReviewAgent
from app.tools.github_client import (
    format_findings_as_comment,
    get_pr_diff_and_repo,
    post_review_comment,
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", help="Path to a local repo to review against")
    parser.add_argument("--diff", help="Path to a diff/patch file (used with --repo)")
    parser.add_argument("--github", help="owner/repo to review a live PR from")
    parser.add_argument("--pr", type=int, help="PR number (used with --github)")
    parser.add_argument("--post-comment", action="store_true", help="Post findings back to the PR")
    parser.add_argument("--out", default="output/review_result.json")
    args = parser.parse_args()

    if args.github:
        token = os.environ["GITHUB_TOKEN"]
        print(f"[1/3] Fetching PR #{args.pr} from {args.github} and cloning base branch...")
        diff_text, repo_path = get_pr_diff_and_repo(args.github, args.pr, token)
        collection_name = f"pr_{args.github.replace('/', '_')}_{args.pr}"
    else:
        repo_path = args.repo
        with open(args.diff) as f:
            diff_text = f.read()
        collection_name = f"local_{os.path.basename(repo_path)}"

    print(f"[2/3] Indexing repo and analyzing diff...")
    agent = ReviewAgent(repo_path, collection_name)
    result = agent.review(diff_text)

    print(f"[3/3] Done — {len(result['verified_findings'])} verified, "
          f"{len(result['unverified_findings'])} unverified, "
          f"{len(result['rejected_findings'])} rejected as false positives.")

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(result, f, indent=2, default=str)
    print(f"Full result saved: {args.out}")

    comment = format_findings_as_comment(result)
    print("\n" + comment)

    if args.github and args.post_comment:
        post_review_comment(args.github, args.pr, os.environ["GITHUB_TOKEN"], comment)
        print(f"\nPosted comment to {args.github}#{args.pr}")


if __name__ == "__main__":
    main()
