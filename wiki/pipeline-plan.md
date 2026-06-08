# Pipeline Architecture

## Two-layer model

```
character.json                    → Human-editable source of truth
  name, description, style, songs[]

  ↓ each songs[] entry expands into ↓

song_000X_title.json              → Production file
  lyrics, style_prompt, mureka payload, paths
```

The character layer is stable and minimal. The song layer is generated and can be
regenerated without touching the character.

---

## Directory layout

```
characters/
  <char_id>/                              e.g. char_001_luke_bently
    character.json                        Minimal character spec
    songs/                                Everything flat — no subdirectories
      song_0001_title.json                Full song spec (lyrics + Mureka payload)
      song_0001_title_lyrics.txt          Plain text lyrics (optional sidecar)
      song_0001_title_candidate_01.mp3    Mureka output (auto-saved here)
      song_0001_title_candidate_02.mp3    Additional candidates if --candidates N
      song_0001_title_accepted.mp3        Human-approved best candidate
      song_0001_title_final.mp4           Finished lyric video
      song_0002_…
      song_0003_…

characters.json                           Human-readable index (all chars + song prompts)
manifest.json                             Machine index — used by pipeline --all flag
```

---

## Voice consistency model

```
First generation (no vocal_id set):
  Mureka picks a random voice every time.
  Voices will differ between songs.

After locking:
  --create-vocal-clone <approved.mp3>  →  uploads to Mureka  →  returns vocal_id
  Store vocal_id in character.json → sonic_identity.vocal_id
  All future generate_music calls for this character pass vocal_id automatically.
  Same singer, same timbre, across every song.
```

---

## Full pipeline per song

```
1. character.json songs[] entry          Human writes title + description_prompt

2. song_000X.json                        Human or Claude generates lyrics + style_prompt

3. generate_music --song …               Mureka generates candidates (MP3s)
   └── vocal_id from character.json → consistent voice across songs

4. Human listens                         Picks best candidate → renames to *_accepted.mp3

5. pipeline.run --song … --audio …       Builds lyric video
   ├── parse_song       lyrics string → sections + lines
   ├── align_lyrics     Whisper timestamps lyrics to audio
   ├── generate_ass     Timed ASS subtitle file (title-card style)
   ├── assign_scenes    Section → scene image mapping
   └── build_video      ffmpeg: Ken Burns + effects + subtitles → 1080p MP4
```

---

## Song JSON key fields

| Field | Source | Used by |
|---|---|---|
| `lyrics` | Human/generated | parse_song, align_lyrics, Mureka |
| `style_prompt` | char style + song brief | Mureka prompt |
| `mureka.vocal_id` | character.json sonic_identity | Mureka for voice lock |
| `mureka.payload_template` | Pre-assembled for direct API use | generate_music |
| `paths.candidates_dir` | Convention from char_id + song_id | generate_music output |
| `paths.accepted_audio` | Convention | pipeline.run --audio |
| `paths.final_video` | Convention | pipeline.run output |

---

## manifest.json vs characters.json

| File | Format | Purpose |
|---|---|---|
| `characters.json` | Human-friendly | Read by people; contains full descriptions |
| `manifest.json` | Machine-friendly | Read by `--all` flag; just IDs and file paths |

Both must be updated when adding a new song. The manifest is what the pipeline actually reads.

---

## API keys and task routing

| Task | Provider | Key |
|---|---|---|
| Music generation | Mureka | `MUREKA_API_KEY` |
| Lyrics / LLM | OpenRouter → Claude Opus 4.7 | `OPENROUTER_API_KEY` |
| Image generation | fal.ai Flux 2 Pro | `FAL_KEY` |
| Image fallback | OpenRouter → DALL-E 3 | `OPENROUTER_API_KEY` |

`pipeline/integrations/registry.py` routes tasks to the best available provider
based on which keys are set. Check status: `python3 -m pipeline.integrations.registry`
