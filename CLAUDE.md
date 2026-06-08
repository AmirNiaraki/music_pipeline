# Music Pipeline — Claude Context

This file gives any new Claude session immediate context about the project.

---

## What this project is

A **character-driven AI music production pipeline**. We maintain fictional artist characters,
each with a minimal JSON spec. The pipeline generates songs (via Mureka) and cinematic lyric
videos from those characters.

**End state per song:**
`character.json + song_000X.json + MP3 → timed lyrics → ASS subtitles → Ken Burns clips → 1080p video`

---

## Project structure

```
music_pipeline/
├── characters/                         NEW canonical structure (pipeline_minimal_v1)
│   ├── char_001_luke_bently/
│   │   ├── character.json              Minimal: name, description, style, songs[]
│   │   └── songs/
│   │       ├── song_0001_the_train_station.json     Lyrics + style_prompt + mureka payload
│   │       ├── song_0001_*_candidates/              Mureka MP3 output
│   │       ├── song_0001_*_accepted.mp3             Best candidate (human-approved)
│   │       ├── song_0001_*_final.mp4                Finished lyric video
│   │       └── song_0002_…  song_0003_…
│   ├── char_002_travis_cole/           (same structure)
│   ├── char_003_mae_calloway/          (same structure)
│   └── music_character_pipeline/      Original zip extract — ignore
├── characters.json                     Human-readable index of all characters + song prompts
├── manifest.json                       Machine-readable index — used by pipeline --all flag
├── pipeline/                           Python pipeline modules
│   ├── config.py                       All settings (resolution, fonts, zoom, etc.)
│   ├── run.py                          CLI entry: python -m pipeline.run --song …
│   ├── parse_song.py                   Parse lyrics string or lyrics_sections array
│   ├── analyze_audio.py                mutagen MP3 duration (NOT librosa — broken)
│   ├── time_lyrics.py                  Weighted auto-timing (cursor-based)
│   ├── generate_ass.py                 ASS subtitle file — title-card style
│   ├── assign_scenes.py                Map sections → scene images
│   ├── build_video.py                  Two-pass ffmpeg: Ken Burns → xfade → effects
│   ├── align_lyrics.py                 faster-whisper Whisper alignment
│   ├── generate_music.py               Mureka generation CLI (--all, --char-id, --song)
│   └── integrations/
│       ├── mureka.py                   Mureka API client + vocal clone support
│       ├── openrouter.py               OpenRouter LLM client
│       ├── fal_client.py               fal.ai Flux image generation
│       ├── registry.py                 get_client("task") → best available provider
│       └── env_loader.py               Auto-loads .env
├── wiki/                               Reference documentation
│   ├── how-to-add-songs.md             ← READ THIS to add new songs
│   ├── pipeline-plan.md                Architecture and workflow overview
│   └── mureka-voice-identity-research.md  Mureka API voice cloning research
├── songs/                              OLD structure — kept for legacy MP3 drafts only
├── .env                                API keys (not committed)
├── env.example                         Key template
└── requirements.txt
```

---

## Character JSON schema (minimal)

```json
{
  "name": "Luke Bently",
  "description": "One paragraph — who the character is, what their songs feel like.",
  "style": {
    "description": "Full Mureka style prompt — genre, instrumentation, vocal type, mood, avoids."
  },
  "songs": [
    {
      "title": "The Train Station",
      "description_prompt": "One-paragraph lyric brief for this specific song."
    }
  ],
  "sonic_identity": {
    "vocal_id": null
  }
}
```

`songs[]` is the list of song ideas. Each entry here generates one `song_000X_*.json` file
with full lyrics and a Mureka payload. Add new entries to get new songs.

---

## Song JSON schema

```json
{
  "song_id": "char_001_luke_bently_song_0001",
  "character_name": "Luke Bently",
  "title": "The Train Station",
  "source_description_prompt": "…the lyric brief from character.json…",
  "style_prompt": "…character style + song-specific direction…",
  "lyrics": "[Verse 1]\nHeadlights crawl…\n\n[Chorus]\nDown by the train station…",
  "mureka": {
    "vocal_id": null,
    "payload_template": {
      "lyrics": "…same as above…",
      "prompt": "…same as style_prompt…",
      "vocal_id": "<set_character_vocal_id_here>"
    }
  },
  "paths": {
    "candidates_dir": "characters/char_001_luke_bently/songs/song_0001_the_train_station_candidates/",
    "accepted_audio": "characters/char_001_luke_bently/songs/song_0001_the_train_station_accepted.mp3",
    "final_video":    "characters/char_001_luke_bently/songs/song_0001_the_train_station_final.mp4"
  }
}
```

---

## How to run

### Generate music for all songs (all characters)
```bash
python3 -m pipeline.generate_music --all
```

### Generate music for one character
```bash
python3 -m pipeline.generate_music --char-id char_001_luke_bently
```

### Generate music for one song
```bash
python3 -m pipeline.generate_music \
  --song characters/char_001_luke_bently/songs/song_0001_the_train_station.json
```

### Dry run (check prompts without spending credits)
```bash
python3 -m pipeline.generate_music --all --dry-run
```

### Lock a character's voice after approving a candidate
```bash
python3 -m pipeline.generate_music \
  --song characters/char_001_luke_bently/songs/song_0001_the_train_station.json \
  --create-vocal-clone characters/char_001_luke_bently/songs/song_0001_the_train_station_candidates/the_train_station_candidate_01.mp3
# → returns a vocal_id → paste into character.json → sonic_identity.vocal_id
```

### Build lyric video (once audio is accepted)
```bash
python3 -m pipeline.run \
  --song characters/char_001_luke_bently/songs/song_0001_the_train_station.json \
  --audio characters/char_001_luke_bently/songs/song_0001_the_train_station_accepted.mp3
```

### Check API key status
```bash
python3 -m pipeline.integrations.registry
```

---

## Adding new songs — quick reference

See `wiki/how-to-add-songs.md` for the full guide. Short version:

1. Open `characters/<char_id>/character.json`
2. Add a new entry to `songs[]`:
   ```json
   { "title": "New Song Title", "description_prompt": "Write a song about…" }
   ```
3. Create `song_000X_new_song_title.json` manually or generate it with the LLM
4. Run `python3 -m pipeline.generate_music --char-id <char_id>`

---

## API keys (.env)

| Key | Used for |
|---|---|
| `MUREKA_API_KEY` | Music generation — required |
| `OPENROUTER_API_KEY` | Lyrics generation, LLM tasks |
| `FAL_KEY` | Image generation (Flux 2 Pro) |
| `OPENAI_API_KEY` | Optional fallback LLM |

---

## Critical technical notes

### ffmpeg
- Use `imageio_ffmpeg.get_ffmpeg_exe()` — system ffmpeg has broken `libavfilter.so.7`.
- `build_video.py` selects the static binary automatically.

### Audio analysis
- Use `mutagen` for MP3 duration — `librosa` is broken in the container.

### Section timing
- Cursor-based slicing in `time_lyrics.py` and `build_video.py`. Never filter by section name.
- Section names repeat ("Chorus" appears 2–3 times); name-based filter collects all of them.

### Mureka API response shape
- Response uses `choices[].url` (not `candidates[].mp3_url`) — mureka.py handles this.
- Polling endpoint: `GET /v1/song/query/{task_id}` (path param, not query string).

### ASS subtitle format
- Color format: `&HAABBGGRR` (BGR, not RGB).
- warm off-white #F5E6C8 → `&H00C8E6F5`

### Film grain
- `noise=c0s=14:c0f=u` — luma-only, uniform. Temporal noise destroys H.264 compression.
