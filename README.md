# Verifying Code Review Agent

An AI code review agent for pull requests — but unlike CodeRabbit and most AI review
tools, it doesn't stop at an LLM's opinion. Every "this looks like a bug" claim is
routed through a verification pass that actually **executes code** to confirm or
reject it before a human ever sees it.

## The problem with every other AI review bot

Ask an LLM to review a diff and it will confidently flag things — some real, many not.
The standard product (CodeRabbit, most clones, raw "review this PR" prompts) posts
every one of those guesses straight to the PR. The result is review fatigue: engineers
learn to skim past AI comments because too many are wrong.

This agent treats an LLM's finding as a **hypothesis**, not a fact:

- **`logic_bug` findings** → the agent generates a minimal repro script and runs it in
  a resource-limited, network-disabled Docker container (`app/core/sandbox.py`,
  `app/core/verifier.py`). Only findings whose repro actually fails (proving the bug is
  real) are marked verified. If a repro passes fine, the finding is discarded as a
  false positive — not shown to anyone.
- **`cross_file_break` findings** (a diff-only reviewer's blind spot — a changed
  signature breaking a caller in a file that isn't even in the diff) → confirmed with a
  grep-based caller check (`app/core/repo_indexer.py::find_callers`) against the full,
  locally-indexed repo. A model can't hallucinate a caller that doesn't actually exist
  in the source.
- **`security` findings** → get a dedicated taint-tracing pass
  (`app/core/security_scanner.py`) that must identify a concrete source (attacker-
  controlled input) and sink (dangerous operation) connected by real data flow — not
  just "eval() was used somewhere."
- **`style` findings** → cannot be mechanically verified, so they're surfaced
  separately, clearly labeled as unverified opinion, never mixed in with confirmed bugs.

## The headline metric

`eval/run_eval.py` runs the full pipeline against `eval/sample_repos/toy_repo` with a
diff (`toy_repo_seeded_bugs.diff`) containing three deliberately seeded, known bugs (one
of each category — see `eval/ground_truth.yaml` for the full writeup) and reports:

- **Recall**: of the known bugs, how many did verification confirm?
- **Precision**: of everything marked "verified," how many are real vs. false alarms?
- **Rejection count**: how many unconfirmed LLM guesses did the verifier correctly
  throw out before they ever reached a user?

Latest run (Groq `llama-3.3-70b-versatile`, free tier, $0 cost): **3/3 known bugs
recalled, 100% precision** — the logic bug was confirmed by an executed repro that
failed as predicted, the cross-file break was confirmed by a grep-verified real caller
in `checkout.py`, and the security finding was confirmed by a traced source (HTTP-
supplied filename) to sink (`shell=True` subprocess) path. Full result in
`eval/results/` after running it yourself.

This is the number most AI review tools don't publish. Re-run it after any prompt
change to check you haven't regressed precision.

## Architecture

```
main.py                        CLI: local diff+repo, or a live GitHub PR
app/core/repo_indexer.py       walks a repo, builds function/class-level chunks
app/core/code_chunker.py       AST-based chunking (whole functions, not char slices)
app/core/vector_store.py       hybrid (embedding + BM25) search + cross-encoder rerank
app/core/diff_analyzer.py      LLM pass #1: propose candidate findings from the diff
app/core/sandbox.py            Docker-based isolated code execution
app/core/verifier.py           logic_bug -> repro+execute; cross_file_break -> grep-confirm
app/core/security_scanner.py   security findings -> taint-tracing verification pass
app/core/review_agent.py       orchestrates analysis -> routing -> verification
app/tools/github_client.py     fetch PR diff + repo, post findings as a PR comment
eval/                          seeded-bug toy repo, ground truth, precision eval
```

## Setup (100% free tier, one paid dependency: Docker Desktop is free too)

```bash
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Fill in `.env`:
- `GEMINI_API_KEY` (free at [aistudio.google.com](https://aistudio.google.com)) or
  `GROQ_API_KEY` + `LLM_PROVIDER=groq`
- `GITHUB_TOKEN` — only needed for `--github` mode. Free fine-grained personal access
  token at github.com/settings/tokens.
- **Docker Desktop must be installed and running** — the sandbox verification step
  needs it. Free download at [docker.com](https://www.docker.com/products/docker-desktop/).

## Run it

**Local mode** (no GitHub needed — review a diff against a local repo):
```bash
python main.py --repo eval/sample_repos/toy_repo --diff eval/sample_repos/toy_repo_seeded_bugs.diff
```

**GitHub mode** (review a real PR, optionally post findings as a comment):
```bash
python main.py --github owner/repo --pr 123 [--post-comment]
```

## Run the eval

```bash
python eval/run_eval.py
```

Prints recall/precision against the seeded-bug ground truth and saves full results to
`eval/results/`.

## Honest scope notes

- Targets Python repos/diffs for the MVP — the architecture (AST chunking, sandbox
  execution, taint tracing) generalizes to other languages, but the parsers and repro
  generation prompts are Python-specific right now.
- The sandbox mounts the repo read-write into a container with networking disabled and
  resource limits, which is adequate for reviewing your own or public repos. Treat it as
  a stronger isolation boundary before pointing it at fully untrusted, adversarial code.
- Repro generation can occasionally produce a script that isn't a meaningful test for a
  given finding (fixed by the `NOT_TESTABLE` escape hatch in `verifier.py` — those
  findings are surfaced as unverified, not silently dropped or falsely confirmed).
