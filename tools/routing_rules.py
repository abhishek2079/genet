"""routing_rules — decides Route A (auto-fix) vs Route B (email) for each issue."""
from __future__ import annotations
import yaml

from ..config import settings
from ..models.issue import Issue
from . import fix_catalog


def load_rules() -> dict:
    with open(settings.ROUTING_RULES_PATH) as f:
        return yaml.safe_load(f)


def decide_route(issue: Issue) -> str:
    """Return 'route_a_fix' or 'route_b_email'."""
    rules = load_rules()
    override = rules.get("overrides", {}).get(issue.rule_id, "auto")
    if override == "route_a_fix":
        return "route_a_fix"
    if override == "route_b_email":
        return "route_b_email"

    # Auto: use fix_catalog availability
    if not fix_catalog.has_auto_fix(issue.rule_id):
        return "route_b_email"

    # Force-escalate thresholds
    thresholds = rules.get("force_escalate_if", {})
    if (issue.severity == thresholds.get("severity") and
            issue.affected_pct >= float(thresholds.get("affects_pct_of_rows_above", 100))):
        return "route_b_email"
    return "route_a_fix"
