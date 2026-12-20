"""Base agent class with pluggable LLM backend (Anthropic or OpenAI)."""
from __future__ import annotations
import json
import re
from pathlib import Path
from ..config import settings


class LLMClient:
    """Wraps whichever provider is configured in .env. Returns raw text."""

    def __init__(self):
        self.provider = settings.LLM_PROVIDER
        if self.provider == "anthropic":
            from anthropic import Anthropic
            if not settings.ANTHROPIC_API_KEY:
                raise RuntimeError("ANTHROPIC_API_KEY is not set. Edit your .env file.")
            self._client = Anthropic(api_key=settings.ANTHROPIC_API_KEY, timeout=settings.LLM_TIMEOUT_S, max_retries=1)
            self._model = settings.ANTHROPIC_FAST_MODEL
        elif self.provider == "openai":
            from openai import OpenAI
            if not settings.OPENAI_API_KEY:
                raise RuntimeError("OPENAI_API_KEY is not set. Edit your .env file.")
            self._client = OpenAI(api_key=settings.OPENAI_API_KEY)
            self._model = settings.OPENAI_MODEL
        elif self.provider == "offline":
            # No API calls. Every agent catches the error below and uses its rule-based fallback.
            self._client = None
            self._model = "offline"
        else:
            raise RuntimeError(f"Unknown LLM_PROVIDER: {self.provider}")

    def complete(self, system: str, user: str, max_tokens: int = 2000, temperature: float = 0.2) -> str:
        """Single-turn completion. Returns the model's text."""
        if self.provider == "offline":
            raise RuntimeError("LLM_PROVIDER=offline: no model call made")
        if self.provider == "anthropic":
            resp = self._client.messages.create(
                model=self._model,
                max_tokens=max_tokens,
                temperature=temperature,
                system=system,
                messages=[{"role": "user", "content": user}],
            )
            return resp.content[0].text
        else:
            resp = self._client.chat.completions.create(
                model=self._model,
                max_tokens=max_tokens,
                temperature=temperature,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            )
            return resp.choices[0].message.content


def load_prompt(name: str) -> str:
    """Load a prompt file from prompts/<name>.md."""
    with open(settings.PROMPTS_DIR / f"{name}.md") as f:
        return f.read()


def extract_json(text: str) -> dict:
    """Pull the first JSON block out of a possibly noisy LLM response."""
    # Try triple-backtick block first
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if m:
        return json.loads(m.group(1))
    # Fallback: first {...} span
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        return json.loads(text[start:end + 1])
    raise ValueError(f"Could not find JSON in LLM response:\n{text[:500]}")


class Agent:
    """Base class for all four agents."""
    name: str = "base"
    prompt_name: str = "base"

    def __init__(self, llm: LLMClient | None = None):
        self.llm = llm or LLMClient()
        self.system_prompt = load_prompt(self.prompt_name)

    last_latency_s: float = 0.0

    def _ask(self, user_payload: str | dict, max_tokens: int = 2000) -> dict:
        """Call the LLM with the agent's system prompt + user payload; return parsed JSON."""
        if isinstance(user_payload, dict):
            user_payload = json.dumps(user_payload, default=str, indent=2)
        import time
        t0 = time.time()
        try:
            raw = self.llm.complete(system=self.system_prompt, user=user_payload, max_tokens=max_tokens)
        finally:
            self.last_latency_s = round(time.time() - t0, 1)
        return extract_json(raw)
