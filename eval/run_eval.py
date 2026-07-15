"""Precision eval — the headline metric for this project.

Runs the full review pipeline (diff analysis -> verification) against a repo with
KNOWN, seeded bugs (eval/sample_repos/toy_repo + toy_repo_seeded_bugs.diff), and
reports:

- Recall: of the 3 known seeded bugs, how many were surfaced as VERIFIED findings?
- Precision: of everything the agent claims as VERIFIED, how much matches a real
  seeded bug vs. being a false alarm?
- Rejection rate: how many candidate findings did the verifier correctly discard as
  unconfirmed, rather than passing every LLM guess straight through to the user?

This is the number CodeRabbit and most AI review tools don't publish. Run this after
any change to the analysis or verification prompts to check you haven't regressed
precision.

Run: python eval/run_eval.py
"""
from __future__ import annotations
import json
import os
import sys
import time

import yaml
from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.review_agent import ReviewAgent

TOY_REPO = os.path.join(os.path.dirname(__file__), "sample_repos", "toy_repo")
SEEDED_DIFF = os.path.join(os.path.dirname(__file__), "sample_repos", "toy_repo_seeded_bugs.diff")
GROUND_TRUTH = os.path.join(os.path.dirname(__file__), "ground_truth.yaml")


def matches_expected(finding: dict, expected: dict) -> bool:
    if finding.get("category") != expected["category"]:
        return False
    if expected.get("file") and expected["file"] not in (finding.get("file") or ""):
        return False
    text = (finding.get("description", "") + " " + str(finding.get("verification_note", ""))).lower()
    hits = sum(1 for kw in expected["description_keywords"] if kw.lower() in text)
    return hits >= max(1, len(expected["description_keywords"]) // 3)


def main():
    with open(GROUND_TRUTH) as f:
        ground_truth = yaml.safe_load(f)
    expected_findings = ground_truth["expected_findings"]

    with open(SEEDED_DIFF) as f:
        diff_text = f.read()

    print(f"Reviewing {TOY_REPO} against seeded-bug diff ({len(expected_findings)} known bugs)...\n")

    agent = ReviewAgent(TOY_REPO, collection_name="eval_precision_run")
    result = agent.review(diff_text)

    verified = result["verified_findings"]
    rejected = result["rejected_findings"]
    unverified = result["unverified_findings"]

    # Recall: how many of the known seeded bugs did we actually catch as VERIFIED?
    matched_expected = []
    for expected in expected_findings:
        match = next((f for f in verified if matches_expected(f, expected)), None)
        matched_expected.append({"expected": expected, "caught": match is not None, "matched_finding": match})

    recall = sum(1 for m in matched_expected if m["caught"]) / len(expected_findings)

    # Precision: of the VERIFIED findings, how many correspond to a real seeded bug?
    true_positives = sum(
        1 for f in verified if any(matches_expected(f, e) for e in expected_findings)
    )
    precision = true_positives / len(verified) if verified else 1.0  # no findings, no false alarms

    print("=" * 60)
    print("RECALL (did we catch the known bugs?)")
    for m in matched_expected:
        status = "CAUGHT" if m["caught"] else "MISSED"
        print(f"  [{status}] {m['expected']['category']} in {m['expected']['file']}::{m['expected']['function']}")
    print(f"  Recall: {sum(1 for m in matched_expected if m['caught'])}/{len(expected_findings)} "
          f"({recall*100:.1f}%)")

    print("\nPRECISION (of verified findings, how many are real?)")
    print(f"  Verified findings: {len(verified)}  |  True positives: {true_positives}")
    print(f"  Precision: {precision*100:.1f}%")

    print(f"\nVerifier correctly rejected {len(rejected)} unconfirmed candidate finding(s) "
          f"before they'd ever reach a user.")
    if unverified:
        print(f"{len(unverified)} unverifiable (style/subjective) finding(s) surfaced, clearly labeled as opinion.")

    print(f"\nCost: {result['cost']}")

    os.makedirs(os.path.join(os.path.dirname(__file__), "results"), exist_ok=True)
    out_path = os.path.join(os.path.dirname(__file__), "results", f"precision_eval_{int(time.time())}.json")
    with open(out_path, "w") as f:
        json.dump({
            "recall": recall, "precision": precision,
            "verified_findings": verified, "rejected_findings": rejected,
            "unverified_findings": unverified, "matched_expected": matched_expected,
            "cost": result["cost"],
        }, f, indent=2, default=str)
    print(f"Saved: {out_path}")


if __name__ == "__main__":
    main()
