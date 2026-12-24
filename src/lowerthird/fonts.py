"""Cross-platform and CJK-aware font resolution and text measurement."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

# Ordered candidate font paths for Linux (Debian/Ubuntu/Fedora), macOS, and Windows.
FONT_CANDIDATES: dict[str, list[str]] = {
    "sans-black": [
        "/usr/share/fonts/truetype/sand-box/google/Fira Sans/FiraSans-ExtraBold.ttf",
        "/usr/share/fonts/truetype/sand-box/custom/Source Sans Pro/SourceSansPro-Black.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Black.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ],
    "sans-bold": [
        "/usr/share/fonts/truetype/sand-box/google/Fira Sans/FiraSans-Bold.ttf",
        "/usr/share/fonts/truetype/sand-box/custom/Source Sans Pro/SourceSansPro-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "C:/Windows/Fonts/segoeuib.ttf",
    ],
    "sans-medium": [
        "/usr/share/fonts/truetype/sand-box/google/Fira Sans/FiraSans-Medium.ttf",
        "/usr/share/fonts/truetype/sand-box/custom/Source Sans Pro/SourceSansPro-Semibold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "C:/Windows/Fonts/segoeui.ttf",
    ],
    "sans-regular": [
        "/usr/share/fonts/truetype/sand-box/custom/Source Sans Pro/SourceSansPro-Regular.ttf",
        "/usr/share/fonts/truetype/sand-box/google/Fira Sans/FiraSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "C:/Windows/Fonts/segoeui.ttf",
    ],
    "serif-bold": [
        "/usr/share/fonts/truetype/sand-box/google/IBM Plex Serif/IBMPlexSerif-Bold.ttf",
        "/usr/share/fonts/truetype/sand-box/google/Playfair Display SC/PlayfairDisplaySC-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
        "/System/Library/Fonts/Supplemental/Georgia Bold.ttf",
        "C:/Windows/Fonts/georgiab.ttf",
    ],
    "serif-regular": [
        "/usr/share/fonts/truetype/sand-box/google/IBM Plex Serif/IBMPlexSerif-SemiBoldItalic.ttf",
        "/usr/share/fonts/truetype/sand-box/google/Inria Serif/InriaSerif-Italic.ttf",
        "/usr/share/fonts/truetype/sand-box/google/Noto Serif/NotoSerif-VariableFont_wdth,wght.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
        "/System/Library/Fonts/Supplemental/Georgia.ttf",
        "C:/Windows/Fonts/georgia.ttf",
    ],
    "serif-sc": [
        "/usr/share/fonts/truetype/sand-box/google/Cormorant SC/CormorantSC-Bold.ttf",
        "/usr/share/fonts/truetype/sand-box/google/Playfair Display SC/PlayfairDisplaySC-Bold.ttf",
        "/usr/share/fonts/truetype/sand-box/google/IBM Plex Serif/IBMPlexSerif-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
    ],
    "mono-bold": [
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        "/usr/share/fonts/truetype/sand-box/google/Geist Mono/GeistMono-VariableFont_wght.ttf",
        "/usr/share/fonts/truetype/sand-box/google/Roboto Mono/RobotoMono-Italic-VariableFont_wght.ttf",
        "/System/Library/Fonts/Menlo.ttc",
    ],
    "cjk-serif-bold": [
        "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/System/Library/Fonts/ヒラギノ明朝 ProN.ttc",
    ],
    "cjk-serif-regular": [
        "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/System/Library/Fonts/ヒラギノ明朝 ProN.ttc",
    ],
    "cjk-sans-bold": [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc",
        "/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc",
    ],
    "cjk-sans-regular": [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
        "/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc",
    ],
}


def contains_cjk(text: str) -> bool:
    """Return True if text contains CJK / Japanese / Korean characters."""
    for ch in text:
        code = ord(ch)
        if (
            0x3000 <= code <= 0x30FF  # CJK punctuation, Hiragana, Katakana
            or 0x3400 <= code <= 0x4DBF  # CJK Extension A
            or 0x4E00 <= code <= 0x9FFF  # CJK Unified Ideographs
            or 0xF900 <= code <= 0xFAFF  # CJK Compatibility Ideographs
            or 0xFF00 <= code <= 0xFFEF  # Fullwidth forms
            or 0xAC00 <= code <= 0xD7AF  # Hangul
        ):
            return True
    return False


def _resolve_role_for_text(role: str, text: str) -> str:
    if not contains_cjk(text):
        return role
    is_serif = "serif" in role
    is_bold = any(tag in role for tag in ("bold", "black", "sc"))
    if is_serif:
        return "cjk-serif-bold" if is_bold else "cjk-serif-regular"
    return "cjk-sans-bold" if is_bold else "cjk-sans-regular"


@lru_cache(maxsize=256)
def _load_font_cached(role: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = FONT_CANDIDATES.get(role, FONT_CANDIDATES["sans-regular"])
    for path_str in candidates:
        p = Path(path_str)
        if p.is_file():
            try:
                return ImageFont.truetype(str(p), size=size)
            except OSError:
                continue
    return ImageFont.load_default(size=size)


def get_font(role: str, size: int, text: str = "") -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load the best matching font for the given role, size, and script."""
    effective_role = _resolve_role_for_text(role, text)
    return _load_font_cached(effective_role, max(8, int(round(size))))


_SCRATCH_DRAW = ImageDraw.Draw(Image.new("RGBA", (16, 16)))


def measure_text(
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    tracking: float = 0.0,
) -> tuple[int, int]:
    """Measure (width, height) of single-line text with optional letter-spacing (tracking)."""
    if not text:
        return (0, 0)
    if tracking <= 0.0 or contains_cjk(text):
        bbox = _SCRATCH_DRAW.textbbox((0, 0), text, font=font, anchor="la")
        return (max(0, int(round(bbox[2] - bbox[0]))), max(0, int(round(bbox[3] - bbox[1]))))
    total_w = 0.0
    max_h = 0
    for idx, ch in enumerate(text):
        bbox = _SCRATCH_DRAW.textbbox((0, 0), ch, font=font, anchor="la")
        adv = _SCRATCH_DRAW.textlength(ch, font=font)
        total_w += adv
        if idx < len(text) - 1:
            total_w += tracking
        max_h = max(max_h, int(round(bbox[3] - bbox[1])))
    return (max(0, int(round(total_w))), max_h)


def truncate_to_width(
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
    tracking: float = 0.0,
) -> str:
    """Truncate text with an ellipsis if it exceeds max_width."""
    if not text or max_width <= 0:
        return ""
    w, _ = measure_text(text, font, tracking=tracking)
    if w <= max_width:
        return text
    ellipsis = "…"
    lo, hi = 0, len(text)
    best = ellipsis
    while lo <= hi:
        mid = (lo + hi) // 2
        candidate = text[:mid].rstrip() + ellipsis
        cw, _ = measure_text(candidate, font, tracking=tracking)
        if cw <= max_width:
            best = candidate
            lo = mid + 1
        else:
            hi = mid - 1
    return best


def draw_tracked_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[float, float],
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: tuple[int, int, int, int],
    tracking: float = 0.0,
) -> None:
    """Draw single-line text with optional letter spacing and exact top-left alignment."""
    if not text:
        return
    x, y = xy
    if tracking <= 0.0 or contains_cjk(text):
        draw.text((x, y), text, font=font, fill=fill, anchor="la")
        return
    cursor_x = float(x)
    for ch in text:
        draw.text((cursor_x, y), ch, font=font, fill=fill, anchor="la")
        cursor_x += _SCRATCH_DRAW.textlength(ch, font=font) + tracking
