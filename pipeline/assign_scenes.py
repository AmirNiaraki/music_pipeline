"""
assign_scenes.py
Map song sections → scene image paths.

Priority order:
  1. Images whose filename contains the category keyword for this section.
  2. Round-robin over all available images if no category match.

When no real images are present, falls back to generating placeholders.
"""
from pathlib import Path
from pipeline.config import SECTION_SCENE_CATEGORY, IMAGES_DIR
from pipeline.placeholder_scenes import generate_placeholder_scenes


_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def _load_images(image_dir: Path) -> list[Path]:
    return sorted(p for p in image_dir.iterdir() if p.suffix.lower() in _IMAGE_EXTS)


def assign_scenes(
    sections:   list[dict],
    image_dir:  str | Path | None = None,
    use_placeholders: bool = True,
) -> list[Path]:
    """
    Returns a list of image paths, one per section (same length as sections).
    """
    image_dir = Path(image_dir) if image_dir else IMAGES_DIR / "char_001"
    images    = _load_images(image_dir)

    if not images:
        if use_placeholders:
            print("  No scene images found — generating placeholders …")
            images = generate_placeholder_scenes(sections, image_dir)
        else:
            raise FileNotFoundError(
                f"No images in {image_dir} and use_placeholders=False"
            )

    assignments: list[Path] = []

    for idx, sec in enumerate(sections):
        category = SECTION_SCENE_CATEGORY.get(sec["section"], "")

        # Try to find an image whose filename matches the category hint
        match = None
        if category:
            for img in images:
                if category.replace("_", "") in img.stem.replace("_", "").lower():
                    match = img
                    break

        # Fall back to round-robin
        if match is None:
            match = images[idx % len(images)]

        assignments.append(match)

    return assignments
