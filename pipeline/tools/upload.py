"""
pipeline/tools/upload.py — Upload a file and return a validated direct-download link.

Uses uguu.se (free, no account, direct .mp3/.mp4 URLs, 48h retention).
Validation: compares remote Content-Length against local file size byte-for-byte.
A link is only returned if sizes match — dead/empty URLs are rejected.

Usage (CLI):
    python -m pipeline.tools.upload videos/output.mp4
    python -m pipeline.tools.upload "Courthouse Crown.mp3"

Usage (Python):
    from pipeline.tools.upload import upload_file
    url = upload_file(Path("videos/output.mp4"))
    print(url)  # https://d.uguu.se/XXXXXXXX.mp4
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import requests

UGUU_UPLOAD  = "https://uguu.se/upload"
MAX_FILE_MB  = 100   # uguu.se free limit
# Note: API returns URLs on the o.uguu.se subdomain (CDN) — this is the working domain.
# Older d.uguu.se subdomain appears to redirect differently and may 404 depending on region.


def _validate_remote_size(url: str, expected_bytes: int, retries: int = 3) -> bool:
    """
    HEAD the URL and confirm Content-Length matches expected_bytes exactly.
    This is the only reliable check — HTTP 200 alone proves nothing.
    """
    for attempt in range(retries):
        try:
            r = requests.head(url, timeout=15, allow_redirects=True)
            remote = int(r.headers.get("content-length", -1))
            if remote == expected_bytes:
                return True
            # Got a response but wrong size — no point retrying
            print(f"  [upload] size mismatch: local={expected_bytes} remote={remote}")
            return False
        except (requests.RequestException, ValueError):
            if attempt < retries - 1:
                time.sleep(2)
    return False


def upload_file(path: Path | str) -> str:
    """
    Upload *path* to uguu.se and return a validated direct-download URL.

    Raises:
        FileNotFoundError: if path does not exist
        ValueError:        if file exceeds MAX_FILE_MB
        RuntimeError:      if upload fails or remote size doesn't match local size
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    local_bytes = path.stat().st_size
    size_mb     = local_bytes / 1_048_576

    if size_mb > MAX_FILE_MB:
        raise ValueError(
            f"File too large for uguu.se: {size_mb:.1f} MB  (limit: {MAX_FILE_MB} MB)\n"
            f"Tip: for videos, upload to YouTube unlisted or Google Drive instead."
        )

    print(f"  [upload] {path.name}  ({size_mb:.1f} MB) → uguu.se …")

    with open(path, "rb") as fh:
        resp = requests.post(
            UGUU_UPLOAD,
            files={"files[]": (path.name, fh)},
            timeout=300,
        )
    resp.raise_for_status()

    data = resp.json()
    if not data.get("success"):
        raise RuntimeError(f"uguu.se upload failed: {data}")

    files = data.get("files", [])
    if not files:
        raise RuntimeError(f"uguu.se returned no files: {data}")

    url            = files[0]["url"]
    reported_bytes = files[0].get("size", -1)

    # Sanity check: API-reported size must match local size
    if reported_bytes != local_bytes:
        raise RuntimeError(
            f"Upload size mismatch: local={local_bytes} API reported={reported_bytes}"
        )

    # Hard validation: fetch remote Content-Length
    print(f"  [upload] validating remote file size …")
    if not _validate_remote_size(url, local_bytes):
        raise RuntimeError(
            f"Remote file failed size validation.\n"
            f"Expected {local_bytes} bytes at {url}"
        )

    print(f"  [upload] ✅ {url}  ({size_mb:.1f} MB, {local_bytes} bytes confirmed)")
    return url


# ── CLI ─────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import os
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

    if len(sys.argv) < 2:
        print("Usage: python -m pipeline.tools.upload <file_path>")
        sys.exit(1)

    from pipeline.config import BASE_DIR
    target = Path(sys.argv[1])
    if not target.is_absolute():
        # Try relative to cwd first, then BASE_DIR
        if not target.exists():
            target = BASE_DIR / sys.argv[1]

    try:
        url = upload_file(target)
        print(f"\n  ✅ Direct download link (48h):\n  {url}\n")
    except (FileNotFoundError, ValueError, RuntimeError) as e:
        print(f"\n  ❌ {e}")
        sys.exit(1)
