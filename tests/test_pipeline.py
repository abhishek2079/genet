"""Tests for the deterministic layer. No API key or network needed.

Run:  LLM_PROVIDER=offline pytest -q
Each test builds a small frame with defects injected at a KNOWN count, then
checks the pipeline finds exactly that many, fixes them, and leaves clean data alone.
"""
import os
os.environ["LLM_PROVIDER"] = "offline"

import pandas as pd
import pytest

from genet.models.issue import Issue
from genet.skills import dq_detection, safe_transform
from genet.tools import fix_functions
from genet.agents.base import LLMClient


def _clean(n_per_sp=40, sps=("SP-A", "SP-B", "SP-C")) -> pd.DataFrame:
    rows = []
    for sp in sps:
        for i in range(n_per_sp):
            rows.append({
                "sp_id": sp, "record_id": f"{sp}-{i:04d}", "patient_id": f"P{i}",
                "referral_date": f"2026-05-{(i % 27) + 1:02d}",
                "status_date": f"2026-06-{(i % 27) + 1:02d}",
                "status": "Shipped", "status_reason": "Refill", "payer_type": "Commercial",
                "ship_date": f"2026-06-{(i % 27) + 1:02d}", "copay_amount": 10.0,
                "prescriber_npi": 1000000000 + i,
            })
    return pd.DataFrame(rows)


def _issues(df):
    return {(i.sp_id, i.rule_id): i for i in dq_detection.detect_issues(df)}


def test_clean_data_raises_no_issues():
    assert dq_detection.detect_issues(_clean()) == []


def test_us_dates_detected_per_row_and_fixed_only_for_that_sp():
    df = _clean()
    b = df.sp_id == "SP-B"
    df.loc[b, "referral_date"] = pd.to_datetime(df.loc[b, "referral_date"]).dt.strftime("%m/%d/%Y")
    iss = _issues(df)[("SP-B", "date_format_variance")]
    assert iss.affected_row_count == 40          # 40 rows, not 40 cells x columns

    new, diff = safe_transform.dry_run(df, iss)
    assert diff.rows_modified == 40 and diff.rows_removed == 0
    assert diff.column_changes["columns_touched"] == ["referral_date"]
    assert (new.loc[b, "referral_date"].str.match(r"^\d{4}-\d{2}-\d{2}$")).all()
    assert dq_detection.detect_issues(new) == []


def test_date_fix_does_not_touch_other_sps():
    df = _clean()
    df.loc[df.sp_id == "SP-B", "ship_date"] = "06/05/2026"
    df.loc[df.sp_id == "SP-C", "ship_date"] = "06/05/2026"   # also bad, but not in this issue
    iss = _issues(df)[("SP-B", "date_format_variance")]
    new, diff = safe_transform.dry_run(df, iss)
    assert diff.rows_modified == 40
    assert (new.loc[new.sp_id == "SP-C", "ship_date"] == "06/05/2026").all()


def test_dedupe_removes_exact_count_and_keeps_first():
    df = _clean()
    dup = df[df.sp_id == "SP-A"].head(5)
    df = pd.concat([df, dup], ignore_index=True)
    iss = _issues(df)[("SP-A", "duplicate_records")]
    new, diff = safe_transform.dry_run(df, iss)
    assert diff.rows_removed == 5 and diff.rows_after == len(df) - 5
    assert new.record_id.is_unique


def test_shipped_without_ship_date_has_no_autofix_and_escalates():
    df = _clean()
    df.loc[df.sp_id == "SP-C", "ship_date"] = None
    iss = _issues(df)[("SP-C", "shipped_without_ship_date")]
    assert iss.severity == "critical"
    new, diff = safe_transform.dry_run(df, iss)
    assert new is None and "Escalate" in diff.description   # never invents a ship date


def test_unparseable_dates_are_left_alone_not_guessed():
    df = _clean()
    df.loc[0, "referral_date"] = "sometime in May"
    new, summary = fix_functions.fix_normalize_dates(df, {})
    assert new.loc[0, "referral_date"] == "sometime in May"
    assert summary["normalized"]["referral_date"]["unparseable_left_as_is"] == 1


def test_fix_is_idempotent():
    df = _clean()
    df.loc[df.sp_id == "SP-B", "ship_date"] = "06/05/2026"
    once, _ = fix_functions.fix_normalize_dates(df, {})
    twice, s2 = fix_functions.fix_normalize_dates(once, {})
    assert once.equals(twice) and s2["rows_changed"] == 0


def test_missing_required_column_is_flagged():
    df = _clean().drop(columns=["status"])
    assert any(r == "schema_shape" for (_, r) in _issues(df))


def test_offline_mode_makes_no_model_call():
    with pytest.raises(RuntimeError):
        LLMClient().complete("s", "u")
