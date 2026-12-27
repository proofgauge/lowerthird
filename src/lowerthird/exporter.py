"""Multi-format exporter (PNG, GIF, MP4, transparent WebM/MOV, proof sheet)."""

from __future__ import annotations

import shutil
from pathlib import Path

from PIL import Image, ImageDraw

from lowerthird._encoder import frame_pipe
from lowerthird._output import gif_delays, staged_output
from lowerthird.fonts import draw_tracked_text, get_font, measure_text
from lowerthird.models import AnimationStyle, LayoutType, LowerThirdSpec, Position, ThemeName
from lowerthird.renderer import render_cinematic_backdrop, render_frame, render_on_backdrop


def _require_ffmpeg() -> str:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg is required for video export but was not found on PATH.")
    return ffmpeg


def _stream_frames_to_ffmpeg(
    spec: LowerThirdSpec,
    ffmpeg_args: list[str],
    backdrop_tone: str | None = None,
) -> None:
    ffmpeg = _require_ffmpeg()
    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-pix_fmt",
        "rgba",
        "-s",
        f"{spec.width}x{spec.height}",
        "-r",
        str(spec.fps),
        "-i",
        "-",
        *ffmpeg_args,
    ]
    with frame_pipe(
        cmd, (spec.width, spec.height), "RGBA", spec.total_frames
    ) as send:
        for idx in range(spec.total_frames):
            frame = render_frame(spec, time_s=idx / float(spec.fps))
            if backdrop_tone is not None and spec.bg_color is None:
                frame = render_on_backdrop(frame, tone=backdrop_tone)
            send(frame)


def validate_export(spec: LowerThirdSpec, destination: Path) -> None:
    """Check the selected format before rendering frames or starting a batch."""
    ext = destination.suffix.lower()
    if ext not in (".png", ".gif", ".mp4", ".webm", ".mov"):
        raise ValueError(
            f"Unsupported output extension '{ext}'. Supported formats: .png, .gif, .mp4, .webm, .mov"
        )
    if ext == ".gif" and spec.fps > 100:
        raise ValueError("GIF frame rate must be at most 100 fps")
    if ext == ".mp4" and (spec.width % 2 or spec.height % 2):
        raise ValueError("MP4 requires an even width and height")
    if ext in (".webm", ".mp4", ".mov"):
        _require_ffmpeg()


def export_lowerthird(
    spec: LowerThirdSpec,
    output_path: str | Path,
    time_s: float | None = None,
    backdrop_tone: str | None = None,
) -> Path:
    """Export a LowerThirdSpec to PNG, GIF, MP4, WebM (VP9 alpha), or MOV (ProRes 4444 alpha)."""
    final = Path(output_path)
    validate_export(spec, final)
    with staged_output(final) as out:
        ext = out.suffix.lower()

        if ext == ".png":
            frame = render_frame(spec, time_s=time_s)
            if backdrop_tone is not None and spec.bg_color is None:
                frame = render_on_backdrop(frame, tone=backdrop_tone)
            frame.save(out, format="PNG")
            return final

        if ext == ".gif":
            frames: list[Image.Image] = []
            total = spec.total_frames
            tone = backdrop_tone or ("studio" if spec.bg_color is None else None)
            for idx in range(total):
                t = idx / float(spec.fps)
                frame = render_frame(spec, time_s=t)
                if tone is not None and spec.bg_color is None:
                    frame = render_on_backdrop(frame, tone=tone)
                frames.append(frame.convert("RGB").quantize(colors=256, method=Image.Quantize.MEDIANCUT))
            duration_ms = gif_delays(len(frames), spec.fps)
            frames[0].save(
                out,
                format="GIF",
                save_all=True,
                append_images=frames[1:],
                duration=duration_ms,
                loop=0,
                optimize=True,
            )
            return final

        if ext == ".mp4":
            tone = backdrop_tone or ("studio" if spec.bg_color is None else None)
            _stream_frames_to_ffmpeg(
                spec,
                [
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    "-crf",
                    "18",
                    "-preset",
                    "medium",
                    "-movflags",
                    "+faststart",
                    str(out),
                ],
                backdrop_tone=tone,
            )
            return final

        if ext == ".webm":
            _stream_frames_to_ffmpeg(
                spec,
                [
                    "-c:v",
                    "libvpx-vp9",
                    "-pix_fmt",
                    "yuva420p",
                    "-auto-alt-ref",
                    "0",
                    "-b:v",
                    "0",
                    "-crf",
                    "24",
                    str(out),
                ],
                backdrop_tone=None,
            )
            return final

        # The remaining validated format is MOV with ProRes 4444 alpha.
        _stream_frames_to_ffmpeg(
            spec,
            [
                "-c:v",
                "prores_ks",
                "-profile:v",
                "4444",
                "-pix_fmt",
                "yuva444p10le",
                str(out),
            ],
            backdrop_tone=None,
        )
        return final


def export_proof_sheet(output_path: str | Path) -> Path:
    """Generate a high-resolution museum-grade multi-panel proof sheet of all 6 themes and 5 layouts."""
    final = Path(output_path)
    with staged_output(final) as out:

        panel_w, panel_h = 960, 440
        cols, rows = 2, 3
        gap = 28
        header_h = 112
        footer_h = 54
        outer_pad = 36

        sheet_w = outer_pad * 2 + cols * panel_w + (cols - 1) * gap
        sheet_h = outer_pad * 2 + header_h + rows * panel_h + (rows - 1) * gap + footer_h

        sheet = Image.new("RGBA", (sheet_w, sheet_h), (10, 13, 20, 255))
        draw = ImageDraw.Draw(sheet)

        # Header typography
        f_brand = get_font("sans-black", 36, "lowerthird")
        f_sub = get_font("sans-regular", 19, "Broadcast-Grade")
        f_tag = get_font("mono-bold", 15, "v1.0.0")
        f_label = get_font("mono-bold", 14, "bbc-doc")

        draw_tracked_text(draw, (outer_pad, outer_pad), "lowerthird", f_brand, (248, 250, 252, 255))
        bw, _ = measure_text("lowerthird", f_brand)
        draw_tracked_text(
            draw,
            (outer_pad + bw + 18, outer_pad + 14),
            "v1.0.0  ·  6 BROADCAST THEMES  ·  5 LAYOUT TYPES",
            f_tag,
            (148, 163, 184, 255),
            tracking=1.4,
        )
        draw_tracked_text(
            draw,
            (outer_pad, outer_pad + 48),
            "Studio-grade animated lower-thirds, speaker nameplates, chapter titles, dual-speaker splits, and archival citation bars.",
            f_sub,
            (186, 198, 214, 255),
        )
        # Header accent rule
        draw.line(
            [(outer_pad, outer_pad + header_h - 18), (sheet_w - outer_pad, outer_pad + header_h - 18)],
            fill=(255, 255, 255, 28),
            width=1,
        )

        panels: list[tuple[str, str, LowerThirdSpec]] = [
            (
                "01 · BBC-DOC  /  SPEAKER NAMEPLATE",
                "studio",
                LowerThirdSpec(
                    title="Dr. Eleanor Vance",
                    subtitle="Senior Fellow in Mediterranean Epigraphy, Oxford",
                    kicker="HISTORIAN · ARCHIVE INTERVIEW",
                    meta="British Museum Expedition · 1954",
                    theme=ThemeName.BBC_DOC,
                    layout=LayoutType.SPEAKER,
                    position=Position.BOTTOM_LEFT,
                    width=panel_w,
                    height=panel_h,
                    safe_margin_pct=5.5,
                    scale=2.25,
                ),
            ),
            (
                "02 · NHK-CHRONICLE  /  BILINGUAL CHAPTER CARD",
                "broadcast",
                LowerThirdSpec(
                    title="第三章　沈黙の石碑",
                    subtitle="Chapter 3: The Silent Stele of the Levant",
                    kicker="歴史ドキュメント · 特別編",
                    meta="紀元前8世紀 — エルサレム考古学調査",
                    theme=ThemeName.NHK_CHRONICLE,
                    layout=LayoutType.CHAPTER,
                    position=Position.BOTTOM_LEFT,
                    width=panel_w,
                    height=panel_h,
                    safe_margin_pct=5.5,
                    scale=2.05,
                ),
            ),
            (
                "03 · VOX-EXPLAINER  /  LOCATION & DATE STAMP",
                "studio",
                LowerThirdSpec(
                    title="Alexandria, Egypt",
                    subtitle="October 14, 1799  ·  Rosetta Survey",
                    kicker="FIELD DATELINE",
                    meta="31.2001° N, 29.9187° E",
                    theme=ThemeName.VOX_EXPLAINER,
                    layout=LayoutType.LOCATION_STAMP,
                    position=Position.BOTTOM_LEFT,
                    width=panel_w,
                    height=panel_h,
                    safe_margin_pct=5.5,
                    scale=2.35,
                ),
            ),
            (
                "04 · ARCHIVAL-SERIF  /  SOURCE & CITATION BAR",
                "archival",
                LowerThirdSpec(
                    title="Codex Sinaiticus, Fol. 247r",
                    subtitle="British Library Add. MS 43725",
                    kicker="PRIMARY SOURCE",
                    meta="c. 350 CE",
                    theme=ThemeName.ARCHIVAL_SERIF,
                    layout=LayoutType.CITATION,
                    position=Position.BOTTOM_LEFT,
                    width=panel_w,
                    height=panel_h,
                    safe_margin_pct=5.0,
                    scale=1.88,
                ),
            ),
            (
                "05 · MINIMAL-GLASS  /  DUAL-SPEAKER SPLIT",
                "broadcast",
                LowerThirdSpec(
                    title="Prof. Kenji Sato",
                    subtitle="Kyoto Univ. · Paleography",
                    meta="Host",
                    secondary_title="Dr. Claire Moreau",
                    secondary_subtitle="Louvre · Near East Dept.",
                    secondary_meta="Guest",
                    kicker="PANEL DISCUSSION · LIVE",
                    theme=ThemeName.MINIMAL_GLASS,
                    layout=LayoutType.DUAL_SPEAKER,
                    position=Position.BOTTOM_LEFT,
                    width=panel_w,
                    height=panel_h,
                    safe_margin_pct=5.0,
                    scale=2.15,
                ),
            ),
            (
                "06 · BREAKING-NEWS  /  BROADCAST RIBBON",
                "studio",
                LowerThirdSpec(
                    title="Dead Sea Scroll Fragment Deciphered",
                    subtitle="Multispectral imaging reveals previously unseen second-century BCE inscription",
                    kicker="BREAKING REPORT",
                    meta="14:30 UTC",
                    theme=ThemeName.BREAKING_NEWS,
                    layout=LayoutType.SPEAKER,
                    position=Position.BOTTOM_LEFT,
                    width=panel_w,
                    height=panel_h,
                    safe_margin_pct=5.0,
                    scale=2.05,
                ),
            ),
        ]

        for idx, (label, tone, spec) in enumerate(panels):
            col = idx % cols
            row = idx // cols
            px = outer_pad + col * (panel_w + gap)
            py = outer_pad + header_h + row * (panel_h + gap)

            bg = render_cinematic_backdrop(panel_w, panel_h, tone=tone)
            fg = render_frame(spec, time_s=spec.peak_time)
            panel_img = Image.alpha_composite(bg, fg)

            # Panel frame & crisp top-left badge label
            pdraw = ImageDraw.Draw(panel_img)
            pdraw.rectangle([0, 0, panel_w - 1, panel_h - 1], outline=(255, 255, 255, 38), width=1)
            lw, lh = measure_text(label, f_label, tracking=1.0)
            pdraw.rounded_rectangle([18, 16, 18 + lw + 22, 16 + lh + 14], radius=4, fill=(8, 12, 20, 200), outline=(255, 255, 255, 35), width=1)
            draw_tracked_text(pdraw, (29, 22), label, f_label, (203, 213, 225, 255), tracking=1.0)

            sheet.alpha_composite(panel_img, (px, py))

        # Footer
        f_foot = get_font("mono-bold", 14, "proofgauge")
        draw_tracked_text(
            draw,
            (outer_pad, sheet_h - outer_pad - 18),
            "proofgauge/lowerthird  ·  CPU-only RGBA compositor  ·  PNG / GIF / MP4 / VP9-Alpha WebM / ProRes-4444 MOV",
            f_foot,
            (100, 116, 139, 255),
            tracking=0.8,
        )

        sheet.convert("RGB").save(out, format="PNG", optimize=True)
        return final


def export_demo_gif(output_path: str | Path) -> Path:
    """Generate a smooth animated multi-style demo GIF for README.md."""
    final = Path(output_path)
    with staged_output(final) as out:

        w, h, fps = 960, 420, 24
        clips = [
            (
                "studio",
                LowerThirdSpec(
                    title="Dr. Eleanor Vance",
                    subtitle="Senior Fellow in Mediterranean Epigraphy, Oxford",
                    kicker="BBC-DOC · SPRING SLIDE",
                    meta="British Museum Archive · 1954",
                    theme=ThemeName.BBC_DOC,
                    layout=LayoutType.SPEAKER,
                    animation=AnimationStyle.SPRING_SLIDE,
                    position=Position.BOTTOM_LEFT,
                    width=w,
                    height=h,
                    fps=fps,
                    in_duration=0.65,
                    hold_duration=1.35,
                    out_duration=0.45,
                    safe_margin_pct=5.5,
                    scale=2.25,
                ),
            ),
            (
                "broadcast",
                LowerThirdSpec(
                    title="第三章　沈黙の石碑",
                    subtitle="Chapter 3: The Silent Stele of the Levant",
                    kicker="NHK-CHRONICLE · WIPE MASK",
                    meta="紀元前8世紀 — 考古学特別編",
                    theme=ThemeName.NHK_CHRONICLE,
                    layout=LayoutType.CHAPTER,
                    animation=AnimationStyle.WIPE_MASK,
                    position=Position.BOTTOM_LEFT,
                    width=w,
                    height=h,
                    fps=fps,
                    in_duration=0.65,
                    hold_duration=1.35,
                    out_duration=0.45,
                    safe_margin_pct=5.5,
                    scale=2.05,
                ),
            ),
            (
                "studio",
                LowerThirdSpec(
                    title="Dead Sea Scroll Fragment Deciphered",
                    subtitle="Multispectral imaging reveals second-century BCE inscription",
                    kicker="BREAKING NEWS · BAR EXPAND",
                    meta="14:30 UTC",
                    theme=ThemeName.BREAKING_NEWS,
                    layout=LayoutType.SPEAKER,
                    animation=AnimationStyle.BAR_EXPAND,
                    position=Position.BOTTOM_LEFT,
                    width=w,
                    height=h,
                    fps=fps,
                    in_duration=0.65,
                    hold_duration=1.35,
                    out_duration=0.45,
                    safe_margin_pct=5.0,
                    scale=2.05,
                ),
            ),
        ]

        frames: list[Image.Image] = []
        for tone, spec in clips:
            bg = render_cinematic_backdrop(w, h, tone=tone)
            for idx in range(spec.total_frames):
                t = idx / float(fps)
                fg = render_frame(spec, time_s=t)
                comp = Image.alpha_composite(bg, fg)
                frames.append(comp.convert("RGB").quantize(colors=256, method=Image.Quantize.MEDIANCUT))

        frames[0].save(
            out,
            format="GIF",
            save_all=True,
            append_images=frames[1:],
            duration=gif_delays(len(frames), fps),
            loop=0,
            optimize=True,
        )
        return final
