"""First pass: LLM reads the diff (plus retrieved repo context for cross-file
awareness) and proposes candidate findings. These are UNVERIFIED — every finding here
gets passed to the verifier pass before it's ever shown to a user. This separation is
the whole point: an LLM guessing "this might break X" is cheap and unreliable; treating
that guess as ground truth (what most review bots do) is the actual problem this project
fixes."""
from __future__ import annotations
import json

from app.core.llm_client import LLMClient
from app.core.cost_tracker import CostTracker
from app.core.vector_store import CodeIndex

ANALYSIS_PROMPT = """You are a senior code reviewer analyzing a pull request diff. You will \
be given the diff, plus some related context from elsewhere in the repo (functions/classes \
that may call or be called by the changed code).

Propose candidate findings in these categories:
- "logic_bug": a suspected functional bug introduced by this diff. Must be specific enough \
that a test could be written to prove or disprove it (e.g. "off-by-one in the loop bound on \
line 42" not "this loop looks risky").
- "cross_file_break": a change to a function/class signature or behavior that likely breaks \
a caller elsewhere in the repo, based on the provided context.
- "security": a suspected security issue (injection, unsafe deserialization, missing auth \
check, secret exposure, etc.) — be specific about the tainted input and the sink.
- "style": minor style/convention issues. These are NEVER verified by execution — flag \
sparingly and only for genuinely notable issues, not nitpicks.

For every finding, be conservative: if you are not fairly confident, do not include it. \
This system will separately attempt to VERIFY logic_bug and cross_file_break findings by \
actually running code, so it is fine (expected, even) to propose a finding you are only \
70% sure about — but state your actual confidence honestly, don't inflate it.

Respond as JSON: {"findings": [{"category": "...", "file": "...", "line": N, \
"description": "...", "confidence": 0.0-1.0, "suggested_repro": "short description of what \
a test/repro script would need to do to confirm this, or null if not applicable", \
"symbol": "the exact function/method/class name this finding is about, with no \
surrounding punctuation — REQUIRED for cross_file_break findings (this is looked up \
verbatim against the rest of the repo to confirm the finding is real), null otherwise"}]}
Respond with ONLY the JSON.
"""


def analyze_diff(diff_text: str, repo_index: CodeIndex, cost: CostTracker) -> list[dict]:
    llm = LLMClient()

    # Pull related context using the diff text itself as the retrieval query — surfaces
    # functions/classes elsewhere in the repo that are semantically related to what changed.
    context_results = repo_index.search(diff_text[:2000], top_k=8)
    context_text = "\n\n".join(
        f"--- {r['chunk'].file_path} (lines {r['chunk'].start_line}-{r['chunk'].end_line}) ---\n{r['chunk'].text}"
        for r in context_results
    )

    prompt = f"Diff:\n{diff_text}\n\nRelated repo context:\n{context_text}"
    response = llm.generate(ANALYSIS_PROMPT, [{"role": "user", "content": prompt}])
    cost.record(response.input_tokens, response.output_tokens, label="diff_analysis")

    text = response.text.strip().strip("`")
    if text.startswith("json"):
        text = text[4:]
    try:
        return json.loads(text)["findings"]
    except (json.JSONDecodeError, KeyError):
        return []
