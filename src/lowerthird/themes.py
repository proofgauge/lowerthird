"""Broadcast theme definitions for lowerthird."""

from __future__ import annotations

from dataclasses import dataclass, replace

from lowerthird.models import ThemeName, parse_hex_color

RGBA = tuple[int, int, int, int]


@dataclass(frozen=True, slots=True)
class ThemeConfig:
    """Visual grammar for a broadcast lower-third theme."""

    name: ThemeName
    label: str
    description: str
    plate_bg: RGBA
    plate_bg_secondary: RGBA
    border_color: RGBA
    border_width: int
    accent: RGBA
    accent_secondary: RGBA
    kicker_bg: RGBA | None
    kicker_text: RGBA
    title_color: RGBA
    subtitle_color: RGBA
    meta_color: RGBA
    divider_color: RGBA
    shadow_color: RGBA
    shadow_offset: tuple[int, int]
    shadow_blur: int
    corner_radius: int
    bar_width: int
    title_font_role: str  # "sans-bold", "serif-bold", "sans-black", "serif-display"
    subtitle_font_role: str  # "sans-regular", "sans-medium", "serif-regular"
    kicker_font_role: str  # "sans-bold", "serif-sc", "mono-bold"
    uppercase_kicker: bool = True
    uppercase_title: bool = False
    parchment_grain: bool = False
    glass_sheen: bool = False
    slanted_kicker: bool = False
    double_frame: bool = False
    hard_shadow: bool = False
    corner_brackets: bool = False


THEMES: dict[ThemeName, ThemeConfig] = {
    ThemeName.BBC_DOC: ThemeConfig(
        name=ThemeName.BBC_DOC,
        label="BBC Documentary",
        description="Clean editorial obsidian plate with crimson accent pillar and crisp sans typography",
        plate_bg=(14, 18, 24, 236),
        plate_bg_secondary=(22, 28, 38, 232),
        border_color=(255, 255, 255, 28),
        border_width=1,
        accent=(230, 57, 70, 255),
        accent_secondary=(248, 113, 113, 255),
        kicker_bg=None,
        kicker_text=(244, 114, 122, 255),
        title_color=(248, 250, 252, 255),
        subtitle_color=(203, 213, 225, 255),
        meta_color=(148, 163, 184, 255),
        divider_color=(255, 255, 255, 36),
        shadow_color=(0, 0, 0, 145),
        shadow_offset=(0, 10),
        shadow_blur=18,
        corner_radius=3,
        bar_width=7,
        title_font_role="sans-bold",
        subtitle_font_role="sans-regular",
        kicker_font_role="sans-bold",
        uppercase_kicker=True,
    ),
    ThemeName.NHK_CHRONICLE: ThemeConfig(
        name=ThemeName.NHK_CHRONICLE,
        label="NHK Chronicle",
        description="Refined Japanese/bilingual documentary indigo glass with champagne-gold hairline and brackets",
        plate_bg=(12, 20, 35, 232),
        plate_bg_secondary=(19, 30, 50, 226),
        border_color=(212, 175, 55, 95),
        border_width=1,
        accent=(212, 175, 55, 255),
        accent_secondary=(236, 208, 120, 255),
        kicker_bg=None,
        kicker_text=(228, 198, 104, 255),
        title_color=(248, 246, 240, 255),
        subtitle_color=(210, 218, 230, 255),
        meta_color=(158, 172, 194, 255),
        divider_color=(212, 175, 55, 115),
        shadow_color=(4, 8, 18, 155),
        shadow_offset=(0, 10),
        shadow_blur=20,
        corner_radius=2,
        bar_width=4,
        title_font_role="serif-bold",
        subtitle_font_role="sans-regular",
        kicker_font_role="sans-medium",
        uppercase_kicker=False,
        corner_brackets=True,
    ),
    ThemeName.VOX_EXPLAINER: ThemeConfig(
        name=ThemeName.VOX_EXPLAINER,
        label="Vox Explainer",
        description="Bold geometric yellow & charcoal editorial plate with hard offset shadow",
        plate_bg=(24, 24, 27, 250),
        plate_bg_secondary=(39, 39, 42, 250),
        border_color=(255, 242, 0, 255),
        border_width=2,
        accent=(255, 242, 0, 255),
        accent_secondary=(250, 204, 21, 255),
        kicker_bg=(255, 242, 0, 255),
        kicker_text=(18, 18, 20, 255),
        title_color=(255, 255, 255, 255),
        subtitle_color=(228, 228, 231, 255),
        meta_color=(255, 242, 0, 235),
        divider_color=(255, 242, 0, 160),
        shadow_color=(255, 242, 0, 225),
        shadow_offset=(8, 8),
        shadow_blur=0,
        corner_radius=0,
        bar_width=10,
        title_font_role="sans-black",
        subtitle_font_role="sans-medium",
        kicker_font_role="sans-black",
        uppercase_kicker=True,
        hard_shadow=True,
    ),
    ThemeName.ARCHIVAL_SERIF: ThemeConfig(
        name=ThemeName.ARCHIVAL_SERIF,
        label="Archival Serif",
        description="Museum placard & historical manuscript vellum with sepia double hairline and classical serif",
        plate_bg=(243, 236, 222, 246),
        plate_bg_secondary=(233, 223, 204, 244),
        border_color=(120, 92, 60, 215),
        border_width=2,
        accent=(138, 90, 43, 255),
        accent_secondary=(176, 128, 72, 255),
        kicker_bg=None,
        kicker_text=(128, 78, 36, 255),
        title_color=(32, 24, 18, 255),
        subtitle_color=(68, 55, 42, 255),
        meta_color=(104, 86, 66, 255),
        divider_color=(138, 90, 43, 125),
        shadow_color=(20, 14, 8, 130),
        shadow_offset=(0, 8),
        shadow_blur=16,
        corner_radius=2,
        bar_width=5,
        title_font_role="serif-bold",
        subtitle_font_role="serif-regular",
        kicker_font_role="serif-sc",
        uppercase_kicker=True,
        parchment_grain=True,
        double_frame=True,
    ),
    ThemeName.MINIMAL_GLASS: ThemeConfig(
        name=ThemeName.MINIMAL_GLASS,
        label="Minimal Glass",
        description="Modern frosted translucent squircle pill with specular rim and cyan accent",
        plate_bg=(18, 24, 38, 188),
        plate_bg_secondary=(28, 37, 56, 178),
        border_color=(255, 255, 255, 68),
        border_width=1,
        accent=(56, 189, 248, 255),
        accent_secondary=(129, 140, 248, 255),
        kicker_bg=(56, 189, 248, 36),
        kicker_text=(125, 211, 252, 255),
        title_color=(248, 250, 252, 255),
        subtitle_color=(203, 213, 225, 245),
        meta_color=(148, 163, 184, 235),
        divider_color=(255, 255, 255, 42),
        shadow_color=(2, 6, 23, 135),
        shadow_offset=(0, 12),
        shadow_blur=24,
        corner_radius=18,
        bar_width=5,
        title_font_role="sans-bold",
        subtitle_font_role="sans-regular",
        kicker_font_role="mono-bold",
        uppercase_kicker=True,
        glass_sheen=True,
    ),
    ThemeName.BREAKING_NEWS: ThemeConfig(
        name=ThemeName.BREAKING_NEWS,
        label="Breaking News",
        description="High-contrast broadcast ribbon with slanted crimson flag, bright headline plate, and dark sub-bar",
        plate_bg=(250, 251, 252, 252),
        plate_bg_secondary=(15, 23, 42, 248),
        border_color=(200, 16, 46, 255),
        border_width=0,
        accent=(200, 16, 46, 255),
        accent_secondary=(251, 191, 36, 255),
        kicker_bg=(200, 16, 46, 255),
        kicker_text=(255, 255, 255, 255),
        title_color=(15, 23, 42, 255),
        subtitle_color=(241, 245, 249, 255),
        meta_color=(251, 191, 36, 255),
        divider_color=(200, 16, 46, 255),
        shadow_color=(0, 0, 0, 160),
        shadow_offset=(0, 10),
        shadow_blur=18,
        corner_radius=0,
        bar_width=8,
        title_font_role="sans-black",
        subtitle_font_role="sans-medium",
        kicker_font_role="sans-black",
        uppercase_kicker=True,
        uppercase_title=True,
        slanted_kicker=True,
    ),
}


def get_theme(name: ThemeName | str, accent_override: str | None = None) -> ThemeConfig:
    """Retrieve a ThemeConfig, optionally overriding its accent color."""
    key = ThemeName(name) if isinstance(name, str) else name
    cfg = THEMES[key]
    if accent_override:
        rgba = parse_hex_color(accent_override)
        updates: dict[str, object] = {"accent": rgba}
        if cfg.kicker_bg is not None and cfg.name != ThemeName.MINIMAL_GLASS:
            updates["kicker_bg"] = rgba
        elif cfg.name == ThemeName.MINIMAL_GLASS:
            updates["kicker_bg"] = (rgba[0], rgba[1], rgba[2], 40)
            updates["kicker_text"] = rgba
        else:
            updates["kicker_text"] = rgba
        if cfg.hard_shadow:
            updates["shadow_color"] = (rgba[0], rgba[1], rgba[2], 225)
            updates["border_color"] = rgba
        cfg = replace(cfg, **updates)
    return cfg
