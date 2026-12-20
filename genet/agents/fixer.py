"""Fixer Agent — runs deterministic fix on a copy; LLM narrates the diff."""
from __future__ import annotations
from pathlib import Path
import pandas as pd

from .base import Agent
from ..models.issue import Issue
from ..models.diff import FixDiff
from ..skills import safe_transform
from ..tools import audit_trail


class FixerAgent(Agent):
    name = "fixer"
    prompt_name = "fixer"

    def dry_run(self, df: pd.DataFrame, issue: Issue, run_dir: Path) -> tuple[pd.DataFrame | None, FixDiff]:
        """Return (new_df, diff). new_df is None if there is no auto-fix for this rule."""
        new_df, diff = safe_transform.dry_run(df, issue)
        audit_trail.log(run_dir, "fixer.dry_run",
                        issue_id=issue.issue_id,
                        fix_function=diff.fix_function,
                        rows_before=diff.rows_before,
                        rows_after=diff.rows_after)

        # Ask LLM to write the H2 description
        if new_df is not None:
            try:
                response = self._ask(
                    {"issue": issue.model_dump(), "fix_diff": diff.model_dump()},
                    max_tokens=800,
                )
                diff.description = f"{response.get('headline', diff.description)} — {response.get('detail', '')}".strip(" —")
                if not response.get("ready_to_commit", True):
                    diff.warnings.append("LLM flagged this diff for extra review before commit.")
            except Exception as e:
                audit_trail.log(run_dir, "fixer.llm_error", error=str(e))

        return new_df, diff

    def commit(self, df_after: pd.DataFrame, run_dir: Path, version_label: str) -> Path:
        """Write the new dataframe as a versioned file. Called only after H2 approval."""
        from ..tools.versioned_dataset import write_versioned
        path = write_versioned(df_after, run_dir, version_label)
        audit_trail.log(run_dir, "fixer.commit", version_label=version_label, path=str(path))
        return path
