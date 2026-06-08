# Music Pipeline — TODO

Small, actionable work items. Bigger architectural features are in PHASES.md.
Status: [ ] open  [~] in progress  [x] done  [!] blocked

---

## 🎬 Video Engine

- [x] **[VIDEO-01] Fix Ken Burns — over-zoom at 30s**  
  Implemented `MOTION_STYLE = "pan_then_hold"` in `build_video.py` and `config.py`.
  Phase 1 (~6s): 6 alternating motion variants (pull-back, pan-left, pan-right, pan-up, pan-down, diagonal).
  Phase 2 (remainder): holds at `ZOOM_HOLD = 1.04` — essentially still while lyrics read.

- [x] **[VIDEO-02] Fix text position — not subtitle style**  
  Implemented in `generate_ass.py`. Title-card mode (`SUBTITLE_USE_TITLECARD = True`):
  - Per-line `\an5\pos(x,y)\fsp3` ASS override tag
  - Character left → text right (x=76%); character right → text left (x=24%)
  - Unknown/center → defaults to right
  - Composition read from line["composition"], section["composition"], or image filename (_left_, _right_)
  - Font size 58pt, letter-spacing 3, bolder outline (3.5)

- [ ] **[VIDEO-03] Add title card at start**  
  First 3–4 seconds: black or near-black frame with character name + song title 
  centered. Fades into first scene. Use ffmpeg `drawtext` or a generated title 
  image overlaid at t=0.

- [x] **[VIDEO-04] Reduce intermediate clip file size**  
  Changed Pass 1 CRF from 15 → 20 in `build_video.py`. ~40% smaller temp files.

- [x] **[VIDEO-07] Single-image video mode**  
  `build_video_single_image()` in `build_video.py`. One anchor portrait for the full video.
  Phase 1 (20s): slow Ken Burns pull-back (ZOOM_PAN_START 1.25 → ZOOM_HOLD 1.04).
  Phase 2 (remainder): rock-solid static hold.
  Uses concat filter (not xfade) to avoid zoompan timebase mismatch.
  `run.py` updated: single-image is now the default mode; auto-finds anchor from
  `images/anchors/<char_id>/`; Whisper alignment is default (add `--no-align` to skip).

- [ ] **[VIDEO-05] Add end card / outro**  
  Last 4–5 seconds: fade to black + artist name / channel mark. 
  Simple ffmpeg `fade=t=out` applied to the final seconds of the last clip.

---

## 🎵 Audio & Lyrics

- [ ] **[LYRICS-01] Improve lyrics quality across all characters** ⭐ HIGH PRIORITY  
  The music generation quality is good but the lyric writing needs significant improvement.  
  Current issues: generic phrasing, weak imagery, verses that don't escalate properly,  
  choruses that lack punch or memorability.  
  **Action plan:**  
  - Review all existing lyrics (start with Luke Bently songs scored 7 or below)  
  - Re-generate bad batches via `generate_lyrics.py` with stricter prompts:  
    more specific concrete imagery, stronger narrative arc, shorter/punchier chorus lines  
  - Add a lyrics QA checklist to each song JSON after re-generation  
  - Consider upgrading to Claude Opus 4.8 (`anthropic/claude-opus-4-8`) for lyric tasks  
  - Songs already scored 5 (every_fence_line_has_a_ghost, kingdom_made_of_cattle_bones)  
    should be first candidates for full lyric rewrites before re-generating music

- [x] **[AUDIO-01] Enable Whisper lyric alignment**  
  `--align` and `--align-model` flags wired into `run.py`. Calls `align_lyrics_to_audio()`
  instead of `time_lyrics()`. Default model: medium. GPU auto-detected.  
  **v2 (2026-05-26):** Rewrote matching engine — `difflib.SequenceMatcher` (order-aware) replaces Jaccard,
  contraction table (gonna/wanna/gotta/…), ASR filler suppression (oh/yeah/hmm/…),
  strict monotonic cursor, micro-gap closer (≤0.30s), confidence score per line.

- [ ] **[AUDIO-02] Export timed lyrics as SRT and LRC**  
  After timing (auto or aligned), write both:  
  - `.srt` file in `lyrics/srt/` — for YouTube auto-captions upload  
  - `.lrc` file in `lyrics/lrc/` — for music platforms  
  Both formats derivable from the same `timed_lines` list.

- [x] **[AUDIO-03] Remove numpy backing tracks — use Mureka instead**  
  `pipeline/generate_audio.py` (numpy sine-wave synthesiser) deleted — output was garbage.  
  All 5 song JSONs have `audio_file: null`. `studio.py audio` subcommand removed.  
  Proper music generation: `python -m pipeline.generate_music --song <path> --no-reference`  
  After first generation: approve best candidate → set `sonic_identity.reference_audio` in char JSON.  
  All future songs for that character use `--reference` to lock persona.  
  **Blocked on MUREKA_API_KEY** — add to `.env` to enable.

- [x] **[AUDIO-04] Whisper alignment default**  
  `run.py` now defaults to Whisper alignment. Use `--no-align` to fall back to
  weighted auto-timing. Whisper gracefully falls back if faster-whisper is not installed.

---

## 🔌 Integrations (see PHASES.md for architecture)

- [x] **[INT-01] OpenRouter client**  
  `pipeline/integrations/openrouter.py` — complete. Retry on 429/503, json_object mode,
  markdown fence stripping. Default models per task.

- [x] **[INT-02] OpenAI client**  
  `pipeline/integrations/openai_client.py` — complete. Includes domain helpers:
  `generate_song_spec()`, `generate_lyrics()`, `generate_youtube_metadata()`.

- [x] **[INT-03a] Mureka music generation client**  
  `pipeline/integrations/mureka.py` — complete. Submit → poll → download MP3s.
  Handles nested API response shapes. Config: `MUREKA_API_KEY`.

- [ ] **[INT-03b] ACE-Step local music generation client**  
  `pipeline/integrations/ace_step.py` — wrap ACE-Step v1.5 (local GPU).  
  Repo: github.com/ace-step/ACE-Step. Runs on <4GB VRAM.  
  Input: lyrics JSON + genre/style text prompt.  
  Output: candidate MP3s locally, no API cost.  
  Long-term: LoRA fine-tune per character (one-time training on 5–10 examples  
  → locks in voice, tempo, and style for all future songs for that character).

- [ ] **[INT-03c] YuE local music generation client**  
  `pipeline/integrations/yue.py` — wrap YuE (HuggingFace: m-a-p/YuE).  
  Apache 2.0 licence, commercially usable.  
  Fallback option if ACE-Step quality is insufficient for a given style.

- [ ] **[INT-03d] Suno manual workflow note**  
  Suno has no official API. Keep it as the quality benchmark.  
  The pipeline already accepts any MP3 regardless of source — no code needed.  
  Document: "For highest quality, generate in Suno web → drop MP3 → run pipeline."

- [x] **[INT-04] Model registry**  
  `pipeline/integrations/registry.py` — complete. `get_client("task")` returns best
  available provider. `status()` shows which keys are set. Auto-loads `.env` on import.
  
- [x] **[INT-05] fal.ai Flux 2 Pro image generation client**  
  `pipeline/integrations/fal_client.py` — complete. `generate_anchor()` (v1.1-ultra),
  `generate_scene()` (v1.1 or Redux with reference images), `generate_scene_batch()`.

- [x] **[INT-06] `.env` loader + `env.example` template**  
  `pipeline/integrations/env_loader.py` — pure stdlib, auto-loaded on registry import.
  `env.example` documents all 5 keys.

---

## 🖼️ Image Generation (placeholder → real scenes)

- [ ] **[IMG-03] Anchor image consistency across generations**  
  **Problem:** AI image generation is non-deterministic — every call produces a different face,
  outfit, and lighting even with the same prompt. Characters change appearance between sessions.
  
  **Root cause:** generative models have no memory; the character prompt alone doesn't anchor
  identity. The same prompt + different internal seed = different person.
  
  **Options to investigate (priority order):**
  1. **Seed storage** — fal.ai Flux supports `seed` parameter. When a good anchor is approved,
     record its seed in the character JSON under `approved_anchor_seed`. Re-use for all future
     generations of that character. (OpenRouter/Gemini does not expose seeds.)
  2. **img2img / IP-Adapter / Redux** — pass the approved anchor as a reference image on every
     subsequent call (`reference_images=[anchor_001]`). Already partially wired in `generate_images.py`
     for scene images. Extend this so ALL scene images reference the approved anchor.
  3. **LoRA fine-tuning** — train a character LoRA on 5–10 approved images (one-time, ~$2–5 on
     Replicate or fal.ai). All future generations will match the character exactly.
     See `INT-03b` in PHASES.md for the ACE-Step LoRA plan.
  4. **Manual curation gate** — after generating anchors, human approves one and marks it in the
     character JSON (`"approved_anchor": "luke_bently_anchor_002.png"`). All scene prompts
     reference that file. No code beyond a JSON field + a CLI flag.
  
  **Immediate workaround:** use `generate_images.py --anchor-index N` to regenerate only the
  bad anchor; when you get a good one, set `"approved_anchor"` manually in the char JSON.

- [ ] **[IMG-01] Scene image generation script**  
  `pipeline/generate_scenes.py` — takes character JSON + scene category list  
  → calls image gen API (SDXL, Flux, or DALL-E 3) → saves to `images/scenes/char_001/`  
  with the naming convention from character JSON `scene_image_pattern`.

- [ ] **[IMG-02] Scene metadata tagger**  
  For each generated scene image, write a sidecar JSON with:  
  `{filename, character_id, scene_type, setting, composition, mood, time_of_day, quality_rating}`  
  (matches the spec in section 6 of character_music_pipeline.md).  
  Used later for intelligent scene-to-section assignment.

---

## 🐳 Infrastructure

- [ ] **[INFRA-01] Standalone Dockerfile — no umpire-assist-dev dependency**  
  Build a self-contained `Dockerfile` for the music pipeline.  
  Base image: `nvidia/cuda:12.1.1-cudnn8-runtime-ubuntu22.04` (public NVIDIA image).  
  Include:
  - Python 3.11
  - All packages from `requirements.txt`
  - imageio-ffmpeg (static ffmpeg v7 binary — no system ffmpeg needed)
  - faster-whisper + CTranslate2
  - PyTorch 2.x with CUDA 12.1
  No dependency on `ua-local`, `umpire-assist-dev`, or any private base image.  
  Add to `docker-compose.yml` as `music-pipeline` service alongside existing services.

- [x] **[INFRA-02] `.env` file template**  
  `env.example` written with all 5 API keys documented. `.env` added to `.gitignore`.

- [x] **[INFRA-03] `CLAUDE.md` for the project**  
  `CLAUDE.md` written — covers project structure, run commands, Docker setup,
  all critical technical notes (ffmpeg, mutagen, cursor-based timing, ASS format).

---

## 🔍 Validation & QA (AI-powered pipeline review)

- [ ] **[VALID-01] Qwen-VL / Gemini video validation tool**  
  `pipeline/tools/validate_output.py` — feed a generated video or images to a vision model  
  and get back a structured quality report.  

  **Confirmed available via OpenRouter (single key):**
  - Image validation: `qwen/qwen3-vl-235b-a22b-instruct` (235B params, image input)  
  - Video validation: `qwen/qwen3.5-plus-20260420` or `qwen/qwen3.6-plus`  
    (both accept `video` modality directly — no frame extraction needed)  
  - Already registered in `registry.py` as task `"video_validation"`  

  **Use cases:**
  - End-of-pipeline QA: does the video match the character's visual identity?  
  - Subtitle readability check: are subtitles positioned correctly?  
  - Image quality gate: reject anchor/scene images that don't match the character brief  
  - Automatic "this scene looks wrong" detection before video render  

  **Implementation plan** (when ready):
  1. `pipeline/tools/validate_output.py` — accepts video path or image path(s)  
  2. Builds a structured prompt with character JSON context  
  3. Sends to Qwen3-VL via `get_client("video_validation")`  
  4. Returns JSON: `{score, issues[], suggestions[], composition_ok, subtitle_ok}`  
  5. Integrate into `studio.py` as `python -m pipeline.studio validate --video ...`  

- [ ] **[STYLE-01] Video frame extractor**  
  `pipeline/tools/extract_frames.py` — samples 1 frame per 10s from any mp4.  
  Output: `frames/` directory. Prerequisite for image-only Qwen-VL analysis  
  (not needed if using video-capable model directly).

- [ ] **[STYLE-02] Qwen-VL style analyser stub**  
  `pipeline/tools/analyse_style.py` — skeleton with placeholder output.  
  Wire to `qwen/qwen3-vl-235b-a22b-instruct` via registry `style_analysis` task.

---

## ✅ Done

- [x] Read and understand `character_music_pipeline.md`
- [x] Create `char_001_luke_bently.json` character bible
- [x] Create `song_001_the_train_station.json` with full lyrics
- [x] Build `pipeline/` directory with full Python pipeline
- [x] Parse lyrics from JSON → sections + lines
- [x] Auto-timing of lyrics across song duration
- [x] ASS subtitle generation with Luke Bently styling
- [x] Placeholder scene generation (Pillow gradients)
- [x] Scene assignment (category-based + round-robin fallback)
- [x] Ken Burns effect via ffmpeg zoompan
- [x] Cinematic color grade (warm shadows, desaturation)
- [x] Vignette + film grain
- [x] Waveform overlay from audio
- [x] Two-pass video assembly (clips → concat → final)
- [x] Static ffmpeg binary (imageio-ffmpeg) — works around broken system ffmpeg
- [x] Fixed temporal noise → uniform noise (film grain no longer destroys compression)
- [x] Fixed section deduplication bug (repeated "Pre-Chorus" / "Chorus" names)
- [x] End-to-end run with real MP3 "Courthouse Crown.mp3" → valid 1080p 5:28 video
- [x] `faster-whisper` installed in container (ready for lyric alignment)
- [x] `align_lyrics.py` written (Whisper transcription + fuzzy line matching)
- [x] Add TODO.md + PHASES.md to project
- [x] Standalone Dockerfile added to TODO list (INFRA-01)
- [x] Integration Sprint A: OpenRouter, OpenAI, Mureka, fal.ai clients + registry
- [x] VIDEO-01: Ken Burns pan-then-hold (6 motion variants, hold at 1.04x)
- [x] VIDEO-02: Title-card text positioning (left/right third, per-line \pos tag)
- [x] VIDEO-04: Intermediate CRF 15 → 20 (~40% smaller temp files)
- [x] New directory structure: characters/ + songs/<char_id>/ 
- [x] New lyrics_sections array format in song JSON (backwards compat with string format)
- [x] char_002_travis_cole.json — "The Last Galactic Cowboy" character
- [x] song_001_the_last_galactic_cowboy.json — with full lyrics
- [x] generate_music.py — CLI for Mureka V7 music generation
- [x] CLAUDE.md written, env.example + .gitignore added
- [x] AUDIO-01: Whisper --align flag wired into run.py
- [x] Kinetic subtitle engine: 6 styles (scale_pop/slide_up/flash_in/hard_cut/glow/classic)
- [x] --compare-styles flag generates all 6 .ass variants in one pass
- [x] generate_lyrics.py — OpenRouter lyric generation (slim char context, not full JSON)
- [x] Two AI-generated songs: Blood in the Dust (Luke) + One More Night Back Home (Travis)
- [x] Whisper alignment v2: SequenceMatcher scoring, contraction table, filler suppression, monotonic cursor
- [x] Cinematic upgrade: 3 color grade presets (golden_hour/blowout/noir), per-section grades, dip-to-black on Bridge/Outro
- [x] Letterbox (2.39:1 black bars), subtitle Y clipped to content area
- [x] **[VIDEO-06] Rebuild The Train Station video** with new Ken Burns + kinetic subtitles  
  Done as part of single-image mode. Re-encoded with unique backing track (E minor, 70 BPM).
- [x] **AUDIO BUG FIX** — All 3 characters now use unique audio (not char_001's Courthouse Crown.mp3)  
  Each song has its own `*_backing.wav` generated from key + BPM + character seed.
- [x] **[VIDEO-08] Waveform-only mode** — `build_video_waveform_only()` in `build_video.py`  
  Static anchor portrait + full-width gold waveform (220px, cline mode, sqrt scale).  
  `run.py --waveform-only` or `studio.py video --waveform-only`. Single-pass encode.  
  No subtitles, no Ken Burns — fastest output mode.
- [x] **[INT-07] Upgrade LLM to Claude Opus 4.7** — `registry.py` now routes  
  `lyric_generation`, `backstory`, and `song_spec` to `anthropic/claude-opus-4-7`  
  (most capable / most expensive model on OpenRouter). Previously used Sonnet/GPT-4o.
- [ ] **[CHAR-01] Shorten character JSONs** — slim to one-liner + genre fields only for LLM context (full detail kept in JSON but not sent to API)

---

## 🔗 Sharing / Distribution

- [!] **[SHARE-01] Reliable media sharing from pipeline** — BLOCKED  
  Free temp-file hosts have all failed in practice:  
  - `litterbox.catbox.moe` → 404 immediately  
  - `gofile.io` → JS SPA, reports 200 for non-existent files  
  - `0x0.st` → upload disabled (bot spam)  
  - `file.io` → returns HTML instead of JSON  
  - `oshi.at` → silent fail  
  - `filebin.net` → uploads 0 bytes  
  - `uguu.se` (`o.uguu.se`) → byte-validation passes locally but link dead from user's network  
  Options to evaluate:  
  1. Cloudflare R2 (free 10 GB/month, direct URL, needs `boto3` + R2 credentials)  
  2. Backblaze B2 (free 10 GB storage, cheap egress, S3-compatible)  
  3. Google Drive API upload (already authenticated via user Google account)  
  4. Netlify large media or GitHub release attachment (for pipeline artifacts)  
  Fix: implement `pipeline/tools/upload_r2.py` once R2 credentials are available.
