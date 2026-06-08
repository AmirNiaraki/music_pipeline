"""
pipeline/integrations — AI service clients and model registry.

Quick-start:
    from pipeline.integrations.registry import get_client

    llm    = get_client("lyric_generation")   # → OpenRouter or OpenAI
    music  = get_client("music_generation")   # → Mureka V7 (cloud) or ACE-Step (local)
    images = get_client("scene_generation")   # → fal.ai Flux 2 Pro
"""
def get_client(task):
    """Lazy proxy — defers import so `python -m pipeline.integrations.registry` works cleanly."""
    from pipeline.integrations.registry import get_client as _get
    return _get(task)

__all__ = ["get_client"]
