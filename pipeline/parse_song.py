"""
parse_song.py
Load a song JSON and return structured sections + lines.

Two lyrics formats are supported:

  1. NEW — lyrics_sections array (preferred for new songs):
     {
       "lyrics_sections": [
         {"section": "Verse 1", "lines": ["line 1", "line 2", ...]},
         {"section": "Chorus",  "lines": ["line 1", ...]},
         ...
       ]
     }
     Blank lines in the lines array are stripped.
     Directly usable — no parsing step.

  2. LEGACY — lyrics string with bracketed section markers:
     {
       "lyrics": "[Verse 1]\nHe wore a black hat...\n\n[Chorus]\nTake him down..."
     }
     Parsed via parse_lyrics(). Still fully supported for backwards compatibility.
"""
import json
import re
from pathlib import Path


def load_song(json_path: str | Path) -> dict:
    """Load and return a song JSON as a dict."""
    with open(json_path, "r", encoding="utf-8") as f:
        return json.load(f)


def get_sections(song: dict) -> list[dict]:
    """
    Return sections from a song dict regardless of which lyrics format is used.

    Returns:
        [{"section": "Verse 1", "lines": ["line 1", "line 2"]}, ...]
    """
    # ── NEW format: lyrics_sections array ─────────────────────────────────────
    if "lyrics_sections" in song:
        sections = []
        for sec in song["lyrics_sections"]:
            # Strip blank lines (used in the JSON for visual spacing)
            lines = [l for l in sec.get("lines", []) if l.strip()]
            if lines:
                sections.append({
                    "section": sec["section"],
                    "lines":   lines,
                })
        return sections

    # ── LEGACY format: lyrics string ──────────────────────────────────────────
    if "lyrics" in song:
        return parse_lyrics(song["lyrics"])

    raise ValueError(
        f"Song JSON has neither 'lyrics_sections' nor 'lyrics' key. "
        f"Keys found: {list(song.keys())}"
    )


def parse_lyrics(raw: str) -> list[dict]:
    """
    Parse the bracketed lyrics format into a list of sections.

    Input format:
        [Title: The Train Station]

        [Verse 1]
        He wore a black hat like a courthouse crown
        ...

        [Chorus]
        Take him down to the train station
        ...

    Returns:
        [
          {"section": "Verse 1",  "lines": ["He wore a black hat...", ...]},
          {"section": "Chorus",   "lines": ["Take him down...", ...]},
          ...
        ]
    """
    sections: list[dict] = []
    current_section: str | None = None
    current_lines: list[str] = []

    for raw_line in raw.split("\n"):
        line = raw_line.strip()

        # Bracketed tag
        if line.startswith("[") and line.endswith("]"):
            tag = line[1:-1].strip()

            # Skip [Title: ...] meta tags
            if re.match(r"title:", tag, re.IGNORECASE):
                continue

            # Save previous section
            if current_section is not None and current_lines:
                sections.append({"section": current_section, "lines": current_lines})

            current_section = tag
            current_lines = []

        elif current_section is not None and line:
            current_lines.append(line)

    # Flush last section
    if current_section is not None and current_lines:
        sections.append({"section": current_section, "lines": current_lines})

    return sections


def get_all_lines(sections: list[dict]) -> list[str]:
    """Flatten all lines from all sections into a single list."""
    return [line for s in sections for line in s["lines"]]
