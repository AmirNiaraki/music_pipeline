# Character-Based AI Music Production Pipeline

## Overview

This pipeline is designed to create a scalable music-production system centered around **10 fictional artist characters**. Each character serves as the source for a repeatable content line: songs, static scenes, lyric videos, thumbnails, and related assets.

The system should be built so that:

- each character has a structured identity,
- songs are generated from that identity,
- images and scenes stay visually consistent,
- most of the pipeline runs locally where possible,
- expensive APIs are used only where necessary,
- every major stage includes a review / quality-control checkpoint.

The goal is **not** full automation from day one.  
The goal is to build a pipeline where each stage can run independently, be reviewed, and then be improved over time.

---

# 1. Core Idea

We will create **10 characters**.

Each character will have a **single JSON file** that defines their identity and becomes the source of truth for downstream generation.

That JSON file should include at minimum:

- character name
- short description
- longer backstory
- genre / style definition
- visual identity
- lyrical themes
- voice / performance direction
- image-generation guidance
- song-generation guidance

From this one JSON file, the rest of the pipeline can derive:

- lyrics prompts
- genre prompts
- song prompts
- character image prompts
- scene prompts
- title ideas
- thumbnail ideas
- metadata for filenames and organization

---

# 2. Important Revision to the Idea

## What should drive the pipeline?

Your original idea is correct in spirit, but it becomes cleaner if the JSON file is treated as a **character bible**, not just a few loose properties.

Instead of only:

- description
- backstory
- genre

the character JSON should become the full source of truth.

That way, everything else is derived from it.

## Revised logic

```text
Character JSON
    ↓
Character identity + style rules
    ↓
Lyrics / song prompt generation
    ↓
Song generation
    ↓
Character reference image generation
    ↓
Scene generation with identity consistency
    ↓
Lyric video assembly
    ↓
Review / selection / publishing
```

So, rather than saying “genre is because of description,” the cleaner phrasing is:

> The character description and backstory define the artist identity.  
> The genre is a structured expression of that identity.  
> The song prompts and lyrics are then derived from the combined identity.

That is more precise and easier to build.

---

# 3. Character JSON Schema

Each character should have one JSON file.

Example structure:

```json
{
  "character_id": "char_001",
  "character_name": "The Last Galactic Cowboy",
  "short_description": "A nostalgic cosmic-country drifter who sings about lonely roads, old love, and the fading frontier.",
  "backstory": "A mythic western traveler suspended between memory and the stars...",
  "genre": {
    "primary": "cosmic country",
    "secondary": ["Americana", "space western", "nostalgic country"],
    "tempo_range": "slow to mid",
    "instrumentation": ["acoustic guitar", "pedal steel", "soft drums", "ambient textures"],
    "mood": ["lonely", "dusty", "nostalgic", "mythic"]
  },
  "lyrical_themes": [
    "home",
    "distance",
    "memory",
    "lost love",
    "old roads",
    "stars"
  ],
  "voice_style": {
    "gender_presentation": "male",
    "tone": "weathered, sincere, reflective",
    "delivery": "emotional, grounded, restrained"
  },
  "visual_identity": {
    "age_range": "30s-40s",
    "hair": "dark, slightly rugged",
    "clothing": ["cowboy hat", "dusty coat", "boots"],
    "signature_colors": ["brown", "tan", "deep blue", "amber"],
    "must_keep": ["cowboy silhouette", "western styling", "cosmic frontier feel"]
  },
  "scene_rules": {
    "allowed_settings": [
      "desert highway",
      "lonely saloon",
      "starry western plain",
      "old truck at dusk"
    ],
    "composition_variants": ["left", "right", "center"],
    "minimum_scene_count_target": 100
  }
}
```

---

# 4. Main Pipeline Stages

## Stage 1 — Character Definition

### Objective
Create the 10 character JSON files.

### Input
Human ideation, channel ideas, concept development.

### Output
10 JSON files, one per character.

### Notes
This is the most important stage. If the character definition is weak, everything downstream becomes weak.

### Review Checkpoint
Manually confirm:

- character feels distinct,
- genre is clear,
- lyrical themes make sense,
- visual identity is strong,
- character is sustainable across many songs.

---

## Stage 2 — Character Reference Image Generation

### Objective
Generate a small set of **high-quality anchor images** for each character.

### Purpose
These are not the 100 final scenes.  
These are the **identity reference images** that define how the character looks.

### Recommended Output per Character
- 2 to 5 core reference images
- 1 hero portrait
- 1 half-body shot
- 1 full-body shot
- optional alternate expression / pose images

### Why this matters
If the character identity is not anchored first, the later scenes will drift and the character may stop looking consistent.

### Review Checkpoint
Manually verify:

- face consistency,
- outfit consistency,
- color consistency,
- mood consistency,
- whether the character still feels like the intended persona.

---

## Stage 3 — Scene Generation

### Objective
Generate many static scene images per character while preserving identity.

### Target
Roughly **100 scene images per character**.

### Scene Logic
Each scene should:

- keep the same character identity,
- place the character in different relevant settings,
- follow the character’s backstory and genre,
- be visually usable for lyric videos, thumbnails, and promos.

### Important Improvement
Do **not** generate 100 totally random scenes immediately.

Instead:

1. generate 10–20 scene prompts first,
2. review them,
3. refine the prompt style,
4. then scale to 100.

This prevents wasting time and compute on bad outputs.

### Suggested Scene Categories
For each character, scenes can be grouped into:

- portrait scenes
- performance scenes
- environment scenes
- cinematic narrative scenes
- thumbnail-style scenes
- lyric-video background scenes

### Composition Rule
You mentioned wanting the character to appear on the left or right.  
That is a good idea.

Use composition variants such as:

- left-composed
- right-composed
- centered

This helps because lyric overlays and title overlays need empty space.

### Naming Convention
Use filenames that encode the composition clearly.

Example:

```text
the_last_galactic_cowboy_desert_highway_left_001.png
the_last_galactic_cowboy_saloon_right_002.png
the_last_galactic_cowboy_starry_plain_center_003.png
```

This is much better than leaving composition implicit.

### Review Checkpoint
After batch generation, review:

- consistency of identity,
- scene quality,
- text-safe composition,
- whether the character remains visually recognizable,
- whether scenes fit the genre.

---

## Stage 4 — Song Prompt Generation

### Objective
Generate structured prompts for song creation.

### Input
Character JSON.

### Output
Prompt package for music generation, including:

- character identity summary,
- lyrical direction,
- genre/style prompt,
- title ideas,
- emotional intent,
- instrumentation hints.

### Important Revision
The song should not be based only on “backstory.”  
It should be based on:

- backstory,
- current song topic,
- genre,
- lyrical themes,
- emotional angle.

That gives more variety.

### Example
For each song request, create a temporary song spec such as:

```json
{
  "character_id": "char_001",
  "song_title": "Dust on the Radio",
  "theme": "remembering a hometown after leaving",
  "emotion": "nostalgic sadness",
  "genre_style_prompt": "warm cinematic country ballad with pedal steel...",
  "lyric_prompt": "write from the perspective of..."
}
```

This helps keep the system organized.

### Review Checkpoint
Review the song spec before generation.

---

## Stage 5 — Song Generation

### Objective
Generate songs using either:

- a local model / local engine where practical,
- or an external music generation API when needed.

### Important Practical Note
At the moment, the most expensive recurring part is likely the music-generation service.  
Everything else can be pushed local more easily.

### Strategy
For each song idea:

1. generate a small number of candidate songs,
2. review them manually,
3. select the best one,
4. optionally generate revisions or variations.

### Suggested Process
Instead of generating one song and accepting it, use:

- candidate A
- candidate B
- candidate C

Then pick one.

That is much more reliable.

### Review Checkpoint
Assess:

- lyric quality,
- melody quality,
- coherence with character,
- genre fit,
- emotional impact.

---

## Stage 6 — Asset Matching

### Objective
Match the selected song with the most appropriate static images.

### Input
- selected song
- lyrics
- character scene library

### Output
A selected scene sequence or scene subset for the lyric video.

### Suggested Strategy
Do not randomly grab images.

Instead, use a basic selection system:

- intro scene
- verse scenes
- chorus scenes
- bridge scenes
- outro scene

You may also want to tag scene images with simple metadata:

- mood
- setting
- composition
- intensity
- day/night
- thumbnail-friendly yes/no

This will make matching easier later.

### Review Checkpoint
Confirm:

- the scenes match the song mood,
- the composition leaves room for lyrics,
- the sequence feels visually coherent.

---

## Stage 7 — Lyric Video Construction

### Objective
Create a final video using:

- song audio,
- static scenes,
- lyric overlays,
- simple local effects,
- audio-reactive waveform or bars.

### Important Design Rule
You mentioned that the composition should intentionally keep the character left or right.  
That is exactly right for lyric video design.

The video should preserve text-safe zones so subtitles do not cover the face or core subject.

### Typical Video Elements
- static or lightly animated scene
- slow zoom or subtle parallax
- lyric subtitles
- waveform / bars
- title card
- watermark / channel mark if desired

### Local Effects
Recommended:

- slow zoom
- glow pulse
- film grain
- dust particles
- vignette
- soft movement across scenes

### Review Checkpoint
Check:

- subtitles are readable,
- subject is not blocked,
- visual style matches the channel,
- exported video looks clean.

---

# 5. Suggested Folder Structure

```text
project/
  characters/
    char_001_the_last_galactic_cowboy.json
    char_002_buckshot_belle.json
    ...

  images/
    references/
      char_001/
      char_002/
    scenes/
      char_001/
      char_002/

  songs/
    prompts/
    drafts/
    finals/

  lyrics/
    txt/
    srt/
    ass/

  videos/
    drafts/
    finals/

  metadata/
    scene_tags/
    song_specs/
    review_notes/
```

---

# 6. Suggested Metadata for Scenes

For each scene image, store optional metadata like:

```json
{
  "filename": "the_last_galactic_cowboy_desert_highway_left_001.png",
  "character_id": "char_001",
  "scene_type": "environment",
  "setting": "desert highway",
  "composition": "left",
  "mood": "nostalgic",
  "time_of_day": "sunset",
  "text_safe_area": "right",
  "quality_rating": 4
}
```

This is very useful later for automation.

---

# 7. Suggested Development Approach

## Do not build the whole pipeline at once

The safest approach is:

### Phase 1
Build one character only.

For example:

- define one JSON,
- generate 3–5 reference images,
- generate 10–20 scenes,
- generate one song,
- build one lyric video,
- review the whole process.

### Phase 2
Refine the workflow.

Only after one character works well should you scale to:

- 10 characters,
- 100 scenes each,
- multiple songs each.

That will save huge amounts of time.

---

# 8. Quality-Control Philosophy

Your idea already includes review, which is good.

The pipeline should be designed so that **every stage can stop and be reviewed**.

That means:

- generate,
- inspect,
- rate,
- revise,
- then continue.

This is much better than trying to make a fully autonomous system too early.

### Review checkpoints should exist after:
- character creation,
- reference image generation,
- scene generation,
- song prompt generation,
- song generation,
- image/song matching,
- final video render.

---

# 9. Best Practical Summary

## Short version

1. Create 10 character JSON files.
2. Treat each JSON as the source of truth.
3. Generate a few high-quality reference images per character first.
4. Generate scene libraries per character using those references.
5. Generate song prompts from character identity plus song theme.
6. Generate several candidate songs and select the best one.
7. Match the best song with the most suitable scenes.
8. Build lyric videos locally with consistent layout and effects.
9. Add review checkpoints between every stage.
10. Scale only after the one-character prototype works well.

---

# 10. Recommended Final Framing

The best wording for the project is:

> We are building a character-driven AI music production pipeline.  
> Each character is defined by a structured JSON “character bible.”  
> That character definition drives both the musical output and the visual output.  
> The system generates consistent character imagery, scene libraries, song prompts, songs, and lyric videos.  
> Most steps should run locally where practical, while expensive APIs should be used selectively.  
> Every stage includes human review and quality control before proceeding.

---

# 11. Immediate Next Step

The best next step is **not** to build everything.

The best next step is:

1. define the JSON schema,
2. pick one character,
3. generate one reference-image set,
4. generate 10–20 scenes,
5. generate one song,
6. build one final lyric video.

If that works, the full pipeline is viable.

---

# 12. Implementation Status

> This section was added after the initial build sprint. The sections above are the
> original design spec and remain the authoritative description of each stage.
> Naming note: section 7 above uses "Phase 1 / Phase 2" to mean prototype vs scale.
> The separate PHASES.md file uses "Phase 1/2/3" to mean API integration sprints —
> different meaning, different document. Do not confuse them.

| Stage | Status | Notes |
|---|---|---|
| Stage 1 — Character Definition | ✅ Done | `char_001_luke_bently.json` complete |
| Stage 2 — Reference Images | 🔲 Planned | Waiting on image gen API (IMG-01) |
| Stage 3 — Scene Generation | 🔲 Planned | Placeholder images only for now |
| Stage 4 — Song Prompt Generation | 🔲 Planned | Templates in char JSON; LLM not wired |
| Stage 4b — Lyric Writing | 🔲 Planned | INT-01/INT-02 in TODO |
| Stage 5 — Music Generation | ✅ Manual | "Courthouse Crown.mp3" created manually via Suno |
| Stage 6 — Asset Matching | ✅ Basic | `assign_scenes.py` round-robin + category hint |
| Stage 6b — Scene Metadata | 🔲 Planned | IMG-02 in TODO |
| Stage 7 — Lyric Video | ✅ Done | Full ffmpeg pipeline; 1080p 5:28 output confirmed |
| Lyric Alignment | ✅ Written / 🔲 Not wired | `align_lyrics.py` ready; needs `--align` flag (AUDIO-01) |
| Stage 8 — QC Validation | 🔲 Planned | Qwen-VL style analyser (PHASES.md Phase 2) |

---

# 13. Technology Stack

Which model or tool handles each stage. Local = runs on your GPU, no API cost.

| Stage | Tool / Model | Local or API | Key required |
|---|---|---|---|
| Character JSON authoring | Claude (assisted) | API | Yes — Anthropic |
| Lyric writing | GPT-4o or Claude via OpenRouter | API | Yes — OpenRouter or OpenAI |
| Song spec generation | GPT-4o structured output | API | Yes — OpenAI |
| Music generation (cloud) | Mureka V7 (official API) | API | Yes — Mureka |
| Music generation (local) | ACE-Step v1.5 (open source, LoRA fine-tuning) | Local GPU | None |
| Music generation (local alt) | YuE (Apache 2.0) | Local GPU | None |
| Music generation (manual benchmark) | Suno web UI (no API exists) | Manual | None |
| Reference image generation | Flux-dev or DALL-E 3 | API or local | Yes |
| Scene generation (100/char) | Flux-dev / SDXL | Local (GPU) or API | HuggingFace token |
| Lyric alignment | faster-whisper (Whisper large-v3) | **Local — no API key** | None — open-source weights |
| Subtitle generation (.ass) | Pure Python | Local | None |
| Video assembly | ffmpeg 7 (static binary) | Local | None |
| Style analysis / QC | Qwen2-VL-7B or 72B | Local or OpenRouter | Optional |
| YouTube metadata | GPT-4o | API | Yes — OpenAI |

**Note on faster-whisper / Whisper:**
OpenAI published Whisper model weights as open-source (MIT licence) on HuggingFace.
`faster-whisper` is a community library that runs those weights locally via CTranslate2.
It is completely different from the paid OpenAI Whisper *API*.
No API key is needed. On first use it downloads the model weights (~1.5 GB for `medium`,
~3 GB for `large-v3`) from HuggingFace automatically. After that it runs on local GPU.

---

# 14. Actual Folder Structure (as built)

The structure below reflects what was actually created, which differs slightly
from the suggestion in section 5 (songs live at root, not in `songs/` subfolder).

```text
music_pipeline/
  char_001_luke_bently.json        ← character bible
  song_001_the_train_station.json  ← song + lyrics
  song_001_the_train_station.md    ← human-readable lyrics
  Courthouse Crown.mp3             ← selected song (manual Suno output)

  pipeline/                        ← all Python pipeline code
    config.py
    parse_song.py
    analyze_audio.py
    time_lyrics.py
    align_lyrics.py                ← Whisper alignment (written, not yet wired)
    generate_ass.py
    placeholder_scenes.py
    assign_scenes.py
    build_video.py
    run.py

  images/
    scenes/
      char_001/                    ← placeholder PNGs (real scenes go here)

  videos/                          ← final .mp4 output
  .tmp/                            ← intermediate clips (auto-cleaned)
  venv/                            ← Python virtual environment

  character_music_pipeline.md      ← this file (design spec)
  PHASES.md                        ← integration sprint plans
  FLOWCHART.md                     ← visual pipeline diagram
  TODO.md                          ← granular work items
  requirements.txt
```
