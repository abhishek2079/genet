"""dq_rulepack — loads DQ rules from YAML and runs them against a dataframe.

Runs deterministic rule-based checks. The Reviewer then wraps the results with
LLM-generated narrative (description, severity rationale).
"""
from __future__ import annotations
import re
import uuid
from datetime import datetime, date
import pandas as pd
import yaml

from ..config import settings
from ..models.issue import Issue


def load_rulepack() -> dict:
    with open(settings.DQ_RULEPACK_PATH) as f:
        return yaml.safe_load(f)


# ---------- individual rule runners ----------

def _rule_schema_shape(df: pd.DataFrame, params: dict) -> dict | None:
    expected = set(params["expected_columns"])
    actual = set(df.columns)
    missing = expected - actual
    extra = actual - expected
    if not missing and not extra:
        return None
    return {
        "affected_row_count": 0,
        "affected_pct": 0.0,
        "example_rows": [],
        "extra": {"missing_columns": sorted(missing), "extra_columns": sorted(extra)},
    }


_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_US_RE = re.compile(r"^\d{1,2}/\d{1,2}/\d{2,4}$")


def _rule_date_format_detect(df: pd.DataFrame, params: dict) -> dict | None:
    formats_seen = set()
    offenders = []
    for col in params["columns"]:
        if col not in df.columns:
            continue
        for v in df[col].dropna().astype(str).head(200):
            if _ISO_RE.match(v):
                formats_seen.add("ISO")
            elif _US_RE.match(v):
                formats_seen.add("US")
                offenders.append({col: v})
            else:
                formats_seen.add(f"OTHER:{v[:12]}")
                offenders.append({col: v})
    if len(formats_seen) <= 1 and "ISO" in formats_seen:
        return None
    return {
        "affected_row_count": len(offenders),
        "affected_pct": round(100 * len(offenders) / max(len(df), 1), 2),
        "example_rows": offenders[:5],
        "extra": {"formats_detected": sorted(formats_seen)},
    }


def _rule_duplicate_detect(df: pd.DataFrame, params: dict) -> dict | None:
    keys = params["key_columns"]
    if any(k not in df.columns for k in keys):
        return None
    dups = df[df.duplicated(subset=keys, keep=False)]
    if dups.empty:
        return None
    return {
        "affected_row_count": int(len(dups)),
        "affected_pct": round(100 * len(dups) / max(len(df), 1), 2),
        "example_rows": dups.head(5).to_dict(orient="records"),
        "extra": {"key_columns": keys, "n_duplicate_groups": int(dups[keys[0]].nunique())},
    }


def _rule_enum_canonicalize(df: pd.DataFrame, params: dict) -> dict | None:
    col = params["column"]
    canonical = set(params["canonical_values"])
    max_allowed = params.get("max_allowed_variants", 15)
    if col not in df.columns:
        return None
    values = df[col].dropna().astype(str).unique()
    non_canonical = [v for v in values if v not in canonical]
    if len(values) <= max_allowed and not non_canonical:
        return None
    offenders = df[df[col].isin(non_canonical)]
    return {
        "affected_row_count": int(len(offenders)),
        "affected_pct": round(100 * len(offenders) / max(len(df), 1), 2),
        "example_rows": offenders.head(5).to_dict(orient="records"),
        "extra": {
            "n_variants_seen": int(len(values)),
            "non_canonical_variants": sorted(non_canonical)[:20],
        },
    }


def _rule_referential_integrity(df: pd.DataFrame, params: dict) -> dict | None:
    cond = params["condition"]
    today = date.today()
    try:
        # Safe-ish eval scope
        local_env = {"df": df, "today": pd.Timestamp(today)}
        if "status" in cond and "ship_date.isnull()" in cond:
            mask = (df.get("status", pd.Series(dtype=object)).astype(str) == "Shipped") & (df.get("ship_date").isnull())
        elif "future" in cond or "> today" in cond:
            mask = pd.Series(False, index=df.index)
            for col in ["referral_date", "ship_date"]:
                if col in df.columns:
                    mask = mask | (pd.to_datetime(df[col], errors="coerce") > pd.Timestamp(today))
        elif "ship_date < referral_date" in cond:
            if "ship_date" in df.columns and "referral_date" in df.columns:
                mask = pd.to_datetime(df["ship_date"], errors="coerce") < pd.to_datetime(df["referral_date"], errors="coerce")
            else:
                mask = pd.Series(False, index=df.index)
        else:
            mask = pd.Series(False, index=df.index)
    except Exception:
        return None
    hits = df[mask]
    if hits.empty:
        return None
    return {
        "affected_row_count": int(len(hits)),
        "affected_pct": round(100 * len(hits) / max(len(df), 1), 2),
        "example_rows": hits.head(5).to_dict(orient="records"),
        "extra": {"condition": cond},
    }


RULE_RUNNERS = {
    "schema_validation": _rule_schema_shape,
    "date_format_detect": _rule_date_format_detect,
    "duplicate_detect": _rule_duplicate_detect,
    "enum_canonicalize": _rule_enum_canonicalize,
    "referential_integrity": _rule_referential_integrity,
}


# ---------- public entry point ----------

def run_rulepack(df: pd.DataFrame, sp_id: str) -> list[Issue]:
    """Run all rules in the pack against one SP's dataframe. Return Issue list."""
    pack = load_rulepack()
    issues: list[Issue] = []
    for rule in pack["rules"]:
        runner = RULE_RUNNERS.get(rule["type"])
        if runner is None:
            continue
        result = runner(df, rule.get("params", {}))
        if result is None:
            continue
        issues.append(Issue(
            issue_id=f"{sp_id.lower()}_{rule['id']}_{uuid.uuid4().hex[:6]}",
            rule_id=rule["id"],
            rule_type=rule["type"],
            sp_id=sp_id,
            severity=rule["severity"],
            title=f"{rule['description']} ({sp_id})",
            description=rule["description"],
            affected_row_count=result["affected_row_count"],
            affected_pct=result["affected_pct"],
            example_rows=result["example_rows"],
            extra=result["extra"],
        ))
    return issues
