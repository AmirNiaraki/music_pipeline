"""
generate_music.py — Generate Mureka candidates for one song or all songs.

New structure (pipeline_minimal_v1):
  characters/<char_id>/character.json          — minimal character spec
  characters/<char_id>/songs/song_000X_*.json  — song with lyrics + style_prompt

Workflow:
  # Generate all 9 songs (3 chars × 3 songs):
  python -m pipeline.generate_music --all

  # Single song:
  python -m pipeline.generate_music \\
    --song characters/char_001_luke_bently/songs/song_0001_the_train_station.json

  # First-time voice clone (after picking best candidate):
  python -m pipeline.generate_music \\
    --song characters/char_001_luke_bently/songs/song_0001_the_train_station.json \\
    --create-vocal-clone <best_candidate.mp3>

  # All songs for one character:
  python -m pipeline.generate_music --char-id char_001_luke_bently

Voice consistency workflow:
  1. Run --all (no vocal_id set → voices will vary)
  2. Listen, pick best voice for each character
  3. Run --create-vocal-clone <best.mp3> for that character's song
  4. Paste the returned vocal_id into character.json → sonic_identity.vocal_id
     OR into each song JSON → mureka.vocal_id
  5. Re-run — all songs for that character will use the locked voice
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.config import BASE_DIR, CHARACTERS_DIR


# ── Schema helpers ──────────────────────────────────────────────────────────────

def load_song_json(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)

def load_char_json(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def get_lyric_prompt(song: dict) -> str:
    """Extract lyrics string from new or old song JSON format."""
    # New format: mureka.payload_template.lyrics (pre-formatted)
    pt = song.get("mureka", {}).get("payload_template", {})
    if pt.get("lyrics"):
        return pt["lyrics"]
    # New format: top-level lyrics string
    if song.get("lyrics"):
        return song["lyrics"]
    # Old format: lyrics_sections array → rebuild bracketed text
    if "lyrics_sections" in song:
        parts = []
        for sec in song["lyrics_sections"]:
            parts.append(f"[{sec['section']}]")
            for line in sec["lines"]:
                if line.strip():
                    parts.append(line)
            parts.append("")
        return "\n".join(parts).strip()
    return ""


def get_style_prompt(song: dict, char: dict | None = None) -> str:
    """Return the Mureka prompt for this song — description_prompt only, no character style."""
    # Priority: payload_template.prompt → style_prompt → source_description_prompt
    pt = song.get("mureka", {}).get("payload_template", {})
    if pt.get("prompt"):
        return pt["prompt"]
    if song.get("style_prompt"):
        return song["style_prompt"]
    if song.get("source_description_prompt"):
        return song["source_description_prompt"]
    # Legacy fields
    for key in ("mureka_prompt", "genre_description_for_mureka", "genre_description_for_suno"):
        if song.get(key):
            return song[key]
    return "country Americana, acoustic guitar, honest male vocal"


def get_vocal_id(song: dict, char: dict | None) -> str | None:
    """Read vocal clone ID: song JSON first, then character JSON."""
    vid = song.get("mureka", {}).get("vocal_id")
    if vid:
        return str(vid)
    if char:
        return (
            char.get("sonic_identity", {}).get("vocal_clone_id") or
            char.get("sonic_identity", {}).get("vocal_id") or
            None
        )
    return None


def get_output_dir(song: dict, song_path: Path, char_id: str) -> Path:
    """Output goes flat into the same directory as the song JSON."""
    p = song_path.parent
    p.mkdir(parents=True, exist_ok=True)
    return p


def get_char_id_from_path(song_path: Path) -> str:
    """Derive char_id from song path: .../characters/<char_id>/songs/song_000X.json"""
    try:
        return song_path.parent.parent.name
    except Exception:
        return "unknown"


def find_char_json(song_path: Path) -> Path | None:
    """Find character.json relative to song path (new structure)."""
    # New: characters/<char_id>/songs/song_000X.json → characters/<char_id>/character.json
    candidate = song_path.parent.parent / "character.json"
    if candidate.exists():
        return candidate
    # Old flat: characters/char_001_luke_bently.json
    char_id = get_char_id_from_path(song_path)
    for p in [
        CHARACTERS_DIR / f"{char_id}.json",
        CHARACTERS_DIR / f"{char_id}" / "character.json",
    ]:
        if p.exists():
            return p
    return None


def all_song_paths() -> list[Path]:
    """Return all song JSON paths from the new characters/ structure."""
    manifest_path = BASE_DIR / "manifest.json"
    if manifest_path.exists():
        with open(manifest_path) as f:
            manifest = json.load(f)
        paths = []
        for char in manifest.get("characters", []):
            for song in char.get("songs", []):
                p = BASE_DIR / song["file"]
                if p.exists():
                    paths.append(p)
        return paths
    # Fallback: glob
    return sorted(CHARACTERS_DIR.glob("char_*/songs/song_*.json"))


# ── CLI ─────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Generate Mureka music candidates",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    src = parser.add_mutually_exclusive_group()
    src.add_argument("--song",     help="Path to a single song JSON")
    src.add_argument("--all",      action="store_true",
                     help="Generate for all songs in manifest.json")
    src.add_argument("--char-id",  help="Generate all songs for one character (e.g. char_001_luke_bently)")

    parser.add_argument("--candidates",        type=int, default=1,
                        help="Candidates per song (default: 1)")
    parser.add_argument("--char",              default=None,
                        help="Override character JSON path")
    parser.add_argument("--vocal-clone-id",    default=None,
                        help="Override vocal clone ID for this run")
    parser.add_argument("--create-vocal-clone", default=None, metavar="AUDIO_PATH",
                        help="Upload MP3 as vocal clone for the character and exit")
    parser.add_argument("--dry-run",           action="store_true",
                        help="Print prompts without calling the API")
    parser.add_argument("--no-reference",      action="store_true",
                        help="Ignore any vocal_id; generate fresh")
    args = parser.parse_args()

    # ── Resolve song list ─────────────────────────────────────────────────
    if args.all:
        song_paths = all_song_paths()
        if not song_paths:
            print("ERROR: No songs found. Check manifest.json or characters/ structure.")
            sys.exit(1)
    elif args.char_id:
        char_dir = CHARACTERS_DIR / args.char_id
        song_paths = sorted(char_dir.glob("songs/song_*.json")) if char_dir.exists() else []
        if not song_paths:
            print(f"ERROR: No songs found for {args.char_id}")
            sys.exit(1)
    elif args.song:
        p = Path(args.song)
        if not p.is_absolute():
            p = BASE_DIR / p
        if not p.exists():
            print(f"ERROR: Song JSON not found: {args.song}")
            sys.exit(1)
        song_paths = [p]
    else:
        parser.print_help()
        sys.exit(1)

    # ── Handle --create-vocal-clone (single song only, then exit) ─────────
    if args.create_vocal_clone:
        if len(song_paths) != 1:
            print("ERROR: --create-vocal-clone requires exactly one --song")
            sys.exit(1)
        clone_path = Path(args.create_vocal_clone)
        if not clone_path.exists():
            print(f"ERROR: Audio file not found: {clone_path}")
            sys.exit(1)
        song_path = song_paths[0]
        char_path = Path(args.char) if args.char else find_char_json(song_path)
        char = load_char_json(char_path) if char_path and char_path.exists() else {}
        char_id = get_char_id_from_path(song_path)
        from pipeline.integrations.registry import get_client
        music_client = get_client("music_generation")
        vocal_id = music_client.create_vocal_clone(
            audio_path=clone_path,
            description=char.get("sonic_identity", {}).get("vocal_style", ""),
        )
        print(f"\n  Add to characters/{char_id}/character.json:")
        print(f'    "sonic_identity": {{ "vocal_id": "{vocal_id}" }}')
        return

    # ── Generate each song ────────────────────────────────────────────────
    from pipeline.integrations.registry import get_client
    music_client = get_client("music_generation")

    total = len(song_paths)
    for idx, song_path in enumerate(song_paths, 1):
        song     = load_song_json(song_path)
        char_path = Path(args.char) if args.char else find_char_json(song_path)
        char      = load_char_json(char_path) if char_path and char_path.exists() else {}
        char_id   = get_char_id_from_path(song_path)

        title     = song.get("title") or song.get("song_title") or song_path.stem
        char_name = song.get("character_name") or char.get("name") or char_id

        lyric_prompt = get_lyric_prompt(song)
        style_prompt = get_style_prompt(song, char)
        vocal_id     = None if args.no_reference else (args.vocal_clone_id or get_vocal_id(song, char))
        output_dir   = get_output_dir(song, song_path, char_id)

        print(f"\n{'═'*62}")
        print(f"  [{idx}/{total}] {char_name} — {title}")
        print(f"  Char ID     : {char_id}")
        print(f"  Candidates  : {args.candidates}")
        print(f"  Vocal ID    : {vocal_id or '(none — voice will be random)'}")
        print(f"  Output      : {output_dir.relative_to(BASE_DIR)}")
        print(f"{'─'*62}")
        print(f"  ── MUREKA PROMPT (sent verbatim) ──────────────────────────")
        import textwrap
        for line in textwrap.wrap(style_prompt, width=76):
            print(f"    {line}")
        print(f"  ── LYRICS ({len(lyric_prompt.splitlines())} lines, first 6) ─────────────────────────")
        for line in lyric_prompt.splitlines()[:6]:
            print(f"    {line}")
        print(f"    …")
        print(f"{'─'*62}")

        if args.dry_run:
            print("  [dry-run] skipped.")
            continue

        try:
            mp3_paths = music_client.generate(
                genre_prompt   = style_prompt,
                lyric_prompt   = lyric_prompt,
                n_candidates   = args.candidates,
                output_dir     = output_dir,
                title          = title,
                vocal_clone_id = vocal_id,
            )

            print(f"\n  ✅  {len(mp3_paths)} candidate(s):")
            for i, p in enumerate(mp3_paths, 1):
                print(f"    [{i}] {p}")

            if not vocal_id:
                print(f"\n  Next: lock voice for {char_name}")
                print(f"    python -m pipeline.generate_music \\")
                print(f"      --song {song_path.relative_to(BASE_DIR)} \\")
                print(f"      --create-vocal-clone {mp3_paths[0].relative_to(BASE_DIR)}")

        except Exception as e:
            print(f"\n  ❌  Failed: {e}")
            if args.all or args.char_id:
                print("  Continuing with next song…")
                continue
            sys.exit(1)

    print(f"\n{'═'*62}")
    print(f"  Done. {total} song(s) processed.")
    if not args.dry_run and not (args.vocal_clone_id or any(
        get_vocal_id(load_song_json(p), {}) for p in song_paths
    )):
        print()
        print("  No vocal IDs set — voices may differ between songs.")
        print("  Run --create-vocal-clone on the best candidate per character")
        print("  to lock vocal identity for all future generations.")
    print()


if __name__ == "__main__":
    main()
