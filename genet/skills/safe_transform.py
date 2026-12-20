"""safe_transform skill — Fixer's apply-with-diff capability."""
from __future__ import annotations
import pandas as pd
from ..tools import fix_catalog, fix_functions
from ..models.issue import Issue
from ..models.diff import FixDiff


def dry_run(df: pd.DataFrame, issue: Issue) -> tuple[pd.DataFrame | None, FixDiff]:
    """Apply the fix on a copy; return (new_df, FixDiff). new_df=None if no auto-fix exists."""
    fn = fix_catalog.fix_function_for(issue.rule_id)
    if fn is None:
        diff = FixDiff(
            issue_id=issue.issue_id,
            fix_function="(none)",
            sp_id=issue.sp_id,
            description=f"No auto-fix exists for rule '{issue.rule_id}'. Escalate to data lead.",
            rows_before=len(df), rows_after=len(df),
            reversible=False,
            warnings=["No fix function registered"],
        )
        return None, diff

    before_df = df.copy()
    after_df, change_summary = fn(df.copy(), issue.extra or {})
    sample_b, sample_a = _match_samples(before_df, after_df)

    diff = FixDiff(
        issue_id=issue.issue_id,
        fix_function=fn.__name__,
        sp_id=issue.sp_id,
        description=fix_catalog.fix_description_for(issue.rule_id),
        rows_before=len(before_df),
        rows_after=len(after_df),
        rows_removed=max(0, len(before_df) - len(after_df)),
        rows_added=max(0, len(after_df) - len(before_df)),
        rows_modified=change_summary.get("rows_changed", 0) or change_summary.get("n_variants_mapped", 0),
        sample_before=sample_b,
        sample_after=sample_a,
        column_changes=change_summary,
        reversible=True,
    )
    return after_df, diff


def _match_samples(before: pd.DataFrame, after: pd.DataFrame, n: int = 5) -> tuple[list[dict], list[dict]]:
    try:
        common = before.index.intersection(after.index)[:n]
        return before.loc[common].to_dict("records"), after.loc[common].to_dict("records")
    except Exception:
        return before.head(n).to_dict("records"), after.head(n).to_dict("records")
