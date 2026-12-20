"""EmailDraft: the Messenger's output. Shown at H2 so the analyst approves wording."""
from __future__ import annotations
from pydantic import BaseModel, Field


class EmailAttachment(BaseModel):
    filename: str
    description: str
    local_path: str


class EmailDraft(BaseModel):
    issue_id: str
    sp_id: str

    to: str
    to_name: str
    cc: list[str] = Field(default_factory=list)
    subject: str
    body: str

    attachments: list[EmailAttachment] = Field(default_factory=list)
    signature: str = ""

    rationale: str = Field(..., description="Why we're emailing this person about this issue (for the analyst)")
