# Music Pipeline — Phase Plans

Phase plans cover architectural features that require design before coding.
Small work items (1–2 hour tasks) live in TODO.md instead.

> **Naming note:** `character_music_pipeline.md` section 7 uses "Phase 1" to mean
> "build one character prototype" (done) and "Phase 2" to mean "scale to 10 characters."
> This file uses **Integration Sprint A/B/C** for the API/model integration work,
> to avoid confusion with those earlier labels.

---

## Integration Sprint A — API & Model Integration Layer

### Goal
Give every pipeline stage access to external AI services through a unified, 
swappable interface. No stage should hardcode a specific provider or model.

### Problem being solved
Right now the pipeline generates nothing autonomously — it uses placeholders 
for images, estimated timing for lyrics, and has no connection to any AI service 
for music, lyrics, or images. Each service (Suno, OpenAI, OpenRouter, local models) 
has a different API shape. We need one abstraction that handles all of them.

### Architecture

```
pipeline/
  integrations/
    __init__.py
    base.py            # Abstract base classes: LLMClient, ImageGenClient, MusicGenClient
    openrouter.py      # OpenRouter → unified access to GPT-4o, Claude, Qwen, Llama, etc.
    openai_client.py   # Direct OpenAI (GPT-4o, o1) for lyrics, metadata, content
    suno.py            # Suno API wrapper for music generation
    model_loader.py    # Local model loader (HuggingFace, CTranslate2, GGUF)
    registry.py        # Model registry — maps task_name → best available provider
```

### Services

**OpenRouter**
- Unified REST API for 200+ LLMs through one key
- Used for: lyric generation, song concept, backstory expansion, metadata
- Models: GPT-4o, Claude Sonnet, Qwen-72B, Llama 3.1 405B depending on task
- Config: `OPENROUTER_API_KEY` env var

**OpenAI**
- Direct access for tasks requiring GPT-4o or structured output
- Used for: lyric writing with character JSON as context, title generation,
  YouTube descriptions, song spec generation
- Config: `OPENAI_API_KEY` env var

**Music Generation — revised (Suno has no official API)**

Suno has no official public API. The revised music generation strategy uses three tiers:

*Tier 1 — Cloud API (primary automated path)*
- **Mureka V7** (`platform.mureka.ai`) — Full official API, accepts lyrics + genre prompt,
  outputs full songs with vocals. Commercial licence included. Best option for automated runs.
- **ElevenLabs Music API** — Official API, high quality, good as a backup cloud provider.

*Tier 2 — Local GPU (free, no API cost)*
- **ACE-Step v1.5** — Open source (GitHub: ace-step/ACE-Step), runs on <4GB VRAM,
  commercial-grade quality, supports LoRA fine-tuning per character style.
  This is the most important long-term option: we can fine-tune ACE-Step on
  a handful of dark outlaw country examples to lock in each character's voice and genre.
- **YuE** — Open source (HuggingFace: m-a-p/YuE), Apache 2.0, lyrics → full song with vocals.

*Tier 3 — Manual benchmark (no automation)*
- **Suno** web interface — Keep for quality reference and manual high-quality creates.
  The pipeline already accepts any MP3 regardless of how it was produced.

*Not suitable for our use case (vocals required)*
- Stability Audio, MusicGen, Replicate/MusicGen → instrumental only, no vocal generation.

**Local Model Loader**
- For models that should not leave the machine (embeddings, classifiers, alignment)
- faster-whisper (already present) — lyric alignment
- Qwen-VL (local) — frame-level video/image analysis
- SDXL / Flux (local or API) — scene image generation
- Uses HuggingFace hub for download, GPU acceleration via CUDA

### Interfaces (abstract base)

```python
class LLMClient:
    def complete(self, system: str, user: str, model: str = None) -> str: ...
    def complete_json(self, system: str, user: str, schema: dict) -> dict: ...

class ImageGenClient:
    def generate(self, prompt: str, negative: str, width: int, height: int) -> Path: ...

class MusicGenClient:
    def generate(self, genre_prompt: str, lyric_prompt: str, n_candidates: int) -> list[Path]: ...
```

### Sub-tasks within Sprint A

**A1 — OpenRouter + OpenAI** *(do first, highest leverage)*
- Wire up OpenRouter client
- Implement lyric generation from character JSON + song spec
- Implement song spec generator (theme + emotion → full spec JSON)
- Test with Luke Bently character

**A2 — Suno**
- Wrap Suno API (or web interface) as a MusicGenClient
- Implement multi-candidate generation (A/B/C)
- Return MP3 paths + Suno metadata

**A3 — Local model loader**
- Register faster-whisper (already present)
- Add Qwen-VL loader
- Add SDXL / Flux loader for scene image generation

### Deliverable
A single `pipeline/integrations/registry.py` that any pipeline stage calls:
```python
from pipeline.integrations.registry import get_client
llm    = get_client("lyric_generation")   # → OpenRouter/GPT-4o
music  = get_client("music_generation")   # → Suno
images = get_client("scene_generation")   # → SDXL local or API
```

---

## Integration Sprint B — Video Style Analysis & QC Tool (Qwen-VL)

### Goal
Use Qwen-VL (multimodal vision-language model) to:
1. **Analyse reference videos** from other producers → extract style profile
2. **Validate our own output** → score it against the extracted style
3. **Feed style data back** into character JSON and video templates

### Problem being solved
Right now text placement, scene composition, and visual style are hardcoded 
in config.py and the character JSON. There is no feedback loop from real-world 
reference content. This phase adds that loop.

### Sub-tools

**Tool A — Reference Video Analyser**
```
Input:  a YouTube video URL or local mp4
Output: style_profile.json
```
Extracts:
- Text position (left / right / center, % from edge, vertical placement)
- Font style impression (bold/italic, serif/sans, size relative to frame)
- Color palette (dominant and accent colors, background mood)
- Character composition (left/right/center, how much frame space)
- Scene transition style (cut / fade / dissolve, average scene length)
- Waveform / audio visualizer style (if any)
- Overall mood label (dark, bright, cinematic, lo-fi, etc.)

**Tool B — Output Validator**
```
Input:  our generated mp4 + target style_profile.json
Output: validation_report.json (scores + suggestions)
```
Scores each attribute 0–10 against the reference:
- Does text sit in the right zone?
- Does the character occupy the expected frame position?
- Is the color mood consistent?
- Is the font weight/style appropriate?
Produces actionable suggestions like:
  "Move text 15% further right — currently overlaps character"
  "Scene transitions too abrupt — reference uses 2s dissolves"

**Tool C — Style Importer**
```
Input:  style_profile.json
Output: updates to video_template block in character JSON
```
Optionally writes back the extracted style preferences into the character 
bible so future runs produce content that better matches the reference.

### Model
- Local: Qwen2-VL-7B-Instruct or Qwen2-VL-72B via OpenRouter
- Frame sampling: extract 1 frame per 10 seconds from video for analysis
- Prompt: structured JSON output enforced via system prompt

### Deliverable
```bash
# Analyse a reference video
python -m pipeline.tools.analyse_style --video ref_video.mp4 --output style_profile.json

# Validate our output
python -m pipeline.tools.validate_video \
  --video luke_bently_the_train_station_v2.mp4 \
  --style style_profile.json
```

---

## Integration Sprint C — Full Autonomous Song Pipeline (future)

When Phases 1 and 2 are stable:
- Character JSON → auto-generate song spec (LLM)
- Song spec → auto-generate lyrics (LLM)
- Lyrics → Suno music generation (A/B/C candidates)
- Best song selected manually (or by LLM scoring)
- Lyrics aligned to audio (faster-whisper)
- Scene images generated (Flux/SDXL)
- Video assembled automatically
- Output validated (Qwen-VL vs style profile)
- YouTube metadata generated (title, description, tags)

Still includes human review at: song selection, image review, final video QC.
