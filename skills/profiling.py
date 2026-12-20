"""profiling skill — gives the Reviewer a one-call dataset summary."""
from __future__ import annotations
import pandas as pd
from ..tools import pandas_profile, sql_describe


def summarize(df: pd.DataFrame) -> dict:
    """Return a Reviewer-friendly summary dict."""
    out = pandas_profile.profile_dataframe(df)
    if "sp_id" in df.columns:
        try:
            out["rows_per_sp"] = sql_describe.summarize_by_group(df, "sp_id").to_dict(orient="records")
        except Exception:
            pass
    if "status" in df.columns and "sp_id" in df.columns:
        try:
            out["status_by_sp"] = sql_describe.status_breakdown(df).to_dict(orient="records")
        except Exception:
            pass
    return out
