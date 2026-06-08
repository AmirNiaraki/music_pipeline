"""
Nano Banana image generation via OpenRouter.

Nano Banana is Google's Gemini image generation model family, available on
OpenRouter using the standard OPENROUTER_API_KEY — no separate FAL_KEY needed.

Models (in order of quality / cost):
  google/gemini-2.5-flash-image          — Nano Banana       ($0.30/$2.50 per M tokens)
  google/gemini-3.1-flash-image-preview  — Nano Banana 2     ($0.50/$3.00 per M tokens)
  google/gemini-3-pro-image-preview      — Nano Banana Pro   ($2.00/$12.00 per M tokens)

API shape:
  POST https://openrouter.ai/api/v1/chat/completions
  Body: { model, messages, modalities: ["image","text"], image_config: {aspect_ratio, image_size} }
  Response: choices[0].message.images[0].image_url.url  →  "data:image/png;base64,…"

Usage:
    client = NanaBananaClient()
    path = client.generate_scene(
        prompt="...",
        output_dir=Path("characters/char_001_luke_bently/images/scenes"),
        filename="char_001_luke_bently_song_0005_scene.png",
    )
"""
from __future__ import annotations

import base64
import os
import time
import uuid
from pathlib import Path

import urllib.request
import urllib.error
import json

from pipeline.integrations.base import ImageGenClient

OPENROUTER_BASE = "https://openrouter.ai/api/v1/chat/completions"

# Default model — Nano Banana 2: Pro-level quality at Flash speed
MODEL_DEFAULT = "google/gemini-3.1-flash-image-preview"
MODEL_FAST    = "google/gemini-2.5-flash-image"
MODEL_PRO     = "google/gemini-3-pro-image-preview"


class NanaBananaClient(ImageGenClient):
    """
    Generate images via Nano Banana (Gemini image models) on OpenRouter.

    Only requires OPENROUTER_API_KEY — no separate image-gen API key.
    """

    def __init__(
        self,
        api_key: str | None = None,
        model: str = MODEL_DEFAULT,
    ):
        self.api_key = api_key or os.environ.get("OPENROUTER_API_KEY", "")
        if not self.api_key:
            raise EnvironmentError(
                "OPENROUTER_API_KEY is not set. Add it to your .env file."
            )
        self.model = model

    # ── Internal ────────────────────────────────────────────────────────────────

    def _post(self, payload: dict) -> dict:
        data = json.dumps(payload).encode()
        req = urllib.request.Request(
            OPENROUTER_BASE,
            data=data,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "X-Title": "music-pipeline-scene-gen",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            body = e.read().decode(errors="replace")
            if e.code == 402:
                raise RuntimeError(
                    f"OpenRouter out of credits (402). "
                    f"Top up at https://openrouter.ai/credits — then re-run to resume "
                    f"(already-saved images will be skipped automatically).\n{body[:200]}"
                ) from None
            raise RuntimeError(f"OpenRouter HTTP {e.code}: {body[:300]}") from None

    @staticmethod
    def _encode_image(path: Path) -> str:
        """Return a base64 data URL for a local image file."""
        import mimetypes
        mime = mimetypes.guess_type(str(path))[0] or "image/png"
        b64 = base64.b64encode(path.read_bytes()).decode()
        return f"data:{mime};base64,{b64}"

    def _build_messages(
        self,
        prompt: str,
        negative: str = "",
        reference_images: list[Path] | None = None,
    ) -> list[dict]:
        """Build the messages array, optionally with reference images embedded."""
        full_prompt = prompt
        if negative:
            full_prompt += f"\n\nAvoid: {negative}"

        if not reference_images:
            return [{"role": "user", "content": full_prompt}]

        # Multimodal message: images first, then the text instruction
        content: list[dict] = []
        for img_path in reference_images:
            content.append({
                "type": "image_url",
                "image_url": {"url": self._encode_image(img_path)},
            })
        content.append({"type": "text", "text": full_prompt})
        return [{"role": "user", "content": content}]

    def _save_image(self, data_url: str, dest: Path) -> Path:
        # data_url = "data:image/png;base64,<b64data>"
        if data_url.startswith("data:"):
            header, b64 = data_url.split(",", 1)
            img_bytes = base64.b64decode(b64)
            dest.write_bytes(img_bytes)
        else:
            # Plain URL — download it
            urllib.request.urlretrieve(data_url, str(dest))
        return dest

    def _resolve_output_dir(self, output_dir: Path | None) -> Path:
        from pipeline.config import BASE_DIR
        d = output_dir or (BASE_DIR / "images" / "generated")
        d.mkdir(parents=True, exist_ok=True)
        return d

    # ── ImageGenClient interface ────────────────────────────────────────────────

    def generate(
        self,
        prompt: str,
        negative: str = "",
        width: int = 1920,
        height: int = 1080,
        model: str | None = None,
        aspect_ratio: str = "16:9",
        image_size: str = "1K",
        reference_images: list[Path] | None = None,
        output_dir: Path | None = None,
        filename: str | None = None,
        **kwargs,
    ) -> Path:
        """Generate a single image and save it to disk."""
        messages = self._build_messages(prompt, negative, reference_images)

        payload = {
            "model": model or self.model,
            "messages": messages,
            "modalities": ["image", "text"],
            "image_config": {
                "aspect_ratio": aspect_ratio,
                "image_size": image_size,
            },
        }

        ref_note = f" + {len(reference_images)} ref(s)" if reference_images else ""
        print(f"  [nanobanana] {model or self.model} · {aspect_ratio} · {image_size}{ref_note}")
        print(f"  prompt: {prompt[:100]}…")

        result = self._post(payload)

        # Extract image from response
        try:
            images = result["choices"][0]["message"]["images"]
            img_url = images[0]["image_url"]["url"]
        except (KeyError, IndexError) as e:
            # Some responses embed image inside content parts
            content = result["choices"][0]["message"].get("content", "")
            raise RuntimeError(
                f"Could not extract image from response. Keys: {list(result.keys())}. "
                f"Content snippet: {str(content)[:200]}"
            ) from e

        dest_dir  = self._resolve_output_dir(output_dir)
        name      = filename or f"{uuid.uuid4().hex[:12]}.png"
        dest      = dest_dir / name

        self._save_image(img_url, dest)
        print(f"  → saved: {dest}")
        return dest

    # ── Convenience helpers ─────────────────────────────────────────────────────

    def generate_anchor(
        self,
        prompt: str,
        negative: str = "",
        reference_images: list[Path] | None = None,
        output_dir: Path | None = None,
        filename: str | None = None,
    ) -> Path:
        """Generate a character anchor portrait (1:1, high quality)."""
        return self.generate(
            prompt=prompt,
            negative=negative,
            aspect_ratio="1:1",
            image_size="1K",
            reference_images=reference_images,
            output_dir=output_dir,
            filename=filename,
        )

    def generate_scene(
        self,
        prompt: str,
        negative: str = "",
        width: int = 1920,
        height: int = 1080,
        reference_images: list[Path] | None = None,
        output_dir: Path | None = None,
        filename: str | None = None,
    ) -> Path:
        """Generate a scene image (16:9). Pass reference_images for character consistency."""
        return self.generate(
            prompt=prompt,
            negative=negative,
            width=width,
            height=height,
            aspect_ratio="16:9",
            image_size="1K",
            reference_images=reference_images,
            output_dir=output_dir,
            filename=filename,
        )

    def generate_scene_batch(
        self,
        prompts: list[str],
        negative: str = "",
        width: int = 1920,
        height: int = 1080,
        reference_images: list[Path] | None = None,
        output_dir: Path | None = None,
        delay_between: float = 1.0,
        **kwargs,
    ) -> list[Path]:
        """Generate multiple scene images sequentially."""
        paths: list[Path] = []
        for i, prompt in enumerate(prompts):
            print(f"  [nanobanana] scene {i+1}/{len(prompts)}")
            p = self.generate_scene(
                prompt=prompt,
                negative=negative,
                width=width,
                height=height,
                reference_images=reference_images,
                output_dir=output_dir,
                filename=f"scene_{i:04d}_{uuid.uuid4().hex[:8]}.png",
            )
            paths.append(p)
            if delay_between and i < len(prompts) - 1:
                time.sleep(delay_between)
        return paths
