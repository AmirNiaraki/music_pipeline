# How to Add New Songs

This guide covers adding new songs to an existing character and generating music for them.

---

## The two-file model

Every song exists at two levels:

| File | Purpose | Edited by |
|---|---|---|
| `characters/<char_id>/character.json` → `songs[]` | Song idea: title + one-paragraph brief | Human |
| `characters/<char_id>/songs/song_000X_*.json` | Full song: lyrics + style prompt + Mureka payload | Generated (or human-written) |

The `character.json` is the **source of truth for what songs exist**. The song JSONs are the
**production files** that get sent to Mureka.

---

## Step 1 — Add a song prompt to the character

Open `characters/<char_id>/character.json` and add a new entry to the `songs[]` array:

```json
{
  "name": "Luke Bently",
  "description": "...",
  "style": { "description": "..." },
  "songs": [
    { "title": "The Train Station",   "description_prompt": "..." },
    { "title": "Branded for Life",    "description_prompt": "..." },
    { "title": "The Law Wears My Name", "description_prompt": "..." },

    {
      "title": "Every Fence Line Has a Ghost",
      "description_prompt": "Write a slow dark-country ballad from Luke's perspective about the ranch fences that mark boundaries between his public power and his private crimes. Use imagery of rusted wire, fence posts rotting in frozen ground, and the sense that every property line holds a memory of something buried or broken."
    }
  ]
}
```

**What makes a good description_prompt:**
- One paragraph, specific to this song's story or emotional angle
- References the character's world (don't be generic)
- Names the mood and a few concrete images
- Doesn't prescribe the exact structure — let the lyric writer decide that

---

## Step 2 — Create the song JSON

### Option A: Write it manually

Copy an existing song JSON and edit it. The required fields are:

```json
{
  "song_id": "char_001_luke_bently_song_0004",
  "character_name": "Luke Bently",
  "title": "Every Fence Line Has a Ghost",
  "source_description_prompt": "...paste from character.json...",
  "style_prompt": "...paste character style.description + any song-specific additions...",
  "lyrics": "[Verse 1]\n...\n\n[Chorus]\n...\n\n[Bridge]\n...\n\n[Outro]\n...",
  "mureka": {
    "vocal_id": null,
    "payload_template": {
      "lyrics": "...same as lyrics above...",
      "prompt": "...same as style_prompt...",
      "vocal_id": "<set_character_vocal_id_here>"
    }
  },
  "paths": {
    "candidates_dir": "characters/char_001_luke_bently/songs/song_0004_every_fence_line_has_a_ghost_candidates/",
    "accepted_audio": "characters/char_001_luke_bently/songs/song_0004_every_fence_line_has_a_ghost_accepted.mp3",
    "final_video":    "characters/char_001_luke_bently/songs/song_0004_every_fence_line_has_a_ghost_final.mp4"
  }
}
```

Save it as: `characters/char_001_luke_bently/songs/song_0004_every_fence_line_has_a_ghost.json`

### Option B: Ask Claude to generate it

Paste the character.json and the new song prompt into a Claude conversation and ask:

> "Generate a full song JSON for this song prompt, following the schema of the existing
> song JSONs in this project. Include lyrics and a Mureka payload template."

Then paste the result into the correct file path.

---

## Step 3 — Add the song to manifest.json

Open `manifest.json` and add the new song to the correct character's `songs[]` list:

```json
{
  "character_id": "char_001_luke_bently",
  "name": "Luke Bently",
  "character_file": "characters/char_001_luke_bently/character.json",
  "songs": [
    { "title": "The Train Station",         "file": "characters/char_001_luke_bently/songs/song_0001_the_train_station.json" },
    { "title": "Branded for Life",          "file": "characters/char_001_luke_bently/songs/song_0002_branded_for_life.json" },
    { "title": "The Law Wears My Name",     "file": "characters/char_001_luke_bently/songs/song_0003_the_law_wears_my_name.json" },
    { "title": "Every Fence Line Has a Ghost", "file": "characters/char_001_luke_bently/songs/song_0004_every_fence_line_has_a_ghost.json" }
  ]
}
```

`manifest.json` is what `--all` reads — if a song isn't in the manifest, `--all` skips it.

---

## Step 4 — Generate music

```bash
# Generate just the new song
python3 -m pipeline.generate_music \
  --song characters/char_001_luke_bently/songs/song_0004_every_fence_line_has_a_ghost.json

# Or regenerate all songs for this character (skips nothing — re-generates everything)
python3 -m pipeline.generate_music --char-id char_001_luke_bently
```

If the character already has a `vocal_id` set in `character.json → sonic_identity.vocal_id`,
the pipeline will lock that voice automatically. If not, the voice will be random — see
**Voice locking** below.

---

## Voice locking (do this once per character)

Without a `vocal_id`, each Mureka generation picks a random voice. Songs from the same
character will sound like different people.

**Lock a character's voice:**

1. Generate a first batch (random voices)
2. Listen to the candidates, pick the one that best fits the character
3. Run:
   ```bash
   python3 -m pipeline.generate_music \
     --song characters/char_001_luke_bently/songs/song_0001_the_train_station.json \
     --create-vocal-clone characters/char_001_luke_bently/songs/song_0001_the_train_station_candidates/the_train_station_candidate_01.mp3
   ```
   This uploads the audio to Mureka and returns a `vocal_id`.

4. Add it to `character.json`:
   ```json
   "sonic_identity": {
     "vocal_id": "vc_abc123..."
   }
   ```

5. All future generations for this character use that voice automatically.

**To override for one run:**
```bash
python3 -m pipeline.generate_music \
  --song ... \
  --vocal-clone-id vc_different_id
```

**To ignore the locked voice:**
```bash
python3 -m pipeline.generate_music --song ... --no-reference
```

---

## Lyrics format

Songs use bracketed section markers. Mureka reads this format directly.

```
[Verse 1]
Line one of the verse
Line two of the verse
Line three

[Pre-Chorus]
Short connecting line
Another short line

[Chorus]
The hook — repeats 2–3 times in the song
Second line of the hook
Third line
Fourth line

[Verse 2]
Different words, same melody slot as Verse 1

[Bridge]
Contrasting section — different feel, builds to final chorus

[Final Chorus]
Same as Chorus (or slightly varied)

[Outro]
One or two closing lines
```

**Rules:**
- Section names must be in `[Square Brackets]`
- Blank lines between sections are fine — the parser strips them
- `[Title: ...]` tags are skipped by the parser
- Repeated section names (two `[Chorus]` entries) are handled correctly — cursor-based timing

---

## Style prompt tips

The `style_prompt` in each song JSON = character's `style.description` + song-specific direction.

The `description_prompt` **is** the Mureka prompt — it is sent verbatim to Mureka with no
character style appended. Each song owns its sound completely.

**Voice consistency** (same singer across songs) comes from `vocal_clone_id`, not from
repeating style text. Once the vocal clone is set, the voice locks regardless of how
different the production style is between songs.

**Examples:**
> "Cinematic dark country, modern heavy beats, dark trap rap, southern gothic, fast
> rhythmic vocal delivery, raspy and bold, heavy bassline, swampy guitar licks,
> defiant, no apologies, stadium-ready mix"

> "Sparse Appalachian folk, unaccompanied female voice for the first verse, open-tuning
> fingerpicked guitar, dark fiddle, 60 BPM, no drums, hymn-slow, grieving and fierce"

Write each one as a complete, standalone Mureka prompt.

---

## File naming convention

Everything lives flat in the character's `songs/` directory — no subdirectories.

```
characters/<char_id>/songs/
  song_<NNNN>_<title_slug>.json              ← Song spec + lyrics
  song_<NNNN>_<title_slug>_lyrics.txt        ← Optional plain text lyrics sidecar
  song_<NNNN>_<title_slug>_candidate_01.mp3  ← Mureka output (auto-saved here)
  song_<NNNN>_<title_slug>_candidate_02.mp3  ← Additional candidates if --candidates 2
  song_<NNNN>_<title_slug>_accepted.mp3      ← Human-approved best candidate (rename manually)
  song_<NNNN>_<title_slug>_final.mp4         ← Finished lyric video (pipeline output)
```

Use zero-padded 4-digit numbers: `0001`, `0002`, `0003`, `0004`…

Title slugs: lowercase, spaces → underscores, remove apostrophes and special chars.
- "The Train Station" → `the_train_station`
- "Eli's Fiddle" → `elis_fiddle`
- "Every Fence Line Has a Ghost" → `every_fence_line_has_a_ghost`
