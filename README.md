# lowerthird

**Broadcast-grade animated lower-thirds, speaker nameplates, chapter titles, and archival citation bars — CPU-only Python CLI, library, and local Studio Web UI.**

![lowerthird animated showcase](docs/demo.gif)

---

## Proof Sheet — All 6 Broadcast Themes & 5 Layout Types

![lowerthird proof sheet](docs/proof-sheet.png)

---

## Features

- **6 Broadcast Themes**
  - `bbc-doc` — Editorial obsidian card with crimson accent pillar and clean sans typography
  - `nhk-chronicle` — Refined Japanese/bilingual documentary indigo glass with champagne-gold hairlines and corner brackets (automatic CJK serif/sans pairing)
  - `vox-explainer` — Bold geometric yellow & charcoal editorial plate with hard offset shadow
  - `archival-serif` — Museum placard & historical manuscript vellum with deterministic paper grain, sepia double hairline, and classical serif
  - `minimal-glass` — Modern frosted translucent squircle with top-edge specular sheen and cyan accent
  - `breaking-news` — High-contrast broadcast news ribbon with slanted crimson flag, bright headline strip, and dark sub-bar
- **5 Layout Types**: `speaker`, `chapter`, `citation`, `dual-speaker`, `location-stamp`
- **Broadcast Motion Physics**: `spring-slide` (damped harmonic overshoot), `wipe-mask`, `bar-expand`, `stagger-reveal`, plus clean exits, configurable FPS, hold duration, title-safe margins, and resolutions (`720p`, `1080p`, `4k`, `vertical` 9:16, or custom `WxH`)
- **Multi-Format Export**:
  - **PNG** (single frame with full RGBA alpha)
  - **GIF** (smooth animated preview)
  - **MP4** (H.264 with studio backdrop or custom chroma-key background)
  - **WebM (VP9 Alpha)** (`yuva420p` transparent overlay for OBS / DaVinci Resolve / Premiere / web)
  - **MOV (ProRes 4444 Alpha)** (`yuva444p10le` broadcast NLE transparent master)
- **Local Studio Web UI (`lowerthird studio`)**: Dark-mode zero-dependency HTTP server with live frame scrubbing, theme/layout/color/position controls, and one-click PNG/GIF/MP4/WebM export
- **Batch Pipeline (`lowerthird batch`)**: Render an entire episode's lower-thirds from a single JSON manifest

---

## Installation

```bash
pip install -e .
```

Requires Python 3.10+, Pillow, NumPy, and `ffmpeg` on `PATH` for MP4/WebM/MOV video exports.

---

## CLI Quickstart

### Render a transparent speaker nameplate (VP9 Alpha WebM)
```bash
lowerthird render \
  --title "Dr. Eleanor Vance" \
  --subtitle "Senior Fellow in Mediterranean Epigraphy, Oxford" \
  --kicker "HISTORIAN · ARCHIVE INTERVIEW" \
  --meta "British Museum Expedition · 1954" \
  --theme bbc-doc \
  --layout speaker \
  --animation spring-slide \
  --resolution 1080p \
  -o vance.webm
```

### Render a bilingual Japanese documentary chapter card (PNG with alpha)
```bash
lowerthird render \
  --title "第三章　沈黙の石碑" \
  --subtitle "Chapter 3: The Silent Stele of the Levant" \
  --kicker "歴史ドキュメント · 特別編" \
  --theme nhk-chronicle \
  --layout chapter \
  -o chapter03.png
```

### Render a chroma-key MP4
```bash
lowerthird render \
  --title "Dead Sea Scroll Fragment Deciphered" \
  --subtitle "Multispectral imaging reveals second-century BCE inscription" \
  --kicker "BREAKING REPORT" \
  --theme breaking-news \
  --bg "#00B140" \
  -o breaking.mp4
```

### Launch the Local Studio Web UI
```bash
lowerthird studio --port 8765
# Open http://127.0.0.1:8765
```

### Batch render from JSON
```bash
lowerthird batch examples/documentary-batch.json -d output/
```

---

## Python Library Usage

```python
from lowerthird import LowerThirdSpec, ThemeName, LayoutType, AnimationStyle, export_lowerthird

spec = LowerThirdSpec(
    title="Codex Sinaiticus, Fol. 247r",
    subtitle="British Library Add. MS 43725",
    kicker="PRIMARY SOURCE",
    meta="c. 350 CE",
    theme=ThemeName.ARCHIVAL_SERIF,
    layout=LayoutType.CITATION,
    animation=AnimationStyle.WIPE_MASK,
    width=1920,
    height=1080,
)
export_lowerthird(spec, "citation.webm")
```

---

## License

MIT License — see [LICENSE](LICENSE).

## Replacing an existing export

For lower thirds, proof sheets and the demo GIF, choose a regular file in a writable directory with enough room for a new copy. The exporter prepares the replacement beside the destination. It only replaces the previous file after a successful write and a nonempty result. Symlinks and directory destinations are rejected for these file outputs. A nonempty file can still contain invalid media.

For the Pillow animation path, delays now use rounded cumulative GIF clock ticks (10 ms). A one-second 30 fps animation gets 1000 ms of encoded delays instead of 900 ms. Use a positive rate up to 100 fps. Players can still apply their own minimum delays.

Covered entry points include `export_lowerthird`, `export_proof_sheet`, `export_demo_gif`. Run `python -m pytest -q tests/test_output_commit.py` to exercise interrupted and successful writes.

## Interrupted exports

Video overlay writers check frame dimensions and counts before publishing the output. A rendering exception or keyboard interrupt stops the encoder and leaves any existing export in place. Diagnostics go to a temporary file while frames are sent, so a full error pipe cannot block the render. Only the final 2 KiB are included in encoder errors. Allow space on the temporary volume for logs.

### Encoder time limit

The streaming FFmpeg writer allows 300 seconds for each frame write and
another 300 seconds for the final flush and encoder exit. Rendering time
between writes does not consume this allowance. If the encoder stops reading
or fails to exit in time, the writer stops it and preserves the previous
output. The error identifies the frame or finalization step.

Set `LOWERTHIRD_ENCODER_TIMEOUT` to a positive number of seconds up to 86400
before starting the process to change this limit. Slow storage and long
finalization steps may need a larger allowance. This setting applies to
the streaming writer only.

### Small screens

The Studio adapts its controls and preview to narrow windows. Resizing the page leaves the export dimensions unchanged.

To check the layout locally, start `lowerthird studio` on the loopback address.
With Node.js, Playwright and Chromium installed, run the command below in a
second terminal. Set `STUDIO_URL` to the local URL printed by Studio.
The test checks the actual page at eight widths from 320 to 1280 pixels.
Playwright is only needed for this test.

```sh
node tests/check-studio.cjs "$STUDIO_URL"
```
