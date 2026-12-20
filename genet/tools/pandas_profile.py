"""pandas_profile — quick dataset profile returned as a dict."""
from __future__ import annotations
import pandas as pd


def profile_dataframe(df: pd.DataFrame, sp_id: str = "") -> dict:
    """Return a summary dict of a dataframe: shape, dtypes, null counts, sample."""
    return {
        "sp_id": sp_id,
        "n_rows": int(len(df)),
        "n_cols": int(df.shape[1]),
        "columns": list(df.columns),
        "dtypes": {c: str(df[c].dtype) for c in df.columns},
        "null_counts": {c: int(df[c].isnull().sum()) for c in df.columns},
        "unique_counts": {c: int(df[c].nunique(dropna=True)) for c in df.columns},
        "sample": df.head(3).to_dict(orient="records"),
    }
