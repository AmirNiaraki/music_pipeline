"""
generate_lyrics.py — Generate song JSONs from character song prompts via OpenRouter (GPT-4o).

Reads song prompts from characters/<char_id>/character.json → songs[]
Writes full song JSONs to characters/<char_id>/songs/song_000X_<title>.json

Usage:
  # Generate lyrics for ALL song prompts that don't have a JSON yet
  python -m pipeline.generate_lyrics --char characters/char_001_luke_bently

  # Generate a specific song by title
  python -m pipeline.generate_lyrics --char characters/char_001_luke_bently \\
    --title "Kingdom Made of Cattle Bones"

  # Regenerate (overwrite existing)
  python -m pipeline.generate_lyrics --char characters/char_001_luke_bently --force

  # All characters, all missing songs
  python -m pipeline.generate_lyrics --all
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.config import BASE_DIR, CHARACTERS_DIR


def _slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def _next_song_number(songs_dir: Path) -> int:
    existing = sorted(songs_dir.glob("song_[0-9][0-9][0-9][0-9]_*.json"))
    if not existing:
        return 1
    last = existing[-1].stem
    m = re.match(r"song_(\d+)", last)
    return int(m.group(1)) + 1 if m else len(existing) + 1


def _song_json_exists(songs_dir: Path, title: str) -> Path | None:
    slug = _slugify(title)
    for p in songs_dir.glob(f"song_*_{slug}.json"):
        return p
    return None


def generate_song(char: dict, char_id: str, song_prompt: dict,
                  songs_dir: Path, force: bool = False) -> Path | None:
    title       = song_prompt["title"]
    description = song_prompt["description_prompt"]
    style       = char["style"]["description"]

    existing = _song_json_exists(songs_dir, title)
    if existing and not force:
        print(f"  [skip] {title} — already exists: {existing.name}")
        return existing

    slug   = _slugify(title)
    num    = _next_song_number(songs_dir) if not existing else int(re.match(r"song_(\d+)", existing.stem).group(1))
    outpath = songs_dir / f"song_{num:04d}_{slug}.json"

    print(f"\n  Generating: {title}")
    print(f"  → {outpath.relative_to(BASE_DIR)}")

    from pipeline.integrations.registry import get_client
    client = get_client("lyric_generation")

    # description_prompt is the Mureka prompt — used verbatim for music generation.
    # Character style is NOT concatenated; vocal_clone_id handles voice consistency.
    style_prompt = description.strip()
    lyric_brief  = description

    system = (
        "You are a professional lyricist writing for a character-driven music project. "
        "Your lyrics must sound like they come from this specific character — their voice, "
        "world, imagery, and emotional register. Use concrete, specific details. "
        "No clichés. No generic sentiments.\n\n"
        "FORMAT RULES (strict):\n"
        "- Use ONLY bracketed section headers: [Verse 1], [Pre-Chorus], [Chorus], [Bridge], [Final Chorus], [Outro]\n"
        "- One blank line between sections\n"
        "- NO title line, NO intro text, NO commentary — lyrics ONLY\n"
        "- 4–8 lines per verse/chorus, 2–4 lines per pre-chorus/outro"
    )

    user = (
        f"CHARACTER: {char['name']}\n"
        f"{char['description']}\n\n"
        f"STYLE: {style}\n\n"
        f"SONG BRIEF:\n{lyric_brief}\n\n"
        f"Write the full lyrics for \"{title}\" now. "
        f"Structure: Verse 1 / Pre-Chorus / Chorus / Verse 2 / Pre-Chorus / Chorus / Bridge / Final Chorus / Outro"
    )

    lyrics = client.complete(system, user, temperature=0.82, max_tokens=2000)
    lyrics = lyrics.strip()

    song_json = {
        "song_id": f"{char_id}_song_{num:04d}",
        "character_name": char["name"],
        "title": title,
        "source_description_prompt": description,
        "style_prompt": style_prompt,
        "lyrics": lyrics,
        "mureka": {
            "vocal_id": char.get("sonic_identity", {}).get("vocal_id") or None,
            "payload_template": {
                "lyrics": lyrics,
                "prompt": style_prompt,
                "vocal_id": char.get("sonic_identity", {}).get("vocal_id") or None,
            }
        },
        "paths": {
            "accepted_audio": f"characters/{char_id}/songs/song_{num:04d}_{slug}_accepted.mp3",
            "final_video":    f"characters/{char_id}/songs/song_{num:04d}_{slug}_final.mp4",
        }
    }

    outpath.write_text(json.dumps(song_json, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"  ✅  Written: {outpath.name}")

    # Also write plain-text lyrics sidecar
    txt_path = outpath.with_suffix(".txt")
    txt_path.write_text(lyrics, encoding="utf-8")

    return outpath


def process_character(char_dir: Path, title_filter: str | None, force: bool) -> list[Path]:
    char_path = char_dir / "character.json"
    if not char_path.exists():
        print(f"  [skip] No character.json in {char_dir.name}")
        return []

    with open(char_path, encoding="utf-8") as f:
        char = json.load(f)

    char_id   = char_dir.name
    char_name = char["name"]
    songs_dir = char_dir / "songs"
    songs_dir.mkdir(exist_ok=True)

    prompts = char.get("songs", [])
    if title_filter:
        prompts = [p for p in prompts if p["title"].lower() == title_filter.lower()]
        if not prompts:
            print(f"  No song prompt found with title '{title_filter}' in {char_name}")
            return []

    print(f"\n{'═'*60}")
    print(f"  {char_name}  ({char_id})")
    print(f"  {len(prompts)} prompt(s) to process")
    print(f"{'─'*60}")

    written = []
    for prompt in prompts:
        path = generate_song(char, char_id, prompt, songs_dir, force=force)
        if path:
            written.append(path)

    return written


def main():
    parser = argparse.ArgumentParser(
        description="Generate song lyrics from character song prompts via OpenRouter (GPT-4o)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    src = parser.add_mutually_exclusive_group()
    src.add_argument("--char",  help="Character directory or character.json path (e.g. characters/char_001_luke_bently)")
    src.add_argument("--all",   action="store_true", help="Process all characters")

    parser.add_argument("--title", help="Generate only the song with this title")
    parser.add_argument("--force", action="store_true", help="Overwrite existing song JSONs")
    args = parser.parse_args()

    if not args.char and not args.all:
        parser.print_help()
        sys.exit(1)

    if args.all:
        char_dirs = sorted(CHARACTERS_DIR.glob("char_*/"))
        char_dirs = [d for d in char_dirs if (d / "character.json").exists()]
    else:
        p = Path(args.char)
        if not p.is_absolute():
            p = BASE_DIR / p
        char_dirs = [p.parent if p.name == "character.json" else p]

    all_written = []
    for char_dir in char_dirs:
        written = process_character(char_dir, args.title, args.force)
        all_written.extend(written)

    print(f"\n{'═'*60}")
    print(f"  Done. {len(all_written)} song JSON(s) written.")
    if all_written:
        print(f"\n  Next: generate music")
        print(f"    python -m pipeline.generate_music --all")
    print()


if __name__ == "__main__":
    main()
