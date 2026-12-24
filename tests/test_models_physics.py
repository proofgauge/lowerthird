"""Tests for models, themes, fonts, and motion physics."""

from __future__ import annotations

import pytest

from lowerthird.fonts import contains_cjk, get_font, measure_text, truncate_to_width
from lowerthird.models import (
    AnimationStyle,
    LowerThirdSpec,
    ThemeName,
    parse_hex_color,
    parse_resolution,
)
from lowerthird.physics import compute_timeline_state, spring_overshoot
from lowerthird.themes import THEMES, get_theme


def test_parse_resolution_presets_and_custom() -> None:
    assert parse_resolution("1080p") == (1920, 1080)
    assert parse_resolution("4k") == (3840, 2160)
    assert parse_resolution("vertical") == (1080, 1920)
    assert parse_resolution("1600x900") == (1600, 900)
    with pytest.raises(ValueError):
        parse_resolution("badres")
    with pytest.raises(ValueError):
        parse_resolution("100x100")


def test_parse_hex_color() -> None:
    assert parse_hex_color("#E63946") == (230, 57, 70, 255)
    assert parse_hex_color("38BDF880") == (56, 189, 248, 128)
    with pytest.raises(ValueError):
        parse_hex_color("#123")


def test_spec_validation_and_properties() -> None:
    spec = LowerThirdSpec(title="Ada Lovelace", in_duration=0.5, hold_duration=2.0, out_duration=0.5, fps=30)
    assert spec.total_duration == pytest.approx(3.0)
    assert spec.peak_time == pytest.approx(1.5)
    assert spec.total_frames == 90

    with pytest.raises(ValueError):
        LowerThirdSpec(title="Bad", width=100, height=100)
    with pytest.raises(ValueError):
        LowerThirdSpec(title="Bad", fps=0)
    with pytest.raises(ValueError):
        LowerThirdSpec(title="Bad", scale=5.0)


def test_all_six_themes_registered_and_accent_override() -> None:
    assert len(THEMES) == 6
    for theme_name in ThemeName:
        cfg = get_theme(theme_name)
        assert cfg.name == theme_name
        overridden = get_theme(theme_name, accent_override="#10B981")
        assert overridden.accent == (16, 185, 129, 255)


def test_cjk_detection_and_truncation() -> None:
    assert contains_cjk("第三章　沈黙の石碑")
    assert not contains_cjk("Dr. Eleanor Vance")
    font = get_font("sans-bold", 28, "Hello World")
    w, h = measure_text("Hello World", font, tracking=1.5)
    assert w > 0 and h > 0
    clamped = truncate_to_width("A very long documentary speaker biography line that must fit", font, 160)
    assert clamped.endswith("…")
    cw, _ = measure_text(clamped, font)
    assert cw <= 160


def test_spring_overshoot_characteristics() -> None:
    assert spring_overshoot(0.0) == pytest.approx(0.0)
    assert spring_overshoot(1.0) == pytest.approx(1.0)
    mid_vals = [spring_overshoot(i / 40.0) for i in range(1, 40)]
    assert max(mid_vals) > 1.0  # genuine spring overshoot


@pytest.mark.parametrize("anim", list(AnimationStyle))
def test_timeline_phases(anim: AnimationStyle) -> None:
    s_in = compute_timeline_state(0.25, 0.6, 2.0, 0.5, anim)
    s_hold = compute_timeline_state(1.5, 0.6, 2.0, 0.5, anim)
    s_out = compute_timeline_state(2.85, 0.6, 2.0, 0.5, anim)

    assert s_in.phase == "in"
    assert s_hold.phase == "hold"
    assert s_hold.global_alpha == pytest.approx(1.0)
    assert s_hold.wipe_ratio == pytest.approx(1.0)
    assert s_out.phase == "out"
    assert 0.0 <= s_out.global_alpha <= 1.0
