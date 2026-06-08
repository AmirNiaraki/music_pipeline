"""
placeholder_scenes.py
Generate test scene images when real AI-generated images are not yet available.
Each placeholder is a cinematic gradient in the character's color palette
with a subtle texture and a scene-label watermark for identification.
Replace these files with real images at any time — the pipeline is image-agnostic.
"""
import numpy as np
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

from pipeline.config import VIDEO_WIDTH, VIDEO_HEIGHT, PLACEHOLDER_COLORS


def _gradient_image(
    width: int,
    height: int,
    color_top: tuple[int, int, int],
    color_bot: tuple[int, int, int],
    noise_strength: int = 18,
) -> Image.Image:
    """Create a vertical gradient with subtle film-grain noise overlay."""
    arr = np.zeros((height, width, 3), dtype=np.float32)

    # Vertical gradient
    for y in range(height):
        t = y / (height - 1)
        for c in range(3):
            arr[y, :, c] = color_top[c] * (1 - t) + color_bot[c] * t

    # Add subtle noise for texture
    rng   = np.random.default_rng(42)
    noise = rng.uniform(-noise_strength, noise_strength, arr.shape)
    arr   = np.clip(arr + noise, 0, 255).astype(np.uint8)

    return Image.fromarray(arr, "RGB")


def _add_label(img: Image.Image, label: str) -> Image.Image:
    """Burn a faint scene label in the lower-left corner."""
    draw = ImageDraw.Draw(img)
    w, h = img.size
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 28)
    except OSError:
        font = ImageFont.load_default()

    x, y = 40, h - 60
    # Dark shadow
    draw.text((x + 2, y + 2), label, fill=(0, 0, 0, 180), font=font)
    # Light text
    draw.text((x, y), label, fill=(180, 160, 130), font=font)
    return img


def generate_placeholder_scenes(
    sections: list[dict],
    output_dir: str | Path,
    width:  int = VIDEO_WIDTH,
    height: int = VIDEO_HEIGHT,
    overwrite: bool = False,
) -> list[Path]:
    """
    Generate one placeholder PNG per section in output_dir.
    Returns list of generated paths.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    paths = []
    n_colors = len(PLACEHOLDER_COLORS)

    for idx, sec in enumerate(sections):
        slug      = sec["section"].lower().replace(" ", "_").replace("-", "_")
        out_path  = output_dir / f"placeholder_{idx:02d}_{slug}.png"

        if out_path.exists() and not overwrite:
            print(f"  [placeholder] exists → {out_path.name}")
            paths.append(out_path)
            continue

        # Pick two adjacent palette colors for gradient
        c_top = PLACEHOLDER_COLORS[idx % n_colors]
        c_bot = PLACEHOLDER_COLORS[(idx + 2) % n_colors]

        img = _gradient_image(width, height, c_top, c_bot)
        img = _add_label(img, f"[PLACEHOLDER] {sec['section']}")
        img.save(str(out_path), "PNG")
        print(f"  [placeholder] generated → {out_path.name}")
        paths.append(out_path)

    return paths
