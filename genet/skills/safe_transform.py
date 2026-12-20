"""safe_transform skill, Fixer's apply-with-diff capability."""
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
    params = {**(issue.extra or {}), "sp_id": issue.sp_id}
    after_df, change_summary = fn(df.copy(), params)
    rows_modified, changed_cols, sample_b, sample_a = _measure(before_df, after_df)

    diff = FixDiff(
        issue_id=issue.issue_id,
        fix_function=fn.__name__,
        sp_id=issue.sp_id,
        description=fix_catalog.fix_description_for(issue.rule_id),
        rows_before=len(before_df),
        rows_after=len(after_df),
        rows_removed=max(0, len(before_df) - len(after_df)),
        rows_added=max(0, len(after_df) - len(before_df)),
        rows_modified=rows_modified,
        sample_before=sample_b,
        sample_after=sample_a,
        column_changes={**change_summary, "columns_touched": changed_cols},
        reversible=True,
    )
    if rows_modified == 0 and diff.rows_removed == 0 and diff.rows_added == 0:
        diff.warnings.append("This fix would change nothing in the current data.")
    return after_df, diff


def _measure(before: pd.DataFrame, after: pd.DataFrame, n: int = 5):
    """Measure the change by comparing the two frames, not by trusting the fix's own summary.

    Returns (rows_modified, columns_touched, sample_before, sample_after).
    Same-length frames: cell-by-cell comparison, null-aware. Shorter after-frame: the
    removed rows are the sample (before) and their surviving twins are the sample (after).
    """
    if len(before) == len(after) and list(before.columns) == list(after.columns):
        b = before.reset_index(drop=True)
        a = after.reset_index(drop=True)
        diff_cells = ~((b == a) | (b.isna() & a.isna()))
        row_mask = diff_cells.any(axis=1)
        cols = [c for c in b.columns if diff_cells[c].any()]
        idx = list(row_mask[row_mask].index[:n])
        return int(row_mask.sum()), cols, b.loc[idx].to_dict("records"), a.loc[idx].to_dict("records")
    if len(after) < len(before) and "record_id" in before.columns:
        kept = before.drop_duplicates(subset=["record_id"], keep="first")
        dropped = before.loc[~before.index.isin(kept.index)].head(n)
        twins = kept[kept["record_id"].isin(dropped["record_id"])].drop_duplicates("record_id")
        return 0, [], dropped.to_dict("records"), twins.to_dict("records")
    return 0, [], before.head(n).to_dict("records"), after.head(n).to_dict("records")
