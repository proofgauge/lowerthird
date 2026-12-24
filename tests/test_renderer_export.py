"""Tests for RGBA rendering, multi-format exports, CLI, and Studio Web UI."""

from __future__ import annotations

import json
import threading
import urllib.request
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from lowerthird.cli import main as cli_main
from lowerthird.exporter import export_lowerthird, export_proof_sheet
from lowerthird.models import AnimationStyle, LayoutType, LowerThirdSpec, Position, ThemeName
from lowerthird.renderer import render_frame, render_on_backdrop
from lowerthird.studio import create_studio_server


@pytest.mark.parametrize("theme", list(ThemeName))
def test_render_all_themes_preserve_alpha(theme: ThemeName) -> None:
    spec = LowerThirdSpec(
        title="Dr. Eleanor Vance",
        subtitle="Senior Fellow, Oxford",
        kicker="INTERVIEW",
        meta="1954",
        theme=theme,
        width=960,
        height=540,
    )
    img = render_frame(spec)
    assert img.mode == "RGBA"
    assert img.size == (960, 540)
    arr = np.array(img)
    # Top-right corner should be transparent (alpha == 0)
    assert arr[5, 950, 3] == 0
    # Graphic area should have non-zero opaque pixels
    assert np.count_nonzero(arr[:, :, 3] > 200) > 5000


@pytest.mark.parametrize("layout", list(LayoutType))
def test_render_all_layouts(layout: LayoutType) -> None:
    spec = LowerThirdSpec(
        title="Codex Sinaiticus",
        subtitle="British Library Add. MS 43725",
        kicker="ARCHIVE",
        meta="c. 350 CE",
        secondary_title="Dr. Claire Moreau",
        secondary_subtitle="Louvre Near East Dept.",
        secondary_meta="Guest",
        layout=layout,
        width=1280,
        height=720,
    )
    img = render_frame(spec)
    assert img.size == (1280, 720)
    arr = np.array(img)
    assert np.count_nonzero(arr[:, :, 3] > 180) > 3000


@pytest.mark.parametrize("pos", list(Position))
def test_render_all_positions_and_vertical(pos: Position) -> None:
    spec = LowerThirdSpec(
        title="Kyoto National Museum",
        subtitle="October 12, 2026",
        position=pos,
        width=540,
        height=960,
    )
    img = render_frame(spec)
    assert img.size == (540, 960)
    assert np.count_nonzero(np.array(img)[:, :, 3] > 150) > 1500


def test_japanese_bilingual_rendering() -> None:
    spec = LowerThirdSpec(
        title="第三章　沈黙の石碑",
        subtitle="紀元前8世紀の碑文をめぐる調査",
        kicker="歴史ドキュメント",
        theme=ThemeName.NHK_CHRONICLE,
        layout=LayoutType.CHAPTER,
        width=960,
        height=540,
    )
    img = render_on_backdrop(render_frame(spec), tone="broadcast")
    assert img.size == (960, 540)
    assert img.mode == "RGBA"


def test_export_png_gif_mp4_webm_mov(tmp_path: Path) -> None:
    spec = LowerThirdSpec(
        title="Prof. Kenji Sato",
        subtitle="Paleography · Kyoto University",
        kicker="EXPERT",
        theme=ThemeName.BBC_DOC,
        animation=AnimationStyle.WIPE_MASK,
        width=640,
        height=360,
        fps=12,
        in_duration=0.25,
        hold_duration=0.35,
        out_duration=0.2,
    )

    png_out = export_lowerthird(spec, tmp_path / "out.png")
    assert png_out.is_file() and png_out.stat().st_size > 1000
    with Image.open(png_out) as im:
        assert im.mode == "RGBA"

    gif_out = export_lowerthird(spec, tmp_path / "out.gif")
    assert gif_out.is_file() and gif_out.stat().st_size > 2000
    with Image.open(gif_out) as im:
        assert getattr(im, "is_animated", False)

    mp4_out = export_lowerthird(spec, tmp_path / "out.mp4")
    assert mp4_out.is_file() and mp4_out.stat().st_size > 2000

    webm_out = export_lowerthird(spec, tmp_path / "out.webm")
    assert webm_out.is_file() and webm_out.stat().st_size > 1500

    mov_out = export_lowerthird(spec, tmp_path / "out.mov")
    assert mov_out.is_file() and mov_out.stat().st_size > 2000


def test_export_proof_sheet(tmp_path: Path) -> None:
    out = export_proof_sheet(tmp_path / "proof.png")
    assert out.is_file()
    with Image.open(out) as im:
        assert im.width >= 1800 and im.height >= 1400


def test_cli_list_render_and_batch(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli_main(["list"]) == 0
    captured = capsys.readouterr().out
    assert "bbc-doc" in captured
    assert "breaking-news" in captured

    png_path = tmp_path / "cli.png"
    rc = cli_main([
        "render",
        "--title",
        "Rosetta Stone",
        "--subtitle",
        "British Museum EA24",
        "--theme",
        "archival-serif",
        "--layout",
        "citation",
        "--resolution",
        "720p",
        "-o",
        str(png_path),
    ])
    assert rc == 0
    assert png_path.is_file()

    manifest = tmp_path / "jobs.json"
    manifest.write_text(
        json.dumps([
            {"title": "Batch One", "subtitle": "Role A", "theme": "vox-explainer", "resolution": "720p", "output": "b1.png"},
            {"title": "Batch Two", "subtitle": "Role B", "theme": "minimal-glass", "resolution": "720p", "output": "b2.png"},
        ]),
        encoding="utf-8",
    )
    assert cli_main(["batch", str(manifest), "-d", str(tmp_path)]) == 0
    assert (tmp_path / "b1.png").is_file()
    assert (tmp_path / "b2.png").is_file()


def test_studio_server_endpoints() -> None:
    server = create_studio_server(host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"
        with urllib.request.urlopen(f"{base}/") as resp:
            assert resp.status == 200
            html = resp.read().decode("utf-8")
            assert "lowerthird" in html

        with urllib.request.urlopen(f"{base}/api/meta") as resp:
            meta = json.loads(resp.read().decode("utf-8"))
            assert len(meta["themes"]) == 6
            assert len(meta["layouts"]) == 5

        req = urllib.request.Request(
            f"{base}/api/preview",
            data=json.dumps({"title": "Studio Test", "theme": "bbc-doc", "resolution": "720p"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            assert resp.status == 200
            assert resp.headers.get("Content-Type") == "image/png"
            png_bytes = resp.read()
            assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"

        req_exp = urllib.request.Request(
            f"{base}/api/export",
            data=json.dumps({"title": "Studio Export", "theme": "minimal-glass", "resolution": "720p", "format": "png"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_exp) as resp:
            assert resp.status == 200
            assert resp.read()[:8] == b"\x89PNG\r\n\x1a\n"
    finally:
        server.shutdown()
        server.server_close()
