"""
analyze_audio.py
Extract duration and BPM from an audio file.

Strategy:
  1. Use mutagen for fast, reliable duration reading (no GStreamer/libavfilter needed).
  2. BPM detection via librosa — only attempted if librosa can decode the file
     (works for WAV/FLAC; MP3 needs a working audioread backend).
     Falls back gracefully to a default BPM if decoding fails.
"""
from pathlib import Path


def _duration_from_mutagen(path: Path) -> float:
    """Read audio duration using mutagen (reads metadata only, no decode)."""
    suffix = path.suffix.lower()
    if suffix == ".mp3":
        from mutagen.mp3 import MP3
        return float(MP3(str(path)).info.length)
    elif suffix in (".flac",):
        from mutagen.flac import FLAC
        return float(FLAC(str(path)).info.length)
    elif suffix in (".ogg", ".oga"):
        from mutagen.oggvorbis import OggVorbis
        return float(OggVorbis(str(path)).info.length)
    elif suffix in (".wav",):
        from mutagen.wave import WAVE
        return float(WAVE(str(path)).info.length)
    else:
        from mutagen import File as MFile
        audio = MFile(str(path))
        if audio and hasattr(audio.info, "length"):
            return float(audio.info.length)
        raise ValueError(f"Cannot determine duration for {path}")


def _bpm_from_librosa(path: Path) -> float | None:
    """Attempt BPM detection via librosa. Returns None on failure."""
    try:
        import librosa
        import numpy as np
        # librosa.load may fail on MP3 if audioread has no backend
        y, sr = librosa.load(str(path), sr=None, mono=True, duration=60.0)
        tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
        bpm = float(np.mean(tempo)) if hasattr(tempo, "__len__") else float(tempo)
        return bpm
    except Exception as e:
        print(f"  [BPM] librosa failed ({e}), using default 76 BPM")
        return None


def analyze_audio(mp3_path: str | Path) -> dict:
    """
    Returns:
        {
          "duration":    float,       # total seconds
          "bpm":         float,       # detected tempo (or 76 as fallback)
          "beat_times":  list[float], # empty list if librosa unavailable
          "sample_rate": int,         # 44100 as fallback
        }
    """
    path = Path(mp3_path)
    print(f"  Analyzing audio: {path.name}")

    duration = _duration_from_mutagen(path)
    bpm      = _bpm_from_librosa(path) or 76.0

    print(f"    Duration: {duration:.1f}s  BPM: {bpm:.1f}")
    return {
        "duration":    duration,
        "bpm":         bpm,
        "beat_times":  [],
        "sample_rate": 44100,
    }


def estimate_duration(sections: list[dict], default_bpm: float = 76.0) -> float:
    """
    Fallback duration estimate when no audio file is available yet.
    Uses total lyric line count and typical dark-country timing.
    """
    from pipeline.config import SECTION_WEIGHTS, SECTION_GAP, INTRO_PAD, OUTRO_PAD
    total = INTRO_PAD + OUTRO_PAD
    for sec in sections:
        w = SECTION_WEIGHTS.get(sec["section"], SECTION_WEIGHTS["_default"])
        total += len(sec["lines"]) * w + SECTION_GAP
    return total
