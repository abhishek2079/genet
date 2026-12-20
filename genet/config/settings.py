"""Central configuration. Reads from .env."""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# --- LLM provider ---
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "anthropic").lower()
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-5")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o")

# --- Paths ---
ROOT = Path(__file__).resolve().parent.parent
PROMPTS_DIR = ROOT / "prompts"
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
RUNS_DIR = ROOT / "runs"
RUNS_DIR.mkdir(parents=True, exist_ok=True)

# --- DQ rulepack ---
DQ_RULEPACK_PATH = CONFIG_DIR / "dq_rulepack.yaml"
FIX_CATALOG_PATH = CONFIG_DIR / "fix_catalog.yaml"
ROUTING_RULES_PATH = CONFIG_DIR / "routing_rules.yaml"
CONTACT_BOOK_PATH = CONFIG_DIR / "contact_book.yaml"

# --- App ---
APP_NAME = "Genet"
APP_TAGLINE = "Data Quality Remediation Agent"
