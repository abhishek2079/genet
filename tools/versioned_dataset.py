"""versioned_dataset — read raw uploads; write cleaned versions to runs/<run_id>/."""
from __future__ import annotations
from pathlib import Path
import pandas as pd


def read_excel_all_sheets(path: str | Path, sp_id_fallback: str = "") -> pd.DataFrame:
    """Read all sheets of an .xlsx and concatenate. Adds sp_id col if missing."""
    path = Path(path)
    xls = pd.ExcelFile(path)
    frames = []
    for sheet in xls.sheet_names:
        df = pd.read_excel(xls, sheet_name=sheet)
        if "sp_id" not in df.columns and sp_id_fallback:
            df["sp_id"] = sp_id_fallback
        frames.append(df)
    out = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    return out


def write_versioned(df: pd.DataFrame, run_dir: Path, version_label: str) -> Path:
    """Write a dataframe as .xlsx under runs/<run_id>/versions/."""
    v_dir = run_dir / "versions"
    v_dir.mkdir(parents=True, exist_ok=True)
    out_path = v_dir / f"{version_label}.xlsx"
    df.to_excel(out_path, index=False)
    return out_path
