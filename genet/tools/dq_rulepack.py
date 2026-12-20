"""dq_rulepack, loads DQ rules from YAML and runs them against a dataframe.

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
    """Only fire on MISSING required columns. Extra columns are informational, not a DQ issue."""
    expected = set(params["expected_columns"])
    actual = set(df.columns)
    missing = expected - actual
    if not missing:
        return None
    return {
        "affected_row_count": 0,
        "affected_pct": 0.0,
        "example_rows": [],
        "extra": {"missing_columns": sorted(missing)},
    }


_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_US_RE = re.compile(r"^\d{1,2}/\d{1,2}/\d{2,4}$")


def _rule_date_format_detect(df: pd.DataFrame, params: dict) -> dict | None:
    """Flag any non-ISO date value. Scans every row; counts distinct ROWS affected."""
    formats_seen: set[str] = set()
    offender_idx: set = set()
    examples: list[dict] = []
    for col in params["columns"]:
        if col not in df.columns:
            continue
        for idx, v in df[col].dropna().astype(str).items():
            if _ISO_RE.match(v):
                formats_seen.add("ISO")
                continue
            formats_seen.add("US" if _US_RE.match(v) else f"OTHER:{v[:12]}")
            offender_idx.add(idx)
            if len(examples) < 5:
                examples.append({col: v})
    if not offender_idx:
        return None
    return {
        "affected_row_count": len(offender_idx),
        "affected_pct": round(100 * len(offender_idx) / max(len(df), 1), 2),
        "example_rows": examples,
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
    """Fire only when distinct variant count exceeds max_allowed.
    Use fuzzy matching so case/whitespace/punctuation variants don't count as separate.
    Affected rows = rows whose value has no close match in the canonical set.
    """
    from difflib import get_close_matches

    col = params["column"]
    canonical_list = list(params["canonical_values"])
    canonical_norm = {_normalize_enum(c): c for c in canonical_list}
    max_allowed = params.get("max_allowed_variants", 15)

    if col not in df.columns:
        return None

    values = df[col].dropna().astype(str).unique()
    if len(values) <= max_allowed:
        return None

    # Classify each variant as canonical / fuzzy-matchable / unmatched
    unmatched = []
    fuzzy_mapped = []
    for v in values:
        vn = _normalize_enum(v)
        if vn in canonical_norm:
            continue  # exact (normalized) match
        match = get_close_matches(vn, list(canonical_norm.keys()), n=1, cutoff=0.75)
        if match:
            fuzzy_mapped.append((v, canonical_norm[match[0]]))
        else:
            unmatched.append(v)

    offenders = df[df[col].isin(unmatched)] if unmatched else df.iloc[:0]

    return {
        "affected_row_count": int(len(offenders)),
        "affected_pct": round(100 * len(offenders) / max(len(df), 1), 2),
        "example_rows": offenders.head(5).to_dict(orient="records"),
        "extra": {
            "n_variants_seen": int(len(values)),
            "max_allowed": max_allowed,
            "n_fuzzy_mapped_variants": len(fuzzy_mapped),
            "n_unmatched_variants": len(unmatched),
            "unmatched_variants": sorted(unmatched)[:20],
            "fuzzy_mapping_examples": fuzzy_mapped[:10],
        },
    }


def _normalize_enum(v: str) -> str:
    """Lowercase, strip, collapse whitespace and underscores for fuzzy matching."""
    s = str(v).strip().lower()
    for ch in ["_", "-", ".", ","]:
        s = s.replace(ch, " ")
    return " ".join(s.split())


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
