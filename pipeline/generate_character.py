"""
generate_character.py — Create a new character.json from a brief description via OpenRouter (GPT-4o).

Creates: characters/<char_id>/character.json
         characters/<char_id>/songs/   (empty, ready for generate_lyrics)

Usage:
  python -m pipeline.generate_character \\
    --id char_004_johnny_rae \\
    --name "Johnny Rae" \\
    --brief "A Delta blues guitarist who left the Mississippi at 17 and spent 40 years on the road. His music is raw Chicago blues with Americana roots. He drinks too much and misses his daughter."

  # With more song prompts
  python -m pipeline.generate_character \\
    --id char_004_johnny_rae \\
    --name "Johnny Rae" \\
    --brief "..." \\
    --song-count 5

After running:
  1. Review and edit characters/<char_id>/character.json
  2. Generate lyrics:  python -m pipeline.generate_lyrics --char characters/<char_id>
  3. Update manifest.json with the new character
  4. Generate music:   python -m pipeline.generate_music --char-id <char_id>
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.config import BASE_DIR, CHARACTERS_DIR


def generate(char_id: str, name: str, brief: str, song_count: int) -> Path:
    from pipeline.integrations.registry import get_client
    client = get_client("character_generation")

    print(f"\n{'═'*60}")
    print(f"  Generating character: {name}  ({char_id})")
    print(f"  Song prompts: {song_count}")
    print(f"{'─'*60}")

    system = (
        "You are a music project designer creating fictional artist characters "
        "for a character-driven music pipeline. Each character needs a minimal, "
        "precise JSON spec that defines their identity and drives song generation.\n\n"
        "Return ONLY valid JSON. No markdown fences. No commentary.\n\n"
        "The JSON must exactly follow this schema:\n"
        "{\n"
        '  "name": "string",\n'
        '  "description": "1-2 paragraphs — who they are, what their music feels like",\n'
        '  "style": {\n'
        '    "description": "full Mureka style prompt: genre, vocal type/age/texture, BPM range, instruments, mood, avoids"\n'
        "  },\n"
        '  "songs": [\n'
        '    { "title": "Song Title", "description_prompt": "one-paragraph lyric brief" },\n'
        "    ... (requested number of songs)\n"
        "  ]\n"
        "}\n\n"
        "Style description rules: be specific about genre label, vocal description (gender/age/texture), "
        "tempo in BPM, named instruments, mood adjectives, and explicit avoids. "
        "This is sent verbatim to an AI music generator.\n\n"
        "Song prompts: each must take a distinct angle on the character — different story, "
        "different speaker or emotional register. Be specific; name concrete images and settings."
    )

    user = (
        f"Create a character spec for:\n\n"
        f"Name: {name}\n"
        f"Brief: {brief}\n\n"
        f"Generate exactly {song_count} song prompts in the songs array."
    )

    print("  Calling OpenRouter (GPT-4o) …")
    raw = client.complete(system, user, temperature=0.7, max_tokens=3000)

    # Strip markdown fences if the model added them
    raw = re.sub(r"^```(?:json)?\s*", "", raw.strip())
    raw = re.sub(r"\s*```$", "", raw.strip())

    char = json.loads(raw)
    char["name"] = name  # ensure exact name is used
    char.setdefault("sonic_identity", {"vocal_id": None})

    char_dir = CHARACTERS_DIR / char_id
    char_dir.mkdir(parents=True, exist_ok=True)
    (char_dir / "songs").mkdir(exist_ok=True)

    out = char_dir / "character.json"
    out.write_text(json.dumps(char, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"\n  ✅  Written: {out.relative_to(BASE_DIR)}")
    print(f"  Songs defined: {len(char.get('songs', []))}")
    for s in char.get("songs", []):
        print(f"    · {s['title']}")

    print(f"\n  Next steps:")
    print(f"  1. Review and edit: {out.relative_to(BASE_DIR)}")
    print(f"  2. Generate lyrics:  python -m pipeline.generate_lyrics --char characters/{char_id}")
    print(f"  3. Add to manifest.json")
    print(f"  4. Generate music:   python -m pipeline.generate_music --char-id {char_id}")

    return out


def main():
    parser = argparse.ArgumentParser(
        description="Create a new character.json via OpenRouter (GPT-4o)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--id",         required=True,
                        help="Directory ID, e.g. char_004_johnny_rae")
    parser.add_argument("--name",       required=True,
                        help="Character's artist name, e.g. 'Johnny Rae'")
    parser.add_argument("--brief",      required=True,
                        help="2-4 sentence description of who they are and what their music sounds like")
    parser.add_argument("--song-count", type=int, default=3,
                        help="Number of song prompts to generate (default: 3)")
    args = parser.parse_args()

    generate(args.id, args.name, args.brief, args.song_count)


if __name__ == "__main__":
    main()
