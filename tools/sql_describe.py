"""sql_describe — profile a dataframe via DuckDB SQL. Used for heavier aggregates."""
from __future__ import annotations
import duckdb
import pandas as pd


def summarize_by_group(df: pd.DataFrame, group_col: str) -> pd.DataFrame:
    """Return rows-per-group summary."""
    con = duckdb.connect(":memory:")
    con.register("t", df)
    out = con.execute(f"""
        SELECT {group_col} AS grp,
               COUNT(*) AS n_rows
        FROM t
        GROUP BY grp
        ORDER BY n_rows DESC
    """).df()
    con.close()
    return out


def status_breakdown(df: pd.DataFrame, group_col: str = "sp_id") -> pd.DataFrame:
    """Count statuses by group (used by Reviewer to surface SP-specific weirdness)."""
    con = duckdb.connect(":memory:")
    con.register("t", df)
    out = con.execute(f"""
        SELECT {group_col} AS grp, status, COUNT(*) AS n
        FROM t
        GROUP BY grp, status
        ORDER BY grp, n DESC
    """).df()
    con.close()
    return out
