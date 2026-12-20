"""Planner Agent, builds candidate plan from routing rules, then LLM narrates/orders."""
from __future__ import annotations
from pathlib import Path

from .base import Agent
from ..models.issue import IssueList
from ..models.plan import RemediationPlan, PlanItem
from ..skills import fix_selection
from ..tools import audit_trail


class PlannerAgent(Agent):
    name = "planner"
    prompt_name = "planner"

    def run(self, issue_list: IssueList, run_dir: Path, feedback: str | None = None) -> RemediationPlan:
        """Build the plan. If feedback is provided (from H1 reject), pass it to the LLM."""
        candidates = [fix_selection.propose_plan_item(iss) for iss in issue_list.issues]

        audit_trail.log(run_dir, "planner.candidates",
                        n=len(candidates),
                        routes={c.issue_id: c.route for c in candidates})

        payload = {
            "issues": [{**i.model_dump(exclude={"example_rows"}), "example_rows": i.example_rows[:2]}
                       for i in issue_list.issues],
            "candidate_plan_items": [c.model_dump() for c in candidates],
        }
        if feedback:
            payload["analyst_feedback_from_previous_round"] = feedback

        try:
            response = self._ask(payload, max_tokens=1200)
        except Exception as e:
            audit_trail.log(run_dir, "planner.llm_error", error=str(e))
            response = {"summary": "(LLM unavailable; using default order.)", "ordered_items": []}

        audit_trail.log(run_dir, "planner.llm_latency", seconds=self.last_latency_s)

        # Merge LLM rationale + ordering back into the items
        rationale_by_id = {}
        deps_by_id = {}
        order = []
        for item in response.get("ordered_items", []):
            iid = item.get("issue_id")
            if iid:
                rationale_by_id[iid] = item.get("rationale", "")
                deps_by_id[iid] = item.get("depends_on", [])
                order.append(iid)

        # Build final items in LLM-provided order; append any missing at end
        indexed = {c.issue_id: c for c in candidates}
        final_items: list[PlanItem] = []
        for iid in order:
            if iid in indexed:
                c = indexed.pop(iid)
                c.rationale = rationale_by_id.get(iid, c.rationale or "")
                c.depends_on = deps_by_id.get(iid, [])
                final_items.append(c)
        for c in indexed.values():
            final_items.append(c)

        plan = RemediationPlan(
            run_id=issue_list.run_id,
            summary=response.get("summary", "Plan drafted."),
            items=final_items,
            feedback_round=1 if feedback else 0,
        )
        audit_trail.log(run_dir, "planner.completed",
                        n_items=len(plan.items),
                        route_breakdown={
                            "route_a_fix": len(plan.auto_items()),
                            "route_b_email": len(plan.email_items()),
                        })
        return plan
