"""Orchestrates the full review: index the repo -> analyze the diff for candidate
findings -> route each candidate to the matching verification pass -> return only
findings that survived verification (plus unverified LLM-opinion findings, clearly
labeled as such, for style/subjective categories where execution can't help)."""
from __future__ import annotations
import os

from app.core.cost_tracker import CostTracker
from app.core.diff_analyzer import analyze_diff
from app.core.llm_client import LLMClient
from app.core.repo_indexer import index_repo
from app.core.sandbox import Sandbox
from app.core.security_scanner import verify_security_finding
from app.core.verifier import verify_cross_file_break, verify_logic_bug


class ReviewAgent:
    def __init__(self, repo_path: str, collection_name: str):
        self.repo_path = repo_path
        self.cost = CostTracker(model=LLMClient()._model)
        self.repo_index, self.chunks = index_repo(repo_path, collection_name)
        self.sandbox = Sandbox()

    def _code_context_for(self, finding: dict) -> str:
        file_path = finding.get("file", "")
        matches = [c for c in self.chunks if c.file_path == file_path]
        if matches:
            return "\n\n".join(c.text for c in matches[:3])
        # Fall back to semantic search on the finding's own description.
        results = self.repo_index.search(finding["description"], top_k=3)
        return "\n\n".join(r["chunk"].text for r in results)

    def review(self, diff_text: str) -> dict:
        candidates = analyze_diff(diff_text, self.repo_index, self.cost)

        verified_findings = []
        unverified_findings = []
        rejected_findings = []

        for finding in candidates:
            category = finding.get("category")
            context = self._code_context_for(finding)

            if category == "logic_bug":
                result = verify_logic_bug(finding, self.repo_path, context, self.cost, self.sandbox)
            elif category == "cross_file_break":
                result = verify_cross_file_break(finding, self.repo_path)
            elif category == "security":
                result = verify_security_finding(finding, context, self.cost)
            else:
                # style/other: not mechanically verifiable, surfaced as-is but clearly labeled.
                result = {**finding, "verified": None, "verification_note": "unverified — style/subjective finding, LLM opinion only"}

            if result.get("verified") is True:
                verified_findings.append(result)
            elif result.get("verified") is None:
                unverified_findings.append(result)
            else:
                rejected_findings.append(result)

        return {
            "verified_findings": verified_findings,
            "unverified_findings": unverified_findings,
            "rejected_findings": rejected_findings,  # kept for transparency/eval, not shown to end users by default
            "cost": self.cost.summary(),
        }
