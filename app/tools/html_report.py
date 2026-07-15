"""Renders a standalone, self-contained HTML report for a review result — shareable,
screenshot-friendly, no server needed. Color-coded by category/verification status so
the headline claim (verified vs. opinion vs. rejected) is visible at a glance."""
from __future__ import annotations
import html
import os

TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Review — {{business_or_repo}}</title>
<style>
  :root {
    --ink: #f4f6f8; --panel: #ffffff; --line: #dde2e8; --text: #1c2128; --muted: #5b6472;
    --signal: #0f8a6b; --signal-soft: #e4f5f0;
    --sev-bug: #c4433a; --sev-bug-soft: #fbe9e7;
    --sev-break: #9a6b12; --sev-break-soft: #fbf1dd;
    --sev-sec: #7439c9; --sev-sec-soft: #f1e9fc;
    --sev-style: #2b6c95; --sev-style-soft: #e8f2f7;
    --mono: ui-monospace, "SF Mono", "JetBrains Mono", Menlo, Consolas, monospace;
    --sans: -apple-system, "Segoe UI", "Inter", sans-serif;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --ink: #0d1117; --panel: #151b23; --line: #232b36; --text: #d7dce3; --muted: #7d8796;
      --signal: #4fd1ae; --signal-soft: rgba(79,209,174,0.12);
      --sev-bug: #f0665a; --sev-bug-soft: rgba(240,102,90,0.12);
      --sev-break: #e8b64a; --sev-break-soft: rgba(232,182,74,0.12);
      --sev-sec: #b98af0; --sev-sec-soft: rgba(185,138,240,0.12);
      --sev-style: #5aa9c9; --sev-style-soft: rgba(90,169,201,0.12);
    }
  }
  :root[data-theme="dark"] {
    --ink: #0d1117; --panel: #151b23; --line: #232b36; --text: #d7dce3; --muted: #7d8796;
    --signal: #4fd1ae; --signal-soft: rgba(79,209,174,0.12);
    --sev-bug: #f0665a; --sev-bug-soft: rgba(240,102,90,0.12);
    --sev-break: #e8b64a; --sev-break-soft: rgba(232,182,74,0.12);
    --sev-sec: #b98af0; --sev-sec-soft: rgba(185,138,240,0.12);
    --sev-style: #5aa9c9; --sev-style-soft: rgba(90,169,201,0.12);
  }
  :root[data-theme="light"] {
    --ink: #f4f6f8; --panel: #ffffff; --line: #dde2e8; --text: #1c2128; --muted: #5b6472;
    --signal: #0f8a6b; --signal-soft: #e4f5f0;
    --sev-bug: #c4433a; --sev-bug-soft: #fbe9e7;
    --sev-break: #9a6b12; --sev-break-soft: #fbf1dd;
    --sev-sec: #7439c9; --sev-sec-soft: #f1e9fc;
    --sev-style: #2b6c95; --sev-style-soft: #e8f2f7;
  }
  * { box-sizing: border-box; }
  html { -webkit-text-size-adjust: 100%; }
  body {
    background: var(--ink); color: var(--text); font-family: var(--sans);
    max-width: 760px; margin: 0 auto; padding: 48px 24px 72px; line-height: 1.5;
  }
  a { color: var(--signal); }
  ::selection { background: var(--signal-soft); }

  header { margin-bottom: 36px; }
  .eyebrow {
    font-family: var(--mono); font-size: 0.72rem; letter-spacing: 0.08em; text-transform: uppercase;
    color: var(--muted); margin: 0 0 6px;
  }
  h1 {
    font-size: 1.5rem; font-weight: 650; margin: 0 0 4px; letter-spacing: -0.01em;
    text-wrap: balance;
  }
  .repo-name { font-family: var(--mono); color: var(--muted); font-size: 0.95rem; margin: 0; }

  .summary {
    display: grid; grid-template-columns: repeat(4, 1fr); gap: 1px;
    background: var(--line); border: 1px solid var(--line); border-radius: 10px;
    overflow: hidden; margin-bottom: 40px;
  }
  .stat { background: var(--panel); padding: 16px 18px; }
  .stat .num {
    font-family: var(--mono); font-variant-numeric: tabular-nums; font-size: 1.6rem;
    font-weight: 600; line-height: 1.1;
  }
  .stat .label { color: var(--muted); font-size: 0.76rem; margin-top: 5px; }
  .stat.verified .num { color: var(--signal); }
  .stat.unverified .num { color: var(--sev-break); }
  .stat.rejected .num { color: var(--muted); }
  .stat.cost .num { font-size: 1.05rem; }

  h2 {
    font-size: 0.8rem; font-weight: 650; text-transform: uppercase; letter-spacing: 0.06em;
    margin: 36px 0 14px; padding-bottom: 8px; border-bottom: 1px solid var(--line);
    color: var(--muted);
  }
  h2.verified { color: var(--signal); border-bottom-color: var(--signal); }

  .finding {
    background: var(--panel); border: 1px solid var(--line); border-left: 3px solid transparent;
    border-radius: 8px; padding: 16px 20px; margin-bottom: 12px;
  }
  .finding.logic_bug { border-left-color: var(--sev-bug); }
  .finding.cross_file_break { border-left-color: var(--sev-break); }
  .finding.security { border-left-color: var(--sev-sec); }
  .finding.style { border-left-color: var(--sev-style); }

  .finding-header { display: flex; align-items: center; gap: 10px; margin-bottom: 9px; flex-wrap: wrap; }
  .badge {
    font-family: var(--mono); font-size: 0.68rem; font-weight: 650; text-transform: uppercase;
    letter-spacing: 0.04em; padding: 2px 8px; border-radius: 4px;
  }
  .badge.logic_bug { background: var(--sev-bug-soft); color: var(--sev-bug); }
  .badge.cross_file_break { background: var(--sev-break-soft); color: var(--sev-break); }
  .badge.security { background: var(--sev-sec-soft); color: var(--sev-sec); }
  .badge.style { background: var(--sev-style-soft); color: var(--sev-style); }
  .location { color: var(--muted); font-size: 0.82rem; font-family: var(--mono); }

  .description { margin: 0 0 12px; }
  .verification-note {
    color: var(--signal); font-size: 0.85rem; margin-bottom: 4px;
    display: flex; align-items: baseline; gap: 6px;
  }
  .unverified .verification-note { color: var(--sev-break); }
  .verification-note .mark { font-family: var(--mono); }

  pre {
    background: var(--ink); border: 1px solid var(--line); border-radius: 6px;
    padding: 12px 14px; overflow-x: auto; font-size: 0.8rem; line-height: 1.5;
    font-family: var(--mono); color: var(--text); margin: 10px 0 0;
  }
  .callers, .taint {
    font-size: 0.84rem; color: var(--muted); margin-top: 10px; padding-top: 10px;
    border-top: 1px dashed var(--line);
  }
  .callers strong, .taint strong { color: var(--text); font-weight: 600; }
  .callers div { font-family: var(--mono); margin: 4px 0 0; font-size: 0.8rem; }
  .clean {
    background: var(--panel); border: 1px solid var(--line); border-left: 3px solid var(--signal);
    border-radius: 8px; padding: 20px; color: var(--text); font-weight: 550;
  }
  footer {
    margin-top: 44px; padding-top: 16px; border-top: 1px solid var(--line);
    color: var(--muted); font-size: 0.78rem;
  }
</style>
</head>
<body>

<header>
  <p class="eyebrow">Verifying Code Review Agent</p>
  <h1>Findings confirmed by execution, not opinion</h1>
  <p class="repo-name">{{business_or_repo}}</p>
</header>

<div class="summary">
  <div class="stat verified"><div class="num">{{verified_count}}</div><div class="label">Verified</div></div>
  <div class="stat unverified"><div class="num">{{unverified_count}}</div><div class="label">Unverified opinion</div></div>
  <div class="stat rejected"><div class="num">{{rejected_count}}</div><div class="label">Rejected false positive</div></div>
  <div class="stat cost"><div class="num">${{cost_usd}}</div><div class="label">{{tokens}} tokens · {{model}}</div></div>
</div>

{{verified_section}}
{{unverified_section}}
{{clean_section}}

<footer>Every verified finding above was confirmed by executing a repro, tracing a real caller, or tracing tainted data flow — not accepted on an LLM's word.</footer>
</body>
</html>
"""


def _esc(s) -> str:
    return html.escape(str(s)) if s else ""


def _render_finding(f: dict, verified: bool) -> str:
    category = f.get("category", "style")
    parts = [
        f'<div class="finding {category}{"" if verified else " unverified"}">',
        '<div class="finding-header">',
        f'<span class="badge {category}">{_esc(category.replace("_", " "))}</span>',
        f'<span class="location">{_esc(f.get("file", "?"))}'
        + (f':{f["line"]}' if f.get("line") else '') + '</span>',
        '</div>',
        f'<div class="description">{_esc(f.get("description", ""))}</div>',
    ]
    if f.get("verification_note"):
        mark = "✓" if verified else "–"
        parts.append(
            f'<div class="verification-note"><span class="mark">{mark}</span> '
            f'{_esc(f["verification_note"])}</div>'
        )
    if f.get("repro_output"):
        parts.append(f'<pre>{_esc(f["repro_output"].strip()[:1200])}</pre>')
    if f.get("callers_found"):
        parts.append('<div class="callers"><strong>Real callers found:</strong>')
        for c in f["callers_found"][:5]:
            parts.append(f'<div>{_esc(c["file"])}:{c["line"]} — {_esc(c["text"])}</div>')
        parts.append('</div>')
    if f.get("data_flow_explanation"):
        parts.append(
            f'<div class="taint"><strong>Source:</strong> {_esc(f.get("source"))}<br>'
            f'<strong>Sink:</strong> {_esc(f.get("sink"))}<br>{_esc(f["data_flow_explanation"])}</div>'
        )
    parts.append('</div>')
    return "\n".join(parts)


def render_html_report(review_result: dict, business_or_repo: str, output_path: str) -> str:
    verified = review_result["verified_findings"]
    unverified = review_result["unverified_findings"]
    rejected = review_result["rejected_findings"]
    cost = review_result["cost"]

    verified_section = ""
    if verified:
        verified_section = '<h2 class="verified">Verified findings</h2>' + "".join(
            _render_finding(f, verified=True) for f in verified
        )

    unverified_section = ""
    if unverified:
        unverified_section = '<h2>Unverified opinion</h2>' + "".join(
            _render_finding(f, verified=False) for f in unverified
        )

    clean_section = ""
    if not verified and not unverified:
        clean_section = '<div class="clean">No issues found — clean diff.</div>'

    html_out = (TEMPLATE
        .replace("{{business_or_repo}}", _esc(business_or_repo))
        .replace("{{verified_count}}", str(len(verified)))
        .replace("{{unverified_count}}", str(len(unverified)))
        .replace("{{rejected_count}}", str(len(rejected)))
        .replace("{{cost_usd}}", f"{cost['estimated_cost_usd']:.4f}")
        .replace("{{tokens}}", str(cost["input_tokens"] + cost["output_tokens"]))
        .replace("{{model}}", _esc(cost["model"]))
        .replace("{{verified_section}}", verified_section)
        .replace("{{unverified_section}}", unverified_section)
        .replace("{{clean_section}}", clean_section)
    )

    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    with open(output_path, "w") as f:
        f.write(html_out)
    return output_path
