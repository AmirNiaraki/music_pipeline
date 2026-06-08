"""
fal.ai image generation client — Flux 2 Pro (anchor portraits & scene images).

fal.ai hosts Flux 2 Pro with official API access and multi-reference image
support (for character consistency across 100 scene images).

Models used:
  • fal-ai/flux-pro/v1.1-ultra  — anchor portraits (highest quality, 4MP)
  • fal-ai/flux-pro/v1.1        — scene images at scale (~$0.06/image)
  • fal-ai/flux-pro/v1/redux    — with reference images for character consistency

Config:
    FAL_KEY  — required (set in .env or environment)
    Also accepts FALAI_KEY or FAL_API_KEY as alternatives.

Install:
    pip install fal-client>=0.4

Pricing (as of 2025):
    flux-pro/v1.1-ultra: ~$0.06/image
    flux-pro/v1.1:       ~$0.04/image

Character consistency strategy:
    For the first 2–5 "anchor" images, use flux-pro/v1.1-ultra with a
    detailed character description.  For the 100+ scene images, pass
    1–3 anchor images as reference_images — Flux Redux holds the character
    consistent across all scenes.
"""
from __future__ import annotations

import os
import time
import urllib.request
import uuid
from pathlib import Path

from pipeline.integrations.base import ImageGenClient

# ── Model identifiers ──────────────────────────────────────────────────────────
MODEL_ANCHOR = "fal-ai/flux-pro/v1.1-ultra"   # best quality for portraits
MODEL_SCENE  = "fal-ai/flux-pro/v1.1"          # fast+good for scenes at scale
MODEL_REDUX  = "fal-ai/flux-pro/v1/redux"       # reference-based generation

# ── Default generation params ──────────────────────────────────────────────────
DEFAULT_STEPS        = 28
DEFAULT_GUIDANCE     = 3.5
DEFAULT_SAFETY_CHECK = False   # fictional characters — no real people


def _get_fal():
    """Lazy-import fal_client so the module loads even if not installed."""
    try:
        import fal_client
        return fal_client
    except ImportError as e:
        raise ImportError(
            "fal-client package not installed. Run: pip install fal-client>=0.4"
        ) from e


class FalClient(ImageGenClient):
    """
    fal.ai image generation client using Flux 2 Pro.

    Usage:
        client = FalClient()

        # Anchor portrait
        path = client.generate_anchor(
            prompt="...",
            output_dir=Path("images/anchors/char_001"),
        )

        # Scene image with character reference
        path = client.generate_scene(
            prompt="Luke Bently standing at a misty train platform…",
            reference_images=[anchor_path],
            output_dir=Path("images/scenes/char_001"),
        )

        # Batch scene generation
        paths = client.generate_scene_batch(
            prompts=[...],
            reference_images=[anchor1, anchor2],
            output_dir=Path("images/scenes/char_001"),
        )
    """

    def __init__(
        self,
        api_key: str | None = None,
        output_dir: Path | None = None,
    ):
        # fal.ai accepts FAL_KEY, FALAI_KEY, or FAL_API_KEY
        self.api_key = (
            api_key
            or os.environ.get("FAL_KEY")
            or os.environ.get("FALAI_KEY")
            or os.environ.get("FAL_API_KEY")
            or ""
        )
        if not self.api_key:
            raise EnvironmentError(
                "FAL_KEY is not set. "
                "Add it to your .env file or export it as FAL_KEY in the shell."
            )

        # Set env var for fal-client SDK auto-pickup
        os.environ["FAL_KEY"] = self.api_key

        self._default_output_dir = output_dir

    # ── Internal helpers ────────────────────────────────────────────────────────

    def _resolve_output_dir(self, output_dir: Path | None) -> Path:
        from pipeline.config import BASE_DIR
        d = output_dir or self._default_output_dir or (BASE_DIR / "images" / "generated")
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _download(self, url: str, dest: Path) -> Path:
        print(f"  [fal.ai] downloading → {dest.name}")
        urllib.request.urlretrieve(url, str(dest))
        return dest

    def _run_sync(self, model: str, arguments: dict) -> dict:
        """Run a fal.ai model synchronously (blocks until done)."""
        fal = _get_fal()
        print(f"  [fal.ai] running {model} …")
        result = fal.run(model, arguments=arguments)
        return result

    def _upload_references(self, image_paths: list[Path]) -> list[str]:
        """Upload local reference images to fal.ai storage and return URLs."""
        fal   = _get_fal()
        urls  = []
        for p in image_paths:
            print(f"  [fal.ai] uploading reference: {p.name}")
            url = fal.upload(str(p), content_type="image/png")
            urls.append(url)
        return urls

    # ── ImageGenClient interface ────────────────────────────────────────────────

    def generate(
        self,
        prompt: str,
        negative: str = "",
        width: int = 1920,
        height: int = 1080,
        model: str = MODEL_SCENE,
        steps: int = DEFAULT_STEPS,
        guidance: float = DEFAULT_GUIDANCE,
        seed: int | None = None,
        output_dir: Path | None = None,
        filename: str | None = None,
        **kwargs,
    ) -> Path:
        """Generate a single image with Flux Pro."""
        arguments: dict = {
            "prompt":            prompt,
            "num_images":        1,
            "image_size":        {"width": width, "height": height},
            "num_inference_steps": steps,
            "guidance_scale":    guidance,
            "enable_safety_checker": DEFAULT_SAFETY_CHECK,
        }
        if negative:
            arguments["negative_prompt"] = negative
        if seed is not None:
            arguments["seed"] = seed
        arguments.update(kwargs)

        result     = self._run_sync(model, arguments)
        image_url  = result["images"][0]["url"]

        dest_dir   = self._resolve_output_dir(output_dir)
        name       = filename or f"{uuid.uuid4().hex[:12]}.png"
        dest       = dest_dir / name

        return self._download(image_url, dest)

    # ── Domain-specific helpers ─────────────────────────────────────────────────

    def generate_anchor(
        self,
        prompt: str,
        negative: str = "",
        width: int = 1024,
        height: int = 1024,
        output_dir: Path | None = None,
        filename: str | None = None,
        seed: int | None = None,
    ) -> Path:
        """
        Generate a high-quality anchor portrait using flux-pro/v1.1-ultra.
        Ultra gives 4MP output, best for the 2–5 reference images per character.
        """
        return self.generate(
            prompt=prompt,
            negative=negative,
            width=width,
            height=height,
            model=MODEL_ANCHOR,
            steps=DEFAULT_STEPS,
            guidance=DEFAULT_GUIDANCE,
            seed=seed,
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
        seed: int | None = None,
    ) -> Path:
        """
        Generate a scene image, optionally with character reference images.

        When reference_images are provided, uses flux-pro/v1/redux for
        character-consistent generation (same person across all scenes).
        Otherwise falls back to flux-pro/v1.1 with the text prompt alone.
        """
        if reference_images:
            ref_urls = self._upload_references(reference_images)
            arguments: dict = {
                "prompt":             prompt,
                "image_url":          ref_urls[0],    # Redux takes the primary ref
                "image_size":         {"width": width, "height": height},
                "num_inference_steps": DEFAULT_STEPS,
                "guidance_scale":     DEFAULT_GUIDANCE,
                "enable_safety_checker": DEFAULT_SAFETY_CHECK,
            }
            if seed is not None:
                arguments["seed"] = seed
            result    = self._run_sync(MODEL_REDUX, arguments)
            image_url = result["images"][0]["url"]

            dest_dir  = self._resolve_output_dir(output_dir)
            name      = filename or f"{uuid.uuid4().hex[:12]}.png"
            dest      = dest_dir / name
            return self._download(image_url, dest)

        return self.generate(
            prompt=prompt,
            negative=negative,
            width=width,
            height=height,
            model=MODEL_SCENE,
            seed=seed,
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
        delay_between: float = 0.5,
    ) -> list[Path]:
        """
        Generate multiple scene images sequentially.

        Args:
            prompts:          List of text prompts (one per scene image)
            negative:         Negative prompt applied to all
            width/height:     Output resolution
            reference_images: Character anchor images for consistency
            output_dir:       Where to save generated images
            delay_between:    Seconds to wait between requests (rate limiting)

        Returns:
            List of Paths in the same order as prompts.
        """
        paths: list[Path] = []
        for i, prompt in enumerate(prompts):
            print(f"  [fal.ai] scene {i+1}/{len(prompts)}: {prompt[:60]}…")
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
