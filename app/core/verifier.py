"""Turns unverified candidate findings from diff_analyzer into verified-or-rejected
findings. This module is the actual product differentiator: every other AI review tool
stops at the LLM's opinion. Here, `logic_bug` findings must survive an executed repro,
and `cross_file_break` findings must survive a grep-confirmed caller check — both are
checks a hallucinating model cannot talk its way around."""
from __future__ import annotations
import json
import re

from app.core.llm_client import LLMClient
from app.core.cost_tracker import CostTracker
from app.core.sandbox import Sandbox
from app.core.repo_indexer import find_callers

REPRO_GENERATION_PROMPT = """You are writing a minimal Python repro script to test a \
suspected bug. You will be given the suspected bug's description and the relevant code. \
Write a short, self-contained Python script that:
1. Imports the relevant function/class directly from the repo (assume the script runs \
from the repo root, so use the same import path a normal user of this repo would use).
2. Calls it with inputs designed to trigger the suspected bug.
3. Asserts the CORRECT behavior (not the buggy behavior) — so the script's assertion \
FAILS (non-zero exit / raised AssertionError) if the bug is really there, and PASSES \
(exit 0) if the code is actually fine.
4. Prints a one-line clear PASS/FAIL-style message before any assert, so partial output \
is still informative if the script crashes.

If the finding is not something a standalone script can meaningfully test (e.g. it \
requires a running server, hits a database, needs specific environment secrets), \
respond with exactly: NOT_TESTABLE

Otherwise respond with ONLY the raw Python code, no markdown fences, no explanation.
"""


def generate_repro(finding: dict, code_context: str, cost: CostTracker) -> str | None:
    llm = LLMClient()
    prompt = (f"Suspected bug: {finding['description']}\n"
              f"File: {finding.get('file')}  Line: {finding.get('line')}\n"
              f"Suggested repro approach: {finding.get('suggested_repro')}\n\n"
              f"Relevant code:\n{code_context}")
    response = llm.generate(REPRO_GENERATION_PROMPT, [{"role": "user", "content": prompt}])
    cost.record(response.input_tokens, response.output_tokens, label="repro_generation")

    text = response.text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(python)?\n?", "", text)
        text = re.sub(r"\n?```$", "", text)
    if text.strip() == "NOT_TESTABLE":
        return None
    return text


def verify_logic_bug(finding: dict, repo_path: str, code_context: str, cost: CostTracker, sandbox: Sandbox) -> dict:
    repro = generate_repro(finding, code_context, cost)
    if repro is None:
        return {**finding, "verified": None, "verification_note": "not mechanically testable — reported as unverified LLM opinion, not a confirmed finding"}

    result = sandbox.run_repro_snippet(repo_path, repro)
    # Our repro convention: assertion FAILS (non-zero exit) when the bug is real.
    confirmed = result.exit_code != 0 and not result.timed_out
    return {
        **finding,
        "verified": confirmed,
        "repro_script": repro,
        "repro_output": (result.stdout or result.stderr)[:2000],
        "verification_note": (
            "confirmed by executing a generated repro — the bug is real" if confirmed
            else "repro ran but did NOT reproduce the suspected bug — likely a false positive, discarded"
        ),
    }


def verify_cross_file_break(finding: dict, repo_path: str) -> dict:
    # Prefer the explicit `symbol` field the analysis prompt now requires for this
    # category — reliable, no guessing. Fall back to a regex heuristic over the
    # free-form description only for older/malformed findings that lack it.
    symbol = finding.get("symbol")
    if not symbol:
        match = re.search(r"`?([a-zA-Z_][a-zA-Z0-9_]*)`?\s*\(", finding["description"])
        symbol = match.group(1) if match else None
    if not symbol:
        return {**finding, "verified": None, "verification_note": "could not extract a specific symbol to check — discarded"}

    callers = find_callers(repo_path, symbol)
    confirmed = len(callers) > 0
    return {
        **finding,
        "verified": confirmed,
        "callers_found": callers[:10],
        "verification_note": (
            f"confirmed: found {len(callers)} real reference(s) to `{symbol}` elsewhere in the repo"
            if confirmed else
            f"no other file actually references `{symbol}` — likely a false positive, discarded"
        ),
    }
