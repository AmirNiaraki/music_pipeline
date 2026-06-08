"""
Batch-encode waveform-only lyric videos for all songs of a character.
Uses each song's scene image as the video background.

Usage:
    # Plain scene images
    python3 batch_encode_scenes.py --char-id char_001_luke_bently

    # Scenes with character inserted (uses *_scene_with_anchor.png)
    python3 batch_encode_scenes.py --char-id char_001_luke_bently --with-character

    # Re-encode existing files
    python3 batch_encode_scenes.py --char-id char_001_luke_bently --overwrite
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).parent


def slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def find_mp3(songs_dir: Path, song_num: str) -> Path | None:
    candidates = sorted(songs_dir.glob(f"song_{song_num}_*.mp3"))
    return candidates[0] if candidates else None


def find_json(songs_dir: Path, song_num: str) -> Path | None:
    candidates = sorted(songs_dir.glob(f"song_{song_num}_*.json"))
    return candidates[0] if candidates else None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--char-id", default="char_001_luke_bently")
    ap.add_argument("--with-character", action="store_true",
                    help="Use *_scene_with_anchor.png images (character in scene)")
    ap.add_argument("--overwrite", action="store_true",
                    help="Re-encode even if output already exists")
    args = ap.parse_args()

    char_dir   = BASE_DIR / "characters" / args.char_id
    songs_dir  = char_dir / "songs"
    scenes_dir = char_dir / "images" / "scenes"
    video_dir  = char_dir / "videos"
    video_dir.mkdir(parents=True, exist_ok=True)

    # Choose scene image pattern based on mode
    if args.with_character:
        scene_pattern = f"{args.char_id}_song_*_scene_with_anchor.png"
        video_suffix  = "waveform_with_character"
    else:
        # Only plain _scene.png (exclude _with_anchor variants)
        scene_pattern = f"{args.char_id}_song_*_scene.png"
        video_suffix  = "waveform"

    scene_files = sorted(
        f for f in scenes_dir.glob(scene_pattern)
        if "_with_anchor" not in f.name or args.with_character
    )

    if not scene_files:
        sys.exit(f"No scene images found matching {scene_pattern} in {scenes_dir}")

    mode_label = "with-character" if args.with_character else "scene"
    print(f"Found {len(scene_files)} {mode_label} scene images for {args.char_id}")
    print(f"Output → {video_dir}\n")

    ok = skipped = failed = 0

    for scene_path in scene_files:
        # Extract song number: char_001_luke_bently_song_0001_scene[_with_anchor].png
        stem     = scene_path.stem                       # e.g. char_001_luke_bently_song_0001_scene
        song_id  = stem.replace("_scene_with_anchor", "").replace("_scene", "")
        song_num = song_id.rsplit("_song_", 1)[-1]      # 0001

        json_path = find_json(songs_dir, song_num)
        mp3_path  = find_mp3(songs_dir, song_num)

        if not json_path:
            print(f"  [SKIP] song_{song_num}: no JSON found")
            continue
        if not mp3_path:
            print(f"  [SKIP] song_{song_num}: no MP3 found")
            continue

        # Build output filename: song_id + song_slug + suffix
        # json_path.stem is e.g. "song_0001_the_train_station"
        # We want the slug part after "song_XXXX_"
        json_stem  = json_path.stem                       # song_0001_the_train_station
        song_slug  = "_".join(json_stem.split("_")[2:])   # the_train_station

        out_name = f"{song_id}_{song_slug}_{video_suffix}.mp4"
        out_path = video_dir / out_name

        if out_path.exists() and not args.overwrite:
            size_mb = out_path.stat().st_size / 1_048_576
            print(f"  [EXISTS] {out_name}  ({size_mb:.0f} MB) — skipping")
            skipped += 1
            continue

        print(f"  [ENCODE] {out_name}")
        cmd = [
            sys.executable, "-m", "pipeline.run",
            "--song",    str(json_path),
            "--audio",   str(mp3_path),
            "--anchor",  str(scene_path),
            "--output",  str(out_path),
            "--waveform-only",
            "--no-align",
        ]
        result = subprocess.run(cmd, cwd=str(BASE_DIR))
        if result.returncode == 0 and out_path.exists():
            size_mb = out_path.stat().st_size / 1_048_576
            print(f"           ✓  {out_name}  ({size_mb:.0f} MB)")
            ok += 1
        else:
            print(f"           ✗  FAILED: {out_name}")
            failed += 1

    print(f"\nDone [{mode_label}]: {ok} encoded, {skipped} skipped, {failed} failed")


if __name__ == "__main__":
    main()
