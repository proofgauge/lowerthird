"""Check Studio stills and decoded WebM pixels against lossless PNG exports."""

import io
import json
import shutil
import subprocess
from unittest.mock import Mock

import numpy as np
import pytest
from PIL import Image

from lowerthird import LowerThirdSpec, render_frame
from lowerthird.cli import main
from lowerthird.studio import StudioHandler


def _post(route, payload):
    """Run the actual handler with in-memory transport."""
    handler = object.__new__(StudioHandler)
    handler.path = "/api/" + route
    handler._read_json = Mock(return_value=payload.copy())
    handler._send_bytes = Mock()
    handler.do_POST()
    return handler._send_bytes.call_args.args


@pytest.mark.parametrize("time_s", [None, 0, 0.125, 1.8, 4.28])
def test_studio_png_uses_the_preview_time_and_margin(time_s):
    payload = {
        "title": "Open arcs",
        "theme": "minimal-glass",
        "resolution": "640x360",
        "format": "png",
        "backdrop": "transparent",
        "safe_margin_pct": 8,
    }
    if time_s is not None:
        payload["time_s"] = time_s
    spec = LowerThirdSpec(
        title="Open arcs",
        theme="minimal-glass",
        width=640,
        height=360,
        safe_margin_pct=8,
    )
    expected = render_frame(spec, time_s=time_s)
    for route in ("preview", "export"):
        status, mime, data = _post(route, payload)
        assert status == 200 and mime == "image/png"
        with Image.open(io.BytesIO(data)) as image:
            assert image.mode == "RGBA"
            assert image.size == expected.size
            assert image.tobytes() == expected.tobytes()


@pytest.mark.parametrize("route", ["preview", "export"])
def test_studio_rejects_nonfinite_time(route):
    status, _, error = _post(route, {"title": "Arcs", "time_s": "NaN"})
    assert status == 400
    assert b"finite" in error


def test_solid_background_override_also_applies_to_preview():
    payload = {
        "title": "Open arcs",
        "resolution": "640x360",
        "time_s": 0,
        "format": "png",
        "backdrop": "studio",
        "bg_color": "#1122337F",
    }
    for route in ("preview", "export"):
        status, _, data = _post(route, payload)
        assert status == 200
        with Image.open(io.BytesIO(data)) as frame:
            assert frame.getpixel((0, 0)) == (17, 34, 51, 127)


def _blend(rgba):
    alpha = rgba[..., 3:4] / 255.0
    return rgba[..., :3] * alpha + (71, 142, 199) * (1 - alpha)


def _bounds(rgba):
    y, x = np.where(rgba[..., 3] >= 128)
    return np.array((x.min(), y.min(), x.max(), y.max()))


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg tools required"
)
def test_batch_webm_matches_png_through_the_last_frame(tmp_path):
    settings = {
        "title": "Open arcs",
        "subtitle": "Main field",
        "theme": "minimal-glass",
        "resolution": "640x360",
        "position": "bottom-right",
        "fps": 20,
        "in_duration": 0.15,
        "hold_duration": 0.30,
        "out_duration": 0.15,
    }
    video = tmp_path / "overlay.webm"
    jobs = [dict(settings, output=video.name)]
    samples = [0, 1, 6, 11, 12]
    for index in samples:
        jobs.append(dict(settings, output=f"frame-{index}.png", time_s=index / 20))
    manifest = tmp_path / "jobs.json"
    manifest.write_text(json.dumps(jobs), encoding="utf-8")
    assert main(["batch", str(manifest), "-d", str(tmp_path)]) == 0

    metadata = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "frame=best_effort_timestamp_time:format=duration",
                "-of",
                "json",
                str(video),
            ],
            timeout=30,
        )
    )
    times = [float(f["best_effort_timestamp_time"]) for f in metadata["frames"]]
    assert times == pytest.approx([n / 20 for n in range(12)], abs=0.001)
    assert float(metadata["format"]["duration"]) == pytest.approx(0.6, abs=0.001)
    raw = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-c:v",
            "libvpx-vp9",
            "-i",
            str(video),
            "-vsync",
            "0",
            "-pix_fmt",
            "rgba",
            "-f",
            "rawvideo",
            "-",
        ],
        timeout=30,
    )
    frames = np.frombuffer(raw, dtype=np.uint8).reshape((12, 360, 640, 4))
    assert frames[0, ..., 3].max() <= 3

    for index in samples:
        with Image.open(tmp_path / f"frame-{index}.png") as image:
            png = np.asarray(image)
        alpha = png[..., 3]
        # The endpoint follows the last video frame by exactly one tick.
        if index in (0, 12):
            assert alpha.max() == 0
            continue
        webm = frames[index]
        if index == 6:
            assert tuple(_bounds(png)[2:]) == (607, 341)
        assert np.abs(_bounds(png) - _bounds(webm)).max() <= 1
        visible = alpha > 24
        semi = visible & (alpha < 239)
        assert semi.sum() > 100
        error = np.abs(_blend(png) - _blend(webm))
        assert error[visible].mean() < 7
        assert error[semi].mean() < 7
        if index == 11:
            previous = np.abs(_blend(png) - _blend(frames[index - 1]))
            assert error[visible].mean() < previous[visible].mean()
