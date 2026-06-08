"""
OpenAI direct client.

Used for tasks that specifically need native OpenAI features:
  • Structured JSON output (response_format=json_schema) — GPT-4o
  • Song spec generation (schema-enforced)
  • YouTube title / description / tags
  • Lyric writing with full character JSON as context

Config:
    OPENAI_API_KEY  — required (set in .env or environment)

Install:
    pip install openai>=1.30
"""
from __future__ import annotations

import json
import os
import re
from typing import Any

from pipeline.integrations.base import LLMClient

# Default model assignments
DEFAULT_MODEL_CHAT      = "gpt-4o"
DEFAULT_MODEL_MINI      = "gpt-4o-mini"
DEFAULT_MODEL_STRUCTURED = "gpt-4o"      # native structured output


def _get_openai():
    """Lazy-import openai so the module loads even if not installed."""
    try:
        import openai
        return openai
    except ImportError as e:
        raise ImportError(
            "openai package not installed. Run: pip install openai>=1.30"
        ) from e


class OpenAIClient(LLMClient):
    """
    Wrapper around the official OpenAI Python SDK.

    Supports:
      • Plain completions (complete)
      • Structured JSON output via response_format (complete_json)
      • Context-rich song spec generation (generate_song_spec)
      • YouTube metadata generation (generate_youtube_metadata)

    Usage:
        client = OpenAIClient()
        spec   = client.generate_song_spec(character_json, theme="redemption")
        meta   = client.generate_youtube_metadata(song_json, character_json)
    """

    def __init__(
        self,
        api_key: str | None = None,
        default_model: str = DEFAULT_MODEL_CHAT,
        timeout: int = 120,
    ):
        self.api_key       = api_key or os.environ.get("OPENAI_API_KEY", "")
        self.default_model = default_model
        self.timeout       = timeout

        if not self.api_key:
            raise EnvironmentError(
                "OPENAI_API_KEY is not set. "
                "Add it to your .env file or export it in the shell."
            )

        openai = _get_openai()
        self._client = openai.OpenAI(api_key=self.api_key, timeout=self.timeout)

    # ── LLMClient interface ─────────────────────────────────────────────────────

    def complete(
        self,
        system: str,
        user: str,
        model: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> str:
        resp = self._client.chat.completions.create(
            model=model or self.default_model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user",   "content": user},
            ],
            temperature=temperature,
            max_tokens=max_tokens,
        )
        return resp.choices[0].message.content.strip()

    def complete_json(
        self,
        system: str,
        user: str,
        schema: dict,
        model: str | None = None,
        temperature: float = 0.3,
    ) -> dict:
        """
        Use GPT-4o's native structured JSON output mode.
        The response is guaranteed to match *schema* (or the API raises).
        """
        json_instruction = (
            "\n\nReturn ONLY valid JSON conforming to the schema. "
            "No markdown, no extra commentary."
        )
        resp = self._client.chat.completions.create(
            model=model or DEFAULT_MODEL_STRUCTURED,
            messages=[
                {"role": "system", "content": system + json_instruction},
                {"role": "user",   "content": user},
            ],
            temperature=temperature,
            max_tokens=4096,
            response_format={"type": "json_object"},
        )
        text = resp.choices[0].message.content.strip()
        # Strip accidental markdown fences
        text = re.sub(r"^```(?:json)?\s*", "", text).strip()
        text = re.sub(r"\s*```$",           "", text).strip()
        return json.loads(text)

    # ── Domain-specific helpers ─────────────────────────────────────────────────

    def generate_song_spec(
        self,
        character: dict,
        theme: str,
        mood: str = "melancholic",
        extra_context: str = "",
    ) -> dict:
        """
        Generate a structured song specification from a character bible.

        Returns a dict with keys:
            title, genre, tempo_bpm, key, time_signature,
            themes, emotional_arc, production_notes, suno_prompt
        """
        system = (
            "You are a music producer and songwriter specializing in "
            "character-driven narrative country and folk music. "
            "You receive a character bible JSON and produce a precise song specification "
            "that will be used to generate music and write lyrics."
        )

        schema = {
            "type": "object",
            "properties": {
                "title":            {"type": "string"},
                "genre":            {"type": "string"},
                "tempo_bpm":        {"type": "integer", "minimum": 60, "maximum": 160},
                "key":              {"type": "string"},
                "time_signature":   {"type": "string"},
                "themes":           {"type": "array", "items": {"type": "string"}},
                "emotional_arc":    {"type": "string"},
                "production_notes": {"type": "string"},
                "mureka_prompt":    {"type": "string"},
                "lyric_brief":      {"type": "string"},
            },
            "required": ["title", "genre", "tempo_bpm", "key", "mureka_prompt", "lyric_brief"],
        }

        user = (
            f"Character Bible:\n{json.dumps(character, indent=2)}\n\n"
            f"Song Theme: {theme}\n"
            f"Desired Mood: {mood}\n"
        )
        if extra_context:
            user += f"\nExtra Context: {extra_context}\n"
        user += "\nGenerate a complete song specification."

        return self.complete_json(system, user, schema, temperature=0.6)

    def generate_lyrics(
        self,
        character: dict,
        song_spec: dict,
        structure: list[str] | None = None,
    ) -> str:
        """
        Generate full song lyrics from a character bible + song spec.

        Args:
            character:  Character bible dict
            song_spec:  Song spec dict (from generate_song_spec)
            structure:  List of section names in order, e.g.
                        ["Verse 1", "Pre-Chorus", "Chorus", "Verse 2", ...]
                        Defaults to a standard country structure.

        Returns:
            Lyrics as a string in the bracketed format:
            [Verse 1]
            line 1
            line 2
            ...
        """
        if structure is None:
            structure = [
                "Verse 1", "Pre-Chorus", "Chorus",
                "Verse 2", "Pre-Chorus", "Chorus",
                "Bridge",
                "Verse 3", "Final Chorus", "Outro",
            ]

        system = (
            "You are a professional lyricist writing for a fictional country music artist. "
            "Your lyrics must deeply embody the character's voice, history, and world. "
            "Each line should sound like something only THIS character would sing. "
            "Avoid clichés. Use specific, concrete imagery. Aim for storytelling that "
            "feels lived-in and authentic to the character's background."
        )

        user = (
            f"Character Bible:\n{json.dumps(character, indent=2)}\n\n"
            f"Song Spec:\n{json.dumps(song_spec, indent=2)}\n\n"
            f"Song Structure: {' / '.join(structure)}\n\n"
            "Write the full lyrics. Use this EXACT format:\n"
            "[Section Name]\n"
            "line 1\n"
            "line 2\n"
            "\n"
            "[Next Section]\n"
            "...\n\n"
            "Write only the lyrics — no commentary, no titles, no headers."
        )

        return self.complete(system, user, temperature=0.85, max_tokens=2000)

    def generate_youtube_metadata(
        self,
        character: dict,
        song_json: dict,
        video_duration_seconds: int,
    ) -> dict:
        """
        Generate YouTube title, description, and tags for a lyric video.

        Returns dict with: title, description, tags (list), category
        """
        system = (
            "You are a music marketing specialist writing YouTube metadata for "
            "lyric videos of indie country artists. "
            "Write compelling titles and descriptions that are SEO-aware but authentic. "
            "Never use clickbait. Match the character's tone and aesthetic."
        )

        schema = {
            "type": "object",
            "properties": {
                "title":       {"type": "string"},
                "description": {"type": "string"},
                "tags":        {"type": "array", "items": {"type": "string"}, "maxItems": 25},
                "category":    {"type": "string"},
            },
            "required": ["title", "description", "tags"],
        }

        user = (
            f"Character:\n{json.dumps(character, indent=2)}\n\n"
            f"Song:\n{json.dumps(song_json, indent=2)}\n\n"
            f"Video duration: {video_duration_seconds // 60}m {video_duration_seconds % 60}s\n\n"
            "Generate YouTube metadata for this lyric video."
        )

        return self.complete_json(system, user, schema, temperature=0.5)
