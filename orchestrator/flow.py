"""flow — deterministic orchestrator. Streamlit calls these functions to advance the state."""
from __future__ import annotations
import uuid
from datetime import datetime
from pathlib import Path
import pandas as pd

from ..config import settings
from ..agents.reviewer import ReviewerAgent
from ..agents.planner import PlannerAgent
from ..agents.fixer import FixerAgent
from ..agents.messenger import MessengerAgent
from ..tools import audit_trail, versioned_dataset, fix_functions
from ..models.issue import IssueList
from ..models.plan import RemediationPlan, PlanItem
from ..models.diff import FixDiff
from ..models.email import EmailDraft
from .state import RunState, Stage


# ---------- helpers ----------

def new_run() -> RunState:
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
    run_dir = settings.RUNS_DIR / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    audit_trail.log(run_dir, "run.created", run_id=run_id)
    return RunState(run_id=run_id, run_dir=run_dir)


def ingest_uploads(state: RunState, uploaded_files) -> RunState:
    """Read all uploaded .xlsx files into a single dataframe."""
    frames = []
    for uf in uploaded_files:
        bytes_path = state.run_dir / "uploads" / uf.name
        bytes_path.parent.mkdir(parents=True, exist_ok=True)
        with open(bytes_path, "wb") as f:
            f.write(uf.getbuffer() if hasattr(uf, "getbuffer") else uf.read())
        df = versioned_dataset.read_excel_all_sheets(bytes_path, sp_id_fallback="")
        state.uploaded_filenames.append(uf.name)
        frames.append(df)
    df_all = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

    # Apply schema rename immediately so downstream rules find canonical column names.
    df_all, _ = fix_functions.fix_schema_rename(df_all)
    state.df_raw = df_all
    state.df_current = df_all.copy()
    audit_trail.log(state.run_dir, "run.ingested",
                    n_files=len(uploaded_files), n_rows=len(df_all), columns=list(df_all.columns))
    return state


# ---------- stage transitions ----------

def run_reviewer(state: RunState) -> RunState:
    agent = ReviewerAgent()
    state.issue_list = agent.run(state.df_current, state.run_id, state.run_dir)
    state.stage = Stage.REVIEWED
    return state


def run_planner(state: RunState, feedback: str | None = None) -> RunState:
    agent = PlannerAgent()
    state.plan = agent.run(state.issue_list, state.run_dir, feedback=feedback)
    state.stage = Stage.H1_PENDING
    if feedback:
        state.h1_feedback_rounds.append(feedback)
    return state


def h1_approve(state: RunState) -> RunState:
    audit_trail.log(state.run_dir, "hitl.h1.approve",
                    n_items=len(state.plan.items) if state.plan else 0)
    state.stage = Stage.EXECUTING
    return state


def h1_reject(state: RunState, feedback: str) -> RunState:
    audit_trail.log(state.run_dir, "hitl.h1.reject", feedback=feedback)
    return run_planner(state, feedback=feedback)


# ---------- per-issue execute path (called from Streamlit loop) ----------

def prepare_item(state: RunState, item: PlanItem) -> tuple[FixDiff | None, EmailDraft | None]:
    """Build the artifact the analyst will approve at H2 for this issue."""
    issue = next((i for i in state.issue_list.issues if i.issue_id == item.issue_id), None)
    if issue is None:
        return None, None

    if item.route == "route_a_fix":
        fixer = FixerAgent()
        new_df, diff = fixer.dry_run(state.df_current, issue, state.run_dir)
        state.diffs[item.issue_id] = diff
        if new_df is not None:
            state.pending_df_after[item.issue_id] = new_df
        return diff, None

    else:  # route_b_email
        msgr = MessengerAgent()
        draft = msgr.draft(issue, state.run_dir)
        state.emails[item.issue_id] = draft
        return None, draft


def h2_approve_fix(state: RunState, item: PlanItem) -> RunState:
    """Commit the fix: promote pending_df_after to df_current, write version."""
    new_df = state.pending_df_after.pop(item.issue_id, None)
    if new_df is None:
        audit_trail.log(state.run_dir, "hitl.h2.fix.no_pending", issue_id=item.issue_id)
        return state
    state.df_current = new_df
    fixer = FixerAgent()
    version_label = f"v_{len(state.executed_issue_ids)+1}_{item.issue_id}"
    fixer.commit(new_df, state.run_dir, version_label)
    state.executed_issue_ids.append(item.issue_id)
    audit_trail.log(state.run_dir, "hitl.h2.fix.approved", issue_id=item.issue_id, version_label=version_label)
    return state


def h2_approve_email(state: RunState, item: PlanItem) -> RunState:
    """Send the email (write to runs/<run_id>/emails/)."""
    draft = state.emails.get(item.issue_id)
    if draft is None:
        return state
    MessengerAgent().send(draft, state.run_dir)
    state.executed_issue_ids.append(item.issue_id)
    audit_trail.log(state.run_dir, "hitl.h2.email.approved", issue_id=item.issue_id)
    return state


def h2_skip(state: RunState, item: PlanItem, reason: str) -> RunState:
    state.skipped_issue_ids.append(item.issue_id)
    audit_trail.log(state.run_dir, "hitl.h2.skipped", issue_id=item.issue_id, reason=reason)
    return state


def auto_validate(state: RunState) -> dict:
    """Re-run the Reviewer against the current dataset and report what's still open."""
    agent = ReviewerAgent()
    post = agent.run(state.df_current, state.run_id, state.run_dir)
    # Write final cleaned file
    versioned_dataset.write_versioned(state.df_current, state.run_dir, "cleaned_final")
    audit_trail.log(state.run_dir, "validation.completed", n_remaining_issues=len(post.issues))
    state.stage = Stage.DONE
    return {
        "remaining_issues": len(post.issues),
        "pass": len(post.issues) == 0,
        "detail": [i.title for i in post.issues],
    }
