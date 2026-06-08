"""
run.py — CLI entry point for the lyric video pipeline.

Default mode: single anchor image + Whisper-aligned subtitles.
  • Finds the first anchor portrait in images/anchors/<char_id>/
  • Aligns lyrics with faster-whisper (falls back to auto-timing if not installed)
  • 20-second Ken Burns pull-back, then rock-solid hold for the rest of the song

Usage (inside Docker container):
  python -m pipeline.run --song songs/char_002/song_001_the_last_galactic_cowboy.json
  python -m pipeline.run --song song_001_the_train_station.json --audio "Courthouse Crown.mp3"

Options:
  --song           Song JSON path (see lookup order below)
  --audio          MP3/WAV path (or relative to song JSON dir).
                   If omitted, uses song JSON audio_file field.
  --output         Output video path
  --char           Character JSON path (optional override)
  --anchor         Explicit anchor image path (default: auto from images/anchors/<char_id>/)
  --no-align       Skip Whisper; use weighted auto-timing instead
  --align-model    Whisper model size (default: medium)
  --subtitle-style scale_pop / slide_up / flash_in / hard_cut / glow / classic
  --compare-styles Generate all 6 subtitle style .ass files for comparison
  --dry-run        Write subtitles only, no encode
  --keep-temp      Keep intermediate clips in .tmp/

Song JSON lookup order (for --song argument):
  1. Absolute path
  2. BASE_DIR / path
  3. songs/<char_id>/ subdirectories (filename match)
  4. BASE_DIR root (legacy flat structure)
  5. cwd-relative
"""
import argparse
import sys
from pathlib import Path

# Allow running as  python pipeline/run.py  from the project root
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.config import (
    BASE_DIR, OUTPUT_DIR, IMAGES_DIR, ANCHORS_DIR,
    TEMP_DIR, SONGS_DIR, CHARACTERS_DIR,
)
from pipeline.parse_song    import load_song, get_sections
from pipeline.analyze_audio import analyze_audio, estimate_duration
from pipeline.time_lyrics   import time_lyrics
from pipeline.generate_ass  import generate_ass
from pipeline.build_video   import build_video_single_image, build_video_waveform_only


# ── Path resolution helpers ────────────────────────────────────────────────────

def find_song_json(arg: str) -> Path | None:
    """
    Resolve a song JSON path from the --song argument.
    Tries multiple locations in priority order.
    """
    p = Path(arg)

    # 1. Absolute path
    if p.is_absolute() and p.exists():
        return p

    # 2. Relative to BASE_DIR
    candidate = BASE_DIR / p
    if candidate.exists():
        return candidate

    # 3. New structure: characters/<char_id>/songs/ subdirectories
    if not p.parent.name:
        for song_file in CHARACTERS_DIR.glob("char_*/songs/" + p.name):
            return song_file

    # 4. Old structure: songs/<char>/ subdirectories
    if not p.parent.name:
        for char_dir in SONGS_DIR.glob("char_*"):
            candidate = char_dir / p.name
            if candidate.exists():
                return candidate

    # 5. Legacy: BASE_DIR root
    candidate = BASE_DIR / p.name
    if candidate.exists():
        return candidate

    # 6. cwd-relative
    candidate = Path.cwd() / p
    if candidate.exists():
        return candidate

    return None


def find_char_json(song: dict, song_path: Path | None = None) -> Path | None:
    """Resolve the character JSON for a song."""
    # New structure: derive from song path → parent.parent/character.json
    if song_path:
        candidate = song_path.parent.parent / "character.json"
        if candidate.exists():
            return candidate

    # Old structure: source_character_json field
    source  = song.get("source_character_json", "")
    char_id = song.get("character_id", "")

    if source:
        for base in [BASE_DIR, Path.cwd()]:
            candidate = base / source
            if candidate.exists():
                return candidate

    if char_id:
        # New: characters/<char_id>/character.json
        candidate = CHARACTERS_DIR / char_id / "character.json"
        if candidate.exists():
            return candidate
        # Old: characters/char_001_luke_bently.json
        for candidate in CHARACTERS_DIR.glob(f"{char_id}_*.json"):
            return candidate

    return None


def find_audio(args_audio: str | None, song: dict, song_path: Path) -> Path | None:
    """Resolve audio file from --audio flag, song JSON, or neighbouring files."""
    # From --audio arg
    if args_audio:
        for base in [Path("."), BASE_DIR, song_path.parent]:
            candidate = base / args_audio
            if candidate.exists():
                return candidate

    # From song JSON audio_file field
    audio_file = song.get("audio_file")
    if audio_file:
        for base in [song_path.parent, BASE_DIR]:
            candidate = base / audio_file
            if candidate.exists():
                return candidate

    # Guess: same stem as the song JSON (.mp3, .wav, .m4a)
    for suffix in [".mp3", ".wav", ".m4a"]:
        candidate = song_path.with_suffix(suffix)
        if candidate.exists():
            return candidate

    # Guess: song_id audio next to the JSON
    song_id = song.get("song_id", "")
    if song_id:
        for suffix in [".mp3", ".wav"]:
            candidate = song_path.parent / f"{song_id}{suffix}"
            if candidate.exists():
                return candidate
            candidate = song_path.parent / f"{song_id}_backing{suffix}"
            if candidate.exists():
                return candidate

    return None


def find_scene_image(char_id: str, song_id: str, with_anchor: bool = False) -> Path | None:
    """
    Find the generated scene image for a song.
    Looks in characters/<char_id>/images/scenes/<song_id>_scene[_with_anchor].png
    """
    scenes_dir = CHARACTERS_DIR / char_id / "images" / "scenes"
    if not scenes_dir.exists():
        return None
    if with_anchor:
        p = scenes_dir / f"{song_id}_scene_with_anchor.png"
        return p if p.exists() else None
    p = scenes_dir / f"{song_id}_scene.png"
    return p if p.exists() else None


def find_anchor_image(char_id: str, char_name: str = "") -> Path | None:
    """
    Find the best anchor portrait for a character.
    Search order:
      1. characters/<char_id>/anchor1.png  (canonical new location)
      2. characters/<char_id>/anchor*.png  (any numbered anchor)
      3. images/anchors/<char_id>/         (old location)
      4. images/scenes/<char_id>/          (last resort)
    """
    # 1. New canonical location: characters/<char_id>/anchor1.png
    new_char_dir = CHARACTERS_DIR / char_id
    anchor1 = new_char_dir / "anchor1.png"
    if anchor1.exists():
        return anchor1

    # 2. Any anchor*.png in the character directory
    if new_char_dir.exists():
        anchors = sorted(new_char_dir.glob("anchor*.png"))
        if anchors:
            return anchors[0]

    # 3. Old anchors directory
    anchor_dir = ANCHORS_DIR / char_id
    if anchor_dir.exists():
        images = sorted(
            p for p in anchor_dir.iterdir()
            if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
        )
        if images:
            return images[0]

    # 4. Scene images directory
    scene_dir = IMAGES_DIR / char_id
    if scene_dir.exists():
        images = sorted(
            p for p in scene_dir.iterdir()
            if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
        )
        if images:
            return images[0]

    return None


def _make_placeholder_anchor(char_name: str, output_path: Path) -> Path:
    """
    Generate a dark gradient placeholder anchor image when no real image exists.
    Uses Pillow if available, otherwise creates a minimal valid PNG.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    W, H = 1920, 1080

    try:
        from PIL import Image, ImageDraw
        img  = Image.new("RGB", (W, H), (14, 10, 8))
        draw = ImageDraw.Draw(img)
        # Subtle vignette-like radial gradient
        for i in range(min(H // 2, W // 2)):
            alpha = int(255 * (1 - i / min(H // 2, W // 2)) * 0.3)
            draw.ellipse(
                [W//2 - i, H//2 - i, W//2 + i, H//2 + i],
                outline=(30 + i//20, 20 + i//25, 14 + i//30),
            )
        img.save(str(output_path))
    except ImportError:
        # Minimal 1×1 black PNG — ffmpeg will scale it
        _MINIMAL_PNG = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
            b"\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00\x00"
            b"\x00\x0cIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18"
            b"\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        output_path.write_bytes(_MINIMAL_PNG)

    return output_path


# ── Main ───────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Lyric video pipeline — single anchor image mode",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--song",            required=True,  help="Song JSON path")
    parser.add_argument("--audio",           default=None,   help="MP3/WAV path")
    parser.add_argument("--output",          default=None,   help="Output .mp4 path")
    parser.add_argument("--char",            default=None,   help="Character JSON path (optional)")
    parser.add_argument("--anchor",          default=None,   help="Anchor image path (default: auto)")
    parser.add_argument("--waveform-only",   action="store_true",
                        help="Static image + audio waveform only. No subtitles, no Ken Burns. "
                             "Fastest mode — skips all lyric/alignment steps.")
    parser.add_argument("--no-align",        action="store_true",
                        help="Skip Whisper; use weighted auto-timing instead")
    parser.add_argument("--align-model",     default="medium",
                        choices=["tiny", "base", "small", "medium", "large-v3"],
                        help="Whisper model size (default: medium)")
    parser.add_argument("--subtitle-style",  default="scale_pop",
                        choices=["scale_pop", "slide_up", "flash_in", "hard_cut", "glow", "classic"],
                        help="Subtitle animation style (default: scale_pop)")
    parser.add_argument("--compare-styles",  action="store_true",
                        help="Generate all 6 subtitle styles as separate .ass files")
    parser.add_argument("--dry-run",         action="store_true",
                        help="Write subtitles only, no encode")
    parser.add_argument("--keep-temp",       action="store_true",
                        help="Keep intermediate clips in .tmp/")
    args = parser.parse_args()

    # ── Resolve song JSON ─────────────────────────────────────────────────
    song_path = find_song_json(args.song)
    if not song_path:
        print(f"ERROR: Song JSON not found: {args.song}")
        print(f"  Looked in: {BASE_DIR}, {SONGS_DIR}/*/, cwd")
        sys.exit(1)

    # ── Load song ─────────────────────────────────────────────────────────
    print(f"\n{'═'*60}")
    rel = song_path.relative_to(BASE_DIR) if song_path.is_relative_to(BASE_DIR) else song_path
    print(f"  Loading song : {rel}")
    song      = load_song(song_path)
    sections  = get_sections(song)

    song_id    = song.get("song_id", song_path.stem)
    # Derive char_id from song_id (char_001_luke_bently_song_0001 → char_001_luke_bently)
    _derived   = song_id.rsplit("_song_", 1)[0] if "_song_" in song_id else ""
    char_id    = song.get("character_id") or _derived or "char_001"
    char_name  = song.get("character_name", char_id)
    song_title = song.get("song_title", song_id)

    print(f"  Character    : {char_name}  ({char_id})")
    print(f"  Song         : {song_title}")
    print(f"  Sections     : {len(sections)}")
    print(f"  Total lines  : {sum(len(s['lines']) for s in sections)}")

    # ── Resolve character JSON (informational) ────────────────────────────
    char_path = Path(args.char) if args.char else find_char_json(song, song_path)
    if char_path and char_path.exists():
        print(f"  Char JSON    : {char_path.name}")

    # ── Audio ─────────────────────────────────────────────────────────────
    audio_path = find_audio(args.audio, song, song_path)
    if audio_path:
        audio_info = analyze_audio(audio_path)
        duration   = audio_info["duration"]
        print(f"  Audio        : {audio_path.name}  ({duration:.1f}s)")
    else:
        print("  Audio        : not found — using estimated duration")
        duration   = estimate_duration(sections)
        audio_info = {"duration": duration, "bpm": 76.0, "beat_times": []}
        print(f"  Est. duration: {duration:.1f}s")

    # ── Anchor image ──────────────────────────────────────────────────────
    if args.anchor:
        anchor_path = Path(args.anchor)
        if not anchor_path.is_absolute():
            anchor_path = BASE_DIR / anchor_path
    else:
        anchor_path = find_anchor_image(char_id, char_name)

    if anchor_path and anchor_path.exists():
        print(f"  Anchor       : {anchor_path.name}")
    else:
        print(f"  Anchor       : not found — generating placeholder")
        placeholder = TEMP_DIR / f"{char_id}_anchor_placeholder.png"
        anchor_path = _make_placeholder_anchor(char_name, placeholder)

    # ── Waveform-only fast path ───────────────────────────────────────────
    if getattr(args, "waveform_only", False):
        if audio_path is None:
            print("\nERROR: --waveform-only requires an audio file.")
            print("  Run: python -m pipeline.generate_audio --song <song.json>  first.")
            sys.exit(1)

        # Background image priority:
        #   1. --anchor explicit override
        #   2. song's scene image  (characters/<char_id>/images/scenes/<song_id>_scene.png)
        #   3. anchor portrait     (characters/<char_id>/anchor1.png)
        #   4. generated placeholder
        if not (anchor_path and anchor_path.exists()):
            scene_img = find_scene_image(char_id, song_id)
            if scene_img:
                anchor_path = scene_img
                print(f"  Scene image  : {scene_img.name}")
        elif not args.anchor:
            # anchor_path was auto-found as anchor portrait — try scene image instead
            scene_img = find_scene_image(char_id, song_id)
            if scene_img:
                anchor_path = scene_img
                print(f"  Scene image  : {scene_img.name}")

        if args.output:
            output_path = Path(args.output)
            if not output_path.is_absolute():
                output_path = BASE_DIR / output_path
        else:
            import re as _re
            _slugify = lambda s: _re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")
            char_video_dir = BASE_DIR / "characters" / char_id / "videos"
            char_video_dir.mkdir(parents=True, exist_ok=True)
            output_path = char_video_dir / f"{_slugify(char_name)}_{_slugify(song_title)}_waveform.mp4"

        print("\n[1/1] Building waveform-only video …")
        print(f"  Mode         : static image + bouncing sound bar")
        print(f"  No subtitles, no Ken Burns")
        build_video_waveform_only(
            anchor_image   = anchor_path,
            audio_path     = audio_path,
            output_path    = output_path,
            audio_duration = duration,
            keep_temp      = args.keep_temp,
        )
        print(f"\n[Done] ✓")
        print(f"  Video → {output_path}")
        print(f"{'═'*60}\n")
        return

    # ── Time / align lyrics ───────────────────────────────────────────────
    use_whisper = (not args.no_align) and (audio_path is not None)

    if use_whisper:
        print(f"\n[1/4] Aligning lyrics with Whisper ({args.align_model}) …")
        try:
            from pipeline.align_lyrics import align_lyrics_to_audio
            timed_lines = align_lyrics_to_audio(
                sections   = sections,
                audio_path = audio_path,
                model_size = args.align_model,
            )
        except Exception as e:
            print(f"  Whisper failed: {e}")
            print("  Falling back to auto-timing …")
            timed_lines = time_lyrics(sections, duration)
    else:
        reason = "no audio" if audio_path is None else "--no-align"
        print(f"\n[1/4] Auto-timing lyrics ({reason}) …")
        timed_lines = time_lyrics(sections, duration)

    for t in timed_lines[:3]:
        print(f"  {t['start']:6.1f}s → {t['end']:6.1f}s  {t['text'][:55]}")
    print(f"  … {len(timed_lines)} lines total")

    # ── Generate subtitles ────────────────────────────────────────────────
    print("\n[2/4] Generating ASS subtitles …")
    TEMP_DIR.mkdir(parents=True, exist_ok=True)
    ass_path = TEMP_DIR / f"{char_id}_{song_id}.ass"

    if args.compare_styles:
        from pipeline.generate_ass import generate_all_styles
        style_paths = generate_all_styles(
            timed_lines, TEMP_DIR,
            base_name=f"{char_id}_{song_id}",
            sections=sections,
        )
        print(f"  Generated {len(style_paths)} style variants:")
        for s, p in style_paths.items():
            print(f"    {s:12s} → {p.name}")
        ass_path = style_paths[args.subtitle_style]
    else:
        generate_ass(timed_lines, ass_path, sections=sections, style=args.subtitle_style)
        print(f"  ASS → {ass_path.name}  (style={args.subtitle_style})")

    if args.dry_run:
        print("\n[dry-run] Subtitles written. Skipping video encode.")
        print(f"  ASS → {ass_path}")
        return

    # ── Check audio for encode ────────────────────────────────────────────
    if audio_path is None or not audio_path.exists():
        print("\nERROR: No audio file found for this song.")
        print("  Generate one with Mureka:")
        print(f"    python -m pipeline.generate_music --song {song_path.name}")
        print("  Or pass an explicit path:")
        print("    --audio /path/to/your_track.mp3")
        print(f"  Or set 'audio_file' in {song_path.name}")
        sys.exit(1)

    # ── Output path ───────────────────────────────────────────────────────
    if args.output:
        output_path = Path(args.output)
        if not output_path.is_absolute():
            output_path = BASE_DIR / output_path
    else:
        import re as _re
        _slugify = lambda s: _re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")
        char_slug = _slugify(char_name)
        song_slug = _slugify(song_title)
        char_video_dir = BASE_DIR / "characters" / char_id / "videos"
        char_video_dir.mkdir(parents=True, exist_ok=True)
        output_path = char_video_dir / f"{char_slug}_{song_slug}_final.mp4"

    # ── Build video ───────────────────────────────────────────────────────
    print("\n[3/4] Building video (single-image mode) …")
    from pipeline.config import SINGLE_IMAGE_PAN_SECONDS
    print(f"  Anchor       : {anchor_path.name}")
    print(f"  Pan phase    : {min(SINGLE_IMAGE_PAN_SECONDS, duration * 0.35):.0f}s")
    print(f"  Hold phase   : {max(duration - SINGLE_IMAGE_PAN_SECONDS, duration * 0.65):.0f}s")
    print(f"  Output       : {output_path.name}")

    build_video_single_image(
        anchor_image   = anchor_path,
        audio_path     = audio_path,
        ass_path       = ass_path,
        output_path    = output_path,
        audio_duration = duration,
        keep_temp      = args.keep_temp,
    )

    print("\n[4/4] Complete ✓")
    print(f"  Video → {output_path}")
    print(f"{'═'*60}\n")


if __name__ == "__main__":
    main()
