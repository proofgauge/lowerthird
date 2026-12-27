"""Command-line interface for lowerthird."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from lowerthird._batch import staged_batch
from lowerthird.exporter import (
    export_demo_gif,
    export_lowerthird,
    export_proof_sheet,
    validate_export,
)
from lowerthird.models import (
    RESOLUTION_PRESETS,
    AnimationStyle,
    LayoutType,
    LowerThirdSpec,
    Position,
    ThemeName,
    parse_resolution,
    parse_time_s,
)
from lowerthird.studio import run_studio
from lowerthird.themes import THEMES


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lowerthird",
        description="Broadcast-grade animated lower-thirds, speaker nameplates, chapter titles, and citation bars.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # render
    p_render = sub.add_parser("render", help="Render a single lower-third to PNG, GIF, MP4, WebM, or MOV")
    p_render.add_argument("--title", required=True, help="Primary text (speaker name, chapter title, source, location)")
    p_render.add_argument("--subtitle", default="", help="Secondary text (role, subtitle, archive/page, date)")
    p_render.add_argument("--kicker", default="", help="Eyebrow tag, chapter number, or badge")
    p_render.add_argument("--meta", default="", help="Optional metadata (organization, year, coordinates)")
    p_render.add_argument("--secondary-title", default="", help="Right speaker name (dual-speaker layout)")
    p_render.add_argument("--secondary-subtitle", default="", help="Right speaker role (dual-speaker layout)")
    p_render.add_argument("--secondary-meta", default="", help="Right speaker meta (dual-speaker layout)")
    p_render.add_argument("--theme", default="bbc-doc", choices=[t.value for t in ThemeName], help="Broadcast visual theme")
    p_render.add_argument("--layout", default="speaker", choices=[x.value for x in LayoutType], help="Layout type")
    p_render.add_argument("--animation", default="spring-slide", choices=[a.value for a in AnimationStyle], help="Motion style")
    p_render.add_argument("--position", default="bottom-left", choices=[p.value for p in Position], help="Anchor position")
    p_render.add_argument("--resolution", default="1080p", help="Preset (720p, 1080p, 4k, vertical) or WxH")
    p_render.add_argument("--fps", type=int, default=30, help="Frame rate for animated exports")
    p_render.add_argument("--in-dur", type=float, default=0.65, help="Entrance animation duration in seconds")
    p_render.add_argument("--hold", type=float, default=3.2, help="Hold duration in seconds")
    p_render.add_argument("--out-dur", type=float, default=0.5, help="Exit animation duration in seconds")
    p_render.add_argument("--safe-margin", type=float, default=5.0, help="Title-safe margin percentage")
    p_render.add_argument("--accent", default=None, help="Override theme accent hex color (e.g. #F59E0B)")
    p_render.add_argument("--bg", default=None, help="Solid background hex color (e.g. #00B140 for chroma key)")
    p_render.add_argument("--backdrop", default=None, choices=["studio", "archival", "broadcast"], help="Composite over a cinematic backdrop")
    p_render.add_argument("--scale", type=float, default=1.0, help="Graphic scale multiplier (0.25 - 3.0)")
    p_render.add_argument("--time", type=float, default=None, help="Specific timestamp in seconds for PNG export")
    p_render.add_argument("-o", "--output", required=True, help="Output file path (.png, .gif, .mp4, .webm, .mov)")

    # batch
    p_batch = sub.add_parser("batch", help="Render multiple lower-thirds from a JSON manifest")
    p_batch.add_argument("manifest", help="Path to JSON file containing a list of render job objects")
    p_batch.add_argument("-d", "--output-dir", default=".", help="Base output directory for relative paths")

    # studio
    p_studio = sub.add_parser("studio", help="Launch the local dark-mode Studio Web UI")
    p_studio.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    p_studio.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")

    # list
    sub.add_parser("list", help="List available themes, layouts, animations, and resolution presets")

    # proof-sheet
    p_proof = sub.add_parser("proof-sheet", help="Generate the high-res multi-panel proof sheet PNG")
    p_proof.add_argument("-o", "--output", default="docs/proof-sheet.png", help="Output PNG path")

    # demo-gif
    p_demo = sub.add_parser("demo-gif", help="Generate the animated showcase demo GIF")
    p_demo.add_argument("-o", "--output", default="docs/demo.gif", help="Output GIF path")

    return parser


def _cmd_render(args: argparse.Namespace) -> int:
    w, h = parse_resolution(args.resolution)
    spec = LowerThirdSpec(
        title=args.title,
        subtitle=args.subtitle,
        kicker=args.kicker,
        meta=args.meta,
        secondary_title=args.secondary_title,
        secondary_subtitle=args.secondary_subtitle,
        secondary_meta=args.secondary_meta,
        theme=ThemeName(args.theme),
        layout=LayoutType(args.layout),
        animation=AnimationStyle(args.animation),
        position=Position(args.position),
        width=w,
        height=h,
        fps=args.fps,
        in_duration=args.in_dur,
        hold_duration=args.hold,
        out_duration=args.out_dur,
        safe_margin_pct=args.safe_margin,
        accent_color=args.accent,
        bg_color=args.bg,
        scale=args.scale,
    )
    out = export_lowerthird(spec, args.output, time_s=parse_time_s(args.time), backdrop_tone=args.backdrop)
    print(f"Exported: {out}")
    return 0


@dataclass(frozen=True)
class _BatchJob:
    spec: LowerThirdSpec
    output: Path
    time_s: float | None
    backdrop: str | None


def _parse_job(job: object, base_dir: Path) -> _BatchJob:
    if not isinstance(job, dict) or not isinstance(job.get("title"), str):
        raise ValueError("Expected an object with a title string")
    if not isinstance(job.get("output"), str) or not job["output"].strip():
        raise ValueError("Expected an output filename")
    for key in ("accent_color", "bg_color"):
        if job.get(key) is not None and not isinstance(job[key], str):
            raise ValueError(f"{key} must be a hex color string")
    backdrop = job.get("backdrop")
    if backdrop not in (None, "transparent", "studio", "archival", "broadcast"):
        raise ValueError(f"Unknown backdrop {backdrop!r}")
    fps = job.get("fps", 30)
    if isinstance(fps, bool) or not float(fps).is_integer():
        raise ValueError("FPS must be a whole number")

    w, h = parse_resolution(str(job.get("resolution", "1080p")))
    spec = LowerThirdSpec(
        title=str(job["title"]),
        subtitle=str(job.get("subtitle", "")),
        kicker=str(job.get("kicker", "")),
        meta=str(job.get("meta", "")),
        secondary_title=str(job.get("secondary_title", "")),
        secondary_subtitle=str(job.get("secondary_subtitle", "")),
        secondary_meta=str(job.get("secondary_meta", "")),
        theme=ThemeName(str(job.get("theme", "bbc-doc"))),
        layout=LayoutType(str(job.get("layout", "speaker"))),
        animation=AnimationStyle(str(job.get("animation", "spring-slide"))),
        position=Position(str(job.get("position", "bottom-left"))),
        width=w,
        height=h,
        fps=int(fps),
        in_duration=float(job.get("in_duration", 0.65)),
        hold_duration=float(job.get("hold_duration", 3.2)),
        out_duration=float(job.get("out_duration", 0.5)),
        safe_margin_pct=float(job.get("safe_margin_pct", 5.0)),
        accent_color=job.get("accent_color"),
        bg_color=job.get("bg_color"),
        scale=float(job.get("scale", 1.0)),
    )
    output = base_dir / job["output"]
    validate_export(spec, output)
    time_s = parse_time_s(job.get("time_s"))
    return _BatchJob(spec, output, time_s, None if backdrop == "transparent" else backdrop)


def _cmd_batch(args: argparse.Namespace) -> int:
    manifest = Path(args.manifest)
    rows = json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        raise ValueError("Batch manifest must be a JSON array of job objects")
    base_dir = Path(args.output_dir)
    jobs = []
    for index, row in enumerate(rows, start=1):
        try:
            jobs.append(_parse_job(row, base_dir))
        except (ValueError, TypeError, OverflowError, RuntimeError) as exc:
            raise ValueError(f"Job #{index}: {exc}") from exc

    with staged_batch(manifest, [job.output for job in jobs]) as paths:
        for index, (job, staged) in enumerate(zip(jobs, paths, strict=True), start=1):
            try:
                export_lowerthird(job.spec, staged, time_s=job.time_s, backdrop_tone=job.backdrop)
            except (ValueError, RuntimeError, OSError, OverflowError) as exc:
                raise RuntimeError(f"Job #{index} ({job.output}) failed: {exc}") from exc

    for index, job in enumerate(jobs, start=1):
        print(f"[{index}/{len(jobs)}] Exported: {job.output}")
    return 0


def _cmd_list() -> int:
    print("Themes:")
    for key, cfg in THEMES.items():
        print(f"  {key.value:<16} {cfg.label} — {cfg.description}")
    print()
    print("Layouts:")
    print("  " + ", ".join(x.value for x in LayoutType))
    print()
    print("Animations:")
    print("  " + ", ".join(a.value for a in AnimationStyle))
    print()
    print("Positions:")
    print("  " + ", ".join(p.value for p in Position))
    print()
    print("Resolution Presets:")
    for name, (w, h) in RESOLUTION_PRESETS.items():
        print(f"  {name:<10} {w}x{h}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command in ("render", "batch"):
        try:
            return _cmd_render(args) if args.command == "render" else _cmd_batch(args)
        except (ValueError, RuntimeError, OSError, OverflowError) as exc:
            parser.error(str(exc))
    if args.command == "studio":
        run_studio(host=args.host, port=args.port)
        return 0
    if args.command == "list":
        return _cmd_list()
    if args.command == "proof-sheet":
        out = export_proof_sheet(args.output)
        print(f"Exported proof sheet: {out}")
        return 0
    if args.command == "demo-gif":
        out = export_demo_gif(args.output)
        print(f"Exported demo GIF: {out}")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
