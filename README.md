# Genet — Data Quality Remediation Agent

Multi-agent system that ingests raw specialty pharmacy (SP) dispense data, identifies data-quality issues, plans remediation, and either auto-fixes the data or drafts an escalation email to the data lead — with human-in-the-loop approval at the two commit points.

Built as a reference implementation for pharma commercial data operations.

---

## Architecture

```
Excel upload  →  [1] Reviewer  →  [2] Planner  →  H1 Plan approval
                                                    │
                                          ┌─────────┴─────────┐
                                          │                   │
                                   [3A] Fixer           [3B] Messenger
                                          │                   │
                                          └─────────┬─────────┘
                                                    │
                                              H2 Execute approval
                                                    │
                                                 Execute
                                                    │
                                           Auto-Validation (no HITL)
                                                    │
                                                 Output
```

**Agents**
- **Reviewer** — profiles each uploaded SP file, runs the DQ rule pack, produces an `IssueList`.
- **Planner** — matches each issue to a fix pattern from the catalog, decides route (auto-fix vs email), drafts a `RemediationPlan`.
- **Fixer** — executes deterministic pandas / SQL transforms on a working copy; produces a `FixDiff` for approval.
- **Messenger** — drafts an `EmailDraft` to the SP data lead with evidence attached.

**HITL gates**
- **H1 — Plan approval** (required). Analyst reviews the whole plan before any work begins.
- **H2 — Execute approval** (required). Per-issue approval of the actual change (fix diff or email draft) before it commits.
- **Close-out** is automated: Reviewer re-runs its DQ pack and alerts the analyst only if the fix did not land.

---

## Setup

Python 3.11+ required.

```bash
git clone <this-repo>
cd genet
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env and paste your ANTHROPIC_API_KEY
streamlit run app.py
```

Open the URL Streamlit prints (default http://localhost:8501).

### API key

The only thing you need to change for the app to run is `ANTHROPIC_API_KEY` in `.env`.

If you prefer OpenAI, set `LLM_PROVIDER=openai` and `OPENAI_API_KEY` instead; see `config/settings.py`.

---

## Using the app

1. **Upload** one or more `.xlsx` dispense files on the home screen.
2. **Review** — Genet profiles the file(s) and lists detected issues with severity.
3. **Plan** — Genet proposes remediation for each issue, with route (auto-fix vs email-to-lead).
4. **H1 — Approve plan** — read the plan; click Approve, or Reject/Modify with feedback (Planner regenerates).
5. **H2 — Approve execute** — for each issue, review the actual change (row diff for fixes, draft text for emails); click Approve to commit.
6. **Done** — cleaned `.xlsx` and audit log appear in `runs/<run_id>/`.

---

## Repo layout

```
genet/
├── app.py                        # Streamlit UI — the only thing users interact with
├── requirements.txt
├── .env.example
├── README.md
│
├── config/
│   ├── settings.py               # Reads .env, exposes config
│   └── dq_rulepack.yaml          # DQ rules the Reviewer runs
│
├── agents/
│   ├── base.py                   # LLM client wrapper (Claude or OpenAI)
│   ├── reviewer.py
│   ├── planner.py
│   ├── fixer.py
│   └── messenger.py
│
├── prompts/
│   ├── reviewer.md               # System prompt for the Reviewer's LLM step
│   ├── planner.md
│   ├── fixer.md
│   └── messenger.md
│
├── skills/                       # Per-agent reasoning skills (imported by agents)
│   ├── schema_validation.py
│   ├── date_format_detect.py
│   ├── duplicate_detect.py
│   ├── enum_canonicalize.py
│   ├── referential_integrity.py
│   ├── fix_pattern_selection.py
│   ├── risk_scoring.py
│   └── owner_routing.py
│
├── tools/                        # Low-level primitives (imported by skills)
│   ├── pandas_profile.py
│   ├── sql_describe.py
│   ├── dq_rulepack.py
│   ├── fix_catalog.py
│   ├── routing_rules.py
│   ├── email_draft.py
│   ├── versioned_dataset.py
│   └── audit_trail.py
│
├── orchestrator/
│   ├── flow.py                   # Deterministic state machine (not an LLM)
│   └── state.py                  # RunState dataclass
│
├── models/                       # Typed dataclasses for inter-agent handoffs
│   ├── issue.py
│   ├── plan.py
│   ├── diff.py
│   └── email.py
│
├── data/
│   └── samples/                  # Example .xlsx dropped by the user
│
└── runs/                         # Per-run artifacts (gitignored)
    └── <run_id>/
        ├── issues.json
        ├── plan.json
        ├── diffs/
        ├── emails/
        ├── cleaned.xlsx
        └── audit.jsonl
```

---

## Design principles

- **SQL for measurement, LLM for judgment, HITL for commitment.** Profiling and fixing are deterministic; the LLM only does the narrative judgment and email drafting.
- **Nothing writes to real data without H2.** Fixer runs on a working copy; the diff is shown to the analyst; only on approval does the change commit.
- **Agents hand off through typed objects.** `IssueList → RemediationPlan → FixDiff / EmailDraft`. Prompts, skills and tools are swappable without touching the orchestrator.
- **Registry-driven.** DQ rules, fix catalog, and routing rules are YAML files, not hardcoded.
- **Full audit trail.** Every tool call, every LLM call, every HITL decision is written to `runs/<run_id>/audit.jsonl`.
