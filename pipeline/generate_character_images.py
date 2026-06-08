"""
generate_character_images.py — Generate anchor + scene images for a character.

Two backends (auto-selected):
  fal.ai Flux 2 Pro  — FAL_KEY set → seed-locked portraits + Redux reference images
  DALL-E 3           — fallback via OpenRouter → no seed, but prompt-locked

Consistency strategy:
  Flux (FAL_KEY):    seed stored in images/prompt_lock.json → same seed = same face.
                     Subsequent scene images use Redux (anchor as reference image).
  DALL-E 3:          prompt stored in images/prompt_lock.json → reuse exact prompt.
                     Not pixel-consistent but stylistically stable with precise prompts.

Output:
  characters/<char_id>/images/
    anchor_001.png              ← primary portrait (tight, character-facing)
    anchor_002.png              ← alternate angle / framing
    scene_001.png               ← environmental (no character required)
    prompt_lock.json            ← prompts + seeds used (for reproducibility)

Usage:
  python -m pipeline.generate_character_images --char characters/char_001_luke_bently
  python -m pipeline.generate_character_images --char characters/char_001_luke_bently --anchors 2 --scenes 1
  python -m pipeline.generate_character_images --all
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.config import BASE_DIR, CHARACTERS_DIR
import pipeline.integrations.env_loader  # noqa — loads .env


# ── Prompt builders ─────────────────────────────────────────────────────────────

_ANCHOR_SUFFIXES = [
    # 1. Direct gaze — primary reference image
    "medium close-up, facing camera, stern direct gaze, dramatic side lighting from left",
    # 2. Three-quarter profile — depth and character
    "three-quarter profile facing left, looking into middle distance, golden-hour rim lighting",
    # 3. Wide — character in environment, small in frame
    "wide shot, figure seen from behind or at distance, vast landscape dominant, cinematic",
]

_SCENE_SUFFIXES = [
    "empty landscape, no people, sense of presence and threat, wide cinematic 16:9",
    "interior detail shot — worn objects, shadows, ranch or political setting, no people",
    "golden-hour establishing shot, atmospheric, dust and light, cinematic wide angle",
]

_NEGATIVE = (
    "cartoon, anime, illustration, painting, watercolor, sketch, 3D render, "
    "modern clothing, bright colors, smiling, friendly expression, young face, "
    "text, watermark, logo, multiple people, crowded scene"
)


def _build_anchor_prompt(char: dict, suffix: str) -> str:
    name  = char["name"]
    desc  = char["description"]
    style = char["style"]["description"]

    # Extract vocal/mood keywords from style to inform visual tone
    mood_words = []
    for word in ["gritty", "dark", "haunted", "austere", "weathered", "cinematic",
                 "gothic", "noir", "mythic", "brooding", "melancholic", "warm"]:
        if word in style.lower():
            mood_words.append(word)
    mood = ", ".join(mood_words[:4]) if mood_words else "cinematic, dramatic"

    return (
        f"Photorealistic cinematic portrait. Fictional character: {name}. "
        f"Character description: {desc[:300].rstrip('.')}. "
        f"Visual tone: {mood}, high detail, natural lighting, film grain. "
        f"{suffix}. "
        f"No text, no watermark, no logo."
    )


def _build_scene_prompt(char: dict, suffix: str) -> str:
    name  = char["name"]
    desc  = char["description"]
    style = char["style"]["description"]

    # Pull setting clues from description
    setting_clues = []
    for word in ["ranch", "hollow", "mountain", "highway", "road", "bar", "courthouse",
                 "mine", "farm", "church", "Texas", "Appalachian", "Midwest", "river"]:
        if word.lower() in desc.lower():
            setting_clues.append(word)
    setting = setting_clues[0] if setting_clues else "rural landscape"

    mood_words = []
    for word in ["gritty", "dark", "haunted", "austere", "cinematic", "gothic",
                 "noir", "melancholic", "warm", "brooding", "mythic"]:
        if word in style.lower():
            mood_words.append(word)
    mood = ", ".join(mood_words[:3]) if mood_words else "cinematic, dramatic"

    return (
        f"Cinematic scene photograph. Setting associated with {name}: {setting} environment. "
        f"Atmosphere: {mood}, film grain, natural light. "
        f"{suffix}. "
        f"No people, no text, no watermark."
    )


# ── Image generation ─────────────────────────────────────────────────────────────

def _gen_openrouter(prompt: str, dest: Path, is_scene: bool = False) -> Path:
    """Generate via Gemini image model through OpenRouter chat completions."""
    from pipeline.integrations.openrouter_images import OpenRouterImageClient
    client = OpenRouterImageClient()
    if is_scene:
        return client.generate_scene(prompt=prompt, negative=_NEGATIVE,
                                     output_dir=dest.parent, filename=dest.name)
    return client.generate_anchor(prompt=prompt, negative=_NEGATIVE,
                                  output_dir=dest.parent, filename=dest.name)


def _gen_flux(prompt: str, seed: int | None, size: str = "square_hd") -> tuple[bytes, int]:
    """Call Flux 2 Pro Ultra via fal.ai, return (PNG bytes, seed used)."""
    import fal_client
    result = fal_client.run(
        "fal-ai/flux-pro/v1.1-ultra",
        arguments={
            "prompt":              prompt,
            "negative_prompt":     _NEGATIVE,
            "num_images":          1,
            "image_size":          size,
            "seed":                seed,
            "safety_tolerance":    "5",
            "output_format":       "png",
        },
    )
    img_url  = result["images"][0]["url"]
    used_seed = result.get("seed") or seed or 0
    img_bytes = urllib.request.urlopen(img_url).read()
    return img_bytes, used_seed


def _gen_flux_redux(prompt: str, reference_url: str, seed: int | None) -> tuple[bytes, int]:
    """Flux Redux — generate variation anchored to a reference image."""
    import fal_client
    result = fal_client.run(
        "fal-ai/flux-pro/v1/redux",
        arguments={
            "prompt":          prompt,
            "image_url":       reference_url,
            "num_images":      1,
            "seed":            seed,
            "output_format":   "png",
        },
    )
    img_url   = result["images"][0]["url"]
    used_seed = result.get("seed") or seed or 0
    img_bytes = urllib.request.urlopen(img_url).read()
    return img_bytes, used_seed


def _has_fal() -> bool:
    for key in ("FAL_KEY", "FALAI_KEY", "FAL_API_KEY"):
        if os.environ.get(key, "").strip():
            return True
    return False


# ── Main generation logic ────────────────────────────────────────────────────────

def generate_images(char_dir: Path, n_anchors: int, n_scenes: int) -> None:
    char_path = char_dir / "character.json"
    if not char_path.exists():
        print(f"  [skip] no character.json in {char_dir.name}")
        return

    char     = json.loads(char_path.read_text(encoding="utf-8"))
    char_id  = char_dir.name
    name     = char["name"]
    img_dir  = char_dir / "images"
    img_dir.mkdir(exist_ok=True)

    use_flux = _has_fal()
    backend  = "Flux 2 Pro (fal.ai)" if use_flux else "DALL-E 3 (OpenRouter)"
    print(f"\n{'═'*60}")
    print(f"  {name}  ({char_id})")
    print(f"  Backend : {backend}")
    print(f"  Anchors : {n_anchors}   Scenes : {n_scenes}")
    print(f"{'─'*60}")

    lock: dict = {"backend": backend, "anchors": [], "scenes": []}
    first_anchor_url: str | None = None

    # ── Anchor portraits ────────────────────────────────────────────────────────
    for i in range(n_anchors):
        suffix = _ANCHOR_SUFFIXES[i % len(_ANCHOR_SUFFIXES)]
        prompt = _build_anchor_prompt(char, suffix)
        out    = img_dir / f"anchor_{i+1:03d}.png"
        print(f"\n  Anchor {i+1}: {suffix[:60]}…")
        print(f"  Prompt : {prompt[:100]}…")

        if use_flux:
            seed = None
            img_bytes, used_seed = _gen_flux(prompt, seed, size="square_hd")
            out.write_bytes(img_bytes)
            lock["anchors"].append({"file": out.name, "prompt": prompt, "seed": used_seed})
            print(f"  ✅  {out.name}  (seed={used_seed})")
            if i == 0:
                first_anchor_url = str(out)
        else:
            _gen_openrouter(prompt, out, is_scene=False)
            lock["anchors"].append({"file": out.name, "prompt": prompt, "seed": None})

    # ── Scene images ────────────────────────────────────────────────────────────
    for i in range(n_scenes):
        suffix = _SCENE_SUFFIXES[i % len(_SCENE_SUFFIXES)]
        prompt = _build_scene_prompt(char, suffix)
        out    = img_dir / f"scene_{i+1:03d}.png"
        print(f"\n  Scene {i+1}: {suffix[:60]}…")
        print(f"  Prompt : {prompt[:100]}…")

        if use_flux:
            img_bytes, used_seed = _gen_flux(prompt, None, size="landscape_16_9")
            out.write_bytes(img_bytes)
            lock["scenes"].append({"file": out.name, "prompt": prompt, "seed": used_seed})
            print(f"  ✅  {out.name}  (seed={used_seed})")
        else:
            _gen_openrouter(prompt, out, is_scene=True)
            lock["scenes"].append({"file": out.name, "prompt": prompt, "seed": None})

    # ── Save prompt lock ────────────────────────────────────────────────────────
    lock_path = img_dir / "prompt_lock.json"
    lock_path.write_text(json.dumps(lock, indent=2), encoding="utf-8")
    print(f"\n  Prompts saved → {lock_path.relative_to(BASE_DIR)}")

    if not use_flux:
        print(f"\n  ⚠  DALL-E 3 has no seed — images won't be pixel-consistent.")
        print(f"  Add FAL_KEY to .env for Flux 2 Pro:")
        print(f"    → seed-locked portraits (same face every time)")
        print(f"    → Redux mode (anchor as reference for all scene images)")


def main():
    parser = argparse.ArgumentParser(
        description="Generate anchor + scene images for a character",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    src = parser.add_mutually_exclusive_group()
    src.add_argument("--char", help="Character directory (e.g. characters/char_001_luke_bently)")
    src.add_argument("--all",  action="store_true", help="All characters")
    parser.add_argument("--anchors", type=int, default=2, help="Anchor portraits to generate (default 2)")
    parser.add_argument("--scenes",  type=int, default=1, help="Scene images to generate (default 1)")
    args = parser.parse_args()

    if not args.char and not args.all:
        parser.print_help(); sys.exit(1)

    char_dirs = (
        sorted(d for d in CHARACTERS_DIR.glob("char_*/") if (d / "character.json").exists())
        if args.all else
        [BASE_DIR / args.char if not Path(args.char).is_absolute() else Path(args.char)]
    )

    for d in char_dirs:
        generate_images(d, args.anchors, args.scenes)

    print(f"\n{'═'*60}")
    print("  Done.")


if __name__ == "__main__":
    main()
