"""Messenger Agent — scaffolds an email; LLM writes subject + body."""
from __future__ import annotations
from pathlib import Path

from .base import Agent
from ..models.issue import Issue
from ..models.email import EmailDraft
from ..skills import message_drafting
from ..tools import audit_trail


class MessengerAgent(Agent):
    name = "messenger"
    prompt_name = "messenger"

    def draft(self, issue: Issue, run_dir: Path) -> EmailDraft:
        scaffold = message_drafting.scaffold_email(issue, run_dir)
        audit_trail.log(run_dir, "messenger.scaffold",
                        issue_id=issue.issue_id,
                        to=scaffold.to, cc=scaffold.cc)

        try:
            response = self._ask(
                {"issue": issue.model_dump(), "scaffold": scaffold.model_dump()},
                max_tokens=1200,
            )
            scaffold.subject = response.get("subject", f"Data quality issue in {issue.sp_id} file")
            scaffold.body = response.get("body", "")
        except Exception as e:
            audit_trail.log(run_dir, "messenger.llm_error", error=str(e))
            scaffold.subject = f"Data quality issue in {issue.sp_id} file — action needed"
            scaffold.body = (
                f"Flagging a data-quality issue in your most recent dispense file for Brand Z:\n\n"
                f"- Rule: {issue.rule_id}\n"
                f"- Severity: {issue.severity}\n"
                f"- Rows affected: {issue.affected_row_count} ({issue.affected_pct}%)\n\n"
                f"Please investigate and resend a corrected file at your earliest convenience."
            )

        audit_trail.log(run_dir, "messenger.drafted", issue_id=issue.issue_id, subject=scaffold.subject)
        return scaffold

    def send(self, draft: EmailDraft, run_dir: Path) -> Path:
        """In this demo, 'send' means write the finalized email to runs/<run_id>/emails/.
        Swap this for a real SMTP / SendGrid call when deploying.
        """
        emails_dir = run_dir / "emails"
        emails_dir.mkdir(parents=True, exist_ok=True)
        out = emails_dir / f"{draft.issue_id}.txt"
        with open(out, "w") as f:
            f.write(f"To: {draft.to_name} <{draft.to}>\n")
            f.write(f"Cc: {', '.join(draft.cc)}\n")
            f.write(f"Subject: {draft.subject}\n\n")
            f.write(f"Hi {draft.to_name.split()[0]},\n\n")
            f.write(draft.body.strip() + "\n\n")
            f.write(draft.signature.strip() + "\n\n")
            if draft.attachments:
                f.write("Attachments:\n")
                for a in draft.attachments:
                    f.write(f"  - {a.filename}: {a.description}\n")
        audit_trail.log(run_dir, "messenger.sent", issue_id=draft.issue_id, path=str(out))
        return out
