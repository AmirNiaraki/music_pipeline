"""
Mureka music generation client.

Mureka is the primary cloud music generation API in this pipeline.
Accepts lyrics + genre/style prompt and returns full songs with vocals.

CHARACTER CONSISTENCY — the img2img pattern for music:
    Text-only generation produces a random vocal timbre every time.
    To lock a character's musical persona across songs, pass a reference_audio_url:

        Song 1:  generate(lyrics, style_prompt)               → 3 candidates → pick best
        Song 2+: generate(lyrics, style_prompt,
                          reference_audio_url="…approved.mp3") → same voice + style

    Store the approved reference MP3 URL in the character JSON under
    "sonic_identity.reference_audio" so every future generation is consistent.

API docs:   https://platform.mureka.ai/docs
Endpoint:   https://api.mureka.ai/v1/song/generate
Upload:     https://api.mureka.ai/v1/upload/audio  (for reference audio upload)

Config:
    MUREKA_API_KEY  — required (set in .env)

Pricing (~2025): ~$0.10/song candidate  |  ~$24/month Pro (voice cloning included)
Commercial licence included in all generated tracks.

Reference audio modes:
    reference_audio_url  — passed as "song_reference" in the payload.
                           Controls overall style, timbre, production, and vocal character.
    voice_reference_url  — if Mureka exposes this separately (Premier plan).
                           Controls vocal identity only.
"""
from __future__ import annotations

import os
import time
import urllib.request
from pathlib import Path
from typing import Any

import requests

from pipeline.integrations.base import MusicGenClient

MUREKA_API_BASE = "https://api.mureka.ai"


class MurekaClient(MusicGenClient):
    """
    Mureka API wrapper.

    Basic usage (first song — no reference):
        client = MurekaClient()
        paths  = client.generate(
            genre_prompt="dark outlaw country, E minor, 70 BPM, acoustic guitar, sparse fiddle",
            lyric_prompt="[Verse 1]\\nHe wore a black hat…",
            n_candidates=3,
            output_dir=Path("songs/char_001"),
        )
        # Human picks best → save as reference

    Consistent character (song 2+):
        paths = client.generate(
            genre_prompt="…",
            lyric_prompt="…",
            reference_audio_url="https://…/approved_reference.mp3",
            n_candidates=3,
        )

    Local reference file (auto-uploaded):
        paths = client.generate(
            …,
            reference_audio_path=Path("songs/char_001/approved_reference.mp3"),
        )
    """

    def __init__(
        self,
        api_key:       str | None = None,
        poll_interval: float = 5.0,
        timeout:       float = 300.0,
    ):
        self.api_key       = api_key or os.environ.get("MUREKA_API_KEY", "")
        self.poll_interval = poll_interval
        self.timeout       = timeout

        if not self.api_key:
            raise EnvironmentError(
                "MUREKA_API_KEY is not set.\n"
                "Add it to your .env file:  MUREKA_API_KEY=your_key_here\n"
                "Get a key at: https://platform.mureka.ai"
            )

    # ── Internal helpers ────────────────────────────────────────────────────────

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type":  "application/json",
        }

    def _upload_audio(self, local_path: Path) -> str:
        """
        Upload a local audio file to Mureka and return the hosted URL.
        Used when reference_audio_path is given instead of a URL.
        """
        print(f"  [Mureka] uploading reference audio: {local_path.name} …")
        upload_url = f"{MUREKA_API_BASE}/v1/upload/audio"
        with open(local_path, "rb") as fh:
            resp = requests.post(
                upload_url,
                headers={"Authorization": f"Bearer {self.api_key}"},
                files={"file": (local_path.name, fh, "audio/mpeg")},
                timeout=120,
            )
        resp.raise_for_status()
        data = resp.json()
        hosted = (
            data.get("url") or
            data.get("audio_url") or
            data.get("data", {}).get("url")
        )
        if not hosted:
            raise ValueError(
                f"Mureka upload did not return a URL.\nResponse: {data}"
            )
        print(f"  [Mureka] reference uploaded → {hosted[:60]}…")
        return hosted

    def _submit_job(self, payload: dict[str, Any]) -> str:
        """Submit a generation job and return the task_id."""
        resp = requests.post(
            f"{MUREKA_API_BASE}/v1/song/generate",
            headers=self._headers(),
            json=payload,
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()

        task_id = (
            data.get("task_id") or
            data.get("id") or
            data.get("data", {}).get("task_id")
        )
        if not task_id:
            raise ValueError(
                f"Mureka API did not return a task_id.\nResponse: {data}"
            )
        return str(task_id)

    def _poll_until_done(self, task_id: str) -> dict:
        """Poll until the task status is 'succeeded' or raises on failure."""
        deadline = time.time() + self.timeout
        while time.time() < deadline:
            resp = requests.get(
                f"{MUREKA_API_BASE}/v1/song/query/{task_id}",
                headers=self._headers(),
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()

            status = data.get("status") or data.get("data", {}).get("status", "")

            if status == "succeeded":
                return data

            if status in ("failed", "error", "cancelled"):
                raise RuntimeError(
                    f"Mureka job {task_id} failed with status '{status}'.\n"
                    f"Response: {data}"
                )

            print(f"  [Mureka] {task_id[:12]}… status={status} — "
                  f"polling in {self.poll_interval:.0f}s")
            time.sleep(self.poll_interval)

        raise TimeoutError(
            f"Mureka job {task_id} did not complete within {self.timeout:.0f}s."
        )

    def _download_mp3(self, url: str, dest: Path) -> Path:
        """Download an MP3 from a URL to a local path."""
        dest.parent.mkdir(parents=True, exist_ok=True)
        print(f"  [Mureka] downloading → {dest.name}")
        urllib.request.urlretrieve(url, str(dest))
        return dest

    def create_vocal_clone(self, audio_path: Path, description: str = "") -> str:
        """
        Upload a voice sample and create a reusable Vocal ID.

        Call this once after picking the best candidate from a first-run generation.
        Store the returned ID in the character JSON under sonic_identity.vocal_clone_id.

        Args:
            audio_path:   Local MP3 or M4A file (max 10 MB, ~10s is enough).
            description:  Optional voice characterisation (up to 1024 chars).
                          e.g. "powerhouse raspy baritone, raw and commanding"

        Returns:
            vocal_clone_id string — pass this to generate() for all future songs.
        """
        print(f"  [Mureka] uploading vocal sample for cloning: {audio_path.name} …")
        url = f"{MUREKA_API_BASE}/v1/song/vocal-clone"
        with open(audio_path, "rb") as fh:
            files = {"file": (audio_path.name, fh, "audio/mpeg")}
            data  = {"description": description} if description else {}
            resp  = requests.post(
                url,
                headers={"Authorization": f"Bearer {self.api_key}"},
                files=files,
                data=data,
                timeout=120,
            )
        resp.raise_for_status()
        result = resp.json()
        vocal_clone_id = (
            result.get("vocal_id") or
            result.get("vocal_clone_id") or
            result.get("id") or
            result.get("data", {}).get("vocal_id") or
            result.get("data", {}).get("vocal_clone_id") or
            result.get("data", {}).get("id")
        )
        if not vocal_clone_id:
            raise ValueError(
                f"Mureka vocal-clone did not return an ID.\nResponse: {result}"
            )
        vocal_clone_id = str(vocal_clone_id)
        print(f"  [Mureka] vocal clone created → ID: {vocal_clone_id}")
        print(f"    Store this in characters/<char>.json → sonic_identity.vocal_clone_id")
        return vocal_clone_id

    def _extract_mp3_urls(self, result: dict) -> list[str]:
        """Pull MP3 URLs from the Mureka API response (handles all known shapes)."""
        # mureka-9 / O2 response: choices[].url
        choices = result.get("choices") or result.get("data", {}).get("choices") or []
        if choices:
            return [c["url"] for c in choices if c.get("url")]

        # older response shapes
        if "mp3_url" in result:
            return [result["mp3_url"]]

        for key in ("candidates", "songs"):
            items = result.get(key) or result.get("data", {}).get(key) or []
            if items:
                return [c["mp3_url"] for c in items if c.get("mp3_url")]

        results = result.get("results") or result.get("data", {}).get("results") or []
        if results:
            return [r["url"] for r in results if r.get("url")]

        raise ValueError(
            f"Could not find MP3 URLs in Mureka response.\n"
            f"Keys: {list(result.keys())}"
        )

    # ── MusicGenClient interface ────────────────────────────────────────────────

    def generate(
        self,
        genre_prompt:          str,
        lyric_prompt:          str,
        n_candidates:          int = 3,
        output_dir:            Path | None = None,
        title:                 str | None = None,
        bpm:                   int | None = None,
        duration_seconds:      int | None = None,
        # ── Character voice identity ─────────────────────────────────────────
        vocal_clone_id:        str | None = None,
        # ── Legacy style reference (production style only, not voice) ────────
        reference_audio_url:   str | None = None,
        reference_audio_path:  Path | None = None,
        **kwargs,
    ) -> list[Path]:
        """
        Generate music candidates via Mureka API.

        Args:
            genre_prompt:         Style description.
                                  e.g. "dark outlaw country, E minor, 70 BPM, acoustic guitar,
                                        sparse fiddle, Waylon Jennings production style"
            lyric_prompt:         Full lyrics in bracketed section format.
            n_candidates:         Number of candidate tracks to generate (1–5).
            output_dir:           Destination directory for downloaded MP3s.
            title:                Optional song title (used in output filenames).
            bpm:                  Optional tempo override.
            duration_seconds:     Optional duration cap.

            vocal_clone_id:       Mureka Vocal Clone ID from create_vocal_clone().
                                  Locks voice timbre across all songs for this character.
                                  Set once after approving a first-run candidate.
                                  Stored in character JSON → sonic_identity.vocal_clone_id.
            reference_audio_url:  URL to a reference MP3 for production style guidance
                                  (arrangement, genre). Does NOT lock vocal identity —
                                  use vocal_clone_id for that.
            reference_audio_path: Local reference MP3 — auto-uploaded and used as
                                  reference_audio_url.

        Returns:
            List of Paths to downloaded MP3 files (one per candidate).
        """
        from pipeline.config import BASE_DIR
        if output_dir is None:
            output_dir = BASE_DIR / "songs" / "drafts"
        output_dir.mkdir(parents=True, exist_ok=True)

        # Auto-upload local reference file if given
        if reference_audio_path and not reference_audio_url:
            reference_audio_url = self._upload_audio(reference_audio_path)

        payload: dict[str, Any] = {
            "prompt":      genre_prompt,
            "lyrics":      lyric_prompt,
            "num_outputs": min(n_candidates, 5),
        }
        if title:
            payload["title"] = title
        if bpm:
            payload["bpm"] = bpm
        if duration_seconds:
            payload["duration"] = duration_seconds

        # Style reference (production/arrangement — not voice identity)
        if reference_audio_url:
            payload["song_reference"]  = reference_audio_url
            payload["reference_audio"] = reference_audio_url

        payload.update(kwargs)

        # Vocal clone ID — primary voice identity lock
        if vocal_clone_id:
            payload["vocal_clone_id"] = vocal_clone_id
            print(f"  [Mureka] 🔒 vocal clone locked — voice identity consistent")
            print(f"    vocal_clone_id: {vocal_clone_id}")
        else:
            print(f"  [Mureka] ⚠  no vocal clone — voice will be random this run")
            print(f"    tip: run --create-vocal-clone <best_candidate.mp3> after approving a voice")

        # Style reference (production/arrangement, not voice)
        if reference_audio_url:
            print(f"  [Mureka] style reference: …{reference_audio_url[-50:]}")

        print(f"  [Mureka] submitting {n_candidates} candidate(s) …")
        print(f"    prompt: {genre_prompt[:80]}")

        task_id  = self._submit_job(payload)
        print(f"  [Mureka] task_id: {task_id}")

        result   = self._poll_until_done(task_id)
        mp3_urls = self._extract_mp3_urls(result)

        if not mp3_urls:
            raise RuntimeError(f"Mureka returned no MP3 URLs for task {task_id}")

        stem    = (title or "mureka_output").replace(" ", "_").lower()
        ref_tag = "_ref" if reference_audio_url else ""
        paths: list[Path] = []
        for i, url in enumerate(mp3_urls[:n_candidates]):
            dest = output_dir / f"{stem}{ref_tag}_candidate_{i+1:02d}.mp3"
            self._download_mp3(url, dest)
            paths.append(dest)

        print(f"  [Mureka] ✓ {len(paths)} candidate(s) → {output_dir}")
        return paths
