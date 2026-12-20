# Genet, Data Quality Remediation Agent

Multi-agent system that ingests raw specialty pharmacy (SP) dispense data, identifies data-quality issues, plans remediation, and either auto-fixes the data or drafts an escalation email to the data lead, with human-in-the-loop approval at the two commit points.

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
- **Reviewer**, profiles each uploaded SP file, runs the DQ rule pack, produces an `IssueList`.
- **Planner**, matches each issue to a fix pattern from the catalog, decides route (auto-fix vs email), drafts a `RemediationPlan`.
- **Fixer**, executes deterministic pandas / SQL transforms on a working copy; produces a `FixDiff` for approval.
- **Messenger**, drafts an `EmailDraft` to the SP data lead with evidence attached.

**HITL gates**
- **H1, Plan approval** (required). Analyst reviews the whole plan before any work begins.
- **H2, Execute approval** (required). Per-issue approval of the actual change (fix diff or email draft) before it commits.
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
2. **Review**, Genet profiles the file(s) and lists detected issues with severity.
3. **Plan**, Genet proposes remediation for each issue, with route (auto-fix vs email-to-lead).
4. **H1, Approve plan**, read the plan; click Approve, or Reject/Modify with feedback (Planner regenerates).
5. **H2, Approve execute**, for each issue, review the actual change (row diff for fixes, draft text for emails); click Approve to commit.
6. **Done**, cleaned `.xlsx` and audit log appear in `runs/<run_id>/`.

---

## Rules vs. language model: what does what

The split is deliberate: **anything that measures or changes data is plain Python. The model only writes words and makes soft judgment calls, and a person approves every change.**

| Step | Rules / code (deterministic) | Language model |
|---|---|---|
| **Reviewer** | Reads the Excel, finds the real header row, renames known column aliases, runs the rule pack (`config/dq_rulepack.yaml`): missing columns, non-ISO dates, duplicate `record_id`, status-reason vocabulary sprawl, Shipped without ship date, future dates, ship before referral. Counts affected rows. | Rewrites each issue description in plain English. May lower or raise severity, or drop an issue it judges a false alarm. |
| **Planner** | Chooses the route per issue from `routing_rules.yaml` + `fix_catalog.yaml` (fix function exists and severity is not forcing escalation = auto-fix, otherwise email). Assigns the risk score. | Writes the rationale, orders the items, notes dependencies, writes the plan summary. Cannot change a route. |
| **Fixer** | The fix itself (`tools/fix_functions.py`), run on a copy. The before/after diff is **measured by comparing the two tables**, not read from what the fix claims. | Writes the headline shown at approval. May add a warning. Cannot alter the data. |
| **Messenger** | Picks the recipient from `contact_book.yaml`, builds the evidence attachment, writes the file. | Writes the subject and body of the email. |
| **Orchestrator, HITL gates, close-out validation** | All of it. `orchestrator/flow.py` is a state machine, not an LLM. Close-out re-runs the same rule pack on the fixed data. | None. |

If the model call fails or `LLM_PROVIDER=offline`, every agent falls back to its rule-based text and the run still completes. The numbers (issues, routes, diffs, validation) are identical either way.

Model calls per run: one for Reviewer, one for Planner, plus one per approved fix or email. The sample below would make about five.

---

## How it was tested

**1. Unit tests on the deterministic layer** (`tests/test_pipeline.py`, 9 tests, no key or network needed):

```bash
LLM_PROVIDER=offline pytest -q
```

Each test injects a defect at a known count into a clean synthetic table, then checks Genet finds exactly that many, fixes them, and leaves everything else alone. Covered: clean data raises nothing, US dates counted per row (not per cell), the date fix touches only the flagged SP, dedupe removes the exact count and keeps the first row, Shipped-without-ship-date is never auto-filled, unparseable dates are left as-is, fixes are idempotent, a missing required column is flagged, offline mode makes no model call.

**2. Independent cross-check on the real take-home file.** The counts Genet reports were recomputed with separate pandas one-liners that do not use Genet's code: 404 rows with a US-format date, 35 duplicate rows, 15 Shipped rows without a ship date. All three match.

**3. End-to-end run with every gate auto-approved** (`scripts/run_sample.py`), shown below.

**4. Bug found and fixed while testing.** The approval screen once showed "0 rows modified" for a date fix that was changing 404 rows, because it read a count the fix never returned. The diff is now measured from the before/after tables, and a test guards it.

**Not tested:** the language-model path. I had no API key in the build environment, so prompts and the parsing of model JSON have not been exercised live. The code is written so a bad model response degrades to the rule-based text, but treat the LLM wording as untested until you run it once with your key.

---

## Sample run (no API key needed)

Produced with `LLM_PROVIDER=offline` on the Brand Z take-home file (3,475 rows, 10 SPs; the data file itself is not in this repo):

```bash
LLM_PROVIDER=offline python scripts/run_sample.py path/to/file.xlsx
```

```text
Mode: LLM_PROVIDER=offline
Loaded 3,475 rows, 10 SPs

[1] REVIEWER found 3 issues
  - SP-B  date_format_variance         moderate   404 rows (100.0%)
  - SP-D  duplicate_records            moderate    70 rows (20.35%)
  - SP-H  shipped_without_ship_date    critical    15 rows (4.52%)

[2] PLANNER drafted 3 items (2 auto-fix, 1 email)
  - SP-B  date_format_variance         -> route_a_fix    fix_normalize_dates
  - SP-D  duplicate_records            -> route_a_fix    fix_drop_duplicates
  - SP-H  shipped_without_ship_date    -> route_b_email  email to SP-H data lead

[HITL 1] plan approved (auto, sample run)

[3] EXECUTE
  FIX   SP-B date_format_variance: rows 3475->3475, removed 0, modified 404, cols ['referral_date', 'status_date', 'ship_date']
        example SPB-00273: {'referral_date': ('08/13/2026', '2026-08-13'), 'status_date': ('08/14/2026', '2026-08-14')}
        example SPB-00115: {'referral_date': ('05/24/2026', '2026-05-24'), 'status_date': ('08/27/2026', '2026-08-27'), 'ship_date': ('08/27/2026', '2026-08-27')}
        [HITL 2] approved (auto, sample run)
  FIX   SP-D duplicate_records: rows 3475->3440, removed 35, modified 0, cols []
        [HITL 2] approved (auto, sample run)
  EMAIL SP-H shipped_without_ship_date: to Hiro Tanaka <hiro@sp-h.example>, subject: Data quality issue in SP-H file, action needed
        [HITL 2] approved (auto, sample run)

[4] AUTO-VALIDATION: 1 issues remain (OPEN ITEMS)
  - still open: Rows where status = Shipped but ship_date is null. (SP-H)
```

Percentages are of that SP's own rows. Full output is in [`docs/sample_run/`](docs/sample_run/): `run_log.txt`, the draft email to the SP-H data lead (`emails/`), and the complete audit trail (`audit.jsonl`). With a key set, only the wording of descriptions, rationales and the email changes.

---

## What it would miss

**Known gap on the sample data.** SP-C's status reasons include "PA Pending", "PRIOR AUTHORIZATION" and "Prior Auth Req" (34 rows) next to the standard "Prior Authorization". Genet does **not** flag this: the sprawl rule only fires above 15 distinct values and this file has exactly 15, and it cannot tell that "Prior Auth Req" means the same as "Prior Authorization". Fixing needs a per-SP vocabulary comparison and a human-approved synonym map.

Other limits:

- **Only checks what is written down.** Rules are explicit. Out-of-range copays (the file has $2,100 values), wrong NPIs, a quiet drop in an SP's record volume, or a ship date that is valid but wrong will all pass.
- **Date ambiguity.** Dates are read as ISO first, then US `MM/DD/YYYY`. An SP that sends `DD/MM/YYYY` would be misread silently when the day is 12 or less.
- **Dedupe keys on `record_id` only** and keeps the first row. On this file the 35 duplicate pairs are identical, so nothing is lost, but if duplicates ever differ, the later version is dropped without comment.
- **The model can suppress an issue.** The Reviewer prompt lets it mark an issue "not worth keeping". It is logged in the audit trail, but the analyst does not see what was dropped on screen.
- **Feedback at H1 changes wording and order, not routes.** Rejecting a plan with "email this one instead" will not flip it to an email.
- **Fixes run on the whole file but are scoped by SP** for dates only; the dedupe and enum fixes are not SP-scoped.
- **Emails are written to disk, not sent.** `contact_book.yaml` holds placeholder contacts. Wiring SMTP or SendGrid is one function in `agents/messenger.py`.
- **One user, one session.** State lives in the Streamlit session. No login, no multi-user locking, no persistence between restarts beyond `runs/`.
- **Excel only**, one workbook at a time, sized for tens of thousands of rows, not millions.

---

## Repo layout

```
genet/                              # repo root
├── app.py                          # Streamlit UI
├── scripts/run_sample.py           # headless run, produces docs/sample_run/
├── tests/test_pipeline.py          # 9 tests, no key needed
├── docs/sample_run/                # committed sample output
├── requirements.txt
├── .env.example
└── genet/                          # the Python package
    ├── agents/                     # reviewer, planner, fixer, messenger, base (LLM client)
    ├── prompts/                    # one system prompt per agent (.md)
    ├── skills/                     # dq_detection, fix_selection, safe_transform, message_drafting, profiling
    ├── tools/                      # dq_rulepack, fix_functions, fix_catalog, routing_rules,
    │                               # versioned_dataset, email_draft, audit_trail, sql_describe, pandas_profile
    ├── orchestrator/               # flow.py (state machine), state.py
    ├── models/                     # issue, plan, diff, email: typed handoffs between agents
    └── config/                     # dq_rulepack, fix_catalog, routing_rules, contact_book (.yaml), settings.py
```

Each run writes to `genet/runs/<run_id>/` (gitignored): versioned `.xlsx` files, `emails/`, and `audit.jsonl`.

---

## Design principles

- **SQL for measurement, LLM for judgment, HITL for commitment.**
- **Nothing writes to real data without H2.** The Fixer works on a copy, shows the diff, and commits only on approval.
- **Agents hand off through typed objects.** `IssueList → RemediationPlan → FixDiff / EmailDraft`.
- **Registry-driven.** Rules, fixes, routing and contacts are YAML, not code.
- **Full audit trail.** Every step, model call and human decision is appended to `audit.jsonl`.
