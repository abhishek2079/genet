"""Reviewer Agent, runs DQ rulepack and asks LLM to narrate each issue."""
from __future__ import annotations
from pathlib import Path
import pandas as pd

from .base import Agent
from ..models.issue import Issue, IssueList
from ..skills import profiling, dq_detection
from ..tools import audit_trail


class ReviewerAgent(Agent):
    name = "reviewer"
    prompt_name = "reviewer"

    def run(self, df: pd.DataFrame, run_id: str, run_dir: Path) -> IssueList:
        """Profile the dataset, run the rulepack, then ask the LLM to narrate each issue."""
        summary = profiling.summarize(df)
        detected = dq_detection.detect_issues(df)

        audit_trail.log(run_dir, "reviewer.detected",
                        n_issues=len(detected),
                        issue_ids=[i.issue_id for i in detected])

        # If no issues, skip the LLM step
        if not detected:
            return IssueList(run_id=run_id, issues=[], dataset_summary=summary)

        # Ask the LLM to write human-friendly descriptions / confirm severity
        payload = {
            "dataset_summary": {
                "n_rows": summary.get("n_rows"),
                "n_cols": summary.get("n_cols"),
                "rows_per_sp": summary.get("rows_per_sp", [])[:10],
            },
            # Lean payload: the model only needs enough to write a sentence, not full example rows.
            "detected_issues": [
                {**i.model_dump(exclude={"example_rows"}), "example_rows": i.example_rows[:2]}
                for i in detected
            ],
        }
        try:
            response = self._ask(payload, max_tokens=900)
        except Exception as e:
            audit_trail.log(run_dir, "reviewer.llm_error", error=str(e))
            response = {"reviewed_issues": []}

        audit_trail.log(run_dir, "reviewer.llm_latency", seconds=self.last_latency_s)

        # Merge LLM-written descriptions back into the Issue list
        narrative = {r["issue_id"]: r for r in response.get("reviewed_issues", [])}
        final: list[Issue] = []
        for iss in detected:
            r = narrative.get(iss.issue_id, {})
            if r.get("keep") is False:
                continue
            if r.get("severity_override"):
                iss.severity = r["severity_override"]
            if r.get("description"):
                iss.description = r["description"]
            final.append(iss)

        audit_trail.log(run_dir, "reviewer.completed", n_final=len(final))
        return IssueList(run_id=run_id, issues=final, dataset_summary=summary)
