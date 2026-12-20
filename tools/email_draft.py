"""email_draft — contact book lookup + evidence pack builder for the Messenger."""
from __future__ import annotations
import json
from pathlib import Path
import yaml

from ..config import settings
from ..models.issue import Issue
from ..models.email import EmailAttachment


def load_contact_book() -> dict:
    with open(settings.CONTACT_BOOK_PATH) as f:
        return yaml.safe_load(f)


def contact_for(sp_id: str) -> dict:
    book = load_contact_book()
    return book["contacts"].get(sp_id, {"name": "Data Lead", "email": f"data-lead@{sp_id.lower()}.example", "role": "Data Lead"})


def default_cc() -> list[str]:
    return [c["email"] for c in load_contact_book().get("default_cc", [])]


def signature() -> str:
    return load_contact_book().get("signature", "")


def build_evidence_pack(issue: Issue, run_dir: Path) -> list[EmailAttachment]:
    """Write a small JSON evidence file with example rows; return attachment stub."""
    ev_dir = run_dir / "evidence"
    ev_dir.mkdir(parents=True, exist_ok=True)
    fn = ev_dir / f"{issue.issue_id}_evidence.json"
    with open(fn, "w") as f:
        json.dump({
            "issue_id": issue.issue_id,
            "sp_id": issue.sp_id,
            "rule_id": issue.rule_id,
            "severity": issue.severity,
            "affected_row_count": issue.affected_row_count,
            "affected_pct": issue.affected_pct,
            "example_rows": issue.example_rows,
            "extra": issue.extra,
        }, f, indent=2, default=str)
    return [EmailAttachment(
        filename=fn.name,
        description=f"{issue.affected_row_count} example row(s) illustrating the issue",
        local_path=str(fn),
    )]
