"""
build_video.py
FFmpeg-based lyric video assembly pipeline.

Two-pass approach:
  Pass 1 — For each scene image, generate a short clip with:
              • Scale + crop to fill target resolution
              • Ken Burns (zoompan) — alternating zoom-in / zoom-out
              • Cinematic color grade (warm shadows, slight desaturation)
  Pass 2 — Concat all clips via xfade crossfade, then in the same
            ffmpeg command apply:
              • Film grain (noise)
              • Vignette
              • Waveform overlay from audio
              • Burned-in ASS subtitles
              • Audio track (copy from mp3)

Run inside the Docker container where ffmpeg and GPU are available.
"""
import subprocess
import shutil
import json
import math
from pathlib import Path
from typing import Sequence


def _get_ffmpeg() -> str:
    """
    Return path to a working ffmpeg binary.
    Prefers the static binary bundled with imageio-ffmpeg (guaranteed to work),
    falls back to system ffmpeg.
    """
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return shutil.which("ffmpeg") or "ffmpeg"


FFMPEG = _get_ffmpeg()


from pipeline.config import (
    VIDEO_WIDTH, VIDEO_HEIGHT, VIDEO_FPS,
    VIDEO_CRF, VIDEO_PRESET, AUDIO_BITRATE,
    TRANSITION_DURATION, TRANSITION_TYPE,
    ZOOM_SPEED, ZOOM_MAX, ZOOM_MIN,
    MOTION_STYLE, PAN_PHASE_SECONDS, ZOOM_HOLD, ZOOM_PAN_START,
    SINGLE_IMAGE_PAN_SECONDS,
    FILM_GRAIN_STRENGTH,
    VIGNETTE_ANGLE, VIGNETTE_STRENGTH,
    WAVEFORM_HEIGHT, WAVEFORM_COLOR,
    LETTERBOX, LETTERBOX_BAR_H,
    SECTION_GRADE_MAP, DIPTOBLACK_SECTIONS,
    TEMP_DIR,
)


# ── Helpers ────────────────────────────────────────────────────────────────────

def _run(cmd: list[str], label: str = "", output_file: Path | None = None) -> None:
    """
    Run a subprocess, raise if it fails.
    Checks both exit code AND output file size (static ffmpeg sometimes exits 0 on error).
    """
    if label:
        print(f"  [{label}] running …")
    result = subprocess.run(cmd, capture_output=True, text=True)

    # Detect real errors: non-zero exit OR output file missing/empty
    failed = result.returncode != 0
    if not failed and output_file is not None:
        if not output_file.exists() or output_file.stat().st_size < 1024:
            failed = True

    if failed:
        # Print last 1200 chars of stderr for diagnosis
        stderr_tail = result.stderr[-1200:] if result.stderr else "(no stderr)"
        print(f"\n{'─'*60}")
        print(f"  FFMPEG ERROR ({label})  exit={result.returncode}")
        print(f"  CMD: {' '.join(cmd[:6])} …")
        print(f"  STDERR (tail):\n{stderr_tail}")
        print(f"{'─'*60}\n")
        raise RuntimeError(f"ffmpeg failed ({label}): exit {result.returncode}")


def _ken_burns_filter(frame_index: int, n_frames: int, clip_duration: float) -> str:
    """
    Return a zoompan filter string for one scene clip.

    MOTION_STYLE == "pan_then_hold"  (VIDEO-01 fix):
        Phase 1 (~PAN_PHASE_SECONDS): dramatic establishing pan or pull-back
        Phase 2 (remainder):          hold at ZOOM_HOLD — scene is steady while
                                      lyrics read on screen
    MOTION_STYLE == "classic":
        Continuous alternating zoom-in / zoom-out (original behaviour)
    """
    W, H  = VIDEO_WIDTH, VIDEO_HEIGHT
    fps   = VIDEO_FPS
    speed = ZOOM_SPEED
    z_max = ZOOM_MAX
    z_min = ZOOM_MIN

    if MOTION_STYLE == "pan_then_hold":
        pan_frames  = int(PAN_PHASE_SECONDS * fps)   # frames in Phase 1
        hold_zoom   = ZOOM_HOLD                       # zoom during Phase 2
        start_zoom  = ZOOM_PAN_START                  # pull-back shots start here

        variant = frame_index % 6   # 6 motion patterns

        if variant == 0:
            # Pull-back: zoom from 1.25 → 1.04 over pan_frames, then hold
            # if(lte(on, pan_frames), max(start-speed_pb*(on-1), hold), hold)
            speed_pb = (start_zoom - hold_zoom) / max(pan_frames, 1)
            z_expr = (
                f"if(lte(on,{pan_frames}),"
                f"max({start_zoom:.3f}-{speed_pb:.5f}*(on-1),{hold_zoom}),"
                f"{hold_zoom})"
            )
            x_expr = "iw/2-(iw/zoom/2)"
            y_expr = "ih/2-(ih/zoom/2)"

        elif variant == 1:
            # Pan right in Phase 1, hold center in Phase 2
            z_expr = f"if(lte(on,{pan_frames}),{start_zoom:.3f},{hold_zoom})"
            x_expr = (
                f"if(lte(on,{pan_frames}),"
                f"iw/2-(iw/zoom/2)+iw*0.08*(on/{pan_frames}),"
                f"iw/2-(iw/zoom/2))"
            )
            y_expr = "ih/2-(ih/zoom/2)"

        elif variant == 2:
            # Pan left in Phase 1, hold center in Phase 2
            z_expr = f"if(lte(on,{pan_frames}),{start_zoom:.3f},{hold_zoom})"
            x_expr = (
                f"if(lte(on,{pan_frames}),"
                f"iw/2-(iw/zoom/2)-iw*0.08*(on/{pan_frames}),"
                f"iw/2-(iw/zoom/2))"
            )
            y_expr = "ih/2-(ih/zoom/2)"

        elif variant == 3:
            # Pan down in Phase 1, hold center in Phase 2
            z_expr = f"if(lte(on,{pan_frames}),{start_zoom:.3f},{hold_zoom})"
            x_expr = "iw/2-(iw/zoom/2)"
            y_expr = (
                f"if(lte(on,{pan_frames}),"
                f"ih/2-(ih/zoom/2)+ih*0.06*(on/{pan_frames}),"
                f"ih/2-(ih/zoom/2))"
            )

        elif variant == 4:
            # Pan up in Phase 1, hold center in Phase 2
            z_expr = f"if(lte(on,{pan_frames}),{start_zoom:.3f},{hold_zoom})"
            x_expr = "iw/2-(iw/zoom/2)"
            y_expr = (
                f"if(lte(on,{pan_frames}),"
                f"ih/2-(ih/zoom/2)-ih*0.06*(on/{pan_frames}),"
                f"ih/2-(ih/zoom/2))"
            )

        else:
            # Pull-back with diagonal pan (dramatic establishing)
            speed_pb = (start_zoom - hold_zoom) / max(pan_frames, 1)
            z_expr = (
                f"if(lte(on,{pan_frames}),"
                f"max({start_zoom:.3f}-{speed_pb:.5f}*(on-1),{hold_zoom}),"
                f"{hold_zoom})"
            )
            x_expr = (
                f"if(lte(on,{pan_frames}),"
                f"iw/2-(iw/zoom/2)+iw*0.05*(on/{pan_frames}),"
                f"iw/2-(iw/zoom/2))"
            )
            y_expr = (
                f"if(lte(on,{pan_frames}),"
                f"ih/2-(ih/zoom/2)-ih*0.04*(on/{pan_frames}),"
                f"ih/2-(ih/zoom/2))"
            )

    else:
        # ── "classic" mode: original continuous zoom ────────────────────────
        if frame_index % 4 == 0:
            z_expr = f"min(zoom+{speed},{z_max})"
            x_expr = "iw/2-(iw/zoom/2)"
            y_expr = "ih/2-(ih/zoom/2)"
        elif frame_index % 4 == 1:
            z_expr = f"if(lte(zoom,{z_min}),{z_max},max(zoom-{speed},{z_min}))"
            x_expr = "iw/2-(iw/zoom/2)"
            y_expr = "ih/2-(ih/zoom/2)"
        elif frame_index % 4 == 2:
            z_expr = f"min(zoom+{speed*0.8},{z_max})"
            x_expr = f"iw/2-(iw/zoom/2)+iw*0.06*(on/{n_frames})"
            y_expr = "ih/2-(ih/zoom/2)"
        else:
            z_expr = f"min(zoom+{speed*0.8},{z_max})"
            x_expr = f"iw/2-(iw/zoom/2)-iw*0.06*(on/{n_frames})"
            y_expr = "ih/2-(ih/zoom/2)"

    return (
        f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}'"
        f":d={n_frames}:s={W}x{H}:fps={fps}"
    )


def _color_grade_filter(preset: str = "golden_hour") -> str:
    """
    Cinematic color grade — three presets.

    colorbalance option names (ffmpeg 7+):
      rs/gs/bs = red/green/blue shadows
      rm/gm/bm = red/green/blue midtones
      rh/gh/bh = red/green/blue highlights

    golden_hour — warm amber, dusty, slightly underexposed (verse default)
    blowout     — lifted mids, punchy contrast, saturated (chorus / climax)
    noir        — cool, dark, crushed blacks, desaturated (bridge / brooding)
    """
    if preset == "blowout":
        return (
            "eq=brightness=0.03:contrast=1.12:saturation=1.10,"
            "colorbalance=rs=0.03:rm=0.02:rh=0.02:bs=-0.02:bm=-0.01"
        )
    elif preset == "noir":
        return (
            "eq=brightness=-0.06:contrast=1.18:saturation=0.62,"
            "colorbalance=rs=-0.02:rm=-0.01:bs=0.03:bm=0.02"
        )
    else:  # golden_hour (default)
        return (
            "eq=brightness=-0.02:contrast=1.06:saturation=0.82,"
            "colorbalance=rs=0.025:rm=0.012:bs=-0.025:bm=-0.012"
        )


# ── Pass 1: Generate individual scene clips ────────────────────────────────────

def generate_clip(
    image_path:   Path,
    duration:     float,
    clip_index:   int,
    output_path:  Path,
    grade_preset: str = "golden_hour",
    fade_out:     bool = False,   # dip-to-black on the outgoing clip
) -> Path:
    """
    Generate a single Ken-Burns clip from a still image.

    grade_preset  — one of "golden_hour", "blowout", "noir" (from SECTION_GRADE_MAP)
    fade_out      — if True, fade the last 0.5s to black (for Bridge/Outro transitions)
    """
    W, H   = VIDEO_WIDTH, VIDEO_HEIGHT
    fps    = VIDEO_FPS
    frames = math.ceil(duration * fps) + 2   # slight buffer

    scale_crop = (
        f"scale={W}:{H}:force_original_aspect_ratio=increase,"
        f"crop={W}:{H},"
        f"setsar=1"
    )
    ken_burns   = _ken_burns_filter(clip_index, frames, duration)
    color_grade = _color_grade_filter(grade_preset)

    vf_parts = [scale_crop, ken_burns, color_grade]

    if fade_out:
        fade_start = max(0.0, duration - 0.5)
        vf_parts.append(
            f"fade=t=out:st={fade_start:.3f}:d=0.5"
        )

    vf = ",".join(vf_parts)

    cmd = [
        FFMPEG, "-y",
        "-loop", "1",
        "-i", str(image_path),
        "-t", str(duration),
        "-vf", vf,
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "20",           # VIDEO-04: intermediate quality (was 15, ~40% smaller)
        "-pix_fmt", "yuv420p",
        "-an",                  # no audio in clip
        str(output_path),
    ]

    _run(cmd, label=f"clip {clip_index:02d}", output_file=output_path)
    return output_path


# ── Pass 2: Concat + effects + subtitles + audio ──────────────────────────────

def _build_xfade_chain(n_clips: int, clip_durations: list[float]) -> tuple[str, str]:
    """
    Build the xfade filter chain for N clips.
    Returns (filter_string, final_label).
    """
    D = TRANSITION_DURATION
    T = TRANSITION_TYPE

    if n_clips == 1:
        return "[0:v]null[vfinal]", "vfinal"

    parts      = []
    prev_label = "[0:v]"
    offset     = 0.0

    for i in range(1, n_clips):
        offset += clip_durations[i - 1] - D
        cur_in    = f"[{i}:v]"
        out_label = f"[vx{i}]" if i < n_clips - 1 else "[vxfinal]"

        parts.append(
            f"{prev_label}{cur_in}xfade="
            f"transition={T}:duration={D}:offset={offset:.4f}"
            f"{out_label}"
        )
        prev_label = out_label

    return ";".join(parts), "vxfinal"


def assemble_final(
    clip_paths:     Sequence[Path],
    clip_durations: Sequence[float],
    audio_path:     Path,
    ass_path:       Path,
    output_path:    Path,
) -> Path:
    """
    Concat clips via xfade, then apply effects, subtitles, and audio.
    """
    n          = len(clip_paths)
    audio_idx  = n       # audio is the Nth input (0-indexed)
    W, H       = VIDEO_WIDTH, VIDEO_HEIGHT
    grain      = FILM_GRAIN_STRENGTH

    # ── Build input args ──────────────────────────────────────────────────
    inputs = []
    for cp in clip_paths:
        inputs += ["-i", str(cp)]
    inputs += ["-i", str(audio_path)]

    # ── Build filter_complex ──────────────────────────────────────────────
    xfade_chain, xfade_out = _build_xfade_chain(n, list(clip_durations))

    # Vignette + grain on the xfade output.
    # c0s = luma-only noise (not chroma), allf=u = uniform distribution,
    # NO 't' flag — same grain per frame so H.264 can compress predictively.
    effects = (
        f"[{xfade_out}]"
        f"vignette=angle={VIGNETTE_ANGLE}:mode=backward,"
        f"noise=c0s={grain}:c0f=u"
        f"[vfx]"
    )

    # Waveform from audio — positioned just above the lower letterbox bar
    wave_y_offset = (LETTERBOX_BAR_H + 8) if LETTERBOX else 8
    waveform = (
        f"[{audio_idx}:a]"
        f"showwaves=s={W}x{WAVEFORM_HEIGHT}:mode=cline:"
        f"colors={WAVEFORM_COLOR}:scale=lin:draw=full"
        f"[wave]"
    )

    # Overlay waveform, burn subtitles, then draw letterbox bars last
    ass_str = str(ass_path).replace("\\", "/")
    overlay_subs = (
        f"[vfx][wave]overlay=0:H-h-{wave_y_offset},"
        f"subtitles='{ass_str}'"
        f"[vsubs]"
    )

    if LETTERBOX:
        bar_h = LETTERBOX_BAR_H
        letterbox = (
            f"[vsubs]"
            f"drawbox=y=0:w=iw:h={bar_h}:color=black:t=fill,"
            f"drawbox=y=ih-{bar_h}:w=iw:h={bar_h}:color=black:t=fill"
            f"[vout]"
        )
        filter_complex = ";".join([xfade_chain, effects, waveform, overlay_subs, letterbox])
    else:
        # Rename vsubs → vout directly
        overlay_subs = overlay_subs.replace("[vsubs]", "[vout]")
        filter_complex = ";".join([xfade_chain, effects, waveform, overlay_subs])

    # ── Build ffmpeg command ──────────────────────────────────────────────
    cmd = (
        [FFMPEG, "-y"]
        + inputs
        + [
            "-filter_complex", filter_complex,
            "-map", "[vout]",
            "-map", f"{audio_idx}:a",
            "-c:v", "libx264",
            "-preset", VIDEO_PRESET,
            "-crf", str(VIDEO_CRF),
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", AUDIO_BITRATE,
            "-movflags", "+faststart",
            "-shortest",
            str(output_path),
        ]
    )

    _run(cmd, label="assemble final", output_file=output_path)
    return output_path


# ── Top-level entry point ──────────────────────────────────────────────────────

def build_video(
    sections:       list[dict],
    timed_lines:    list[dict],
    scene_images:   list[Path],
    audio_path:     Path,
    ass_path:       Path,
    output_path:    Path,
    audio_duration: float,
    keep_temp:      bool = False,
) -> Path:
    """
    Full two-pass video build.

    sections:       parse_song output
    timed_lines:    time_lyrics output
    scene_images:   one image per section (assign_scenes output)
    audio_path:     mp3 file
    ass_path:       generated .ass subtitle file
    output_path:    final .mp4 destination
    audio_duration: total duration in seconds
    """
    TEMP_DIR.mkdir(parents=True, exist_ok=True)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # ── Compute per-section durations ─────────────────────────────────────
    # Use a cursor to slice timed_lines by position, NOT by section name.
    # Section names repeat (e.g. two "Pre-Chorus") — name-based lookup
    # would span the whole song and produce clips 100s+ long.
    from pipeline.config import TRANSITION_DURATION as TD

    section_starts: list[float] = []
    section_ends:   list[float] = []
    line_cursor = 0

    for sec in sections:
        n = len(sec["lines"])
        sec_timed = timed_lines[line_cursor : line_cursor + n]
        line_cursor += n
        if sec_timed:
            section_starts.append(sec_timed[0]["start"])
            section_ends.append(sec_timed[-1]["end"])
        else:
            section_starts.append(0.0)
            section_ends.append(10.0)

    clip_durations: list[float] = []
    for i, (start, end) in enumerate(zip(section_starts, section_ends)):
        # Each clip covers its section + half a transition on each side
        t_start = max(0.0, start - TD / 2)
        t_end   = min(audio_duration, end + TD / 2)
        clip_durations.append(round(t_end - t_start, 3))

    print(f"\n{'─'*60}")
    print(f"  Sections  : {len(sections)}")
    print(f"  Images    : {len(scene_images)}")
    print(f"  Duration  : {audio_duration:.1f}s")
    print(f"  Output    : {output_path.name}")
    print(f"{'─'*60}")

    # ── Pass 1: Generate clips ────────────────────────────────────────────
    print("\n[Pass 1] Generating scene clips …")
    clip_paths: list[Path] = []

    for idx, (sec, image, duration) in enumerate(zip(sections, scene_images, clip_durations)):
        out   = TEMP_DIR / f"clip_{idx:02d}.mp4"
        sname = sec["section"]
        grade = SECTION_GRADE_MAP.get(sname, SECTION_GRADE_MAP.get("_default", "golden_hour"))
        # Dip to black before Bridge/Outro sections (applied to the OUTGOING clip)
        next_sec = sections[idx + 1]["section"] if idx + 1 < len(sections) else ""
        fade_out = next_sec in DIPTOBLACK_SECTIONS
        print(f"  → clip {idx:02d}/{len(sections)-1}  "
              f"[{sname:15s}] {grade:12s}  "
              f"{'fade→' if fade_out else '      '}  "
              f"{image.name:40s}  {duration:.1f}s")
        generate_clip(image, duration, idx, out,
                      grade_preset=grade, fade_out=fade_out)
        clip_paths.append(out)

    # ── Pass 2: Assemble ──────────────────────────────────────────────────
    print("\n[Pass 2] Assembling final video …")
    assemble_final(
        clip_paths=clip_paths,
        clip_durations=clip_durations,
        audio_path=audio_path,
        ass_path=ass_path,
        output_path=output_path,
    )

    # ── Cleanup ───────────────────────────────────────────────────────────
    if not keep_temp:
        for cp in clip_paths:
            cp.unlink(missing_ok=True)

    size_mb = output_path.stat().st_size / 1_048_576
    print(f"\n✓ Done → {output_path}  ({size_mb:.1f} MB)")
    return output_path


# ── Waveform-only mode (no subtitles, static image, bouncing sound bar) ───────

def build_video_waveform_only(
    anchor_image:   Path,
    audio_path:     Path,
    output_path:    Path,
    audio_duration: float,
    keep_temp:      bool = False,   # unused — single-pass, no temp files
) -> Path:
    """
    Minimal lyric-video mode: static anchor portrait + prominent audio waveform.

    No Ken Burns, no subtitles, no scene transitions.
    A full-width waveform bar bounces along the bottom of the content area.

    Single ffmpeg pass — fastest possible encode.
    """
    W, H  = VIDEO_WIDTH, VIDEO_HEIGHT
    fps   = VIDEO_FPS

    # Waveform: CQT spectrum — each bar maps to a musical note (A0–C8), 30fps
    wave_h     = 90     # strip height in pixels
    wave_alpha = 0.65   # overlay opacity

    grade = _color_grade_filter("golden_hour")

    # ── Filter complex ────────────────────────────────────────────────────────
    # [bg]: scale+crop the image to fill W×H, then colour grade
    bg = (
        f"[0:v]"
        f"scale={W}:{H}:force_original_aspect_ratio=increase,"
        f"crop={W}:{H},setsar=1,fps={fps},"
        f"{grade}"
        f"[bg]"
    )

    # [wave]: Constant-Q Transform spectrum
    # showcqt maps each bar to a real musical note — bass/kick/vocals land on
    # musically meaningful positions (unlike arbitrary FFT bins)
    # bar_t: built-in bar fade (0=transparent, 1=solid)
    # attack/timeclamp: smooth temporal response — no frantic jumping
    # cscheme: warm gold — left|right channel R|G|B (0.0–1.0)
    wave = (
        f"[1:a]"
        f"showcqt=s={W}x{wave_h}:fps={fps}:bar_h={wave_h}:sono_h=0:axis_h=0:axis=0:"
        f"bar_t=0.65:attack=0.12:timeclamp=0.15:"
        f"basefreq=27.5:endfreq=4186:bar_v=10:bar_g=2:"
        f"cscheme=1|0.55|0|0.85|0.4|0,"
        f"format=rgba,"
        f"colorchannelmixer=aa={wave_alpha}"
        f"[wave]"
    )

    # Overlay waveform just above the lower letterbox bar
    if LETTERBOX:
        bar_h  = LETTERBOX_BAR_H
        y_wave = H - bar_h - wave_h   # bottom of content area
        ov     = f"[bg][wave]overlay=0:{y_wave}[vov]"
        lb     = (
            f"[vov]"
            f"drawbox=y=0:w=iw:h={bar_h}:color=black:t=fill,"
            f"drawbox=y=ih-{bar_h}:w=iw:h={bar_h}:color=black:t=fill"
            f"[vout]"
        )
        fc = ";".join([bg, wave, ov, lb])
    else:
        ov = f"[bg][wave]overlay=0:H-h[vout]"
        fc = ";".join([bg, wave, ov])

    output_path.parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        FFMPEG, "-y",
        "-loop", "1", "-r", str(fps), "-i", str(anchor_image),
        "-i", str(audio_path),
        "-filter_complex", fc,
        "-map", "[vout]",
        "-map", "1:a",
        "-c:v", "libx264",
        "-preset", VIDEO_PRESET,
        "-crf", str(VIDEO_CRF),
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", AUDIO_BITRATE,
        "-movflags", "+faststart",
        "-t", str(audio_duration),
        str(output_path),
    ]

    print(f"\n[Pass 1/1] Waveform-only encode ({audio_duration:.0f}s) …")
    _run(cmd, label="waveform encode", output_file=output_path)

    size_mb = output_path.stat().st_size / 1_048_576
    print(f"\n✓ Done → {output_path}  ({size_mb:.1f} MB)")
    return output_path


# ── Single-image mode ──────────────────────────────────────────────────────────

def build_video_single_image(
    anchor_image:   Path,
    audio_path:     Path,
    ass_path:       Path,
    output_path:    Path,
    audio_duration: float,
    keep_temp:      bool = False,
) -> Path:
    """
    Simplified video build using ONE anchor image for the entire video.

    Phase 1 (SINGLE_IMAGE_PAN_SECONDS, default 20s):
        Slow Ken Burns pull-back from ZOOM_PAN_START (1.25) → ZOOM_HOLD (1.04).
        Cinematic establishing move while the song opens.

    Phase 2 (remainder):
        Rock-solid hold at ZOOM_HOLD — image is perfectly still while lyrics play.

    This avoids the complexity of scene assignment and per-section clip generation.
    The entire video is one zoompan clip followed by effects + subtitles + audio.
    """
    W, H  = VIDEO_WIDTH, VIDEO_HEIGHT
    fps   = VIDEO_FPS

    pan_secs    = min(float(SINGLE_IMAGE_PAN_SECONDS), audio_duration * 0.35)
    pan_frames  = int(pan_secs * fps)
    hold_dur    = audio_duration - pan_secs

    TEMP_DIR.mkdir(parents=True, exist_ok=True)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # ── Clip A: Ken Burns pull-back (pan_secs) ────────────────────────────
    clip_a = TEMP_DIR / "si_pan.mp4"
    speed_pb = (ZOOM_PAN_START - ZOOM_HOLD) / max(pan_frames, 1)
    z_expr_a = (
        f"max({ZOOM_PAN_START:.4f}-{speed_pb:.6f}*(on-1),{ZOOM_HOLD:.4f})"
    )
    x_expr = "iw/2-(iw/zoom/2)"
    y_expr = "ih/2-(ih/zoom/2)"

    scale_crop = (
        f"scale={W}:{H}:force_original_aspect_ratio=increase,"
        f"crop={W}:{H},setsar=1"
    )
    ken_a = (
        f"zoompan=z='{z_expr_a}':x='{x_expr}':y='{y_expr}'"
        f":d={pan_frames}:s={W}x{H}:fps={fps}"
    )
    grade = _color_grade_filter("golden_hour")
    # Force -r to lock the timebase so concat works later
    vf_a  = f"{scale_crop},{ken_a},fps={fps},{grade}"

    print(f"\n[Pass 1a] Ken Burns pan  {pan_secs:.0f}s …")
    cmd_a = [
        FFMPEG, "-y",
        "-loop", "1", "-i", str(anchor_image),
        "-t", f"{pan_secs:.3f}",
        "-vf", vf_a,
        "-r", str(fps),
        "-c:v", "libx264", "-preset", "fast", "-crf", "20",
        "-pix_fmt", "yuv420p", "-an",
        str(clip_a),
    ]
    _run(cmd_a, label="pan clip", output_file=clip_a)

    # ── Clip B: static hold at ZOOM_HOLD (hold_dur) ───────────────────────
    clip_b = TEMP_DIR / "si_hold.mp4"
    # Scale image so ZOOM_HOLD-zoomed view fills W×H exactly
    zoom_w = int(W * ZOOM_HOLD / 2) * 2   # must be even for H.264
    zoom_h = int(H * ZOOM_HOLD / 2) * 2
    vf_b = (
        f"scale={zoom_w}:{zoom_h}:force_original_aspect_ratio=increase,"
        f"crop={W}:{H},setsar=1,fps={fps},"
        f"{grade}"
    )

    print(f"[Pass 1b] Static hold    {hold_dur:.0f}s …")
    cmd_b = [
        FFMPEG, "-y",
        "-loop", "1", "-i", str(anchor_image),
        "-t", f"{hold_dur:.3f}",
        "-vf", vf_b,
        "-r", str(fps),
        "-c:v", "libx264", "-preset", "fast", "-crf", "20",
        "-pix_fmt", "yuv420p", "-an",
        str(clip_b),
    ]
    _run(cmd_b, label="hold clip", output_file=clip_b)

    # ── Pass 2: Assemble with concat (NOT xfade — avoids timebase mismatch) ─
    #
    # zoompan sets timebase = 1/(fps×N) which differs from a plain loop clip.
    # The concat filter handles mixed timebases; xfade does not.
    print("\n[Pass 2] Assembling final video …")

    grain     = FILM_GRAIN_STRENGTH
    audio_idx = 2   # inputs: 0=pan, 1=hold, 2=audio

    concat   = "[0:v][1:v]concat=n=2:v=1:a=0[vcat]"
    effects  = (
        f"[vcat]vignette=angle={VIGNETTE_ANGLE}:mode=backward,"
        f"noise=c0s={grain}:c0f=u[vfx]"
    )
    wave_y   = (LETTERBOX_BAR_H + 8) if LETTERBOX else 8
    waveform = (
        f"[{audio_idx}:a]"
        f"showwaves=s={W}x{WAVEFORM_HEIGHT}:mode=cline:"
        f"colors={WAVEFORM_COLOR}:scale=lin:draw=full[wave]"
    )
    ass_str  = str(ass_path).replace("\\", "/")
    ov_subs  = (
        f"[vfx][wave]overlay=0:H-h-{wave_y},"
        f"subtitles='{ass_str}'[vsubs]"
    )

    if LETTERBOX:
        bar_h     = LETTERBOX_BAR_H
        lb        = (
            f"[vsubs]drawbox=y=0:w=iw:h={bar_h}:color=black:t=fill,"
            f"drawbox=y=ih-{bar_h}:w=iw:h={bar_h}:color=black:t=fill[vout]"
        )
        fc = ";".join([concat, effects, waveform, ov_subs, lb])
    else:
        ov_subs = ov_subs.replace("[vsubs]", "[vout]")
        fc = ";".join([concat, effects, waveform, ov_subs])

    cmd_final = (
        [FFMPEG, "-y",
         "-i", str(clip_a),
         "-i", str(clip_b),
         "-i", str(audio_path),
         "-filter_complex", fc,
         "-map", "[vout]",
         "-map", f"{audio_idx}:a",
         "-c:v", "libx264",
         "-preset", VIDEO_PRESET,
         "-crf", str(VIDEO_CRF),
         "-pix_fmt", "yuv420p",
         "-c:a", "aac",
         "-b:a", AUDIO_BITRATE,
         "-movflags", "+faststart",
         "-shortest",
         str(output_path),
        ]
    )
    _run(cmd_final, label="assemble final", output_file=output_path)

    if not keep_temp:
        clip_a.unlink(missing_ok=True)
        clip_b.unlink(missing_ok=True)

    size_mb = output_path.stat().st_size / 1_048_576
    print(f"\n✓ Done → {output_path}  ({size_mb:.1f} MB)")
    return output_path
