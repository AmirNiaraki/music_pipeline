"""
studio.py — Single-command entry point for all pipeline tools.

Every task is one sub-command. Each sub-command maps to the correct module
so you don't have to remember which python -m command does what.

Usage:
  python -m pipeline.studio <command> [options]

Commands:
  song       Generate song spec + lyrics for a character
  images     Generate anchor portraits + scene images for characters
  video      Build a lyric video from a song JSON + audio file
  status     Show which API keys are configured and which tasks are ready

─────────────────────────────────────────────────────────────────────────────
SONG generation
─────────────────────────────────────────────────────────────────────────────
  python -m pipeline.studio song \\
    --char characters/char_001_luke_bently.json \\
    --theme "the empire falls" \\
    --title "Blood in the Dust"   # optional — AI picks if omitted
    --mood "grim, tragic"         # optional — from character JSON if omitted
    --verbose                     # print full lyrics preview

  Saves to: songs/<char_id>/song_XXX_<title_slug>.json

  To regenerate (overwrite an existing song file):
    python -m pipeline.studio song ... --overwrite songs/char_001/song_002_blood_in_the_dust.json

─────────────────────────────────────────────────────────────────────────────
IMAGE generation
─────────────────────────────────────────────────────────────────────────────
  # All characters at once (3 anchors + 3 scenes each)
  python -m pipeline.studio images --all

  # One character
  python -m pipeline.studio images --char characters/char_001_luke_bently.json

  # Custom count
  python -m pipeline.studio images --char ... --anchors 5 --scenes 10

  # Regenerate a bad image by index (0-based)
  python -m pipeline.studio images --char ... --anchor-index 1   # redo anchor #2
  python -m pipeline.studio images --char ... --scene-index 2    # redo scene  #3

  Saves to: images/anchors/<char_id>/  and  images/scenes/<char_id>/

─────────────────────────────────────────────────────────────────────────────
VIDEO pipeline
─────────────────────────────────────────────────────────────────────────────
  python -m pipeline.studio video \\
    --song songs/char_001/song_001_the_train_station.json \\
    --audio "songs/char_001/Courthouse Crown.mp3" \\
    --subtitle-style scale_pop    # scale_pop / slide_up / flash_in / hard_cut / glow / classic
    --align                       # use faster-whisper for beat-accurate timing (GPU)
    --compare-styles              # generate all 6 subtitle .ass files for comparison
    --dry-run                     # subtitles only, no video encode

  Output: videos/<char_id>/<char_name>_<song_title>_final.mp4

─────────────────────────────────────────────────────────────────────────────
STATUS
─────────────────────────────────────────────────────────────────────────────
  python -m pipeline.studio status
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


# ── Sub-command handlers ───────────────────────────────────────────────────────

def cmd_song(args):
    """Generate song spec + lyrics for a character."""
    from pipeline.config import BASE_DIR
    from pipeline.generate_lyrics import generate

    char_path = Path(args.char)
    if not char_path.is_absolute():
        char_path = BASE_DIR / char_path
    if not char_path.exists():
        print(f"ERROR: character JSON not found: {char_path}")
        sys.exit(1)

    # Resolve mood from character JSON if not provided
    mood = args.mood
    if not mood:
        import json
        with open(char_path) as f:
            char = json.load(f)
        moods = char.get("genre", {}).get("mood", [])
        mood  = ", ".join(moods[:3]) if moods else "melancholic"

    out_path = generate(
        char_path = char_path,
        theme     = args.theme,
        title     = getattr(args, "title", None),
        mood      = mood,
        structure = getattr(args, "structure", None),
        verbose   = getattr(args, "verbose", False),
    )

    # Optional: overwrite an existing file
    overwrite = getattr(args, "overwrite", None)
    if overwrite:
        import json, shutil
        target = Path(overwrite)
        if not target.is_absolute():
            target = BASE_DIR / target
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(out_path, target)
        print(f"  → also copied to {target.relative_to(BASE_DIR)}")


def cmd_images(args):
    """Generate anchor portraits + scene images."""
    from pipeline.config import BASE_DIR, CHARACTERS_DIR
    from pipeline.generate_images import generate_for_character

    if getattr(args, "all", False):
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
            anchor_index=getattr(args, "anchor_index", None),
            scene_index=getattr(args, "scene_index", None),
            delay=args.delay,
        )


def cmd_video(args):
    """Build a lyric video (wraps pipeline.run.main)."""
    # Reconstruct sys.argv so run.main() works unchanged
    run_args = ["pipeline.run", "--song", args.song]
    if args.audio:
        run_args += ["--audio", args.audio]
    if getattr(args, "output", None):
        run_args += ["--output", args.output]
    if getattr(args, "char", None):
        run_args += ["--char", args.char]
    if getattr(args, "images", None):
        run_args += ["--images", args.images]
    if getattr(args, "align", False):
        run_args.append("--align")
    if getattr(args, "align_model", None):
        run_args += ["--align-model", args.align_model]
    if getattr(args, "subtitle_style", None):
        run_args += ["--subtitle-style", args.subtitle_style]
    if getattr(args, "compare_styles", False):
        run_args.append("--compare-styles")
    if getattr(args, "dry_run", False):
        run_args.append("--dry-run")
    if getattr(args, "keep_temp", False):
        run_args.append("--keep-temp")
    if getattr(args, "no_placeholder", False):
        run_args.append("--no-placeholder")
    if getattr(args, "waveform_only", False):
        run_args.append("--waveform-only")

    sys.argv = run_args
    from pipeline.run import main as run_main
    run_main()


def cmd_status(_args):
    """Show API key status."""
    from pipeline.integrations.registry import status as reg_status
    print("\n  Music Pipeline — API Key Status")
    print("  " + "─" * 52)
    for task, state in reg_status().items():
        print(f"  {task:<22} {state}")
    print()


# ── Argument parser ────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        prog="python -m pipeline.studio",
        description="Music Pipeline — unified command-line interface",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # ── song ──────────────────────────────────────────────────────────────
    p_song = sub.add_parser("song", help="Generate song spec + lyrics")
    p_song.add_argument("--char",      required=True, help="Character JSON path")
    p_song.add_argument("--theme",     required=True, help="Song theme / concept")
    p_song.add_argument("--title",     default=None,  help="Optional song title")
    p_song.add_argument("--mood",      default=None,  help="Desired mood (from char JSON if omitted)")
    p_song.add_argument("--structure", nargs="+",     help="Section names in order")
    p_song.add_argument("--verbose",   action="store_true", help="Print full lyrics preview")
    p_song.add_argument("--overwrite", default=None,
                        help="Copy the new song JSON to this path (e.g. to replace a bad generation)")

    # ── images ────────────────────────────────────────────────────────────
    p_img = sub.add_parser("images", help="Generate anchor + scene images")
    img_group = p_img.add_mutually_exclusive_group(required=True)
    img_group.add_argument("--char", help="Character JSON path")
    img_group.add_argument("--all",  action="store_true", help="All characters")
    p_img.add_argument("--anchors",      type=int,   default=3,    help="Anchor count per character")
    p_img.add_argument("--scenes",       type=int,   default=3,    help="Scene count per character")
    p_img.add_argument("--anchor-index", type=int,   default=None, help="Regenerate one anchor (0-based)")
    p_img.add_argument("--scene-index",  type=int,   default=None, help="Regenerate one scene (0-based)")
    p_img.add_argument("--delay",        type=float, default=2.0,  help="Seconds between API calls")

    # ── video ─────────────────────────────────────────────────────────────
    p_vid = sub.add_parser("video", help="Build lyric video")
    p_vid.add_argument("--song",            required=True,  help="Song JSON path")
    p_vid.add_argument("--audio",           default=None,   help="MP3 path")
    p_vid.add_argument("--output",          default=None,   help="Output .mp4 path")
    p_vid.add_argument("--char",            default=None,   help="Character JSON path")
    p_vid.add_argument("--images",          default=None,   help="Scene image directory")
    p_vid.add_argument("--align",           action="store_true", help="Whisper beat-accurate timing")
    p_vid.add_argument("--align-model",     default="medium",
                        choices=["tiny", "base", "small", "medium", "large-v3"])
    p_vid.add_argument("--subtitle-style",  default="scale_pop",
                        choices=["scale_pop", "slide_up", "flash_in", "hard_cut", "glow", "classic"])
    p_vid.add_argument("--compare-styles",  action="store_true", help="Generate all 6 .ass variants")
    p_vid.add_argument("--dry-run",         action="store_true", help="Subtitles only, no encode")
    p_vid.add_argument("--keep-temp",       action="store_true", help="Keep temp clips")
    p_vid.add_argument("--no-placeholder",  action="store_true", help="Fail if no real scene images")
    p_vid.add_argument("--waveform-only",   action="store_true",
                       help="Static image + waveform only; no subtitles (fastest mode)")

    # ── status ────────────────────────────────────────────────────────────
    sub.add_parser("status", help="Show API key status")

    args = parser.parse_args()

    dispatch = {
        "song":   cmd_song,
        "images": cmd_images,
        "video":  cmd_video,
        "status": cmd_status,
    }
    dispatch[args.command](args)


if __name__ == "__main__":
    main()
