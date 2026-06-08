# Audio Visualization for Music Videos — Research Results
**Date:** 2026-06-08

---

## Summary: Best FFmpeg Filters Ranked for Cinematic Music Video Use

| Filter | What it does | Music awareness | Best for |
|--------|-------------|-----------------|----------|
| **showcqt** | Constant-Q Transform → musical note bars | ★★★★★ | Best overall — maps to actual notes/octaves |
| showfreqs | FFT frequency bins → bars/lines | ★★★★ | Good general spectrum; our current approach |
| showspectrum | Scrolling spectrogram heatmap | ★★★★ | Cinematic background glow effect |
| showwaves | Raw amplitude waveform | ★★ | Simple but no musical context |
| avectorscope | Stereo field Lissajous | ★★★ | Artistic/abstract; not bar-style |
| showvolume | RMS level meter | ★★ | Too simple for lyric video |

---

## 1. showcqt — The Best Option (Constant-Q Transform)

**Why it's music-aware:** CQT maps frequencies logarithmically to musical notes (A, B, C, D, E, F, G).
Each bar corresponds to a musical note, not an arbitrary FFT bin. Bass guitar, kick drum, and vocals
each land on musically meaningful positions. Invented specifically to visualize music structure.

### Key parameters (from ffmpeg binary):
```
showcqt=
  s=1920x90         video size
  fps=30            frame rate — always match video fps for sync
  bar_h=90          bar graph height in pixels (set equal to s height for bars-only mode)
  sono_h=0          sonogram height — set 0 to disable scrolling heatmap
  axis_h=0          axis/piano labels height — set 0 to hide
  axis=0            disable piano key axis overlay
  bar_t=0.7         bar transparency 0–1 (0=transparent, 1=opaque) — BUILT IN, no colorchannelmixer needed
  attack=0.12       attack time smoothing 0–1 (higher = smoother/slower response, good for 0.05–0.2)
  timeclamp=0.15    temporal resolution 0.002–1 (lower = faster response, higher = smoother)
  basefreq=27.5     lowest frequency — 27.5 Hz = A0 (lowest piano note)
  endfreq=4186      highest frequency — 4186 Hz = C8 (highest piano note)
  bar_v=10          bargraph volume/gain (default 16, reduce for less clipping)
  bar_g=2           bargraph gamma curve (1=linear, higher=more mid-range detail)
  cscheme=R|G|B|R|G|B  color for left/right channel RGB (0.0–1.0 each)
```

### Warm gold cinematic preset:
```
showcqt=s=1920x90:fps=30:bar_h=90:sono_h=0:axis_h=0:axis=0:
        bar_t=0.65:attack=0.12:timeclamp=0.15:
        basefreq=27.5:endfreq=4186:bar_v=10:bar_g=2:
        cscheme=1|0.55|0|0.85|0.4|0
```

---

## 2. showfreqs — Current Approach (Good, but less musical)

### Key parameters:
```
showfreqs=
  s=1920x90         size
  mode=bar          bar / line / dot
  fscale=log        log frequency scale (best for music — use this)
  ascale=log        amplitude scale: lin / sqrt / cbrt / log
  win_size=2048     FFT window (bigger = more freq resolution, less time resolution)
  win_func=hann     window function (hann is best general purpose)
  overlap=0.75      window overlap 0–1 (higher = smoother temporal response)
  averaging=2       time averaging frames (1=none, 2-3=smoother bars)
  colors=0xD4A040   bar color
```

### Improvements over current config:
- Add `overlap=0.75` — smooths bar movement significantly
- Add `averaging=2` — averages 2 frames, reduces single-sample spikes
- These two params together eliminate most of the "frantic" feel without losing sync

---

## 3. showspectrum — Scrolling Heatmap (great as background layer)

Scrolling left-to-right spectrogram. Beautiful as a subtle background layer behind bars.

### Key parameters:
```
showspectrum=
  slide=scroll      scroll from right to left (classic spectrogram)
  color=magma       color: fire/fiery/magma/plasma/nebulae/cool (all cinematic)
  scale=cbrt        amplitude scale (cbrt looks best for music)
  fscale=log        log frequency scale
  opacity=0.4       built-in opacity 0–10
  gain=1.5          brightness gain
  overlap=1         maximum overlap for smooth scroll
  fps=30
```

### Combination idea: bars (showcqt) + scroll (showspectrum) layered:
```
[1:a]showcqt=...:[wave_bars]
[1:a]showspectrum=slide=scroll:color=magma:opacity=0.3:scale=cbrt:...[spec_scroll]
[bg][spec_scroll]overlay=...[with_scroll]
[with_scroll][wave_bars]overlay=...[vout]
```

---

## 4. avectorscope — Stereo Field / Artistic

Not a bar visualizer but creates Lissajous stereo field patterns.
- `mode=polar` — circular/radial pattern, very cinematic
- Can layer as a subtle circular glow behind bars
- Color via `rc` / `gc` / `bc` contrast values (0–255)

---

## Recommended Implementation for Music Pipeline

### Option A — Best quality, music-aware (recommended):
Replace `showfreqs` with `showcqt`. Built-in `attack` param smooths response naturally.
The CQT is the gold standard for music visualization.

### Option B — Keep showfreqs, tune it:
Add `overlap=0.75:averaging=2` to current config. Quick win, no visual change in look.

### Option C — Dual layer (high effort, cinematic):
`showcqt` bars + `showspectrum=color=magma` scroll behind them.
Requires a 3-input overlay in the filter_complex.

---

## Sources
- [ffmpeg: audio visualization tricks — Luka Prinčič](https://lukaprincic.si/development-log/ffmpeg-audio-visualization-tricks)
- [FFmpeg Audio Visualization as Visual Effects — hhsprings](https://hhsprings.bitbucket.io/docs/programming/examples/ffmpeg/audio_visualization/use_of_audio_visualization_as_a_visual_effect.html)
- [showcqt + showspectrum + showwaves combined — GitHub Gist](https://gist.github.com/kentbye/d643216a3c2ace30cabc9efa023df3db)
- [FFmpeg Filters Documentation](https://ffmpeg.org/ffmpeg-filters.html)
- [InMotion: Audio Spectrum Visuals with FFmpeg](https://www.inmotionhosting.com/support/edu/live-broadcasting/audio-spectrum-visuals-ffmpeg/)
- ffmpeg binary: `ffmpeg -h filter=showcqt|showfreqs|showspectrum|showwaves|avectorscope`
