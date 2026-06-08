"""
openrouter_images.py — Image generation via OpenRouter (Gemini 2.5 Flash Image).

OpenRouter routes image generation through the standard chat completions endpoint.
Image models return generated images in the `message.images[]` field as base64
data URIs alongside (or instead of) text content.

Model used: google/gemini-2.5-flash-image
  - Generates photorealistic images from text prompts
  - Accessible via OPENROUTER_API_KEY — no FAL_KEY required
  - 1024×1024 and various sizes supported

Fallback: openai/gpt-5-image-mini (if Gemini quota is exceeded)

Usage:
    from pipeline.integrations.openrouter_images import OpenRouterImageClient
    client = OpenRouterImageClient()
    path = client.generate_anchor(
        prompt="Photorealistic portrait of a 65-year-old cowboy patriarch…",
        output_dir=Path("images/anchors/char_001"),
        filename="luke_bently_anchor_001.png",
    )
"""
from __future__ import annotations

import base64
import os
import time
import uuid
from pathlib import Path

import requests

from pipeline.integrations.base import ImageGenClient

OPENROUTER_CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"
APP_NAME            = "music-pipeline"
APP_URL             = "https://github.com/your-org/music-pipeline"

# Models tried in order — first one that returns an image wins.
# Tier 1 (best quality, use this):
#   google/gemini-3-pro-image-preview  — most expensive Gemini image model on OpenRouter
#                                         ($0.000002/token); highest photorealism
# Tier 2 (fallback if Pro quota exceeded):
#   google/gemini-3.1-flash-image-preview — newer flash, good quality
#   google/gemini-2.5-flash-image          — original flash, fast
IMAGE_MODELS = [
    "google/gemini-3-pro-image-preview",       # ← best/most expensive — primary
    "google/gemini-3.1-flash-image-preview",   # fallback 1
    "google/gemini-2.5-flash-image",           # fallback 2
    "openai/gpt-5-image",                      # fallback 3 (OpenAI image gen)
]


class OpenRouterImageClient(ImageGenClient):
    """
    Image generation client using OpenRouter → Gemini 2.5 Flash Image.
    Uses the chat completions endpoint; images are returned as base64 data URIs
    in `message.images[]`.
    """

    def __init__(
        self,
        api_key:     str | None = None,
        model:       str = IMAGE_MODELS[0],
        timeout:     int = 180,
        max_retries: int = 3,
    ):
        self.api_key     = api_key or os.environ.get("OPENROUTER_API_KEY", "")
        self.model       = model
        self.timeout     = timeout
        self.max_retries = max_retries

        if not self.api_key:
            raise EnvironmentError(
                "OPENROUTER_API_KEY is not set. Add it to .env: OPENROUTER_API_KEY=sk-or-..."
            )

    # ── Internal helpers ────────────────────────────────────────────────────────

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type":  "application/json",
            "HTTP-Referer":  APP_URL,
            "X-Title":       APP_NAME,
        }

    def _call_model(self, model: str, prompt: str) -> list[str]:
        """
        Call one model. Returns list of base64 PNG data URIs from message.images[].
        Raises RuntimeError on failure.
        """
        payload = {
            "model":    model,
            "messages": [{"role": "user", "content": prompt}],
        }

        for attempt in range(1, self.max_retries + 1):
            try:
                resp = requests.post(
                    OPENROUTER_CHAT_URL,
                    headers=self._headers(),
                    json=payload,
                    timeout=self.timeout,
                )
                resp.raise_for_status()
                data = resp.json()

                msg = data["choices"][0]["message"]

                # Images are in message.images[] as {"type": "image_url", "image_url": {"url": "data:..."}}
                images = msg.get("images", [])
                urls = [
                    item["image_url"]["url"]
                    for item in images
                    if item.get("type") == "image_url"
                ]

                # Also check if content itself is a data URI (some models do this)
                content = msg.get("content", "")
                if isinstance(content, str) and content.startswith("data:image"):
                    urls.append(content)

                return urls

            except requests.exceptions.HTTPError as e:
                status = e.response.status_code if e.response is not None else 0
                if status in (429, 503) and attempt < self.max_retries:
                    wait = 4.0 * attempt
                    print(f"  [img] {status} — retrying in {wait:.0f}s ({attempt}/{self.max_retries})")
                    time.sleep(wait)
                    continue
                try:
                    body = e.response.json()
                except Exception:
                    body = e.response.text[:300] if e.response else ""
                raise RuntimeError(f"HTTP {status}: {body}") from e

        return []

    def _generate_image(
        self,
        prompt:   str,
        negative: str,
        dest:     Path,
    ) -> Path:
        """
        Generate one image, try each model in order, save as PNG.
        """
        full_prompt = prompt
        if negative:
            full_prompt += f"\n\nIMPORTANT — do NOT include: {negative}"

        dest.parent.mkdir(parents=True, exist_ok=True)

        for model in IMAGE_MODELS:
            print(f"  [img] {model}  →  {dest.name}")
            print(f"  [img] {prompt[:90]}…")
            try:
                urls = self._call_model(model, full_prompt)
                if not urls:
                    print(f"  [img] no image returned by {model} — trying next")
                    continue

                data_uri = urls[0]
                # data:image/png;base64,<base64data>
                if "base64," in data_uri:
                    b64 = data_uri.split("base64,", 1)[1]
                    img_bytes = base64.b64decode(b64)
                    dest.write_bytes(img_bytes)
                    print(f"  [img] ✅  {dest.name}  ({len(img_bytes)//1024} KB)")
                    return dest
                else:
                    # It's a regular URL — download it
                    import urllib.request
                    urllib.request.urlretrieve(data_uri, str(dest))
                    print(f"  [img] ✅  {dest.name}  ({dest.stat().st_size//1024} KB)")
                    return dest

            except Exception as e:
                print(f"  [img] {model} failed: {e}")
                continue

        raise RuntimeError(
            f"All image models failed for prompt: {prompt[:80]}…"
        )

    # ── ImageGenClient interface ────────────────────────────────────────────────

    def generate(
        self,
        prompt:    str,
        negative:  str = "",
        width:     int = 1792,
        height:    int = 1024,
        output_dir: Path | None = None,
        filename:  str | None = None,
        **kwargs,
    ) -> Path:
        from pipeline.config import BASE_DIR
        dest_dir = output_dir or (BASE_DIR / "images" / "generated")
        dest_dir.mkdir(parents=True, exist_ok=True)
        name = filename or f"{uuid.uuid4().hex[:12]}.png"
        dest = dest_dir / name
        return self._generate_image(prompt, negative, dest)

    def generate_anchor(
        self,
        prompt:     str,
        negative:   str = "",
        width:      int = 1024,
        height:     int = 1024,
        output_dir: Path | None = None,
        filename:   str | None = None,
        seed:       int | None = None,
    ) -> Path:
        return self.generate(
            prompt=prompt, negative=negative,
            width=width, height=height,
            output_dir=output_dir, filename=filename,
        )

    def generate_scene(
        self,
        prompt:           str,
        negative:         str = "",
        width:            int = 1792,
        height:           int = 1024,
        reference_images: list[Path] | None = None,
        output_dir:       Path | None = None,
        filename:         str | None = None,
        seed:             int | None = None,
    ) -> Path:
        return self.generate(
            prompt=prompt, negative=negative,
            width=width, height=height,
            output_dir=output_dir, filename=filename,
        )

    def generate_scene_batch(
        self,
        prompts:          list[str],
        negative:         str = "",
        width:            int = 1792,
        height:           int = 1024,
        reference_images: list[Path] | None = None,
        output_dir:       Path | None = None,
        delay_between:    float = 1.5,
    ) -> list[Path]:
        paths: list[Path] = []
        for i, p in enumerate(prompts):
            print(f"  [img] scene {i+1}/{len(prompts)}")
            path = self.generate_scene(
                prompt=p, negative=negative,
                width=width, height=height,
                output_dir=output_dir,
                filename=f"scene_{i:04d}_{uuid.uuid4().hex[:8]}.png",
            )
            paths.append(path)
            if delay_between and i < len(prompts) - 1:
                time.sleep(delay_between)
        return paths
