"""Command-line interface for lowerthird."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from lowerthird.exporter import export_demo_gif, export_lowerthird, export_proof_sheet
from lowerthird.models import (
    RESOLUTION_PRESETS,
    AnimationStyle,
    LayoutType,
    LowerThirdSpec,
    Position,
    ThemeName,
    parse_resolution,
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
    out = export_lowerthird(spec, args.output, time_s=args.time, backdrop_tone=args.backdrop)
    print(f"Exported: {out}")
    return 0


def _cmd_batch(args: argparse.Namespace) -> int:
    manifest_path = Path(args.manifest)
    jobs = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(jobs, list):
        raise ValueError("Batch manifest must be a JSON array of job objects")
    base_dir = Path(args.output_dir)
    for idx, job in enumerate(jobs):
        if not isinstance(job, dict) or "title" not in job or "output" not in job:
            raise ValueError(f"Job #{idx} must be an object with 'title' and 'output' keys")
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
            fps=int(job.get("fps", 30)),
            in_duration=float(job.get("in_duration", 0.65)),
            hold_duration=float(job.get("hold_duration", 3.2)),
            out_duration=float(job.get("out_duration", 0.5)),
            safe_margin_pct=float(job.get("safe_margin_pct", 5.0)),
            accent_color=job.get("accent_color"),
            bg_color=job.get("bg_color"),
            scale=float(job.get("scale", 1.0)),
        )
        out_path = Path(job["output"])
        if not out_path.is_absolute():
            out_path = base_dir / out_path
        export_lowerthird(spec, out_path, backdrop_tone=job.get("backdrop"))
        print(f"[{idx + 1}/{len(jobs)}] Exported: {out_path}")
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
    if args.command == "render":
        return _cmd_render(args)
    if args.command == "batch":
        return _cmd_batch(args)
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
