"""fix_catalog — loads the fix catalog and routes rule_id -> fix function."""
from __future__ import annotations
import yaml
from ..config import settings
from . import fix_functions


def load_catalog() -> dict:
    with open(settings.FIX_CATALOG_PATH) as f:
        return yaml.safe_load(f)


def fix_function_for(rule_id: str):
    """Return the callable for a rule_id, or None if no auto-fix exists."""
    cat = load_catalog()
    entry = cat["fixes"].get(rule_id, {})
    name = entry.get("function")
    if not name:
        return None
    return getattr(fix_functions, name, None)


def fix_description_for(rule_id: str) -> str:
    cat = load_catalog()
    return cat["fixes"].get(rule_id, {}).get("description", "")


def has_auto_fix(rule_id: str) -> bool:
    return fix_function_for(rule_id) is not None
