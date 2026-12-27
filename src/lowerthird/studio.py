"""Local dark-mode broadcast Studio Web UI for lowerthird (stdlib http.server)."""

from __future__ import annotations

import io
import json
import tempfile
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from lowerthird.exporter import export_lowerthird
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
from lowerthird.renderer import render_frame, render_on_backdrop
from lowerthird.themes import THEMES

STUDIO_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>lowerthird studio — Broadcast Lower-Third Composer</title>
<style>
:root { color-scheme: dark; }
  :root {
    --bg: #0b0f17;
    --panel: #111827;
    --panel-2: #182234;
    --border: rgba(255,255,255,0.09);
    --text: #f1f5f9;
    --muted: #94a3b8;
    --accent: #38bdf8;
    --accent-2: #e63946;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: var(--bg); color: var(--text); height: 100vh; display: flex; flex-direction: column;
  }
  header {
    display: flex; align-items: center; justify-content: space-between;
    padding: 12px 20px; background: var(--panel); border-bottom: 1px solid var(--border);
  }
  header .brand { font-weight: 800; font-size: 17px; letter-spacing: 0.02em; display: flex; align-items: center; gap: 10px; }
  header .pill { font-size: 11px; padding: 2px 8px; border-radius: 999px; background: rgba(56,189,248,0.14); color: var(--accent); font-weight: 600; }
  main { flex: 1; display: grid; grid-template-columns: 360px 1fr; overflow: hidden; }
  aside {
    background: var(--panel); border-right: 1px solid var(--border); padding: 16px;
    overflow-y: auto; display: flex; flex-direction: column; gap: 12px;
  }
  .group { display: flex; flex-direction: column; gap: 6px; }
  .row { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
  label { font-size: 11px; text-transform: uppercase; letter-spacing: 0.06em; color: var(--muted); font-weight: 600; }
  input, select {
    width: 100%; padding: 8px 10px; border-radius: 6px; border: 1px solid var(--border);
    background: var(--panel-2); color: var(--text); font-size: 13px; outline: none;
  }
  input:focus, select:focus { border-color: var(--accent); }
  input[type="color"] { padding: 2px 4px; height: 34px; cursor: pointer; }
  .stage {
    display: flex; flex-direction: column; align-items: center; justify-content: center;
    padding: 24px; gap: 16px; overflow: auto;
  }
  .preview-wrap {
    width: 100%; max-width: 1040px; border-radius: 10px; overflow: hidden;
    border: 1px solid var(--border); box-shadow: 0 20px 50px rgba(0,0,0,0.45);
    background-image: linear-gradient(45deg, #1b2230 25%, transparent 25%),
      linear-gradient(-45deg, #1b2230 25%, transparent 25%),
      linear-gradient(45deg, transparent 75%, #1b2230 75%),
      linear-gradient(-45deg, transparent 75%, #1b2230 75%);
    background-size: 20px 20px; background-position: 0 0, 0 10px, 10px -10px, -10px 0;
    background-color: #131924;
  }
  #previewImg { display: block; width: 100%; height: auto; }
  .toolbar {
    width: 100%; max-width: 1040px; display: flex; flex-wrap: wrap; align-items: center;
    justify-content: space-between; gap: 12px; background: var(--panel);
    padding: 12px 16px; border-radius: 8px; border: 1px solid var(--border);
  }
  .scrubber { display: flex; align-items: center; gap: 10px; flex: 1; min-width: 220px; }
  .scrubber input[type="range"] { flex: 1; }
  .actions { display: flex; gap: 8px; flex-wrap: wrap; }
  button {
    padding: 8px 14px; border-radius: 6px; border: 1px solid var(--border);
    background: var(--panel-2); color: var(--text); font-weight: 600; font-size: 13px; cursor: pointer;
  }
  button.primary { background: var(--accent); color: #08101c; border-color: transparent; }
  button:hover { filter: brightness(1.1); }
  .status { font-size: 12px; color: var(--muted); }
  .dual-box { display: none; padding: 10px; border-radius: 6px; border: 1px dashed var(--border); gap: 8px; flex-direction: column; }
  .dual-box.show { display: flex; }

@media (max-width: 900px) {
  body { height: auto; }
  header { flex-wrap: wrap; gap: 8px; padding: 12px 14px; }
  main { grid-template-columns: minmax(0, 1fr); overflow: visible; }
  aside, .stage { overflow: visible; padding: 14px; }
  .group, .row > *, .scrubber, input, select { min-width: 0; }
  .scrubber { flex-basis: 100%; }
  .actions button { min-height: 40px; }
  .status { overflow-wrap: anywhere; }
}
@media (max-width: 400px) {
  .row { grid-template-columns: minmax(0, 1fr); }
}
</style>
</head>
<body>
<header>
  <div class="brand">lowerthird <span class="pill">STUDIO v1.0</span></div>
  <div class="status" id="statusText">Ready</div>
</header>
<main>
  <aside>
    <div class="row">
      <div class="group">
        <label for="theme">Theme</label>
        <select id="theme">
          <option value="bbc-doc">bbc-doc</option>
          <option value="nhk-chronicle">nhk-chronicle</option>
          <option value="vox-explainer">vox-explainer</option>
          <option value="archival-serif">archival-serif</option>
          <option value="minimal-glass">minimal-glass</option>
          <option value="breaking-news">breaking-news</option>
        </select>
      </div>
      <div class="group">
        <label for="layout">Layout</label>
        <select id="layout">
          <option value="speaker">speaker</option>
          <option value="chapter">chapter</option>
          <option value="citation">citation</option>
          <option value="dual-speaker">dual-speaker</option>
          <option value="location-stamp">location-stamp</option>
        </select>
      </div>
    </div>
    <div class="row">
      <div class="group">
        <label for="animation">Animation</label>
        <select id="animation">
          <option value="spring-slide">spring-slide</option>
          <option value="wipe-mask">wipe-mask</option>
          <option value="bar-expand">bar-expand</option>
          <option value="stagger-reveal">stagger-reveal</option>
        </select>
      </div>
      <div class="group">
        <label for="position">Position</label>
        <select id="position">
          <option value="bottom-left">bottom-left</option>
          <option value="bottom-center">bottom-center</option>
          <option value="bottom-right">bottom-right</option>
          <option value="top-left">top-left</option>
          <option value="top-right">top-right</option>
          <option value="center">center</option>
        </select>
      </div>
    </div>
    <div class="group">
      <label for="kicker">Kicker / Eyebrow</label>
      <input id="kicker" value="HISTORIAN · ARCHIVE INTERVIEW" />
    </div>
    <div class="group">
      <label for="title">Primary Title / Name</label>
      <input id="title" value="Dr. Eleanor Vance" />
    </div>
    <div class="group">
      <label for="subtitle">Subtitle / Role</label>
      <input id="subtitle" value="Senior Fellow in Mediterranean Epigraphy, Oxford" />
    </div>
    <div class="group">
      <label for="meta">Meta (Org / Year / Ref)</label>
      <input id="meta" value="British Museum Expedition · 1954" />
    </div>
    <div class="dual-box" id="dualBox">
      <label for="secondary_title">Right Speaker (Dual Layout)</label>
      <input id="secondary_title" placeholder="Right speaker name" value="Dr. Claire Moreau" />
      <input id="secondary_subtitle" aria-label="Right speaker role" placeholder="Right speaker role" value="Louvre · Near East Dept." />
      <input id="secondary_meta" aria-label="Right speaker details" placeholder="Right speaker meta" value="Guest" />
    </div>
    <div class="row">
      <div class="group">
        <label for="resolution">Resolution</label>
        <select id="resolution">
          <option value="1080p">1080p (1920x1080)</option>
          <option value="720p">720p (1280x720)</option>
          <option value="4k">4K (3840x2160)</option>
          <option value="vertical">Vertical 9:16 (1080x1920)</option>
        </select>
      </div>
      <div class="group">
        <label for="backdrop">Preview Backdrop</label>
        <select id="backdrop">
          <option value="studio">Studio Dark</option>
          <option value="transparent">Transparent Alpha</option>
          <option value="archival">Archival Warm</option>
          <option value="broadcast">Broadcast Blue</option>
        </select>
      </div>
    </div>
    <div class="row">
      <div class="group">
        <label for="accent_color">Custom Accent (optional)</label>
        <input id="accent_color" placeholder="#E63946 (leave blank for theme)" />
      </div>
      <div class="group">
        <label for="scale">Scale</label>
        <input id="scale" type="number" step="0.05" min="0.5" max="2.5" value="1.0" />
      </div>
    </div>
  </aside>
  <section class="stage">
    <div class="preview-wrap">
      <img id="previewImg" alt="Live lower-third preview" />
    </div>
    <div class="toolbar">
      <div class="scrubber">
        <label for="timeSlider">Time</label>
        <input id="timeSlider" type="range" min="0" max="4.35" step="0.05" value="1.80" />
        <span id="timeVal" class="status">1.80s</span>
      </div>
      <div class="actions">
        <button class="primary" onclick="exportFile('png')">Export PNG</button>
        <button onclick="exportFile('gif')">Export GIF</button>
        <button onclick="exportFile('mp4')">Export MP4</button>
        <button onclick="exportFile('webm')">Export WebM Alpha</button>
      </div>
    </div>
  </section>
</main>
<script>
const ids = ["theme","layout","animation","position","kicker","title","subtitle","meta",
  "secondary_title","secondary_subtitle","secondary_meta","resolution","backdrop","accent_color","scale","timeSlider"];
let timer = null;

function gatherPayload() {
  return {
    theme: document.getElementById("theme").value,
    layout: document.getElementById("layout").value,
    animation: document.getElementById("animation").value,
    position: document.getElementById("position").value,
    kicker: document.getElementById("kicker").value,
    title: document.getElementById("title").value,
    subtitle: document.getElementById("subtitle").value,
    meta: document.getElementById("meta").value,
    secondary_title: document.getElementById("secondary_title").value,
    secondary_subtitle: document.getElementById("secondary_subtitle").value,
    secondary_meta: document.getElementById("secondary_meta").value,
    resolution: document.getElementById("resolution").value,
    backdrop: document.getElementById("backdrop").value,
    accent_color: document.getElementById("accent_color").value.trim() || null,
    scale: parseFloat(document.getElementById("scale").value) || 1.0,
    time_s: parseFloat(document.getElementById("timeSlider").value)
  };
}

async function refreshPreview() {
  const layout = document.getElementById("layout").value;
  document.getElementById("dualBox").classList.toggle("show", layout === "dual-speaker");
  document.getElementById("timeVal").textContent = parseFloat(document.getElementById("timeSlider").value).toFixed(2) + "s";
  document.getElementById("statusText").textContent = "Rendering preview...";
  try {
    const res = await fetch("/api/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(gatherPayload())
    });
    if (!res.ok) throw new Error(await res.text());
    const blob = await res.blob();
    const img = document.getElementById("previewImg");
    if (img.dataset.url) URL.revokeObjectURL(img.dataset.url);
    const url = URL.createObjectURL(blob);
    img.src = url;
    img.dataset.url = url;
    document.getElementById("statusText").textContent = "Preview updated";
  } catch (err) {
    document.getElementById("statusText").textContent = "Error: " + err.message;
  }
}

async function exportFile(fmt) {
  document.getElementById("statusText").textContent = "Exporting " + fmt.toUpperCase() + "...";
  try {
    const payload = gatherPayload();
    payload.format = fmt;
    const res = await fetch("/api/export", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    if (!res.ok) throw new Error(await res.text());
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "lowerthird-" + payload.theme + "." + fmt;
    a.click();
    document.getElementById("statusText").textContent = "Exported " + a.download;
  } catch (err) {
    document.getElementById("statusText").textContent = "Export error: " + err.message;
  }
}

for (const id of ids) {
  document.getElementById(id).addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(refreshPreview, 120);
  });
}
refreshPreview();
</script>
</body>
</html>
"""


def _spec_from_payload(payload: dict[str, Any], preview_cap: bool = False) -> LowerThirdSpec:
    w, h = parse_resolution(str(payload.get("resolution", "1080p")))
    if preview_cap and w > 1280:
        ratio = 1280.0 / float(w)
        w = 1280
        h = max(360, int(round(h * ratio)))
    return LowerThirdSpec(
        title=str(payload.get("title", "Dr. Eleanor Vance")),
        subtitle=str(payload.get("subtitle", "")),
        kicker=str(payload.get("kicker", "")),
        meta=str(payload.get("meta", "")),
        secondary_title=str(payload.get("secondary_title", "")),
        secondary_subtitle=str(payload.get("secondary_subtitle", "")),
        secondary_meta=str(payload.get("secondary_meta", "")),
        theme=ThemeName(str(payload.get("theme", "bbc-doc"))),
        layout=LayoutType(str(payload.get("layout", "speaker"))),
        animation=AnimationStyle(str(payload.get("animation", "spring-slide"))),
        position=Position(str(payload.get("position", "bottom-left"))),
        width=w,
        height=h,
        fps=int(payload.get("fps", 24 if payload.get("format") == "gif" else 30)),
        in_duration=float(payload.get("in_duration", 0.65)),
        hold_duration=float(payload.get("hold_duration", 3.2)),
        out_duration=float(payload.get("out_duration", 0.5)),
        safe_margin_pct=float(payload.get("safe_margin_pct", 5.0)),
        accent_color=payload.get("accent_color") or None,
        bg_color=payload.get("bg_color") or None,
        scale=float(payload.get("scale", 1.0)),
    )


class StudioHandler(BaseHTTPRequestHandler):
    """HTTP handler for lowerthird studio."""

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def _send_bytes(self, status: int, content_type: str, data: bytes, filename: str | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        parsed = json.loads(raw.decode("utf-8"))
        if not isinstance(parsed, dict):
            raise ValueError("JSON body must be an object")
        return parsed

    def do_GET(self) -> None:  # noqa: N802
        if self.path in ("/", "/index.html"):
            self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", STUDIO_HTML.encode("utf-8"))
            return
        if self.path == "/api/meta":
            meta = {
                "themes": [{"id": k.value, "label": v.label, "description": v.description} for k, v in THEMES.items()],
                "layouts": [x.value for x in LayoutType],
                "animations": [x.value for x in AnimationStyle],
                "positions": [x.value for x in Position],
                "resolutions": RESOLUTION_PRESETS,
            }
            self._send_bytes(HTTPStatus.OK, "application/json", json.dumps(meta).encode("utf-8"))
            return
        self._send_bytes(HTTPStatus.NOT_FOUND, "text/plain; charset=utf-8", b"Not Found")

    def do_POST(self) -> None:  # noqa: N802
        try:
            payload = self._read_json()
        except Exception as exc:
            self._send_bytes(HTTPStatus.BAD_REQUEST, "text/plain; charset=utf-8", str(exc).encode("utf-8"))
            return

        if self.path == "/api/preview":
            try:
                spec = _spec_from_payload(payload, preview_cap=True)
                frame = render_frame(spec, time_s=parse_time_s(payload.get("time_s")))
                backdrop = str(payload.get("backdrop", "studio"))
                if backdrop != "transparent" and spec.bg_color is None:
                    frame = render_on_backdrop(frame, tone=backdrop)
                buf = io.BytesIO()
                frame.save(buf, format="PNG")
                self._send_bytes(HTTPStatus.OK, "image/png", buf.getvalue())
            except Exception as exc:
                self._send_bytes(HTTPStatus.BAD_REQUEST, "text/plain; charset=utf-8", str(exc).encode("utf-8"))
            return

        if self.path == "/api/export":
            try:
                fmt = str(payload.get("format", "png")).lower().lstrip(".")
                if fmt not in ("png", "gif", "mp4", "webm", "mov"):
                    raise ValueError(f"Unsupported format: {fmt}")
                spec = _spec_from_payload(payload, preview_cap=False)
                backdrop = str(payload.get("backdrop", "studio"))
                tone = None if backdrop == "transparent" else backdrop
                with tempfile.TemporaryDirectory() as tmpdir:
                    out_path = Path(tmpdir) / f"export.{fmt}"
                    time_s = parse_time_s(payload.get("time_s")) if fmt == "png" else None
                    export_lowerthird(spec, out_path, time_s=time_s, backdrop_tone=tone)
                    data = out_path.read_bytes()
                mime = {
                    "png": "image/png",
                    "gif": "image/gif",
                    "mp4": "video/mp4",
                    "webm": "video/webm",
                    "mov": "video/quicktime",
                }[fmt]
                self._send_bytes(HTTPStatus.OK, mime, data, filename=f"lowerthird-{spec.theme.value}.{fmt}")
            except Exception as exc:
                self._send_bytes(HTTPStatus.BAD_REQUEST, "text/plain; charset=utf-8", str(exc).encode("utf-8"))
            return

        self._send_bytes(HTTPStatus.NOT_FOUND, "text/plain; charset=utf-8", b"Not Found")


def create_studio_server(host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    """Create and return a configured ThreadingHTTPServer for lowerthird studio."""
    return ThreadingHTTPServer((host, port), StudioHandler)


def run_studio(host: str = "127.0.0.1", port: int = 8765) -> None:
    """Start the local lowerthird Studio Web UI server."""
    server = create_studio_server(host=host, port=port)
    print(f"lowerthird studio running at http://{host}:{port}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
