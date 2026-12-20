"""Issue: one DQ finding from the Reviewer."""
from __future__ import annotations
from typing import Literal, Optional
from pydantic import BaseModel, Field

Severity = Literal["critical", "moderate", "minor"]


class Issue(BaseModel):
    """A single data-quality issue identified by the Reviewer."""
    issue_id: str = Field(..., description="Stable unique id for this issue instance (e.g. 'sp-d_duplicate_records_1')")
    rule_id: str = Field(..., description="The rule in the DQ rulepack that fired")
    rule_type: str
    sp_id: str = Field(..., description="The specialty pharmacy this issue applies to, e.g. 'SP-D'")
    severity: Severity
    title: str = Field(..., description="Short human-readable title, e.g. 'Duplicate records in SP-D'")
    description: str = Field(..., description="One-paragraph explanation for the analyst")
    affected_row_count: int = Field(0, description="How many rows this issue touches")
    affected_pct: float = Field(0.0, description="Pct of the SP's rows")
    example_rows: list[dict] = Field(default_factory=list, description="A few example rows (max 5) for the reviewer to eyeball")
    extra: dict = Field(default_factory=dict, description="Rule-specific context (e.g. detected_variants for enum rules)")


class IssueList(BaseModel):
    """The Reviewer's output."""
    run_id: str
    issues: list[Issue]
    dataset_summary: dict = Field(default_factory=dict, description="Row counts per SP, date range, etc.")

    def by_sp(self) -> dict[str, list[Issue]]:
        out: dict[str, list[Issue]] = {}
        for i in self.issues:
            out.setdefault(i.sp_id, []).append(i)
        return out
