"""RunState — the whole state of one remediation run, held in Streamlit session."""
from __future__ import annotations
from enum import Enum
from pathlib import Path
from typing import Optional
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

from ..models.issue import IssueList
from ..models.plan import RemediationPlan
from ..models.diff import FixDiff
from ..models.email import EmailDraft


class Stage(str, Enum):
    UPLOAD = "upload"
    REVIEWED = "reviewed"
    PLANNED = "planned"
    H1_PENDING = "h1_pending"
    EXECUTING = "executing"
    DONE = "done"


class RunState(BaseModel):
    """One Genet run. Streamlit stores a single instance in st.session_state."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    run_id: str
    run_dir: Path
    stage: Stage = Stage.UPLOAD

    # Data
    df_raw: Optional[pd.DataFrame] = None
    df_current: Optional[pd.DataFrame] = None   # latest cleaned version
    uploaded_filenames: list[str] = Field(default_factory=list)

    # Agent outputs
    issue_list: Optional[IssueList] = None
    plan: Optional[RemediationPlan] = None

    # Per-issue artifacts (built lazily during execute phase)
    diffs: dict[str, FixDiff] = Field(default_factory=dict)
    emails: dict[str, EmailDraft] = Field(default_factory=dict)
    executed_issue_ids: list[str] = Field(default_factory=list)
    skipped_issue_ids: list[str] = Field(default_factory=list)
    pending_df_after: dict[str, pd.DataFrame] = Field(default_factory=dict)

    # H1 history
    h1_feedback_rounds: list[str] = Field(default_factory=list)
