"""FixDiff: the Fixer's output. Shown at H2 so the analyst approves the actual change."""
from __future__ import annotations
from pydantic import BaseModel, Field


class FixDiff(BaseModel):
    """What the Fixer is about to do to the working copy."""
    issue_id: str
    fix_function: str
    sp_id: str
    description: str = Field(..., description="Plain-English what-and-why for the analyst")

    rows_before: int
    rows_after: int
    rows_removed: int = 0
    rows_modified: int = 0
    rows_added: int = 0

    sample_before: list[dict] = Field(default_factory=list, description="Up to 5 example rows as they are now")
    sample_after: list[dict] = Field(default_factory=list, description="The same rows after the fix")

    column_changes: dict = Field(default_factory=dict, description="col -> {before_summary, after_summary}")
    warnings: list[str] = Field(default_factory=list)
    reversible: bool = True
