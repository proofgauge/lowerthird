"""Broadcast animation easing curves, spring physics, and timeline state."""

from __future__ import annotations

import math
from dataclasses import dataclass

from lowerthird.models import AnimationStyle


def clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


def ease_out_cubic(t: float) -> float:
    t = clamp01(t)
    return 1.0 - (1.0 - t) ** 3


def ease_in_cubic(t: float) -> float:
    t = clamp01(t)
    return t**3


def ease_out_expo(t: float) -> float:
    t = clamp01(t)
    return 1.0 if t >= 1.0 else 1.0 - 2.0 ** (-10.0 * t)


def ease_in_out_cubic(t: float) -> float:
    t = clamp01(t)
    if t < 0.5:
        return 4.0 * t * t * t
    return 1.0 - ((-2.0 * t + 2.0) ** 3) / 2.0


def spring_overshoot(t: float, stiffness: float = 11.5, damping: float = 5.4) -> float:
    """Underdamped spring curve: starts at 0, subtly overshoots ~1.04, settles smoothly at 1.0."""
    t = clamp01(t)
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    val = 1.0 - math.exp(-damping * t) * math.cos(stiffness * t)
    # Normalize endpoint so val(1.0) == 1.0 smoothly
    end_val = 1.0 - math.exp(-damping) * math.cos(stiffness)
    return val / end_val if abs(end_val) > 1e-6 else val


def sub_progress(t: float, start: float, end: float) -> float:
    """Map normalized timeline t into [0, 1] over [start, end]."""
    if end <= start:
        return 1.0 if t >= start else 0.0
    return clamp01((t - start) / (end - start))


@dataclass(frozen=True, slots=True)
class TimelineState:
    """Normalized animation state for all graphic sub-elements at a single frame."""

    bar_progress: float  # 0..1 (or slight overshoot)
    plate_progress: float  # 0..1+ (slide/wipe/expand)
    kicker_progress: float  # 0..1
    title_progress: float  # 0..1
    subtitle_progress: float  # 0..1
    meta_progress: float  # 0..1
    wipe_ratio: float  # 0..1 horizontal reveal mask ratio
    slide_offset_norm: float  # 0 = resting, negative = off to the left
    global_alpha: float  # 0..1
    phase: str  # "in" | "hold" | "out"


def compute_timeline_state(
    time_s: float,
    in_duration: float,
    hold_duration: float,
    out_duration: float,
    animation: AnimationStyle,
) -> TimelineState:
    """Compute broadcast motion-graphics state at timestamp time_s."""
    total = in_duration + hold_duration + out_duration
    t_clamped = max(0.0, min(time_s, total))

    # Determine phase & base normalized progress p in [0, 1]
    if in_duration > 0 and t_clamped < in_duration:
        phase = "in"
        p = t_clamped / in_duration
    elif t_clamped <= in_duration + hold_duration:
        phase = "hold"
        p = 1.0
    else:
        phase = "out"
        if out_duration > 0:
            p_out = (t_clamped - (in_duration + hold_duration)) / out_duration
            p = clamp01(1.0 - ease_in_cubic(p_out))
        else:
            p = 0.0

    if phase == "hold":
        return TimelineState(
            bar_progress=1.0,
            plate_progress=1.0,
            kicker_progress=1.0,
            title_progress=1.0,
            subtitle_progress=1.0,
            meta_progress=1.0,
            wipe_ratio=1.0,
            slide_offset_norm=0.0,
            global_alpha=1.0,
            phase="hold",
        )

    if phase == "out":
        # Clean, crisp exit tailored to the chosen style
        if animation == AnimationStyle.WIPE_MASK:
            return TimelineState(
                bar_progress=clamp01(p * 1.3),
                plate_progress=p,
                kicker_progress=p,
                title_progress=p,
                subtitle_progress=p,
                meta_progress=p,
                wipe_ratio=p,
                slide_offset_norm=0.0,
                global_alpha=clamp01(p * 1.2),
                phase="out",
            )
        return TimelineState(
            bar_progress=p,
            plate_progress=p,
            kicker_progress=p,
            title_progress=p,
            subtitle_progress=p,
            meta_progress=p,
            wipe_ratio=1.0,
            slide_offset_norm=-(1.0 - p) * 0.18,
            global_alpha=p,
            phase="out",
        )

    # Entrance phase ("in")
    if animation == AnimationStyle.SPRING_SLIDE:
        sp = spring_overshoot(p, stiffness=9.8, damping=5.2)
        bar_p = ease_out_expo(sub_progress(p, 0.0, 0.35))
        return TimelineState(
            bar_progress=bar_p,
            plate_progress=sp,
            kicker_progress=ease_out_cubic(sub_progress(p, 0.18, 0.65)),
            title_progress=ease_out_cubic(sub_progress(p, 0.25, 0.78)),
            subtitle_progress=ease_out_cubic(sub_progress(p, 0.38, 0.90)),
            meta_progress=ease_out_cubic(sub_progress(p, 0.48, 1.0)),
            wipe_ratio=1.0,
            slide_offset_norm=(sp - 1.0) * 0.32,
            global_alpha=ease_out_cubic(sub_progress(p, 0.0, 0.25)),
            phase="in",
        )

    if animation == AnimationStyle.WIPE_MASK:
        bar_p = ease_out_expo(sub_progress(p, 0.0, 0.30))
        wipe_p = ease_out_expo(sub_progress(p, 0.12, 0.95))
        return TimelineState(
            bar_progress=bar_p,
            plate_progress=wipe_p,
            kicker_progress=ease_out_cubic(sub_progress(p, 0.20, 0.65)),
            title_progress=ease_out_cubic(sub_progress(p, 0.28, 0.78)),
            subtitle_progress=ease_out_cubic(sub_progress(p, 0.38, 0.90)),
            meta_progress=ease_out_cubic(sub_progress(p, 0.48, 1.0)),
            wipe_ratio=wipe_p,
            slide_offset_norm=0.0,
            global_alpha=1.0,
            phase="in",
        )

    if animation == AnimationStyle.BAR_EXPAND:
        bar_p = ease_out_expo(sub_progress(p, 0.0, 0.38))
        wipe_p = ease_out_cubic(sub_progress(p, 0.28, 0.92))
        return TimelineState(
            bar_progress=bar_p,
            plate_progress=wipe_p,
            kicker_progress=ease_out_cubic(sub_progress(p, 0.36, 0.76)),
            title_progress=ease_out_cubic(sub_progress(p, 0.42, 0.86)),
            subtitle_progress=ease_out_cubic(sub_progress(p, 0.52, 0.95)),
            meta_progress=ease_out_cubic(sub_progress(p, 0.60, 1.0)),
            wipe_ratio=wipe_p,
            slide_offset_norm=0.0,
            global_alpha=clamp01(p * 3.0),
            phase="in",
        )

    # AnimationStyle.STAGGER_REVEAL
    return TimelineState(
        bar_progress=ease_out_expo(sub_progress(p, 0.0, 0.35)),
        plate_progress=ease_out_cubic(sub_progress(p, 0.05, 0.50)),
        kicker_progress=ease_out_cubic(sub_progress(p, 0.18, 0.55)),
        title_progress=ease_out_cubic(sub_progress(p, 0.30, 0.72)),
        subtitle_progress=ease_out_cubic(sub_progress(p, 0.48, 0.88)),
        meta_progress=ease_out_cubic(sub_progress(p, 0.62, 1.0)),
        wipe_ratio=1.0,
        slide_offset_norm=0.0,
        global_alpha=ease_out_cubic(sub_progress(p, 0.0, 0.35)),
        phase="in",
    )
