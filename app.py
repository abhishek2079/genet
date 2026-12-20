"""Genet, Streamlit UI.
Run: streamlit run app.py
"""
from __future__ import annotations
import json
import pandas as pd
import streamlit as st

from genet.config import settings
from genet.orchestrator import flow
from genet.orchestrator.state import Stage, RunState
from genet.tools import audit_trail, fix_catalog, email_draft


st.set_page_config(page_title=f"{settings.APP_NAME}, {settings.APP_TAGLINE}", page_icon="🤖", layout="wide")


# ---------- session bootstrapping ----------

def get_state() -> RunState:
    if "run_state" not in st.session_state:
        st.session_state.run_state = flow.new_run()
    return st.session_state.run_state


def reset_state():
    st.session_state.run_state = flow.new_run()


# ---------- header ----------

AGENT_ICON_SVG = """
<svg width="36" height="36" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
  <rect x="4" y="7" width="16" height="12" rx="3" fill="white" opacity="0.98"/>
  <circle cx="12" cy="4" r="1.2" fill="white"/>
  <line x1="12" y1="5.2" x2="12" y2="7" stroke="white" stroke-width="1.2"/>
  <circle cx="9" cy="12" r="1.6" fill="#1E40AF"/>
  <circle cx="15" cy="12" r="1.6" fill="#1E40AF"/>
  <rect x="9" y="15" width="6" height="1.4" rx="0.7" fill="#1E40AF"/>
  <rect x="2" y="12" width="2" height="2.5" rx="0.5" fill="white"/>
  <rect x="20" y="12" width="2" height="2.5" rx="0.5" fill="white"/>
</svg>
"""

st.markdown(f"""
<div style="display:flex; align-items:center; gap:12px; border-bottom:2px solid #1E40AF; padding-bottom:10px; margin-bottom:18px;">
  <div style="width:44px; height:44px; border-radius:10px; background:#1E40AF; display:flex; align-items:center; justify-content:center;">
    {AGENT_ICON_SVG}
  </div>
  <div>
    <div style="font-size:22px; font-weight:800; color:#0E2841;">{settings.APP_NAME}</div>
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


# ---------- helpers ----------

def _default_rationale(item, issue) -> str:
    """Fallback rationale when the Planner LLM didn't fill one in."""
    if item.route == "route_a_fix":
        fn = item.fix_function or "a registered fix function"
        return (
            f"Deterministic fix exists for this rule (`{fn}`). Risk {item.risk_score}/5. "
            f"Applies to {issue.affected_row_count} row(s) at {issue.sp_id}. "
            f"Safe to auto-apply after HITL #2 reviews the dry-run diff."
        )
    return (
        f"No safe auto-fix for this rule. Needs SP coordination. "
        f"Messenger will draft an email to the {issue.sp_id} data lead with example rows attached; "
        f"HITL #2 reviews before send."
    )


def render_flow_diagram(active_stage: str):
    """Horizontal step strip. Highlights the current stage."""
    steps = [
        ("upload", "📄", "Upload", "Excel dispense files"),
        ("review", "🔍", "Review", "DQ rule pack detects issues"),
        ("plan", "🧠", "Plan", "Planner routes each issue"),
        ("h1", "👤", "HITL 1", "Approve the plan"),
        ("execute", "⚙", "Execute", "Fix OR email per issue"),
        ("h2", "👤", "HITL 2", "Approve each change"),
        ("done", "✅", "Done", "Cleaned data + audit"),
    ]
    active_map = {
        Stage.UPLOAD.value: "upload",
        Stage.REVIEWED.value: "review",
        Stage.H1_PENDING.value: "h1",
        Stage.EXECUTING.value: "execute",
        Stage.DONE.value: "done",
    }
    active_key = active_map.get(active_stage, "upload")
    html_parts = ['<div style="display:flex; align-items:stretch; gap:0; margin:10px 0 20px 0; overflow-x:auto; padding:4px;">']
    found_active = False
    for i, (key, icon, title, caption) in enumerate(steps):
        is_active = key == active_key
        if is_active:
            found_active = True
        is_past = not found_active and not is_active
        bg = "#1E40AF" if is_active else ("#E6FAF3" if is_past else "#F3F5FA")
        fg = "white" if is_active else ("#047857" if is_past else "#49576F")
        subcolor = "rgba(255,255,255,0.85)" if is_active else ("#047857" if is_past else "#94A3B8")
        border = "2px solid #1E40AF" if is_active else "1px solid #E2E8F0"
        html_parts.append(f"""
        <div style="flex:1; min-width:120px; background:{bg}; color:{fg}; border:{border}; border-radius:10px; padding:10px 8px; text-align:center;">
          <div style="font-size:18px; line-height:1;">{icon}</div>
          <div style="font-size:11px; font-weight:800; letter-spacing:0.04em; text-transform:uppercase; margin-top:4px;">{title}</div>
          <div style="font-size:9.5px; color:{subcolor}; margin-top:2px; line-height:1.3;">{caption}</div>
        </div>""")
        if i < len(steps) - 1:
            arrow_color = "#94A3B8" if not is_active else "#1E40AF"
            html_parts.append(f'<div style="display:flex; align-items:center; padding:0 3px; color:{arrow_color}; font-size:18px;">›</div>')
    html_parts.append("</div>")
    st.markdown("".join(html_parts), unsafe_allow_html=True)


# ================================================================
# STAGE 1, UPLOAD
# ================================================================
if state.stage == Stage.UPLOAD:
    render_flow_diagram(state.stage.value)
    st.subheader("Step 1 · Upload SP dispense files (.xlsx)")
    st.caption("Drop one or more Excel files from your specialty pharmacies. Genet will profile them, run the DQ rule pack, and propose a remediation plan.")

    files = st.file_uploader("Upload .xlsx files", type=["xlsx"], accept_multiple_files=True)
    col_a, col_b = st.columns([1, 3])
    with col_a:
        if st.button("Ingest and Review", type="primary", disabled=not files):
            with st.spinner("Ingesting files…"):
                flow.ingest_uploads(state, files)
            with st.spinner("Reviewer: running the rule pack, then asking the model to write up findings (can take 10 to 20 seconds)…"):
                flow.run_reviewer(state)
            st.rerun()
    with col_b:
        if state.df_raw is not None:
            st.success(f"Loaded {len(state.df_raw):,} rows across {len(state.uploaded_filenames)} file(s).")


# ================================================================
# STAGE 2, REVIEWED (show issues, button to run Planner)
# ================================================================
if state.stage == Stage.REVIEWED:
    render_flow_diagram(state.stage.value)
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
                    st.markdown(f"**{issue.sp_id} · {issue.rule_id}** · {issue.affected_row_count} row(s), {issue.affected_pct}% of SP")
                    st.caption(issue.description)
                    if issue.example_rows:
                        with st.expander("Example rows"):
                            st.dataframe(pd.DataFrame(issue.example_rows), use_container_width=True)

        st.divider()
        if st.button("Plan remediation", type="primary"):
            with st.spinner("Planner: routing is instant; the model is writing the rationale (10 to 20 seconds)…"):
                flow.run_planner(state)
            st.rerun()


# ================================================================
# STAGE 3, H1: PLAN APPROVAL
# ================================================================
if state.stage == Stage.H1_PENDING:
    render_flow_diagram(state.stage.value)
    st.subheader(f"Step 3 · HITL #1, Approve the remediation plan")
    plan = state.plan
    if plan.feedback_round > 0:
        st.info(f"Plan regenerated after your feedback (round {plan.feedback_round}).")

    # Summary + quick counts
    st.markdown(f"**Plan summary:** {plan.summary}")

    c_a, c_b, c_c = st.columns(3)
    c_a.metric("Total items", len(plan.items))
    c_b.metric("Auto-fix (Route A)", len(plan.auto_items()))
    c_c.metric("Escalation emails (Route B)", len(plan.email_items()))

    st.divider()
    st.markdown("**Plan details (one card per issue):**")

    # Load lookups for richer per-item detail
    try:
        contact_book_data = email_draft.load_contact_book().get("contacts", {})
    except Exception:
        contact_book_data = {}

    for i, item in enumerate(plan.items, 1):
        issue = next(iss for iss in state.issue_list.issues if iss.issue_id == item.issue_id)
        route_color = "#10D39E" if item.route == "route_a_fix" else "#F59E0B"
        route_label = "AUTO-FIX" if item.route == "route_a_fix" else "EMAIL SP DATA LEAD"
        sev_color = {"critical": "#B01C2E", "moderate": "#F59E0B", "minor": "#1E40AF"}.get(issue.severity, "#49576F")

        with st.container(border=True):
            # Top row: number, title, route badge
            c1, c2, c3 = st.columns([0.07, 0.68, 0.25])
            with c1:
                st.markdown(f"<div style='font-size:22px; font-weight:800; color:#0E2841; text-align:center; padding-top:4px;'>{i}</div>", unsafe_allow_html=True)
            with c2:
                st.markdown(f"**{issue.sp_id} · {issue.rule_id}**")
                sev_pill = f"<span style='background:{sev_color}; color:white; padding:2px 7px; border-radius:999px; font-size:9px; font-weight:700;'>{issue.severity.upper()}</span>"
                st.markdown(f"{sev_pill} · {issue.affected_row_count} row(s), {issue.affected_pct}% of SP", unsafe_allow_html=True)
            with c3:
                st.markdown(f"<div style='background:{route_color}; color:white; padding:6px 10px; border-radius:6px; font-size:10px; text-align:center; font-weight:700;'>{route_label}</div>", unsafe_allow_html=True)
                st.caption(f"Risk: {item.risk_score}/5")

            # Issue description (short)
            if issue.description:
                st.caption(f"**Issue:** {issue.description}")

            # Rationale
            rat = item.rationale or _default_rationale(item, issue)
            st.markdown(f"**Planner rationale:** {rat}")

            # Route specifics
            if item.route == "route_a_fix":
                fn_name = item.fix_function or "(none)"
                try:
                    fn_desc = fix_catalog.fix_description_for(issue.rule_id) or ""
                except Exception:
                    fn_desc = ""
                st.markdown(f"**Fix function:** `{fn_name}`")
                if fn_desc:
                    st.caption(f"What it does: {fn_desc}")
            else:
                sp = item.email_to_sp or issue.sp_id
                contact = contact_book_data.get(sp, {})
                lead = contact.get("name", "Data Lead")
                email = contact.get("email", f"data-lead@{sp.lower()}.example")
                st.markdown(f"**Email recipient:** {lead} &lt;{email}&gt; (data lead at {sp})", unsafe_allow_html=True)
                st.caption("The Messenger agent will draft the email; you approve it at HITL #2 before anything is sent.")

            if item.depends_on:
                st.caption(f"Depends on: {', '.join(item.depends_on)}")

    st.divider()
    col_a, col_b = st.columns(2)
    with col_a:
        if st.button("✓ Approve plan", type="primary", use_container_width=True):
            flow.h1_approve(state)
            st.rerun()
    with col_b:
        with st.expander("↺ Reject / modify with feedback"):
            feedback = st.text_area(
                "Feedback to Planner (what to change)",
                placeholder="e.g. Please move the SP-H status issue up. Prefer escalating SP-D dedup instead of auto-fixing.",
            )
            if st.button("Regenerate plan with feedback", disabled=not feedback.strip()):
                with st.spinner("Planner regenerating…"):
                    flow.h1_reject(state, feedback.strip())
                st.rerun()


# ================================================================
# STAGE 4, EXECUTING (per-issue H2 gate)
# ================================================================
if state.stage == Stage.EXECUTING:
    render_flow_diagram(state.stage.value)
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
                st.warning("No auto-fix available for this rule. Skipping to escalation.")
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
                            st.caption(f"  • `{a.filename}` · {a.description}")

                col_a, col_b = st.columns(2)
                if col_a.button("✉ Approve and send", type="primary", use_container_width=True):
                    flow.h2_approve_email(state, item)
                    st.rerun()
                if col_b.button("↷ Skip this issue", use_container_width=True):
                    flow.h2_skip(state, item, "analyst skipped")
                    st.rerun()


# ================================================================
# STAGE 5, DONE
# ================================================================
if state.stage == Stage.DONE:
    render_flow_diagram(state.stage.value)
    st.subheader("Step 5 · Done")
    result = st.session_state.get("validation_result", {})
    if result.get("pass"):
        st.success("✓ Auto-validation passed. No DQ issues remain in the cleaned dataset.")
    else:
        st.warning(f"⚠ {result.get('remaining_issues', 0)} issue(s) still open after remediation:")
        for d in result.get("detail", []):
            st.caption(f"  • {d}")

    st.markdown(f"**Final dataset:** `{state.run_dir}/versions/cleaned_final.xlsx`")
    st.markdown(f"**Audit trail:** `{state.run_dir}/audit.jsonl`")
    st.markdown(f"**Emails sent:** `{state.run_dir}/emails/` (demo mode, written as .txt files)")

    cleaned_path = state.run_dir / "versions" / "cleaned_final.xlsx"
    if cleaned_path.exists():
        with open(cleaned_path, "rb") as f:
            st.download_button("Download cleaned dataset (.xlsx)", f, file_name="cleaned_final.xlsx", use_container_width=True)
