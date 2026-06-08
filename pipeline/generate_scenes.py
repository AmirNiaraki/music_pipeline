"""
Generate scene images for all songs of a character.

Each song JSON must have a `scene_prompt` field.
Images are saved to:
    characters/<char_id>/images/scenes/<song_id>_scene.png          (landscape only)
    characters/<char_id>/images/scenes/<song_id>_scene_with_anchor.png  (character in scene)

Anchors live directly in the character directory:
    characters/<char_id>/anchor1.png   (canonical approved anchor)

Usage:
    # Pure landscape scenes (no character)
    python3 -m pipeline.generate_scenes --char-id char_001_luke_bently

    # Scenes WITH character inserted (Nano Banana img+text generation)
    python3 -m pipeline.generate_scenes --char-id char_001_luke_bently --with-character

    # One specific song
    python3 -m pipeline.generate_scenes \
        --song characters/char_001_luke_bently/songs/song_0001_the_train_station.json

    # Dry run
    python3 -m pipeline.generate_scenes --char-id char_001_luke_bently --dry-run --with-character
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# ── Negative prompt applied to every scene ─────────────────────────────────────
SCENE_NEGATIVE = (
    "human faces, portrait, people facing camera, close-up face, "
    "cartoon, anime, bright pop colors, cheerful lighting, modern fashion, "
    "neon, urban skyline, text, watermark, blurry, low quality"
)


def load_approved_anchor(base_dir: Path, char_id: str) -> Path | None:
    """
    Find the approved anchor for a character.
    Checks character.json visual_identity.approved_anchor first,
    then falls back to anchor1.png directly in the character directory.
    Anchors live in: characters/<char_id>/anchor1.png
    """
    char_dir = base_dir / "characters" / char_id

    # 1. Check character.json
    char_json = char_dir / "character.json"
    if char_json.exists():
        char = json.loads(char_json.read_text())
        rel = char.get("visual_identity", {}).get("approved_anchor", "")
        if rel:
            p = base_dir / rel
            if p.exists():
                return p

    # 2. Fall back to anchor1.png in character directory
    fallback = char_dir / "anchor1.png"
    return fallback if fallback.exists() else None


def load_manifest(base_dir: Path) -> dict:
    p = base_dir / "manifest.json"
    if p.exists():
        return json.loads(p.read_text())
    return {}


def find_songs_for_char(base_dir: Path, char_id: str) -> list[Path]:
    char_dir = base_dir / "characters" / char_id / "songs"
    if not char_dir.exists():
        sys.exit(f"Character dir not found: {char_dir}")
    return sorted(char_dir.glob("song_*.json"))


def scene_output_path(base_dir: Path, song: dict) -> Path:
    # Derive char dir from song_id: char_001_luke_bently_song_0001 → char_001_luke_bently
    song_id: str = song.get("song_id", "")
    parts = song_id.rsplit("_song_", 1)
    char_id = parts[0] if len(parts) == 2 else "unknown"
    scene_dir = base_dir / "characters" / char_id / "images" / "scenes"
    scene_dir.mkdir(parents=True, exist_ok=True)
    slug = song_id  # e.g. char_001_luke_bently_song_0001
    return scene_dir / f"{slug}_scene.png"


CHARACTER_INSERT_SUFFIX = (
    " The character from the reference image — a rugged weathered cowboy in a wide-brim "
    "brown hat and shearling leather jacket — appears naturally in this scene. Show him "
    "from behind, as a silhouette, or at a distance integrated into the environment. "
    "Do not show his face. Keep full cinematic 16:9 framing. Realistic, photographic."
)


def scene_output_path_with_anchor(base_dir: Path, song: dict) -> Path:
    """Output path for scenes with the character inserted."""
    base = scene_output_path(base_dir, song)
    return base.parent / (base.stem + "_with_anchor.png")


def generate_scene(
    song_path: Path,
    base_dir: Path,
    anchor: Path | None,
    dry_run: bool,
    client,
    with_character: bool = False,
) -> Path | None:
    song = json.loads(song_path.read_text())
    song_id = song.get("song_id", song_path.stem)
    title   = song.get("title", song_path.stem)
    prompt  = song.get("scene_prompt", "").strip()
    score   = song.get("score", 0)

    if not prompt:
        print(f"  [SKIP] {song_id}: no scene_prompt set")
        return None

    if with_character:
        out_path = scene_output_path_with_anchor(base_dir, song)
        full_prompt = prompt + CHARACTER_INSERT_SUFFIX
        refs = [anchor] if anchor and anchor.exists() else None
        if not refs:
            print(f"  [SKIP] {song_id}: --with-character requires an anchor image")
            return None
    else:
        out_path = scene_output_path(base_dir, song)
        full_prompt = prompt
        refs = None

    if out_path.exists():
        print(f"  [EXISTS] {out_path.name} — skipping (delete to regenerate)")
        return out_path

    mode_tag = "+character" if with_character else "landscape"
    print(f"\n  [{score:2d}] {title}  [{mode_tag}]")
    print(f"       prompt: {full_prompt[:90]}…")

    if dry_run:
        print(f"       → DRY RUN, would save to {out_path}")
        return None

    try:
        path = client.generate_scene(
            prompt=full_prompt,
            negative=SCENE_NEGATIVE,
            width=1920,
            height=1080,
            reference_images=refs,
            output_dir=out_path.parent,
            filename=out_path.name,
        )
    except RuntimeError as e:
        msg = str(e)
        print(f"       ERROR: {msg[:120]}")
        if "402" in msg or "credits" in msg.lower():
            # Hard stop — no point continuing if account is empty
            sys.exit(f"\n  Stopping: {msg}")
        return None
    print(f"       → saved: {path}")
    return path


def main() -> None:
    from pipeline.integrations.env_loader import load_env
    load_env()

    ap = argparse.ArgumentParser(description="Generate scene images for songs")
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--char-id", help="Character ID, e.g. char_001_luke_bently")
    group.add_argument("--song",    help="Path to a single song JSON")
    ap.add_argument("--anchor",         help="Explicit anchor PNG path (default: auto from character dir)")
    ap.add_argument("--with-character", action="store_true",
                    help="Insert character into scene via Nano Banana img+text (saves as *_with_anchor.png)")
    ap.add_argument("--dry-run",        action="store_true", help="Print prompts without generating")
    args = ap.parse_args()

    base_dir = Path(__file__).parent.parent

    if args.anchor:
        anchor = Path(args.anchor)
    elif args.char_id:
        # Auto-load approved anchor from character.json
        anchor = load_approved_anchor(base_dir, args.char_id)
        if anchor:
            print(f"  Using approved anchor: {anchor.name}")
        else:
            print("  No approved anchor found — generating without reference")
    else:
        # Single song mode: derive char_id from song path
        song_data = json.loads(Path(args.song).read_text())
        song_id = song_data.get("song_id", "")
        char_id_from_song = song_id.rsplit("_song_", 1)[0] if "_song_" in song_id else ""
        anchor = load_approved_anchor(base_dir, char_id_from_song) if char_id_from_song else None
        if anchor:
            print(f"  Using approved anchor: {anchor.name}")

    if args.dry_run:
        fal_client = None
    else:
        from pipeline.integrations.registry import get_client
        fal_client = get_client("scene_generation")

    if args.song:
        song_paths = [Path(args.song)]
    else:
        song_paths = find_songs_for_char(base_dir, args.char_id)

    with_character = args.with_character

    total = len(song_paths)
    ok = 0
    for i, sp in enumerate(song_paths, 1):
        print(f"[{i}/{total}] {sp.name}")
        result = generate_scene(sp, base_dir, anchor, args.dry_run, fal_client,
                                with_character=with_character)
        if result:
            ok += 1

    mode = "with-character" if with_character else "landscape"
    print(f"\n{'DRY RUN — ' if args.dry_run else ''}Done [{mode}]: {ok}/{total} scenes generated.")


if __name__ == "__main__":
    main()
