"""
Model registry — maps task names to the best available provider.

SINGLE-KEY SETUP (recommended):
    Set only OPENROUTER_API_KEY in .env
    → all text tasks (lyrics, song spec, metadata, style analysis) run through OpenRouter
    → image generation uses Nano Banana (Gemini image models) via OpenRouter — same key
    → add MUREKA_API_KEY when you want cloud music generation
    → FAL_KEY is optional (fal.ai Flux 2 Pro); Nano Banana is preferred

Priority order for text tasks:
    OPENROUTER_API_KEY first  (single-key setup — recommended)
    OPENAI_API_KEY second     (direct OpenAI, optional upgrade)

IMPORTANT — OpenRouter capabilities:
    ✅ Text generation (LLMs): Claude, GPT-4o, Gemini, Qwen, Llama, etc.
    ✅ Image generation: Gemini image models, GPT image via chat completions endpoint
    ❌ Audio/music generation: NOT supported — OpenRouter has no audio output models.
       For music: use Mureka API (MUREKA_API_KEY) or run generate_audio.py (numpy fallback).

Usage:
    from pipeline.integrations.registry import get_client, status

    llm    = get_client("lyric_generation")   # → OpenRouter (Claude Opus 4.7)
    music  = get_client("music_generation")   # → Mureka V7
    images = get_client("scene_generation")   # → Nano Banana (Gemini) via OpenRouter

    # Check which tasks are ready with current keys:
    python -m pipeline.integrations.registry

Task → Model routing (via OpenRouter):
    lyric_generation    anthropic/claude-opus-4-7      best creative writing (most expensive)
    backstory           anthropic/claude-opus-4-7
    song_spec           anthropic/claude-opus-4-7      best structured creative JSON
    youtube_metadata    openai/gpt-4o-mini             fast, cheap
    style_analysis      qwen/qwen3-vl-235b-a22b-instruct  best vision model for analysis
    video_validation    qwen/qwen3.5-plus-20260420     accepts video input directly
"""
from __future__ import annotations

import os
from functools import lru_cache
from typing import Literal

# Auto-load .env on first import
import pipeline.integrations.env_loader  # noqa: F401  (side-effect import)

TaskName = Literal[
    "lyric_generation",
    "song_spec",
    "character_generation",
    "backstory",
    "youtube_metadata",
    "style_analysis",
    "video_validation",
    "music_generation",
    "anchor_generation",
    "scene_generation",
]

# OpenRouter model to use per task (all accessible via one OPENROUTER_API_KEY)
# lyric_generation and song_spec use claude-opus-4-7 — the most capable (and most expensive)
# Claude model, chosen deliberately for maximum creative quality in song generation.
OPENROUTER_MODELS: dict[str, str] = {
    "lyric_generation":      "openai/gpt-4o",      # ChatGPT-4o via OpenRouter
    "song_spec":             "openai/gpt-4o",
    "character_generation":  "openai/gpt-4o",
    "backstory":             "openai/gpt-4o",
    "youtube_metadata":      "openai/gpt-4o-mini",
    "style_analysis":        "qwen/qwen3-vl-235b-a22b-instruct",
    "video_validation":      "qwen/qwen3.5-plus-20260420",
    "default":               "openai/gpt-4o-mini",
}


# ── Key detection ───────────────────────────────────────────────────────────────

def _has(key: str) -> bool:
    return bool(os.environ.get(key, "").strip())


def _require_one(*keys: str, task: str) -> None:
    for k in keys:
        if _has(k):
            return
    key_list = " or ".join(keys)
    raise EnvironmentError(
        f"\n  Task '{task}' needs an API key.\n"
        f"  Add this to music_pipeline/.env:\n\n"
        f"      {keys[0]}=your_key_here\n\n"
        f"  Get a key at: {_signup_url(keys[0])}"
    )


def _signup_url(key: str) -> str:
    urls = {
        "OPENROUTER_API_KEY": "https://openrouter.ai/keys",
        "MUREKA_API_KEY":     "https://platform.mureka.ai",
        "FAL_KEY":            "https://fal.ai/dashboard/keys",
        "OPENAI_API_KEY":     "https://platform.openai.com/api-keys",
    }
    return urls.get(key, "https://openrouter.ai/keys")


# ── Cached client factories ─────────────────────────────────────────────────────

@lru_cache(maxsize=None)
def _openrouter(model: str):
    from pipeline.integrations.openrouter import OpenRouterClient
    return OpenRouterClient(default_model=model)


@lru_cache(maxsize=None)
def _openai(model: str):
    from pipeline.integrations.openai_client import OpenAIClient
    return OpenAIClient(default_model=model)


@lru_cache(maxsize=None)
def _mureka():
    from pipeline.integrations.mureka import MurekaClient
    return MurekaClient()


@lru_cache(maxsize=None)
def _fal():
    from pipeline.integrations.fal_client import FalClient
    return FalClient()


@lru_cache(maxsize=None)
def _nanobanana():
    from pipeline.integrations.nanobanana import NanaBananaClient
    return NanaBananaClient()


# ── Public API ──────────────────────────────────────────────────────────────────

def get_client(task: TaskName):
    """
    Return the best available client for *task*.

    For all text tasks, OPENROUTER_API_KEY is checked first.
    OPENAI_API_KEY is an optional direct-access upgrade.

    Raises EnvironmentError with signup URL if no key is available.
    """
    match task:

        # ── Text / LLM tasks — OpenRouter first ───────────────────────────────
        case "lyric_generation" | "song_spec" | "character_generation" | "backstory" | "youtube_metadata" | "style_analysis" | "video_validation":
            model = OPENROUTER_MODELS.get(task, OPENROUTER_MODELS["default"])

            if _has("OPENROUTER_API_KEY"):
                return _openrouter(model)

            # Direct OpenAI as fallback if someone only has that key
            if _has("OPENAI_API_KEY"):
                openai_model = {
                    "song_spec":        "gpt-4o",
                    "youtube_metadata": "gpt-4o-mini",
                }.get(task, "gpt-4o")
                return _openai(openai_model)

            _require_one("OPENROUTER_API_KEY", task=task)

        # ── Music generation ───────────────────────────────────────────────────
        case "music_generation":
            _require_one("MUREKA_API_KEY", task=task)
            return _mureka()

        # ── Image generation ───────────────────────────────────────────────────
        case "anchor_generation" | "scene_generation":
            # Nano Banana (Gemini image models) via OpenRouter — preferred, same key as LLM tasks
            if _has("OPENROUTER_API_KEY"):
                return _nanobanana()
            # fal.ai Flux 2 Pro — optional alternative
            fal_ok = _has("FAL_KEY") or _has("FALAI_KEY") or _has("FAL_API_KEY")
            if fal_ok:
                return _fal()
            _require_one("OPENROUTER_API_KEY", task=task)
            return None  # unreachable

        case _:
            raise ValueError(f"Unknown task: '{task}'")


def status() -> dict[str, str]:
    """
    Return a human-readable status dict for all tasks.
    Run directly:  python -m pipeline.integrations.registry
    """
    lines: dict[str, str] = {}

    text_tasks = ["lyric_generation", "backstory", "song_spec", "youtube_metadata", "style_analysis", "video_validation"]
    for t in text_tasks:
        if _has("OPENROUTER_API_KEY"):
            model = OPENROUTER_MODELS.get(t, "?")
            lines[t] = f"✅ OpenRouter → {model}"
        elif _has("OPENAI_API_KEY"):
            lines[t] = "✅ OpenAI (direct)"
        else:
            lines[t] = "❌ needs OPENROUTER_API_KEY  →  openrouter.ai/keys"

    lines["music_generation"] = (
        "✅ Mureka V7" if _has("MUREKA_API_KEY")
        else "❌ needs MUREKA_API_KEY  →  platform.mureka.ai"
    )

    if _has("OPENROUTER_API_KEY"):
        img_status = "✅ Nano Banana 2 (Gemini 3.1 Flash Image) via OpenRouter"
    elif _has("FAL_KEY") or _has("FALAI_KEY") or _has("FAL_API_KEY"):
        img_status = "✅ fal.ai Flux 2 Pro"
    else:
        img_status = "❌ needs OPENROUTER_API_KEY  →  openrouter.ai/keys"
    lines["anchor_generation"] = img_status
    lines["scene_generation"]  = img_status

    return lines


# ── CLI ─────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("\n  Music Pipeline — API Key Status")
    print("  " + "─" * 50)
    for task, state in status().items():
        print(f"  {task:<22} {state}")
    print()

    if not _has("OPENROUTER_API_KEY"):
        print("  ── Quick setup ──────────────────────────────────")
        print("  1. Get a free key at: https://openrouter.ai/keys")
        print(f"  2. Add to .env:  OPENROUTER_API_KEY=sk-or-...")
        print("  3. Re-run this check")
    print()
