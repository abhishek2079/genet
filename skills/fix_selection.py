"""fix_selection skill — for the Planner. Maps issue -> candidate fix + route."""
from __future__ import annotations
from ..tools import fix_catalog, routing_rules
from ..models.issue import Issue
from ..models.plan import PlanItem


RISK_BY_RULE = {
    "schema_shape": 1,
    "date_format_variance": 2,
    "duplicate_records": 2,
    "status_reason_sprawl": 3,
    "shipped_without_ship_date": 5,
    "future_dates": 4,
    "ship_before_referral": 4,
}


def propose_plan_item(issue: Issue) -> PlanItem:
    route = routing_rules.decide_route(issue)
    item = PlanItem(
        issue_id=issue.issue_id,
        route=route,
        rationale="",     # filled by the Planner LLM
        fix_function=None,
        email_to_sp=None,
        risk_score=RISK_BY_RULE.get(issue.rule_id, 2),
    )
    if route == "route_a_fix":
        fn = fix_catalog.fix_function_for(issue.rule_id)
        item.fix_function = fn.__name__ if fn else None
    else:
        item.email_to_sp = issue.sp_id
    return item
