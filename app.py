"""Genet — Streamlit UI.
Run: streamlit run app.py
"""
from __future__ import annotations
import json
import pandas as pd
import streamlit as st

from genet.config import settings
from genet.orchestrator import flow
from genet.orchestrator.state import Stage, RunState
from genet.tools import audit_trail


st.set_page_config(page_title=f"{settings.APP_NAME} — {settings.APP_TAGLINE}", page_icon="π", layout="wide")


# ---------- session bootstrapping ----------

def get_state() -> RunState:
    if "run_state" not in st.session_state:
        st.session_state.run_state = flow.new_run()
    return st.session_state.run_state


def reset_state():
    st.session_state.run_state = flow.new_run()


# ---------- header ----------

st.markdown(f"""
<div style="display:flex; align-items:center; gap:12px; border-bottom:2px solid #1E40AF; padding-bottom:10px; margin-bottom:18px;">
  <div style="width:36px; height:36px; border-radius:8px; background:#1E40AF; color:white; display:flex; align-items:center; justify-content:center; font-weight:800;">π</div>
  <div>
    <div style="font-size:20px; font-weight:800; color:#0E2841;">{settings.APP_NAME}</div>
    <div style="font-size:12px; color:#49576F;">{settings.APP_TAGLINE}</div>
  </div>
</div>
""", unsafe_allow_html=True)

state = get_state()

# Sidebar: run info + reset
with st.sidebar:
    st.subheader("Run")
    st.caption(f"ID: `{state.run_id}`")
    st.caption(f"Stage: **{state.stage.value}**")
    if st.button("Start new run", use_container_width=True):
        reset_state()
        st.rerun()
    st.divider()
    st.subheader("Audit trail")
    events = audit_trail.read_audit(state.run_dir)
    st.caption(f"{len(events)} events")
    with st.expander("View last 10 events"):
        for e in events[-10:]:
            st.code(json.dumps(e, indent=2), language="json")


# ================================================================
# STAGE 1 — UPLOAD
# ================================================================
if state.stage == Stage.UPLOAD:
    st.subheader("Step 1 · Upload SP dispense files (.xlsx)")
    st.caption("Drop one or more Excel files from your specialty pharmacies. Genet will profile them, run the DQ rule pack, and propose a remediation plan.")

    files = st.file_uploader("Upload .xlsx files", type=["xlsx"], accept_multiple_files=True)
    col_a, col_b = st.columns([1, 3])
    with col_a:
        if st.button("Ingest and Review", type="primary", disabled=not files):
            with st.spinner("Ingesting files…"):
                flow.ingest_uploads(state, files)
            with st.spinner("Reviewer: profiling + running DQ rule pack…"):
                flow.run_reviewer(state)
            st.rerun()
    with col_b:
        if state.df_raw is not None:
            st.success(f"Loaded {len(state.df_raw):,} rows across {len(state.uploaded_filenames)} file(s).")


# ================================================================
# STAGE 2 — REVIEWED (show issues, button to run Planner)
# ================================================================
if state.stage == Stage.REVIEWED:
    st.subheader("Step 2 · Reviewer findings")
    il = state.issue_list
    if not il or not il.issues:
        st.success("No DQ issues detected. Nothing to remediate.")
        if st.button("Export cleaned data"):
            with st.spinner("Writing cleaned file…"):
                flow.auto_validate(state)
            st.rerun()
    else:
        st.caption(f"{len(il.issues)} issue(s) detected across {len(il.by_sp())} SP(s).")

        for issue in il.issues:
            sev_color = {"critical": "#B01C2E", "moderate": "#F59E0B", "minor": "#1E40AF"}.get(issue.severity, "#49576F")
            with st.container(border=True):
                c1, c2 = st.columns([0.1, 0.9])
                with c1:
                    st.markdown(f"<div style='background:{sev_color}; color:white; padding:4px 8px; border-radius:6px; font-size:10px; text-align:center; font-weight:700;'>{issue.severity.upper()}</div>", unsafe_allow_html=True)
                with c2:
                    st.markdown(f"**{issue.sp_id} · {issue.rule_id}** — {issue.affected_row_count} row(s), {issue.affected_pct}% of SP")
                    st.caption(issue.description)
                    if issue.example_rows:
                        with st.expander("Example rows"):
                            st.dataframe(pd.DataFrame(issue.example_rows), use_container_width=True)

        st.divider()
        if st.button("Plan remediation", type="primary"):
            with st.spinner("Planner: matching fixes, routing, ordering…"):
                flow.run_planner(state)
            st.rerun()


# ================================================================
# STAGE 3 — H1: PLAN APPROVAL
# ================================================================
if state.stage == Stage.H1_PENDING:
    st.subheader(f"Step 3 · HITL #1 — Approve the remediation plan")
    plan = state.plan
    if plan.feedback_round > 0:
        st.info(f"Plan regenerated after your feedback (round {plan.feedback_round}).")

    st.markdown(f"**Summary:** {plan.summary}")
    st.caption(f"{len(plan.auto_items())} auto-fix item(s) · {len(plan.email_items())} escalation email(s)")

    for i, item in enumerate(plan.items, 1):
        issue = next(iss for iss in state.issue_list.issues if iss.issue_id == item.issue_id)
        route_color = "#10D39E" if item.route == "route_a_fix" else "#F59E0B"
        route_label = "AUTO-FIX" if item.route == "route_a_fix" else "EMAIL SP"
        with st.container(border=True):
            c1, c2, c3 = st.columns([0.1, 0.7, 0.2])
            with c1:
                st.markdown(f"<div style='font-size:20px; font-weight:800; color:#0E2841; text-align:center;'>{i}</div>", unsafe_allow_html=True)
            with c2:
                st.markdown(f"**{issue.sp_id} · {issue.rule_id}**")
                st.caption(item.rationale or "(no rationale)")
            with c3:
                st.markdown(f"<div style='background:{route_color}; color:white; padding:4px 8px; border-radius:6px; font-size:10px; text-align:center; font-weight:700;'>{route_label}</div>", unsafe_allow_html=True)
                st.caption(f"Risk: {item.risk_score}/5")

    st.divider()
    col_a, col_b = st.columns(2)
    with col_a:
        if st.button("✓ Approve plan", type="primary", use_container_width=True):
            flow.h1_approve(state)
            st.rerun()
    with col_b:
        with st.expander("↺ Reject / modify with feedback"):
            feedback = st.text_area("Feedback to Planner (what to change)", placeholder="e.g. Please move the SP-H status issue up — it's blocking downstream work.")
            if st.button("Regenerate plan with feedback", disabled=not feedback.strip()):
                with st.spinner("Planner regenerating…"):
                    flow.h1_reject(state, feedback.strip())
                st.rerun()


# ================================================================
# STAGE 4 — EXECUTING (per-issue H2 gate)
# ================================================================
if state.stage == Stage.EXECUTING:
    st.subheader("Step 4 · Execute (HITL #2 per issue)")
    plan = state.plan
    remaining = [it for it in plan.items
                 if it.issue_id not in state.executed_issue_ids
                 and it.issue_id not in state.skipped_issue_ids]

    if not remaining:
        st.success(f"All {len(plan.items)} items handled. Running auto-validation…")
        with st.spinner("Re-running Reviewer against cleaned dataset…"):
            result = flow.auto_validate(state)
        st.session_state.validation_result = result
        st.rerun()
    else:
        item = remaining[0]
        issue = next(iss for iss in state.issue_list.issues if iss.issue_id == item.issue_id)
        st.caption(f"Issue {len(state.executed_issue_ids)+1} of {len(plan.items)} · {issue.sp_id} · {issue.rule_id}")

        # Prepare artifact on demand
        if item.route == "route_a_fix" and item.issue_id not in state.diffs:
            with st.spinner("Fixer: computing dry-run diff…"):
                flow.prepare_item(state, item)
        elif item.route == "route_b_email" and item.issue_id not in state.emails:
            with st.spinner("Messenger: drafting email…"):
                flow.prepare_item(state, item)

        if item.route == "route_a_fix":
            diff = state.diffs.get(item.issue_id)
            if diff is None or diff.fix_function == "(none)":
                st.warning("No auto-fix available for this rule — skipping to escalation.")
                flow.h2_skip(state, item, "no auto-fix")
                st.rerun()
            else:
                with st.container(border=True):
                    st.markdown(f"**{diff.description}**")
                    c1, c2, c3 = st.columns(3)
                    c1.metric("Rows before", diff.rows_before)
                    c2.metric("Rows after", diff.rows_after)
                    c3.metric("Rows removed / modified", f"{diff.rows_removed} / {diff.rows_modified}")
                    if diff.warnings:
                        for w in diff.warnings:
                            st.warning(w)
                    if diff.sample_before:
                        tab1, tab2 = st.tabs(["Before (sample)", "After (sample)"])
                        with tab1:
                            st.dataframe(pd.DataFrame(diff.sample_before), use_container_width=True)
                        with tab2:
                            st.dataframe(pd.DataFrame(diff.sample_after), use_container_width=True)
                    if diff.column_changes:
                        with st.expander("Technical diff"):
                            st.code(json.dumps(diff.column_changes, indent=2, default=str), language="json")

                col_a, col_b, col_c = st.columns(3)
                if col_a.button("✓ Approve and apply", type="primary", use_container_width=True):
                    flow.h2_approve_fix(state, item)
                    st.rerun()
                if col_b.button("↷ Skip this issue", use_container_width=True):
                    flow.h2_skip(state, item, "analyst skipped")
                    st.rerun()
                if col_c.button("✉ Escalate instead (email SP)", use_container_width=True):
                    item.route = "route_b_email"
                    state.diffs.pop(item.issue_id, None)
                    st.rerun()

        else:  # route_b_email
            draft = state.emails.get(item.issue_id)
            if draft is None:
                st.error("Could not draft email.")
            else:
                with st.container(border=True):
                    st.markdown(f"**To:** {draft.to_name} &lt;{draft.to}&gt;", unsafe_allow_html=True)
                    if draft.cc:
                        st.markdown(f"**Cc:** {', '.join(draft.cc)}")
                    st.markdown(f"**Subject:** {draft.subject}")
                    st.divider()
                    st.markdown(f"Hi {draft.to_name.split()[0]},\n\n{draft.body}\n\n{draft.signature}")
                    if draft.attachments:
                        st.caption("Attachments:")
                        for a in draft.attachments:
                            st.caption(f"  • `{a.filename}` — {a.description}")

                col_a, col_b = st.columns(2)
                if col_a.button("✉ Approve and send", type="primary", use_container_width=True):
                    flow.h2_approve_email(state, item)
                    st.rerun()
                if col_b.button("↷ Skip this issue", use_container_width=True):
                    flow.h2_skip(state, item, "analyst skipped")
                    st.rerun()


# ================================================================
# STAGE 5 — DONE
# ================================================================
if state.stage == Stage.DONE:
    st.subheader("Step 5 · Done")
    result = st.session_state.get("validation_result", {})
    if result.get("pass"):
        st.success("✓ Auto-validation passed — no DQ issues remain in the cleaned dataset.")
    else:
        st.warning(f"⚠ {result.get('remaining_issues', 0)} issue(s) still open after remediation:")
        for d in result.get("detail", []):
            st.caption(f"  • {d}")

    st.markdown(f"**Final dataset:** `{state.run_dir}/versions/cleaned_final.xlsx`")
    st.markdown(f"**Audit trail:** `{state.run_dir}/audit.jsonl`")
    st.markdown(f"**Emails sent:** `{state.run_dir}/emails/` (demo mode — written as .txt files)")

    cleaned_path = state.run_dir / "versions" / "cleaned_final.xlsx"
    if cleaned_path.exists():
        with open(cleaned_path, "rb") as f:
            st.download_button("Download cleaned dataset (.xlsx)", f, file_name="cleaned_final.xlsx", use_container_width=True)
