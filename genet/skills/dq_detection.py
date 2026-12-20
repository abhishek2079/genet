"""dq_detection skill — runs the full rulepack, returns Issue list grouped by SP."""
from __future__ import annotations
import pandas as pd
from ..tools import dq_rulepack
from ..models.issue import Issue


def detect_issues(df: pd.DataFrame) -> list[Issue]:
    """Run the DQ rulepack per SP. df must have an 'sp_id' column (fix_schema_rename adds it)."""
    if "sp_id" not in df.columns:
        # Treat entire file as one unknown SP
        return dq_rulepack.run_rulepack(df, sp_id="UNKNOWN")
    out: list[Issue] = []
    for sp_id, sub in df.groupby("sp_id"):
        out.extend(dq_rulepack.run_rulepack(sub.reset_index(drop=True), sp_id=str(sp_id)))
    return out
