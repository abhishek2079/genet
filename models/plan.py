"""RemediationPlan: the Planner's output."""
from __future__ import annotations
from typing import Literal, Optional
from pydantic import BaseModel, Field

Route = Literal["route_a_fix", "route_b_email"]


class PlanItem(BaseModel):
    """One item in the remediation plan — one issue, one route, one owner."""
    issue_id: str
    route: Route
    rationale: str = Field(..., description="Why this route (plain English, surfaces to analyst)")
    fix_function: Optional[str] = Field(None, description="For route_a_fix: name of the fix function to call")
    email_to_sp: Optional[str] = Field(None, description="For route_b_email: SP whose data lead will be emailed")
    risk_score: int = Field(1, ge=1, le=5, description="1 (safe) .. 5 (destructive); Fixer uses this to decide dry-run verbosity")
    depends_on: list[str] = Field(default_factory=list, description="Issue ids that must complete first")


class RemediationPlan(BaseModel):
    """The Planner's output. Shown to the analyst at H1."""
    run_id: str
    summary: str = Field(..., description="One paragraph overview for the analyst")
    items: list[PlanItem]
    feedback_round: int = 0

    def auto_items(self) -> list[PlanItem]:
        return [i for i in self.items if i.route == "route_a_fix"]

    def email_items(self) -> list[PlanItem]:
        return [i for i in self.items if i.route == "route_b_email"]
