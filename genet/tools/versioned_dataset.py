"""versioned_dataset — read raw uploads; write cleaned versions to runs/<run_id>/."""
from __future__ import annotations
from pathlib import Path
import pandas as pd


EXPECTED_COLUMNS = {
    "patient_id", "sp_id", "sp_code",
    "record_id", "referral_date", "ship_date", "status_date",
    "status", "status_reason",
    "payer_type", "copay_amount", "patient_copay_usd",
    "prescriber_npi",
}


def _try_read_sheet(xls: pd.ExcelFile, sheet: str) -> pd.DataFrame | None:
    """Try reading a sheet with header=0..4. Pick the header row that matches the most expected columns."""
    best_df: pd.DataFrame | None = None
    best_score = 0
    for header_row in range(0, 5):
        try:
            df = pd.read_excel(xls, sheet_name=sheet, header=header_row)
        except Exception:
            continue
        cols = {str(c).strip().lower() for c in df.columns}
        score = len(cols & EXPECTED_COLUMNS)
        if score > best_score:
            best_score = score
            best_df = df
    # Only return if at least 3 expected columns matched
    if best_score >= 3:
        return best_df
    return None


def read_excel_all_sheets(path: str | Path, sp_id_fallback: str = "") -> pd.DataFrame:
    """Read every sheet; keep only the ones that look like dispense data; concat them."""
    path = Path(path)
    xls = pd.ExcelFile(path)
    data_frames = []
    for sheet in xls.sheet_names:
        df = _try_read_sheet(xls, sheet)
        if df is None:
            continue
        # Normalize column names: strip whitespace, lowercase (keep order)
        df = df.rename(columns={c: str(c).strip() for c in df.columns})
        if "sp_id" not in df.columns and "sp_code" not in df.columns and sp_id_fallback:
            df["sp_id"] = sp_id_fallback
        data_frames.append(df)

    if not data_frames:
        # Fallback: read first sheet as-is, caller will debug
        return pd.read_excel(xls, sheet_name=0)

    out = pd.concat(data_frames, ignore_index=True)
    return out


def write_versioned(df: pd.DataFrame, run_dir: Path, version_label: str) -> Path:
    """Write a dataframe as .xlsx under runs/<run_id>/versions/."""
    v_dir = run_dir / "versions"
    v_dir.mkdir(parents=True, exist_ok=True)
    out_path = v_dir / f"{version_label}.xlsx"
    df.to_excel(out_path, index=False)
    return out_path
