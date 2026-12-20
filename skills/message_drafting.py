"""message_drafting skill — Messenger's structural email building (contacts, evidence)."""
from __future__ import annotations
from pathlib import Path
from ..tools import email_draft
from ..models.issue import Issue
from ..models.email import EmailDraft


def scaffold_email(issue: Issue, run_dir: Path) -> EmailDraft:
    """Build the EmailDraft frame with contacts and evidence attached. LLM fills body."""
    contact = email_draft.contact_for(issue.sp_id)
    attachments = email_draft.build_evidence_pack(issue, run_dir)
    return EmailDraft(
        issue_id=issue.issue_id,
        sp_id=issue.sp_id,
        to=contact["email"],
        to_name=contact["name"],
        cc=email_draft.default_cc(),
        subject="",     # filled by LLM
        body="",        # filled by LLM
        attachments=attachments,
        signature=email_draft.signature(),
        rationale=f"{issue.rule_id} at {issue.sp_id}: {issue.affected_row_count} rows affected. Needs SP action to resolve.",
    )
