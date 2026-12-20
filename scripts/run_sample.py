"""Headless run of the full Genet flow, with every HITL gate auto-approved.

Used to produce docs/sample_run/ so a reader can see real output without an API key.
Run:  LLM_PROVIDER=offline python scripts/run_sample.py path/to/file.xlsx

In offline mode no model is called: every agent uses its rule-based fallback, so
the issue counts, routes, diffs and validation result below are exactly what the
deterministic layer produces. With a key set, the model only rewrites the wording.
"""
from __future__ import annotations
import json
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("LLM_PROVIDER", "offline")

from genet.orchestrator import flow  # noqa: E402


class _Upload:
    def __init__(self, path: Path):
        self.name = path.name
        self._b = path.read_bytes()

    def getbuffer(self):
        return self._b


def main(xlsx: str, out_dir: str = "docs/sample_run") -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []

    def say(s: str = "") -> None:
        print(s)
        lines.append(s)

    state = flow.new_run()
    state = flow.ingest_uploads(state, [_Upload(Path(xlsx))])
    say(f"Mode: LLM_PROVIDER={os.environ['LLM_PROVIDER']}")
    say(f"Loaded {len(state.df_current):,} rows, {state.df_current['sp_id'].nunique()} SPs")

    state = flow.run_reviewer(state)
    say(f"\n[1] REVIEWER found {len(state.issue_list.issues)} issues")
    for i in state.issue_list.issues:
        say(f"  - {i.sp_id:5} {i.rule_id:28} {i.severity:9} {i.affected_row_count:>4} rows ({i.affected_pct}%)")

    state = flow.run_planner(state)
    say(f"\n[2] PLANNER drafted {len(state.plan.items)} items "
        f"({len(state.plan.auto_items())} auto-fix, {len(state.plan.email_items())} email)")
    issues = {i.issue_id: i for i in state.issue_list.issues}
    for it in state.plan.items:
        iss = issues[it.issue_id]
        target = it.fix_function if it.route == "route_a_fix" else f"email to {it.email_to_sp} data lead"
        say(f"  - {iss.sp_id:5} {iss.rule_id:28} -> {it.route:14} {target}")

    flow.h1_approve(state)
    say("\n[HITL 1] plan approved (auto, sample run)")

    say("\n[3] EXECUTE")
    for it in state.plan.items:
        iss = issues[it.issue_id]
        diff, draft = flow.prepare_item(state, it)
        if diff is not None:
            say(f"  FIX   {iss.sp_id} {iss.rule_id}: rows {diff.rows_before}->{diff.rows_after}, "
                f"removed {diff.rows_removed}, modified {diff.rows_modified}, "
                f"cols {diff.column_changes.get('columns_touched', [])}")
            for b, a in list(zip(diff.sample_before, diff.sample_after))[:2]:
                ch = {k: (b[k], a[k]) for k in b if str(b[k]) != str(a.get(k))}
                if ch:
                    say(f"        example {b.get('record_id')}: {ch}")
            flow.h2_approve_fix(state, it)
        elif draft is not None:
            say(f"  EMAIL {iss.sp_id} {iss.rule_id}: to {draft.to_name} <{draft.to}>, subject: {draft.subject}")
            flow.h2_approve_email(state, it)
        say("        [HITL 2] approved (auto, sample run)")

    result = flow.auto_validate(state)
    say(f"\n[4] AUTO-VALIDATION: {result['remaining_issues']} issues remain "
        f"({'PASS' if result['pass'] else 'OPEN ITEMS'})")
    for d in result["detail"]:
        say(f"  - still open: {d}")

    (out / "run_log.txt").write_text("\n".join(lines) + "\n")
    for sub in ("emails",):
        src = state.run_dir / sub
        if src.exists():
            shutil.copytree(src, out / sub, dirs_exist_ok=True)
    shutil.copy(state.run_dir / "audit.jsonl", out / "audit.jsonl") if (state.run_dir / "audit.jsonl").exists() else None
    print(f"\nWrote {out}/")


if __name__ == "__main__":
    main(sys.argv[1], *(sys.argv[2:3]))
