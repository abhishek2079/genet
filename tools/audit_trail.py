"""audit_trail — append-only JSONL log of every tool call, LLM call, and HITL decision."""
from __future__ import annotations
import json
from datetime import datetime
from pathlib import Path


def log(run_dir: Path, event_type: str, **payload) -> None:
    """Append one event to runs/<run_id>/audit.jsonl."""
    run_dir.mkdir(parents=True, exist_ok=True)
    entry = {
        "ts": datetime.utcnow().isoformat() + "Z",
        "event": event_type,
        **payload,
    }
    with open(run_dir / "audit.jsonl", "a") as f:
        f.write(json.dumps(entry, default=str) + "\n")


def read_audit(run_dir: Path) -> list[dict]:
    """Read all audit entries back (newest last)."""
    path = run_dir / "audit.jsonl"
    if not path.exists():
        return []
    with open(path) as f:
        return [json.loads(l) for l in f if l.strip()]
