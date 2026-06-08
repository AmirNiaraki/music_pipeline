"""
OpenRouter LLM client.

OpenRouter provides a single REST endpoint for 200+ LLMs (GPT-4o, Claude,
Qwen, Llama, Mistral, etc.) through one API key.  It uses the same request
format as the OpenAI chat completions API, so the same client works for all
models hosted there.

Config:
    OPENROUTER_API_KEY  — required (set in .env or environment)

Default models (can be overridden per-call):
    lyric_generation:  claude-sonnet-4-6 (fast, creative, follows character JSON)
    song_spec:         gpt-4o            (structured JSON output)
    metadata:          gpt-4o-mini       (cheap, fast, good for descriptions)
    fallback:          meta-llama/llama-3.1-8b-instruct:free  (no-cost fallback)
"""
from __future__ import annotations

import json
import os
import re
import time
from typing import Any

import requests

from pipeline.integrations.base import LLMClient

# ── Default model map (can be overridden via registry or per-call) ─────────────
DEFAULT_MODELS: dict[str, str] = {
    "lyric_generation":   "anthropic/claude-sonnet-4-6",
    "song_spec":          "openai/gpt-4o",
    "backstory":          "anthropic/claude-sonnet-4-6",
    "youtube_metadata":   "openai/gpt-4o-mini",
    "style_analysis":     "qwen/qwen-2.5-72b-instruct",
    "default":            "openai/gpt-4o-mini",
}

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
APP_NAME       = "music-pipeline"
APP_URL        = "https://github.com/your-org/music-pipeline"   # informational header


class OpenRouterClient(LLMClient):
    """
    Thin wrapper around the OpenRouter chat completions REST API.

    Usage:
        client = OpenRouterClient()
        text   = client.complete("You are a songwriter.", "Write a verse about trains.")
        data   = client.complete_json(system, user, schema={"type":"object",...})
    """

    def __init__(
        self,
        api_key: str | None = None,
        default_model: str | None = None,
        timeout: int = 120,
        max_retries: int = 3,
        retry_delay: float = 2.0,
    ):
        self.api_key       = api_key or os.environ.get("OPENROUTER_API_KEY", "")
        self.default_model = default_model or DEFAULT_MODELS["default"]
        self.timeout       = timeout
        self.max_retries   = max_retries
        self.retry_delay   = retry_delay

        if not self.api_key:
            raise EnvironmentError(
                "OPENROUTER_API_KEY is not set. "
                "Add it to your .env file or export it in the shell."
            )

    # ── Internal helpers ────────────────────────────────────────────────────────

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type":  "application/json",
            "HTTP-Referer":  APP_URL,
            "X-Title":       APP_NAME,
        }

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        """POST to OpenRouter with retry on transient errors."""
        last_exc: Exception | None = None

        for attempt in range(1, self.max_retries + 1):
            try:
                resp = requests.post(
                    OPENROUTER_URL,
                    headers=self._headers(),
                    json=payload,
                    timeout=self.timeout,
                )
                resp.raise_for_status()
                return resp.json()

            except requests.exceptions.HTTPError as e:
                status = e.response.status_code if e.response is not None else 0
                # 429 = rate limit, 503 = overloaded — retry
                if status in (429, 503) and attempt < self.max_retries:
                    wait = self.retry_delay * (2 ** (attempt - 1))
                    print(f"  [OpenRouter] {status} — retrying in {wait:.1f}s "
                          f"(attempt {attempt}/{self.max_retries})")
                    time.sleep(wait)
                    last_exc = e
                    continue
                raise

            except requests.exceptions.Timeout:
                if attempt < self.max_retries:
                    print(f"  [OpenRouter] timeout — retrying ({attempt}/{self.max_retries})")
                    time.sleep(self.retry_delay)
                    continue
                raise

        raise last_exc  # type: ignore[misc]

    def _extract_text(self, response: dict) -> str:
        """Pull the assistant message text out of the API response."""
        try:
            return response["choices"][0]["message"]["content"].strip()
        except (KeyError, IndexError, TypeError) as e:
            raise ValueError(
                f"Unexpected OpenRouter response shape: {e}\n"
                f"Raw response: {json.dumps(response, indent=2)[:500]}"
            ) from e

    # ── Public API ──────────────────────────────────────────────────────────────

    def complete(
        self,
        system: str,
        user: str,
        model: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> str:
        """Send a chat completion and return the reply as a string."""
        payload = {
            "model": model or self.default_model,
            "messages": [
                {"role": "system",    "content": system},
                {"role": "user",      "content": user},
            ],
            "temperature": temperature,
            "max_tokens":  max_tokens,
        }
        response = self._post(payload)
        return self._extract_text(response)

    def complete_json(
        self,
        system: str,
        user: str,
        schema: dict,
        model: str | None = None,
        temperature: float = 0.3,
    ) -> dict:
        """
        Send a completion that should return JSON conforming to *schema*.

        The system prompt is automatically augmented with a JSON-mode instruction.
        The response is parsed and returned as a dict.

        Raises:
            ValueError: if the response is not valid JSON.
        """
        json_instruction = (
            "\n\nIMPORTANT: Your entire response must be valid JSON only. "
            "No markdown fences, no commentary, no extra text. "
            f"Conform exactly to this schema:\n{json.dumps(schema, indent=2)}"
        )

        payload: dict[str, Any] = {
            "model": model or self.default_model,
            "messages": [
                {"role": "system", "content": system + json_instruction},
                {"role": "user",   "content": user},
            ],
            "temperature":   temperature,
            "max_tokens":    4096,
            "response_format": {"type": "json_object"},
        }

        response = self._post(payload)
        text     = self._extract_text(response)

        # Strip accidental markdown fences
        text = re.sub(r"^```(?:json)?\s*", "", text).strip()
        text = re.sub(r"\s*```$",           "", text).strip()

        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            raise ValueError(
                f"OpenRouter did not return valid JSON.\n"
                f"Error: {e}\n"
                f"Raw text: {text[:800]}"
            ) from e

    def list_models(self) -> list[dict]:
        """Fetch available models from OpenRouter (for debugging / model discovery)."""
        resp = requests.get(
            "https://openrouter.ai/api/v1/models",
            headers=self._headers(),
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json().get("data", [])
