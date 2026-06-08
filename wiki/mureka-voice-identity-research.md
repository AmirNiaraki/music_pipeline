# Mureka API — Voice Identity & Character Consistency Research
**Date:** 2026-05-31

---

## Summary

Mureka has a **dedicated voice cloning system** that is the correct mechanism for
maintaining character vocal identity across songs. The current `mureka.py` client
uses `song_reference` / `reference_audio` payload fields — these control *production
style*, not vocal identity. The right path is the **Vocal Clone workflow**.

---

## Two Distinct Mechanisms (don't confuse them)

| Mechanism | What it locks | How it works |
|---|---|---|
| **Vocal Clone** (`/v1/song/vocal-clone`) | Voice timbre, singing style | Upload 10s sample → get Vocal ID → pass to generate |
| **Song Reference** (`ref_id` / `song_reference`) | Production style, genre, arrangement | Pass a reference track ID/URL to steer overall sound |

For character consistency in a multi-song pipeline, **Vocal Clone** is the right tool.

---

## Vocal Clone Workflow (Official API — platform.mureka.ai)

### Step 1 — Create a Vocal Clone
```
POST https://api.mureka.ai/v1/song/vocal-clone
Authorization: Bearer $MUREKA_API_KEY
Content-Type: multipart/form-data

file: <audio file, MP3 or M4A, max 10 MB>
description: "deep gravelly outlaw country male tenor, sparse and dry" (optional, max 1024 chars)
```

**Response:** JSON object — the created vocal clone resource (contains a reusable Vocal ID).

- Only 10 seconds of audio needed to clone a voice
- Private: uploaded files are not visible to other users
- Returns a Vocal ID that is referenced in all future generation calls

### Step 2 — Generate songs using that Vocal ID
```
POST https://api.mureka.ai/v1/song/generate
Authorization: Bearer $MUREKA_API_KEY
Content-Type: application/json

{
  "lyrics": "[Verse]\nHe wore a black hat...",
  "model": "auto",
  "prompt": "dark outlaw country, E minor, 70 BPM, acoustic guitar",
  "vocal_clone_id": "<id from step 1>"   ← exact param name unconfirmed from official docs
}
```

> **Note:** The official quickstart only shows `lyrics`, `model`, `prompt` in its example.
> The exact parameter name for referencing a vocal clone in `/v1/song/generate` is **not
> explicitly documented** in the public quickstart. It needs to be verified against the
> actual API response from the vocal-clone endpoint once a key is in hand.

---

## Third-Party Wrapper API (useapi.net — wraps Mureka's web app, not the dev API)

The useapi.net wrapper exposes more explicit parameter names and may reflect the
internal API structure:

### Upload vocal sample
```
POST https://api.useapi.net/v1/mureka/files/vocal/
Content-Type: audio/mpeg   (raw binary MP3)
?title=luke_bently_voice
?account=<account_id>
```
Returns: `{ "id": 47235584950273, "title": "...", "url": "...", "duration_milliseconds": ... }`

### Reference in song creation
```
POST https://api.useapi.net/v1/mureka/music/create-advanced/

{
  "lyrics": "...",
  "vocal_id": 47235584950273,   ← the id from upload
  "model": "V9",
  "title": "The Train Station"
}
```

### Mutual exclusivity constraint
`desc`, `ref_id`, `vocal_id`, and `motif_id` are **mutually exclusive** in the
useapi.net wrapper — you can only use one per request.

---

## Available Vocal Library

Before cloning, Mureka has a library of pre-built vocals:
```
GET https://api.mureka.ai/v1/music/vocals          (or useapi.net equivalent)
?mine=true    → returns only user-uploaded vocals
?mine=false   → full library including community vocals
```
These can be browsed to find a close match before committing to a custom clone.

---

## What the Current `mureka.py` Gets Wrong

The current client sends:
```python
payload["song_reference"] = reference_audio_url
payload["reference_audio"] = reference_audio_url
```

These are **style/production references**, not voice identity locks. A style reference
steers the arrangement and genre, but the vocal timbre will still vary between runs.

**Fix needed:** Implement the two-step vocal-clone flow:
1. `POST /v1/song/vocal-clone` with character's voice sample → store Vocal ID in char JSON
2. Pass Vocal ID to `POST /v1/song/generate` on every subsequent song

---

## Where to store the Vocal ID in the pipeline

Character JSON (`characters/char_001_luke_bently.json`):
```json
"sonic_identity": {
  "vocal_clone_id": "vc_xxxx",          ← returned by /v1/song/vocal-clone
  "vocal_clone_description": "deep gravelly outlaw country male tenor",
  "reference_audio": null               ← can remove once vocal clone is set
}
```

---

## Recommended Pipeline Changes

1. **Add** `pipeline/integrations/mureka.py` → `create_vocal_clone(audio_path, description)` method
2. **Add** `pipeline/generate_music.py` → `--clone-voice` flag to run the clone step separately
3. **Update** `generate()` to use `vocal_clone_id` from character JSON instead of `song_reference`
4. **Verify** exact parameter name for vocal ID in `/v1/song/generate` after getting API key

---

## Sources
- [Mureka API Platform — Generate Song](https://platform.mureka.ai/docs/api/operations/post-v1-song-generate.html)
- [Mureka API Platform — Vocal Cloning](https://platform.mureka.ai/docs/api/operations/post-v1-song-vocal-clone.html)
- [Mureka API Platform — Quickstart](https://platform.mureka.ai/docs/en/quickstart.html)
- [Mureka O1 Announcement](https://platform.mureka.ai/docs/en/ai-music-o1-moment.html)
- [useapi.net — Mureka API v1 (third-party wrapper)](https://useapi.net/docs/api-mureka-v1)
- [useapi.net — POST music/create-advanced](https://useapi.net/docs/api-mureka-v1/post-mureka-music-create-advanced)
- [useapi.net — POST files/vocal](https://useapi.net/docs/api-mureka-v1/post-mureka-files-vocal)
- [useapi.net — GET music/vocals](https://useapi.net/docs/api-mureka-v1/get-mureka-music-vocals)
- [Eachlabs — Mureka Generate Song](https://www.eachlabs.ai/mureka/mureka/mureka-generate-song)
