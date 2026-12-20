"""fix_functions, the deterministic Python functions that the Fixer can call.

Each function takes (df, params) -> (new_df, change_summary) and makes NO
assumptions about state outside its arguments. Deterministic by construction.
"""
from __future__ import annotations
import pandas as pd
from difflib import get_close_matches


# ---------- helpers ----------

def _sample_before_after(before: pd.DataFrame, after: pd.DataFrame, n: int = 5) -> tuple[list[dict], list[dict]]:
    """Return matching example rows before and after. Falls back to head() if indices diverge."""
    try:
        common_idx = before.index.intersection(after.index)[:n]
        return before.loc[common_idx].to_dict("records"), after.loc[common_idx].to_dict("records")
    except Exception:
        return before.head(n).to_dict("records"), after.head(n).to_dict("records")


# ---------- fix functions ----------

def fix_schema_rename(df: pd.DataFrame, params: dict | None = None) -> tuple[pd.DataFrame, dict]:
    """Rename common variant columns to canonical names; add missing columns as null."""
    ALIASES = {
        # Date columns
        "rx_date": "ship_date", "dispense_date": "ship_date",
        # Patient
        "patient": "patient_id", "patientid": "patient_id",
        # SP (handle common pharma dataset names)
        "sp": "sp_id", "sp_name": "sp_id", "sp_code": "sp_id",
        "specialty_pharmacy": "sp_id", "specialtypharmacy": "sp_id",
        # Record
        "record": "record_id",
        # Payer
        "payer": "payer_type",
        # Copay, the PharmaAI take-home uses patient_copay_usd
        "copay": "copay_amount", "patient_copay_usd": "copay_amount",
        "patient_copay": "copay_amount", "copay_usd": "copay_amount",
        # NPI
        "npi": "prescriber_npi", "hcp_npi": "prescriber_npi",
    }
    EXPECTED = ["patient_id", "sp_id", "record_id", "referral_date", "ship_date",
                "status", "status_reason", "payer_type", "copay_amount", "prescriber_npi"]
    renamed = {}
    df = df.copy()
    for src, dst in ALIASES.items():
        if src in df.columns and dst not in df.columns:
            df.rename(columns={src: dst}, inplace=True)
            renamed[src] = dst
    added = []
    for col in EXPECTED:
        if col not in df.columns:
            df[col] = pd.NA
            added.append(col)
    return df, {"renamed": renamed, "added_columns": added}


def fix_normalize_dates(df: pd.DataFrame, params: dict | None = None) -> tuple[pd.DataFrame, dict]:
    """Coerce date columns to ISO (YYYY-MM-DD). Try ISO first, fall back to US.

    Only rows whose value is not already ISO are touched. Returns per-column and
    total counts of values actually rewritten.
    """
    df = df.copy()
    cols = (params or {}).get("columns") or ["referral_date", "status_date", "ship_date"]
    sp_id = (params or {}).get("sp_id")
    scope = (df["sp_id"] == sp_id) if (sp_id and "sp_id" in df.columns) else pd.Series(True, index=df.index)
    normalized = {}
    total = 0
    for c in cols:
        if c not in df.columns:
            continue
        orig = df[c]
        as_text = orig.astype("string")
        iso = pd.to_datetime(as_text, format="%Y-%m-%d", errors="coerce")
        us = pd.to_datetime(as_text, format="%m/%d/%Y", errors="coerce")
        general = pd.to_datetime(as_text, errors="coerce")
        combined = iso.fillna(us).fillna(general)
        new_text = combined.dt.strftime("%Y-%m-%d").astype("string")
        # A value is "changed" only if it was non-null, parsed, and the text differs
        changed_mask = scope & as_text.notna() & combined.notna() & (new_text != as_text)
        unparseable = int((scope & as_text.notna() & combined.isna()).sum())
        df.loc[changed_mask, c] = new_text[changed_mask]
        n = int(changed_mask.sum())
        total += n
        normalized[c] = {"rows_changed": n, "unparseable_left_as_is": unparseable}
    return df, {"normalized": normalized, "rows_changed": total}


def fix_drop_duplicates(df: pd.DataFrame, params: dict | None = None) -> tuple[pd.DataFrame, dict]:
    """Drop duplicate rows based on key columns, keeping first occurrence."""
    keys = (params or {}).get("key_columns") or ["record_id"]
    before = len(df)
    deduped = df.drop_duplicates(subset=keys, keep="first")
    return deduped.reset_index(drop=True), {
        "key_columns": keys,
        "rows_before": before,
        "rows_after": len(deduped),
        "rows_removed": before - len(deduped),
    }


def fix_canonicalize_enum(df: pd.DataFrame, params: dict | None = None) -> tuple[pd.DataFrame, dict]:
    """Map status_reason variants to canonical set via fuzzy match."""
    col = (params or {}).get("column", "status_reason")
    canonical = (params or {}).get("canonical_values") or [
        "Pending PA", "PA Approved", "PA Denied", "Awaiting Patient", "Shipped",
        "Cancelled by HCP", "Cancelled by Patient", "Insurance Denied",
        "High Copay", "Physician Decision",
    ]
    if col not in df.columns:
        return df, {"mapped": 0}
    df = df.copy()
    mapping = {}
    for v in df[col].dropna().astype(str).unique():
        if v in canonical:
            mapping[v] = v
            continue
        match = get_close_matches(v, canonical, n=1, cutoff=0.6)
        mapping[v] = match[0] if match else v  # keep original if no reasonable match
    df[col] = df[col].astype(str).map(mapping).where(df[col].notna(), df[col])
    n_mapped = sum(1 for src, dst in mapping.items() if src != dst)
    return df, {
        "n_variants_mapped": n_mapped,
        "mapping": {src: dst for src, dst in mapping.items() if src != dst},
    }
