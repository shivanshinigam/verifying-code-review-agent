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
from rich.console import Console

load_dotenv()

from app.core.review_agent import ReviewAgent
from app.tools.github_client import (
    format_findings_as_comment,
    get_pr_diff_and_repo,
    post_review_comment,
)
from app.tools.html_report import render_html_report
from app.tools.terminal_report import render_terminal_report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", help="Path to a local repo to review against")
    parser.add_argument("--diff", help="Path to a diff/patch file (used with --repo)")
    parser.add_argument("--github", help="owner/repo to review a live PR from")
    parser.add_argument("--pr", type=int, help="PR number (used with --github)")
    parser.add_argument("--post-comment", action="store_true", help="Post findings back to the PR")
    parser.add_argument("--out", default="output/review_result.json")
    parser.add_argument("--html-out", default="output/review_report.html")
    args = parser.parse_args()

    console = Console()

    if args.github:
        token = os.environ["GITHUB_TOKEN"]
        with console.status(f"[bold blue]Fetching PR #{args.pr} from {args.github}..."):
            diff_text, repo_path = get_pr_diff_and_repo(args.github, args.pr, token)
        collection_name = f"pr_{args.github.replace('/', '_')}_{args.pr}"
        label = f"{args.github}#{args.pr}"
    else:
        repo_path = args.repo
        with open(args.diff) as f:
            diff_text = f.read()
        collection_name = f"local_{os.path.basename(repo_path)}"
        label = os.path.basename(repo_path)

    with console.status("[bold blue]Indexing repo and analyzing diff (this calls the LLM + sandbox)..."):
        agent = ReviewAgent(repo_path, collection_name)
        result = agent.review(diff_text)

    render_terminal_report(result, console=console)

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(result, f, indent=2, default=str)

    html_path = render_html_report(result, label, args.html_out)

    console.print(f"[dim]JSON result: {args.out}[/]")
    console.print(f"[dim]HTML report: {html_path}[/]")

    if args.github and args.post_comment:
        comment = format_findings_as_comment(result)
        post_review_comment(args.github, args.pr, os.environ["GITHUB_TOKEN"], comment)
        console.print(f"[bold green]Posted comment to {args.github}#{args.pr}[/]")


if __name__ == "__main__":
    main()
