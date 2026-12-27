"""Core data models and enums for lowerthird."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum


class ThemeName(str, Enum):
    BBC_DOC = "bbc-doc"
    NHK_CHRONICLE = "nhk-chronicle"
    VOX_EXPLAINER = "vox-explainer"
    ARCHIVAL_SERIF = "archival-serif"
    MINIMAL_GLASS = "minimal-glass"
    BREAKING_NEWS = "breaking-news"


class LayoutType(str, Enum):
    SPEAKER = "speaker"
    CHAPTER = "chapter"
    CITATION = "citation"
    DUAL_SPEAKER = "dual-speaker"
    LOCATION_STAMP = "location-stamp"


class AnimationStyle(str, Enum):
    SPRING_SLIDE = "spring-slide"
    WIPE_MASK = "wipe-mask"
    BAR_EXPAND = "bar-expand"
    STAGGER_REVEAL = "stagger-reveal"


class Position(str, Enum):
    BOTTOM_LEFT = "bottom-left"
    BOTTOM_CENTER = "bottom-center"
    BOTTOM_RIGHT = "bottom-right"
    TOP_LEFT = "top-left"
    TOP_RIGHT = "top-right"
    CENTER = "center"


RESOLUTION_PRESETS: dict[str, tuple[int, int]] = {
    "720p": (1280, 720),
    "1080p": (1920, 1080),
    "4k": (3840, 2160),
    "vertical": (1080, 1920),
    "square": (1080, 1080),
}


def parse_resolution(value: str) -> tuple[int, int]:
    """Parse a resolution preset ('1080p', '4k', 'vertical') or 'WxH' string."""
    key = value.strip().lower()
    if key in RESOLUTION_PRESETS:
        return RESOLUTION_PRESETS[key]
    if "x" in key:
        parts = key.split("x", 1)
        try:
            w, h = int(parts[0]), int(parts[1])
            if w >= 320 and h >= 180:
                return (w, h)
        except ValueError as exc:
            raise ValueError(f"Invalid resolution '{value}': expected preset or WxH") from exc
    raise ValueError(
        f"Invalid resolution '{value}'. Valid presets: {', '.join(RESOLUTION_PRESETS)} or WxH."
    )


def parse_time_s(value: float | str | None) -> float | None:
    """Keep an explicit zero distinct from an unspecified still-frame time."""
    if value is None:
        return None
    timestamp = float(value)
    if not math.isfinite(timestamp):
        raise ValueError("Frame time must be finite")
    return timestamp


def parse_hex_color(value: str, alpha: int = 255) -> tuple[int, int, int, int]:
    """Parse '#RRGGBB' or '#RRGGBBAA' into an RGBA 4-tuple."""
    raw = value.strip().lstrip("#")
    if len(raw) == 6:
        r = int(raw[0:2], 16)
        g = int(raw[2:4], 16)
        b = int(raw[4:6], 16)
        return (r, g, b, alpha)
    if len(raw) == 8:
        r = int(raw[0:2], 16)
        g = int(raw[2:4], 16)
        b = int(raw[4:6], 16)
        a = int(raw[6:8], 16)
        return (r, g, b, a)
    raise ValueError(f"Invalid hex color '{value}': expected #RRGGBB or #RRGGBBAA")


@dataclass(slots=True)
class LowerThirdSpec:
    """Complete specification for rendering a lower-third graphic or animation."""

    title: str
    subtitle: str = ""
    kicker: str = ""
    meta: str = ""
    secondary_title: str = ""
    secondary_subtitle: str = ""
    secondary_meta: str = ""
    theme: ThemeName = ThemeName.BBC_DOC
    layout: LayoutType = LayoutType.SPEAKER
    animation: AnimationStyle = AnimationStyle.SPRING_SLIDE
    position: Position = Position.BOTTOM_LEFT
    width: int = 1920
    height: int = 1080
    fps: int = 30
    in_duration: float = 0.65
    hold_duration: float = 3.2
    out_duration: float = 0.5
    safe_margin_pct: float = 5.0
    accent_color: str | None = None
    bg_color: str | None = None
    scale: float = 1.0

    def __post_init__(self) -> None:
        if isinstance(self.theme, str):
            self.theme = ThemeName(self.theme)
        if isinstance(self.layout, str):
            self.layout = LayoutType(self.layout)
        if isinstance(self.animation, str):
            self.animation = AnimationStyle(self.animation)
        if isinstance(self.position, str):
            self.position = Position(self.position)
        if self.width < 320 or self.height < 180:
            raise ValueError(f"Canvas dimensions too small: {self.width}x{self.height}")
        if not 1 <= self.fps <= 120:
            raise ValueError(f"FPS must be between 1 and 120, got {self.fps}")
        if not math.isfinite(self.total_duration * self.fps) or min(
            self.in_duration, self.hold_duration, self.out_duration
        ) < 0:
            raise ValueError("Durations must be finite and non-negative")
        if not 0 <= self.safe_margin_pct < 50:
            raise ValueError("Safe margin must be at least 0 and less than 50 percent")
        if not 0.25 <= self.scale <= 3.0:
            raise ValueError(f"Scale must be between 0.25 and 3.0, got {self.scale}")
        if self.accent_color is not None:
            parse_hex_color(self.accent_color)
        if self.bg_color is not None:
            parse_hex_color(self.bg_color)

    @property
    def total_duration(self) -> float:
        return self.in_duration + self.hold_duration + self.out_duration

    @property
    def peak_time(self) -> float:
        """Timestamp in the middle of the fully visible hold phase."""
        return self.in_duration + self.hold_duration * 0.5

    @property
    def total_frames(self) -> int:
        return max(1, round(self.total_duration * self.fps))
