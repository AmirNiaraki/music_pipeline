# Music Pipeline — Architecture Flowchart

Render with any Mermaid-compatible viewer (GitHub, VS Code Mermaid Preview, etc.)

**Status legend:**
- ✅ Built and running
- 🟡 Written but not wired in
- 🔲 Planned (code not yet written)

---

## Full Pipeline Flow

```mermaid
flowchart TD

    %% ── Source of Truth ───────────────────────────────────────
    CHAR["📄 Character Bible JSON\nchar_001_luke_bently.json\n✅ Built"]
    SONG_JSON["📄 Song JSON\nsong_001_the_train_station.json\n✅ Built"]

    %% ── Stage 1: Character Definition ─────────────────────────
    subgraph STAGE1["Stage 1 — Character Definition ✅"]
        direction LR
        S1_IN["Human ideation\n+ Claude assisted authoring"]
        S1_IN --> CHAR
    end

    %% ── Stage 2: Reference Images ──────────────────────────────
    subgraph STAGE2["Stage 2 — Reference Images 🔲"]
        direction LR
        S2_PROMPT["image_prompt_template\nfrom character JSON"]
        S2_GEN["🖼️ Image Generation\nFlux-dev API\nor DALL-E 3\n🔲 Not built"]
        S2_OUT["2–5 anchor images\nhero / half-body / full-body"]
        S2_PROMPT --> S2_GEN --> S2_OUT
    end

    %% ── Stage 3: Scene Library ─────────────────────────────────
    subgraph STAGE3["Stage 3 — Scene Library 🔲  (100 scenes/char)"]
        direction LR
        S3_GEN["🖼️ Scene Generation\nFlux-dev local GPU\nor SDXL via HuggingFace\n🔲 Not built"]
        S3_META["Scene metadata JSON\nsidecar per image\n🔲 Not built"]
        S3_GEN --> S3_META
    end

    %% ── Stage 4: Song Prompt + Lyrics ─────────────────────────
    subgraph STAGE4["Stage 4 — Song Prompt & Lyrics 🔲"]
        direction LR
        S4_SPEC["📝 Song Spec Generator\nGPT-4o structured output\nvia OpenAI API\n🔲 Not built"]
        S4_LYRICS["✍️ Lyric Writer\nGPT-4o or Claude via OpenRouter\n🔲 Not built"]
        S4_SPEC --> S4_LYRICS
    end

    %% ── Stage 5: Music Generation ──────────────────────────────
    subgraph STAGE5["Stage 5 — Music Generation  ✅ Manual / 🔲 Automated"]
        direction LR
        S5_CLOUD["☁️ Mureka V7 API\n3 candidates — official API\n🔲 Not wired yet\nConfig: MUREKA_API_KEY"]
        S5_LOCAL["🖥️ ACE-Step v1.5 local GPU\nopen source · LoRA fine-tuning\n🔲 Not wired yet\nno API cost"]
        S5_MANUAL["✋ Suno web UI\nmanual — no API exists\nkeep as quality benchmark"]
        S5_REVIEW{{"👤 Human Review\nSelect best candidate"}}
        S5_MP3["selected.mp3"]
        S5_CLOUD --> S5_REVIEW
        S5_LOCAL --> S5_REVIEW
        S5_MANUAL --> S5_REVIEW
        S5_REVIEW --> S5_MP3
    end

    %% ── Stage 6: Asset Matching ────────────────────────────────
    subgraph STAGE6["Stage 6 — Asset Matching  ✅ Basic"]
        direction LR
        S6_ASSIGN["assign_scenes.py\nCategory hint + round-robin\n✅ Built"]
        S6_PLAN["Scene sequence\nper song section"]
        S6_ASSIGN --> S6_PLAN
    end

    %% ── Stage 7: Lyric Alignment ───────────────────────────────
    subgraph STAGE7A["Stage 7a — Lyric Alignment  🟡 Written / not wired"]
        direction LR
        S7A_WHISPER["🎙️ faster-whisper\nWhisper large-v3\nLOCAL — no API key\nOpen-source weights\n🟡 align_lyrics.py written\n     needs --align flag"]
        S7A_TIMED["timed_lines.json\nword-accurate timestamps"]
        S7A_WHISPER --> S7A_TIMED
    end

    %% ── Stage 7b: Subtitles ────────────────────────────────────
    subgraph STAGE7B["Stage 7b — Subtitle Generation  ✅"]
        direction LR
        S7B_ASS["generate_ass.py\nASS format subtitles\nGeorgia serif · warm off-white\nFade in/out per line\n✅ Built"]
        S7B_FILE[".ass file"]
        S7B_ASS --> S7B_FILE
    end

    %% ── Stage 7c: Video Assembly ───────────────────────────────
    subgraph STAGE7C["Stage 7c — Video Assembly  ✅"]
        direction LR
        S7C_BUILD["build_video.py\nffmpeg 7 static binary\n✅ Built\n\nEffects applied:\n• Ken Burns zoompan\n• Color grade warm shadows\n• Vignette\n• Film grain\n• Audio waveform overlay\n• ASS subtitle burn-in"]
        S7C_OUT["final_video.mp4\n1920×1080 · 24fps\nH.264 crf18 · AAC 192k"]
        S7C_BUILD --> S7C_OUT
    end

    %% ── Stage 8: QC Validation ─────────────────────────────────
    subgraph STAGE8["Stage 8 — QC Validation  🔲  (Integration Sprint B)"]
        direction LR
        S8_FRAMES["Frame extractor\n1 frame / 10s\n🔲 Not built"]
        S8_QWEN["👁️ Qwen2-VL-7B\nStyle analysis\nLocal GPU or OpenRouter\n🔲 Not built"]
        S8_REPORT["validation_report.json\ntext position score\ncomposition score\nmood match score"]
        S8_FRAMES --> S8_QWEN --> S8_REPORT
    end

    subgraph STAGE9["Stage 9 — Publish  🔲"]
        direction LR
        S9_META["YouTube metadata\nGPT-4o\n🔲 Not built"]
        S9_PUB["YouTube · Spotify\n· Music platforms"]
        S9_META --> S9_PUB
    end

    %% ── Data flow ──────────────────────────────────────────────
    CHAR --> STAGE2
    CHAR --> STAGE3
    CHAR --> STAGE4

    STAGE1 --> STAGE2
    STAGE2 --> S3_GEN
    STAGE3 --> S6_ASSIGN

    STAGE4 --> STAGE5
    STAGE5 --> S6_ASSIGN
    STAGE5 --> S7A_WHISPER

    SONG_JSON --> S7A_WHISPER
    SONG_JSON --> S7B_ASS

    S6_PLAN --> S7C_BUILD
    S7A_TIMED --> S7B_ASS
    S7B_FILE --> S7C_BUILD
    S5_MP3 --> S7C_BUILD
    S5_MP3 --> S7A_WHISPER

    STAGE7C --> STAGE8
    S8_REPORT --> HR2{{"👤 Human Review"}}
    HR2 -->|"approved"| STAGE9
    HR2 -->|"revise"| S7C_BUILD

    STAGE9 --> S9_PUB
```

---

## Model Registry (Integration Sprint A)

| Task | Model / Service | Where it runs | API key |
|---|---|---|---|
| Lyric writing | GPT-4o · Claude Sonnet · Qwen-72B | OpenRouter API | `OPENROUTER_API_KEY` |
| Song spec JSON | GPT-4o structured output | OpenAI API | `OPENAI_API_KEY` |
| YouTube metadata | GPT-4o | OpenAI API | `OPENAI_API_KEY` |
| Music generation (cloud) | Mureka V7 — 3 candidates | Mureka API | `MUREKA_API_KEY` |
| Music generation (local) | ACE-Step v1.5 — LoRA fine-tunable | Local GPU | None |
| Music generation (local alt) | YuE — Apache 2.0 | Local GPU | None |
| Music generation (manual) | Suno web UI — no API exists | Manual | None |
| Reference image gen | Flux-dev · DALL-E 3 | API or local | `HF_TOKEN` / `OPENAI_API_KEY` |
| Scene image gen (100/char) | Flux-dev · SDXL | Local GPU | `HF_TOKEN` |
| Lyric alignment | faster-whisper (Whisper large-v3) | **Local GPU — no key** | None |
| Video assembly | ffmpeg 7 static binary | Local CPU | None |
| Style analysis / QC | Qwen2-VL-7B or 72B | Local GPU or OpenRouter | Optional |
| Subtitle generation | Pure Python | Local | None |

---

## What is faster-whisper / Whisper? (no API key explanation)

```
OpenAI published Whisper model weights as open-source (MIT licence)
                        ↓
Community built faster-whisper: same weights, faster via CTranslate2
                        ↓
Runs entirely on LOCAL GPU  ←  no internet after first download
                        ↓
First run: auto-downloads weights from HuggingFace (~3 GB for large-v3)
                        ↓
Subsequent runs: instant load from local disk cache

This is DIFFERENT from the paid OpenAI Whisper API — same model name,
completely different deployment. No API key, no per-request cost.
```

---

## Current Data Flow (what runs today)

```
char_001_luke_bently.json
        +
song_001_the_train_station.json  (lyrics)
        +
Courthouse Crown.mp3  (manual Suno)
        │
        ▼
  parse_song.py    ─── parse lyrics → 10 sections, 66 lines
        │
        ▼
  analyze_audio.py ─── mutagen duration read (no decode, no API)
        │
        ▼
  time_lyrics.py   ─── weighted auto-timing (pure math, no AI)
        │                         ↑
        │              [planned: swap for align_lyrics.py / Whisper]
        ▼
  generate_ass.py  ─── styled .ass subtitle file
        │
        ▼
  assign_scenes.py ─── scene images → section mapping
        │
        ▼
  build_video.py   ─── ffmpeg two-pass:
                         Pass 1: Ken Burns clip per scene
                         Pass 2: xfade + grain + vignette
                                + waveform + subtitles + audio
        │
        ▼
  luke_bently_the_train_station_v2.mp4
  1920×1080 · 24fps · H.264 · 5:28
```
