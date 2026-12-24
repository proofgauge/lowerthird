"""lowerthird — Broadcast-grade animated lower-thirds, nameplates, chapter cards, and citation bars."""

from __future__ import annotations

from lowerthird.exporter import export_lowerthird, export_proof_sheet
from lowerthird.models import (
    RESOLUTION_PRESETS,
    AnimationStyle,
    LayoutType,
    LowerThirdSpec,
    Position,
    ThemeName,
    parse_resolution,
)
from lowerthird.renderer import render_frame, render_on_backdrop
from lowerthird.themes import THEMES, ThemeConfig, get_theme

__version__ = "1.0.0"

__all__ = [
    "__version__",
    "AnimationStyle",
    "LayoutType",
    "LowerThirdSpec",
    "Position",
    "RESOLUTION_PRESETS",
    "THEMES",
    "ThemeConfig",
    "ThemeName",
    "export_lowerthird",
    "export_proof_sheet",
    "get_theme",
    "parse_resolution",
    "render_frame",
    "render_on_backdrop",
]
