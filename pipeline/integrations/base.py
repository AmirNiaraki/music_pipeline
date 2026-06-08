"""
Abstract base classes for all AI service clients.

Every concrete integration must implement one of these ABCs so that the
registry can swap providers without touching pipeline stage code.
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from pathlib import Path


class LLMClient(ABC):
    """Text-in / text-out or structured JSON-out language model client."""

    @abstractmethod
    def complete(
        self,
        system: str,
        user: str,
        model: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> str:
        """
        Send a chat completion request.

        Args:
            system:      System prompt / context
            user:        User message
            model:       Model identifier (overrides client default)
            temperature: Sampling temperature (0.0 – 1.0)
            max_tokens:  Maximum tokens to generate

        Returns:
            The assistant's reply as a plain string.
        """

    @abstractmethod
    def complete_json(
        self,
        system: str,
        user: str,
        schema: dict,
        model: str | None = None,
        temperature: float = 0.3,
    ) -> dict:
        """
        Send a completion request that must return valid JSON
        conforming to *schema* (a JSON Schema dict).

        Returns:
            Parsed dict — caller can treat it as validated output.
        Raises:
            ValueError: if response cannot be parsed as JSON.
        """


class ImageGenClient(ABC):
    """Text-prompt → image file client."""

    @abstractmethod
    def generate(
        self,
        prompt: str,
        negative: str = "",
        width: int = 1920,
        height: int = 1080,
        **kwargs,
    ) -> Path:
        """
        Generate an image from a text prompt.

        Args:
            prompt:   Main generation prompt
            negative: Things to avoid (optional)
            width:    Output width in pixels
            height:   Output height in pixels
            **kwargs: Provider-specific extras (seed, steps, style, etc.)

        Returns:
            Path to the saved image file on disk.
        """

    def generate_batch(
        self,
        prompts: list[str],
        negative: str = "",
        width: int = 1920,
        height: int = 1080,
        **kwargs,
    ) -> list[Path]:
        """
        Generate multiple images. Default: serial calls to generate().
        Subclasses may override for native batching.
        """
        return [
            self.generate(p, negative=negative, width=width, height=height, **kwargs)
            for p in prompts
        ]


class MusicGenClient(ABC):
    """Lyrics + genre prompt → MP3 file(s) client."""

    @abstractmethod
    def generate(
        self,
        genre_prompt: str,
        lyric_prompt: str,
        n_candidates: int = 3,
        output_dir: Path | None = None,
        **kwargs,
    ) -> list[Path]:
        """
        Generate music candidates.

        Args:
            genre_prompt:  Style / genre description (e.g. "dark outlaw country, minor key")
            lyric_prompt:  Full lyrics text
            n_candidates:  Number of candidate tracks to generate
            output_dir:    Where to save the MP3s (default: SONGS_DIR/drafts)
            **kwargs:      Provider-specific extras (bpm, duration, title, etc.)

        Returns:
            List of Paths to the generated MP3 files.
            Length is <= n_candidates (some providers may return fewer).
        """
