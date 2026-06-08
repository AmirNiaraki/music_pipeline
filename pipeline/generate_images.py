"""
generate_images.py — Generate anchor portraits and scene images for characters.

Reads each character JSON, builds cinematic prompts from the character's
visual_identity and scene_rules, and generates images via the best available
image backend (fal.ai Flux 2 Pro if FAL_KEY is set, otherwise DALL-E 3 via
OPENROUTER_API_KEY).

Output directories:
  images/anchors/<char_id>/   — portrait/reference images (square)
  images/scenes/<char_id>/    — scene images (16:9 landscape)

Usage:
  # One character
  python -m pipeline.generate_images --char characters/char_001_luke_bently.json

  # All characters at once
  python -m pipeline.generate_images --all

  # Specify counts
  python -m pipeline.generate_images --char characters/char_001_luke_bently.json \\
      --anchors 3 --scenes 3

  # Regenerate a specific image (retry a bad result)
  python -m pipeline.generate_images --char characters/char_001_luke_bently.json \\
      --anchor-index 2     # regenerate anchors[2]
  python -m pipeline.generate_images --char characters/char_001_luke_bently.json \\
      --scene-index 0      # regenerate scenes[0]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.config import BASE_DIR, CHARACTERS_DIR, ANCHORS_DIR, IMAGES_DIR


# ── Prompt builders ────────────────────────────────────────────────────────────

def _anchor_prompts(char: dict) -> list[str]:
    """
    Build 3 anchor portrait prompts with different compositions.
    All are photorealistic, 1:1, character-focused.
    """
    tmpl    = char.get("image_prompt_template", {})
    base    = tmpl.get("base_prompt", "")
    name    = char["character_name"]
    vis     = char.get("visual_identity", {})
    clothing= ", ".join(vis.get("clothing", [])[:3])
    colors  = ", ".join(vis.get("signature_colors", [])[:3])
    must    = ". ".join(vis.get("must_keep", [])[:3])

    styles = [
        # 1. Centered, direct gaze — primary reference
        (
            f"Photorealistic cinematic portrait, direct gaze, center frame. {base} "
            f"Clothing: {clothing}. Color palette: {colors}. {must}. "
            "Shot with a 50mm lens at f/2.8, shallow depth of field, "
            "natural lighting, no flash, film grain. Ultra high detail."
        ),
        # 2. Character on the right, landscape open on left
        (
            f"Photorealistic wide portrait. {name} stands on the right third of the frame, "
            f"left two-thirds open showing the landscape background. {base} "
            f"Clothing: {clothing}. Documentary photography style, rule-of-thirds composition, "
            "cinematic widescreen framing. Natural light."
        ),
        # 3. Character on the left, moody silhouette / dramatic angle
        (
            f"Photorealistic cinematic portrait. {name} on the left third of the frame, "
            f"looking toward the right. {base} "
            f"Dramatic rim lighting, late-day sun behind, slight silhouette effect. "
            f"{must}. Cinematographer's eye, ARRI look, deep shadows."
        ),
    ]
    return styles


def _scene_prompts(char: dict) -> list[str]:
    """
    Build 3 scene image prompts: landscape, mid-distance character, close action.
    All are cinematic 16:9, no text, high photorealism.
    """
    tmpl     = char.get("image_prompt_template", {})
    negative = tmpl.get("negative_prompt", "")
    name     = char["character_name"]
    rules    = char.get("scene_rules", {})
    settings = rules.get("allowed_settings", [])
    cats     = rules.get("scene_categories", [])
    vis      = char.get("visual_identity", {})
    colors   = ", ".join(vis.get("signature_colors", [])[:4])
    tmpl_base = tmpl.get("base_prompt", "")

    # Pick 3 distinct settings from the list
    chosen_settings = settings[:3] if len(settings) >= 3 else settings + ["wide establishing shot"] * (3 - len(settings))

    # Category hints
    cat_hint = [cats[i] if i < len(cats) else "hero portrait" for i in range(3)]

    prompts = [
        # Scene 1: pure landscape, no character — establishes world
        (
            f"Photorealistic cinematic landscape, ultra wide shot, {chosen_settings[0]}. "
            f"Country / rural setting, no people, establishing shot. "
            f"Color palette: {colors}. "
            "Cinematic photography, 35mm lens, golden hour or dusk, "
            "perfect composition, film grain, dramatic sky. No text, no logo."
        ),
        # Scene 2: character right composition (open left for lyrics)
        (
            f"Photorealistic cinematic shot. {name} stands on the RIGHT side of the frame, "
            f"left half open and clear for text. {chosen_settings[1]} in background. "
            f"{tmpl_base} "
            "Wide cinematic framing, {cat_hint[1]} composition, natural light. No text, no logo."
        ),
        # Scene 3: character left composition (open right for lyrics)
        (
            f"Photorealistic cinematic shot. {name} stands on the LEFT side of the frame, "
            f"right half open and clear for text. {chosen_settings[2]} in background. "
            f"{tmpl_base} "
            "Wide cinematic framing, {cat_hint[2]} composition, natural light. No text, no logo."
        ),
    ]
    return prompts


def _negative(char: dict) -> str:
    tmpl = char.get("image_prompt_template", {})
    base_neg = tmpl.get("negative_prompt", "")
    standard = "text, watermark, logo, blurry, distorted face, extra fingers, cartoon, CGI render"
    return f"{base_neg}, {standard}" if base_neg else standard


# ── Filename helpers ───────────────────────────────────────────────────────────

def _anchor_filename(char: dict, idx: int) -> str:
    name_slug = char["character_name"].lower().replace(" ", "_")
    return f"{name_slug}_anchor_{idx:03d}.png"


def _scene_filename(char: dict, idx: int, composition: str = "right") -> str:
    name_slug = char["character_name"].lower().replace(" ", "_")
    return f"{name_slug}_scene_{idx:03d}_{composition}.png"


# ── Core generation function ───────────────────────────────────────────────────

def generate_for_character(
    char_path:     Path,
    n_anchors:     int = 3,
    n_scenes:      int = 3,
    anchor_index:  int | None = None,   # None = generate all
    scene_index:   int | None = None,   # None = generate all
    delay:         float = 2.0,
) -> dict:
    """
    Generate anchor portraits and scene images for one character.

    Returns dict with 'anchors' and 'scenes' lists of generated Paths.
    """
    with open(char_path) as f:
        char = json.load(f)

    char_id   = char["character_id"]
    char_name = char["character_name"]

    print(f"\n{'═'*62}")
    print(f"  Character : {char_name}  ({char_id})")
    print(f"  Anchors   : {n_anchors}   Scenes: {n_scenes}")
    print(f"{'─'*62}")

    from pipeline.integrations.registry import get_client

    client = get_client("anchor_generation")
    print(f"  Backend   : {type(client).__name__}")

    anchor_dir = ANCHORS_DIR / char_id
    scene_dir  = IMAGES_DIR  / char_id
    anchor_dir.mkdir(parents=True, exist_ok=True)
    scene_dir.mkdir(parents=True, exist_ok=True)

    anchor_prompts = _anchor_prompts(char)
    scene_prompts  = _scene_prompts(char)
    negative       = _negative(char)

    result = {"anchors": [], "scenes": []}

    # ── Anchors ───────────────────────────────────────────────────────────
    anchor_indices = [anchor_index] if anchor_index is not None else list(range(n_anchors))

    for i in anchor_indices:
        if i >= len(anchor_prompts):
            print(f"  [warn] no anchor prompt for index {i}")
            continue

        fname = _anchor_filename(char, i + 1)
        out   = anchor_dir / fname

        if out.exists() and anchor_index is None:
            print(f"  [anchor {i+1}] exists — skipping ({fname})")
            result["anchors"].append(out)
            continue

        print(f"\n  [anchor {i+1}/{n_anchors}] generating …")
        try:
            path = client.generate_anchor(
                prompt=anchor_prompts[i],
                negative=negative,
                width=1024,
                height=1024,
                output_dir=anchor_dir,
                filename=fname,
            )
            print(f"  [anchor {i+1}] ✅ {path.name}  ({path.stat().st_size // 1024} KB)")
            result["anchors"].append(path)
        except Exception as e:
            print(f"  [anchor {i+1}] ❌ FAILED: {e}")

        if delay and i < max(anchor_indices):
            time.sleep(delay)

    # ── Scenes ────────────────────────────────────────────────────────────
    scene_indices = [scene_index] if scene_index is not None else list(range(n_scenes))
    compositions  = ["center", "right", "left"]

    for i in scene_indices:
        if i >= len(scene_prompts):
            print(f"  [warn] no scene prompt for index {i}")
            continue

        comp  = compositions[i % len(compositions)]
        fname = _scene_filename(char, i + 1, comp)
        out   = scene_dir / fname

        if out.exists() and scene_index is None:
            print(f"  [scene {i+1}] exists — skipping ({fname})")
            result["scenes"].append(out)
            continue

        # Use anchor reference for scenes 2+ if anchors were generated
        ref_images: list[Path] | None = None
        if result["anchors"]:
            ref_images = result["anchors"][:1]   # primary anchor as reference

        print(f"\n  [scene {i+1}/{n_scenes}] composition={comp}  generating …")
        try:
            path = client.generate_scene(
                prompt=scene_prompts[i],
                negative=negative,
                width=1792,
                height=1024,
                reference_images=ref_images,
                output_dir=scene_dir,
                filename=fname,
            )
            print(f"  [scene {i+1}] ✅ {path.name}  ({path.stat().st_size // 1024} KB)")
            result["scenes"].append(path)
        except Exception as e:
            print(f"  [scene {i+1}] ❌ FAILED: {e}")

        if delay and i < max(scene_indices):
            time.sleep(delay)

    # ── Summary ───────────────────────────────────────────────────────────
    print(f"\n  Generated: {len(result['anchors'])} anchors, {len(result['scenes'])} scenes")
    print(f"  Anchors  → {anchor_dir}")
    print(f"  Scenes   → {scene_dir}")
    print(f"{'═'*62}\n")

    return result


# ── CLI ─────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Generate anchor + scene images for one or all characters."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--char", help="Path to a single character JSON")
    group.add_argument("--all",  action="store_true", help="Process all characters in characters/")

    parser.add_argument("--anchors",       type=int, default=3, help="Number of anchor images (default 3)")
    parser.add_argument("--scenes",        type=int, default=3, help="Number of scene images (default 3)")
    parser.add_argument("--anchor-index",  type=int, default=None, help="Regenerate a single anchor by 0-based index")
    parser.add_argument("--scene-index",   type=int, default=None, help="Regenerate a single scene by 0-based index")
    parser.add_argument("--delay",         type=float, default=2.0, help="Seconds between API calls (default 2.0)")

    args = parser.parse_args()

    if args.all:
        char_paths = sorted(CHARACTERS_DIR.glob("char_*.json"))
        if not char_paths:
            print(f"ERROR: no character JSONs found in {CHARACTERS_DIR}")
            sys.exit(1)
        print(f"Found {len(char_paths)} characters")
        for cp in char_paths:
            generate_for_character(
                cp,
                n_anchors=args.anchors,
                n_scenes=args.scenes,
                delay=args.delay,
            )
    else:
        cp = Path(args.char)
        if not cp.is_absolute():
            cp = BASE_DIR / cp
        if not cp.exists():
            print(f"ERROR: character JSON not found: {cp}")
            sys.exit(1)

        generate_for_character(
            cp,
            n_anchors=args.anchors,
            n_scenes=args.scenes,
            anchor_index=args.anchor_index,
            scene_index=args.scene_index,
            delay=args.delay,
        )


if __name__ == "__main__":
    main()
