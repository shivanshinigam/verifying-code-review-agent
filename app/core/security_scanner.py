"""Security findings get a dedicated second LLM pass that must explicitly trace a
tainted-input path (source -> sink) rather than pattern-matching on scary function
names. This catches the common false-positive mode of generic scanners ("eval() is
used" without checking whether the input to eval() is ever attacker-controlled)."""
from __future__ import annotations
import json

from app.core.llm_client import LLMClient
from app.core.cost_tracker import CostTracker

TAINT_TRACE_PROMPT = """You are a security reviewer. You will be given a suspected security \
finding and the surrounding code. Your job is to trace whether there is an actual, concrete \
path from an untrusted input SOURCE (e.g. HTTP request params, file upload, environment \
variable, third-party API response) to a dangerous SINK (e.g. eval, exec, raw SQL string \
formatting, subprocess with shell=True, unsafe deserialization, file path built from \
user input).

If you cannot identify both a concrete source AND a concrete sink connected by data flow \
in the given code, this is NOT a confirmed finding — respond with confirmed: false, because \
a dangerous-looking function called only on hardcoded/trusted input is not exploitable.

Respond as JSON: {"confirmed": true|false, "source": "...", "sink": "...", \
"data_flow_explanation": "...", "severity": "low|medium|high|critical"}
Respond with ONLY the JSON.
"""


def verify_security_finding(finding: dict, code_context: str, cost: CostTracker) -> dict:
    llm = LLMClient()
    prompt = f"Suspected finding: {finding['description']}\n\nCode:\n{code_context}"
    response = llm.generate(TAINT_TRACE_PROMPT, [{"role": "user", "content": prompt}])
    cost.record(response.input_tokens, response.output_tokens, label="security_trace")

    text = response.text.strip().strip("`")
    if text.startswith("json"):
        text = text[4:]
    try:
        trace = json.loads(text)
    except json.JSONDecodeError:
        return {**finding, "verified": None, "verification_note": "taint trace pass failed to parse — discarded"}

    return {
        **finding,
        "verified": trace.get("confirmed", False),
        "source": trace.get("source"),
        "sink": trace.get("sink"),
        "data_flow_explanation": trace.get("data_flow_explanation"),
        "severity": trace.get("severity", finding.get("severity", "medium")),
        "verification_note": (
            "confirmed: concrete source-to-sink data flow traced" if trace.get("confirmed")
            else "no concrete tainted data flow found — likely a false positive, discarded"
        ),
    }
