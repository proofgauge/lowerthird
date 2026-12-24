"""Broadcast-grade RGBA compositor for lower-third graphics."""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from lowerthird.fonts import draw_tracked_text, get_font, measure_text, truncate_to_width
from lowerthird.models import LayoutType, LowerThirdSpec, Position, ThemeName, parse_hex_color
from lowerthird.physics import TimelineState, clamp01, compute_timeline_state
from lowerthird.themes import RGBA, ThemeConfig, get_theme


def _with_alpha(color: RGBA, mult: float) -> RGBA:
    return (color[0], color[1], color[2], max(0, min(255, int(round(color[3] * clamp01(mult))))))


def _scale_rgba_alpha(img: Image.Image, mult: float) -> Image.Image:
    mult = clamp01(mult)
    if mult >= 0.999:
        return img
    if mult <= 0.001:
        return Image.new("RGBA", img.size, (0, 0, 0, 0))
    arr = np.array(img, dtype=np.uint8)
    arr[:, :, 3] = np.clip(np.round(arr[:, :, 3].astype(np.float32) * mult), 0, 255).astype(np.uint8)
    return Image.fromarray(arr, mode="RGBA")


def _apply_wipe_mask(img: Image.Image, wipe_ratio: float, feather_px: int = 6) -> Image.Image:
    """Apply a crisp broadcast left-to-right horizontal wipe mask with subtle anti-aliased edge."""
    ratio = clamp01(wipe_ratio)
    if ratio >= 0.999:
        return img
    if ratio <= 0.001:
        return Image.new("RGBA", img.size, (0, 0, 0, 0))
    arr = np.array(img, dtype=np.uint8)
    w = arr.shape[1]
    cut = ratio * w
    xs = np.arange(w, dtype=np.float32)
    if feather_px > 0:
        mask = np.clip((cut - xs) / float(feather_px) + 0.5, 0.0, 1.0)
    else:
        mask = (xs <= cut).astype(np.float32)
    arr[:, :, 3] = np.round(arr[:, :, 3].astype(np.float32) * mask[None, :]).astype(np.uint8)
    return Image.fromarray(arr, mode="RGBA")


def _add_parchment_grain(plate: Image.Image, seed: int = 42) -> Image.Image:
    """Blend subtle deterministic archival paper grain onto the opaque area of a plate."""
    arr = np.array(plate, dtype=np.float32)
    h, w, _ = arr.shape
    rng = np.random.default_rng(seed)
    noise = rng.normal(0.0, 4.2, size=(h, w, 1)).astype(np.float32)
    # Faint warm horizontal laid-paper fibers
    y_idx = np.arange(h, dtype=np.float32)[:, None, None]
    fibers = np.sin(y_idx * 0.9) * 1.4
    alpha_mask = (arr[:, :, 3:4] > 0).astype(np.float32)
    arr[:, :, :3] = np.clip(arr[:, :, :3] + (noise + fibers) * alpha_mask, 0, 255)
    return Image.fromarray(arr.astype(np.uint8), mode="RGBA")


def _add_glass_sheen(plate: Image.Image, radius: int) -> Image.Image:
    """Add a subtle frosted top-edge specular gradient highlight inside a glass plate."""
    w, h = plate.size
    sheen = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    band_h = max(4, int(h * 0.42))
    grad = np.linspace(46.0, 0.0, band_h, dtype=np.float32)
    arr[:band_h, :, 0] = 255
    arr[:band_h, :, 1] = 255
    arr[:band_h, :, 2] = 255
    arr[:band_h, :, 3] = grad[:, None].astype(np.uint8)
    sheen = Image.fromarray(arr, mode="RGBA")
    # Clip sheen to the plate's alpha silhouette
    mask = plate.getchannel("A")
    out = plate.copy()
    out.paste(Image.alpha_composite(plate, sheen), (0, 0), mask)
    return out


def _draw_shadowed_plate(
    card_w: int,
    card_h: int,
    theme: ThemeConfig,
    u: float,
    pad: int,
) -> tuple[Image.Image, int, int]:
    """Create a padded RGBA layer with drop shadow + styled base plate.

    Returns (layer_image, plate_x0, plate_y0).
    """
    layer_w = card_w + pad * 2
    layer_h = card_h + pad * 2
    ox, oy = pad, pad
    radius = max(0, int(round(theme.corner_radius * u)))

    layer = Image.new("RGBA", (layer_w, layer_h), (0, 0, 0, 0))

    # 1. Shadow
    sx = int(round(theme.shadow_offset[0] * u))
    sy = int(round(theme.shadow_offset[1] * u))
    if theme.shadow_color[3] > 0:
        shadow_layer = Image.new("RGBA", (layer_w, layer_h), (0, 0, 0, 0))
        sdraw = ImageDraw.Draw(shadow_layer)
        box = [ox + sx, oy + sy, ox + card_w + sx, oy + card_h + sy]
        if radius > 0:
            sdraw.rounded_rectangle(box, radius=radius, fill=theme.shadow_color)
        else:
            sdraw.rectangle(box, fill=theme.shadow_color)
        blur_px = max(0, int(round(theme.shadow_blur * u)))
        if blur_px > 0 and not theme.hard_shadow:
            shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=blur_px))
        layer = Image.alpha_composite(layer, shadow_layer)

    # 2. Base plate
    plate = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
    pdraw = ImageDraw.Draw(plate)
    pbox = [0, 0, card_w - 1, card_h - 1]
    if radius > 0:
        pdraw.rounded_rectangle(pbox, radius=radius, fill=theme.plate_bg)
    else:
        pdraw.rectangle(pbox, fill=theme.plate_bg)

    if theme.parchment_grain:
        plate = _add_parchment_grain(plate)
    if theme.glass_sheen:
        plate = _add_glass_sheen(plate, radius)

    # 3. Borders & theme-specific ornaments
    pdraw = ImageDraw.Draw(plate)
    bw = max(0, int(round(theme.border_width * u)))
    if bw > 0 and theme.border_color[3] > 0:
        if radius > 0:
            pdraw.rounded_rectangle(pbox, radius=radius, outline=theme.border_color, width=bw)
        else:
            pdraw.rectangle(pbox, outline=theme.border_color, width=bw)

    if theme.double_frame:
        inset = max(4, int(round(6 * u)))
        inner_box = [inset, inset, card_w - 1 - inset, card_h - 1 - inset]
        pdraw.rectangle(inner_box, outline=_with_alpha(theme.border_color, 0.55), width=max(1, int(round(1 * u))))
        # Subtle museum corner ticks
        tick = max(6, int(round(10 * u)))
        tc = theme.accent
        tw = max(1, int(round(2 * u)))
        # Top-left & bottom-right archival corner accents
        pdraw.line([(inset, inset + tick), (inset, inset), (inset + tick, inset)], fill=tc, width=tw)
        pdraw.line(
            [
                (card_w - 1 - inset - tick, card_h - 1 - inset),
                (card_w - 1 - inset, card_h - 1 - inset),
                (card_w - 1 - inset, card_h - 1 - inset - tick),
            ],
            fill=tc,
            width=tw,
        )

    if theme.corner_brackets:
        br = max(8, int(round(13 * u)))
        bw_c = max(1, int(round(2 * u)))
        col = theme.accent
        # Top-right & bottom-right subtle gold documentary brackets
        pdraw.line([(card_w - 1 - br, 1), (card_w - 2, 1), (card_w - 2, br)], fill=col, width=bw_c)
        pdraw.line(
            [(card_w - 1 - br, card_h - 2), (card_w - 2, card_h - 2), (card_w - 2, card_h - 1 - br)],
            fill=col,
            width=bw_c,
        )

    layer.alpha_composite(plate, (ox, oy))
    return layer, ox, oy


def _draw_location_reticle(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    r: float,
    color: RGBA,
    width: int,
) -> None:
    """Draw a crisp documentary map-pin / crosshair reticle glyph."""
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=color, width=width)
    inner_r = max(2.0, r * 0.34)
    draw.ellipse([cx - inner_r, cy - inner_r, cx + inner_r, cy + inner_r], fill=color)
    tick = r * 0.55
    draw.line([(cx - r - tick, cy), (cx - r * 0.72, cy)], fill=color, width=width)
    draw.line([(cx + r * 0.72, cy), (cx + r + tick, cy)], fill=color, width=width)
    draw.line([(cx, cy - r - tick), (cx, cy - r * 0.72)], fill=color, width=width)
    draw.line([(cx, cy + r * 0.72), (cx, cy + r + tick)], fill=color, width=width)


def _render_breaking_news_card(
    spec: LowerThirdSpec,
    theme: ThemeConfig,
    state: TimelineState,
    u: float,
    max_w: int,
) -> tuple[Image.Image, int]:
    """Dedicated two-tier broadcast news ribbon renderer for breaking-news theme."""
    pad = int(round(32 * u))
    kicker_raw = spec.kicker.strip() or ("BREAKING NEWS" if spec.layout != LayoutType.LOCATION_STAMP else "LIVE REPORT")
    kicker_text = kicker_raw.upper() if theme.uppercase_kicker else kicker_raw
    title_raw = spec.title.strip()
    title_text = title_raw.upper() if theme.uppercase_title else title_raw
    sub_text = spec.subtitle.strip()
    meta_text = spec.meta.strip()

    f_kicker = get_font(theme.kicker_font_role, int(round(17 * u)), kicker_text)
    f_title = get_font(theme.title_font_role, int(round(36 * u)), title_text)
    f_sub = get_font(theme.subtitle_font_role, int(round(20 * u)), sub_text)
    f_meta = get_font("mono-bold", int(round(17 * u)), meta_text)

    px = int(round(24 * u))
    slant = int(round(18 * u))
    k_track = 1.6 * u

    kw, kh = measure_text(kicker_text, f_kicker, tracking=k_track)
    dot_space = int(round(18 * u))
    kicker_h = max(int(round(30 * u)), kh + int(round(12 * u)))
    kicker_w = min(max_w - slant, kw + dot_space + px * 2)

    inner_max = max(200, max_w - px * 2)
    title_text = truncate_to_width(title_text, f_title, inner_max)
    tw, th = measure_text(title_text, f_title)

    sub_line = sub_text
    if spec.layout == LayoutType.DUAL_SPEAKER and spec.secondary_title:
        right_chunk = spec.secondary_title.strip()
        if spec.secondary_subtitle:
            right_chunk += f" — {spec.secondary_subtitle.strip()}"
        sub_line = f"{sub_text}   |   {right_chunk}" if sub_text else right_chunk

    meta_w = 0
    if meta_text:
        mw, _ = measure_text(meta_text, f_meta, tracking=0.8 * u)
        meta_w = mw + int(round(28 * u))
    sub_text_clamped = truncate_to_width(sub_line, f_sub, max(120, inner_max - meta_w))
    sw, sh = measure_text(sub_text_clamped, f_sub)

    main_h = max(int(round(58 * u)), th + int(round(24 * u)))
    sub_h = max(int(round(40 * u)), sh + int(round(18 * u))) if (sub_text_clamped or meta_text) else 0
    card_w = min(max_w, max(kicker_w + slant + int(round(40 * u)), tw + px * 2 + int(round(16 * u)), sw + meta_w + px * 2))
    card_h = kicker_h + main_h + sub_h

    layer = Image.new("RGBA", (card_w + pad * 2, card_h + pad * 2), (0, 0, 0, 0))
    ox, oy = pad, pad

    # Shadow behind main + sub ribbon
    sx = int(round(theme.shadow_offset[0] * u))
    sy = int(round(theme.shadow_offset[1] * u))
    shadow = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shadow)
    sdraw.rectangle([ox + sx, oy + kicker_h + sy, ox + card_w + sx, oy + card_h + sy], fill=theme.shadow_color)
    blur_px = max(1, int(round(theme.shadow_blur * u)))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=blur_px))
    layer = Image.alpha_composite(layer, shadow)

    draw = ImageDraw.Draw(layer)

    # 1. Slanted crimson kicker flag
    flag_pts = [
        (ox, oy + kicker_h),
        (ox, oy),
        (ox + kicker_w, oy),
        (ox + kicker_w + slant, oy + kicker_h),
    ]
    draw.polygon(flag_pts, fill=theme.kicker_bg or theme.accent)
    # Live dot inside kicker flag
    dot_r = max(3, int(round(4.5 * u)))
    dot_cx = ox + int(round(18 * u))
    dot_cy = oy + kicker_h // 2
    draw.ellipse([dot_cx - dot_r, dot_cy - dot_r, dot_cx + dot_r, dot_cy + dot_r], fill=_with_alpha((255, 255, 255, 255), state.kicker_progress))
    draw_tracked_text(
        draw,
        (dot_cx + dot_r + int(round(10 * u)), oy + (kicker_h - kh) / 2.0 - int(round(1 * u))),
        kicker_text,
        f_kicker,
        _with_alpha(theme.kicker_text, state.kicker_progress),
        tracking=k_track,
    )

    # 2. Bright white main headline bar with left crimson accent pillar
    bar_w = max(4, int(round(theme.bar_width * u)))
    draw.rectangle([ox, oy + kicker_h, ox + card_w, oy + kicker_h + main_h], fill=theme.plate_bg)
    bar_h_now = int(round((main_h + sub_h) * clamp01(state.bar_progress)))
    if bar_h_now > 0:
        draw.rectangle([ox, oy + kicker_h, ox + bar_w, oy + kicker_h + bar_h_now], fill=theme.accent)

    t_y_shift = int(round((1.0 - state.title_progress) * 10 * u))
    draw_tracked_text(
        draw,
        (ox + bar_w + px * 0.75, oy + kicker_h + (main_h - th) / 2.0 - int(round(2 * u)) + t_y_shift),
        title_text,
        f_title,
        _with_alpha(theme.title_color, state.title_progress),
    )

    # 3. Dark navy sub-bar
    if sub_h > 0:
        sy0 = oy + kicker_h + main_h
        draw.rectangle([ox + bar_w, sy0, ox + card_w, sy0 + sub_h], fill=theme.plate_bg_secondary)
        s_y_shift = int(round((1.0 - state.subtitle_progress) * 8 * u))
        if sub_text_clamped:
            draw_tracked_text(
                draw,
                (ox + bar_w + px * 0.75, sy0 + (sub_h - sh) / 2.0 - int(round(1 * u)) + s_y_shift),
                sub_text_clamped,
                f_sub,
                _with_alpha(theme.subtitle_color, state.subtitle_progress),
            )
        if meta_text:
            mw, mh = measure_text(meta_text, f_meta, tracking=0.8 * u)
            draw_tracked_text(
                draw,
                (ox + card_w - px * 0.75 - mw, sy0 + (sub_h - mh) / 2.0 - int(round(1 * u))),
                meta_text,
                f_meta,
                _with_alpha(theme.meta_color, state.meta_progress),
                tracking=0.8 * u,
            )

    return layer, pad


def _render_standard_card(
    spec: LowerThirdSpec,
    theme: ThemeConfig,
    state: TimelineState,
    u: float,
    max_w: int,
) -> tuple[Image.Image, int]:
    """Render speaker, chapter, citation, dual-speaker, or location-stamp card."""
    pad = int(round(36 * u))
    layout = spec.layout
    bar_w = max(3, int(round(theme.bar_width * u)))
    pad_x = int(round(26 * u))
    pad_y = int(round(20 * u))
    inset_extra = int(round(10 * u)) if theme.double_frame else 0

    kicker_raw = spec.kicker.strip()
    if not kicker_raw:
        if layout == LayoutType.CITATION:
            kicker_raw = "ARCHIVE SOURCE"
        elif layout == LayoutType.CHAPTER:
            kicker_raw = "CHAPTER"
    kicker_text = kicker_raw.upper() if (kicker_raw and theme.uppercase_kicker) else kicker_raw
    title_raw = spec.title.strip()
    title_text = title_raw.upper() if (title_raw and (theme.uppercase_title or layout == LayoutType.LOCATION_STAMP)) else title_raw
    sub_text = spec.subtitle.strip()
    meta_text = spec.meta.strip()

    # Typography sizes per layout
    if layout == LayoutType.CHAPTER:
        sz_kicker, sz_title, sz_sub, sz_meta = 17, 46, 23, 16
    elif layout == LayoutType.CITATION:
        sz_kicker, sz_title, sz_sub, sz_meta = 15, 24, 20, 17
    elif layout == LayoutType.LOCATION_STAMP:
        sz_kicker, sz_title, sz_sub, sz_meta = 15, 30, 21, 16
    elif layout == LayoutType.DUAL_SPEAKER:
        sz_kicker, sz_title, sz_sub, sz_meta = 15, 32, 20, 16
    else:  # SPEAKER
        sz_kicker, sz_title, sz_sub, sz_meta = 16, 38, 22, 17

    f_kicker = get_font(theme.kicker_font_role, int(round(sz_kicker * u)), kicker_text)
    f_title = get_font(theme.title_font_role, int(round(sz_title * u)), title_text)
    f_sub = get_font(theme.subtitle_font_role, int(round(sz_sub * u)), sub_text)
    f_meta = get_font("mono-bold" if theme.name == ThemeName.MINIMAL_GLASS else theme.subtitle_font_role, int(round(sz_meta * u)), meta_text)

    k_track = (2.0 if theme.uppercase_kicker else 0.4) * u

    # --- CITATION HORIZONTAL STRIP ---
    if layout == LayoutType.CITATION:
        kw, kh = measure_text(kicker_text, f_kicker, tracking=k_track) if kicker_text else (0, 0)
        badge_px = int(round(12 * u))
        badge_w = (kw + badge_px * 2) if kicker_text else 0
        gap = int(round(16 * u))
        content_left = bar_w + pad_x + inset_extra
        avail = max(240, max_w - content_left - pad_x - inset_extra - badge_w - (gap if badge_w else 0))

        # Assemble inline right info
        right_parts = [p for p in (sub_text, meta_text) if p]
        right_str = "  ·  ".join(right_parts)
        f_right = get_font(theme.subtitle_font_role, int(round(sz_sub * u)), right_str)

        tw, th = measure_text(title_text, f_title)
        rw, rh = measure_text(right_str, f_right) if right_str else (0, 0)
        sep_w = int(round(24 * u)) if right_str else 0

        if tw + sep_w + rw > avail:
            # Clamp both proportionally so nothing ever clips
            t_budget = int(avail * 0.56)
            r_budget = avail - t_budget - sep_w
            title_text = truncate_to_width(title_text, f_title, t_budget)
            right_str = truncate_to_width(right_str, f_right, max(80, r_budget))
            tw, th = measure_text(title_text, f_title)
            rw, rh = measure_text(right_str, f_right) if right_str else (0, 0)

        card_w = min(max_w, content_left + badge_w + (gap if badge_w else 0) + tw + sep_w + rw + pad_x + inset_extra)
        row_h = max(kh + int(round(12 * u)), th, rh, int(round(32 * u)))
        card_h = row_h + int(round(24 * u)) + inset_extra * 2

        layer, ox, oy = _draw_shadowed_plate(card_w, card_h, theme, u, pad)
        draw = ImageDraw.Draw(layer)

        # Left accent bar
        bh = int(round(card_h * clamp01(state.bar_progress)))
        if bh > 0:
            bar_x = ox + (inset_extra if theme.double_frame else 0)
            bar_y0 = oy + (inset_extra if theme.double_frame else 0)
            bar_h_eff = max(1, bh - (inset_extra * 2 if theme.double_frame else 0))
            draw.rectangle([bar_x, bar_y0, bar_x + bar_w, bar_y0 + bar_h_eff], fill=theme.accent)

        cx = ox + content_left
        cy = oy + card_h / 2.0

        if kicker_text:
            bh_k = kh + int(round(10 * u))
            ky0 = int(round(cy - bh_k / 2.0))
            kbg = theme.kicker_bg or _with_alpha(theme.accent, 0.22)
            kfg = theme.kicker_text if theme.kicker_bg else theme.accent
            if theme.name == ThemeName.ARCHIVAL_SERIF:
                kbg = (62, 42, 26, 255)
                kfg = (245, 239, 226, 255)
            kr = max(0, int(round(min(theme.corner_radius, 6) * u)))
            draw.rounded_rectangle([cx, ky0, cx + badge_w, ky0 + bh_k], radius=kr, fill=_with_alpha(kbg, state.kicker_progress))
            draw_tracked_text(
                draw,
                (cx + badge_px, cy - kh / 2.0 - int(round(1 * u))),
                kicker_text,
                f_kicker,
                _with_alpha(kfg, state.kicker_progress),
                tracking=k_track,
            )
            cx += badge_w + gap

        draw_tracked_text(
            draw,
            (cx, cy - th / 2.0 - int(round(1 * u))),
            title_text,
            f_title,
            _with_alpha(theme.title_color, state.title_progress),
        )
        cx += tw

        if right_str:
            sep_x = cx + sep_w // 2
            sep_h = int(round(row_h * 0.58))
            draw.line(
                [(sep_x, cy - sep_h / 2.0), (sep_x, cy + sep_h / 2.0)],
                fill=_with_alpha(theme.divider_color, state.subtitle_progress),
                width=max(1, int(round(1.5 * u))),
            )
            draw_tracked_text(
                draw,
                (cx + sep_w, cy - rh / 2.0 - int(round(1 * u))),
                right_str,
                f_right,
                _with_alpha(theme.subtitle_color, state.subtitle_progress),
            )

        return layer, pad

    # --- DUAL-SPEAKER SPLIT ---
    if layout == LayoutType.DUAL_SPEAKER:
        right_title = spec.secondary_title.strip() or "Guest Speaker"
        right_sub = spec.secondary_subtitle.strip()
        right_meta = spec.secondary_meta.strip()

        f_rtitle = get_font(theme.title_font_role, int(round(sz_title * u)), right_title)
        f_rsub = get_font(theme.subtitle_font_role, int(round(sz_sub * u)), right_sub)
        f_rmeta = get_font(theme.subtitle_font_role, int(round(sz_meta * u)), right_meta)

        col_gap = int(round(36 * u))
        content_left = bar_w + pad_x + inset_extra
        half_max = max(180, (max_w - content_left - pad_x - inset_extra - col_gap) // 2)

        l_title = truncate_to_width(title_text, f_title, half_max)
        l_sub = truncate_to_width(sub_text, f_sub, half_max)
        l_meta = truncate_to_width(meta_text, f_meta, half_max)

        r_title = truncate_to_width(right_title, f_rtitle, half_max)
        r_sub = truncate_to_width(right_sub, f_rsub, half_max)
        r_meta = truncate_to_width(right_meta, f_rmeta, half_max)

        ltw, lth = measure_text(l_title, f_title)
        lsw, lsh = measure_text(l_sub, f_sub)
        lmw, lmh = measure_text(l_meta, f_meta)
        rtw, rth = measure_text(r_title, f_rtitle)
        rsw, rsh = measure_text(r_sub, f_rsub)
        rmw, rmh = measure_text(r_meta, f_rmeta)

        left_col_w = max(ltw, lsw, lmw, int(round(180 * u)))
        right_col_w = max(rtw, rsw, rmw, int(round(180 * u)))
        col_w = min(half_max, max(left_col_w, right_col_w))

        kw, kh = measure_text(kicker_text, f_kicker, tracking=k_track) if kicker_text else (0, 0)
        kicker_block_h = (kh + int(round(16 * u))) if kicker_text else 0
        title_h = max(lth, rth)
        sub_h = max(lsh, rsh)
        meta_h = max(lmh, rmh)

        gap_ts = int(round(12 * u)) if sub_h else 0
        gap_sm = int(round(8 * u)) if meta_h else 0
        body_h = title_h + gap_ts + sub_h + gap_sm + meta_h
        card_h = pad_y * 2 + inset_extra * 2 + kicker_block_h + body_h
        card_w = min(max_w, content_left + col_w * 2 + col_gap + pad_x + inset_extra)

        layer, ox, oy = _draw_shadowed_plate(card_w, card_h, theme, u, pad)
        draw = ImageDraw.Draw(layer)

        # Left accent bar
        bh = int(round(card_h * clamp01(state.bar_progress)))
        if bh > 0:
            bx = ox + (inset_extra if theme.double_frame else 0)
            by = oy + (inset_extra if theme.double_frame else 0)
            draw.rectangle([bx, by, bx + bar_w, by + max(1, bh - (inset_extra * 2 if theme.double_frame else 0))], fill=theme.accent)

        cur_y = oy + pad_y + inset_extra
        x_left = ox + content_left
        x_right = x_left + col_w + col_gap

        if kicker_text:
            draw_tracked_text(
                draw,
                (x_left, cur_y),
                kicker_text,
                f_kicker,
                _with_alpha(theme.kicker_text, state.kicker_progress),
                tracking=k_track,
            )
            cur_y += kicker_block_h

        # Center vertical divider
        div_x = x_left + col_w + col_gap // 2
        draw.line(
            [(div_x, cur_y), (div_x, cur_y + body_h)],
            fill=_with_alpha(theme.accent, 0.7 * state.bar_progress),
            width=max(2, int(round(2 * u))),
        )

        # Left speaker
        ty_shift = int(round((1.0 - state.title_progress) * 8 * u))
        sy_shift = int(round((1.0 - state.subtitle_progress) * 6 * u))
        draw_tracked_text(draw, (x_left, cur_y + ty_shift), l_title, f_title, _with_alpha(theme.title_color, state.title_progress))
        if l_sub:
            draw_tracked_text(draw, (x_left, cur_y + title_h + gap_ts + sy_shift), l_sub, f_sub, _with_alpha(theme.subtitle_color, state.subtitle_progress))
        if l_meta:
            draw_tracked_text(draw, (x_left, cur_y + title_h + gap_ts + sub_h + gap_sm), l_meta, f_meta, _with_alpha(theme.meta_color, state.meta_progress))

        # Right speaker
        draw_tracked_text(draw, (x_right, cur_y + ty_shift), r_title, f_rtitle, _with_alpha(theme.title_color, state.title_progress))
        if r_sub:
            draw_tracked_text(draw, (x_right, cur_y + title_h + gap_ts + sy_shift), r_sub, f_rsub, _with_alpha(theme.subtitle_color, state.subtitle_progress))
        if r_meta:
            draw_tracked_text(draw, (x_right, cur_y + title_h + gap_ts + sub_h + gap_sm), r_meta, f_rmeta, _with_alpha(theme.meta_color, state.meta_progress))

        return layer, pad

    # --- SPEAKER / CHAPTER / LOCATION-STAMP ---
    icon_space = int(round(40 * u)) if layout == LayoutType.LOCATION_STAMP else 0
    content_left = bar_w + pad_x + inset_extra + icon_space
    inner_max = max(200, max_w - content_left - pad_x - inset_extra)

    if kicker_text:
        kicker_text = truncate_to_width(kicker_text, f_kicker, inner_max - int(round(24 * u)), tracking=k_track)
    title_text = truncate_to_width(title_text, f_title, inner_max)
    sub_text = truncate_to_width(sub_text, f_sub, inner_max)
    meta_text = truncate_to_width(meta_text, f_meta, inner_max)

    kw, kh = measure_text(kicker_text, f_kicker, tracking=k_track) if kicker_text else (0, 0)
    tw, th = measure_text(title_text, f_title)
    sw, sh = measure_text(sub_text, f_sub) if sub_text else (0, 0)
    mw, mh = measure_text(meta_text, f_meta) if meta_text else (0, 0)

    kicker_pill_pad_x = int(round(10 * u)) if theme.kicker_bg else 0
    kicker_pill_pad_y = int(round(5 * u)) if theme.kicker_bg else 0
    kicker_dot_w = int(round(16 * u)) if (kicker_text and theme.kicker_bg is None and theme.name == ThemeName.BBC_DOC) else 0
    kicker_total_w = kw + kicker_pill_pad_x * 2 + kicker_dot_w
    kicker_h = (kh + kicker_pill_pad_y * 2) if kicker_text else 0

    gap_kt = int(round(12 * u)) if (kicker_text and title_text) else 0
    divider_h = int(round(18 * u)) if (sub_text or meta_text) else 0
    gap_sm = int(round(9 * u)) if (sub_text and meta_text) else 0

    content_w = max(kicker_total_w, tw, sw, mw, int(round(240 * u)))
    if layout == LayoutType.CHAPTER:
        content_w = max(content_w, int(round(420 * u)))

    card_w = min(max_w, content_left + content_w + pad_x + inset_extra)
    card_h = pad_y * 2 + inset_extra * 2 + kicker_h + gap_kt + th + divider_h + sh + gap_sm + mh

    layer, ox, oy = _draw_shadowed_plate(card_w, card_h, theme, u, pad)
    draw = ImageDraw.Draw(layer)

    # Left accent bar (animated growth)
    bh_full = card_h - (inset_extra * 2 if theme.double_frame else 0)
    bh_now = int(round(bh_full * clamp01(state.bar_progress)))
    if bh_now > 0:
        bx = ox + (inset_extra if theme.double_frame else 0)
        by = oy + (inset_extra if theme.double_frame else 0)
        if theme.name == ThemeName.MINIMAL_GLASS:
            # Floating vertical accent pill inside glass card
            pill_m = int(round(14 * u))
            pill_h = max(8, int(round((card_h - pill_m * 2) * clamp01(state.bar_progress))))
            draw.rounded_rectangle(
                [ox + int(round(12 * u)), oy + pill_m, ox + int(round(12 * u)) + bar_w, oy + pill_m + pill_h],
                radius=bar_w // 2,
                fill=theme.accent,
            )
        else:
            draw.rectangle([bx, by, bx + bar_w, by + bh_now], fill=theme.accent)

    # Optional location reticle glyph
    if layout == LayoutType.LOCATION_STAMP:
        rx = ox + bar_w + pad_x + inset_extra + int(round(14 * u))
        ry = oy + card_h / 2.0
        _draw_location_reticle(
            draw,
            rx,
            ry,
            r=11.0 * u,
            color=_with_alpha(theme.accent, state.bar_progress),
            width=max(1, int(round(2.0 * u))),
        )

    tx = ox + content_left
    cy = oy + pad_y + inset_extra

    # 1. Kicker
    if kicker_text:
        ky_shift = int(round((1.0 - state.kicker_progress) * 6 * u))
        if theme.kicker_bg is not None:
            kr = max(0, int(round(min(theme.corner_radius, 6) * u)))
            draw.rounded_rectangle(
                [tx, cy + ky_shift, tx + kw + kicker_pill_pad_x * 2, cy + kicker_h + ky_shift],
                radius=kr,
                fill=_with_alpha(theme.kicker_bg, state.kicker_progress),
            )
            draw_tracked_text(
                draw,
                (tx + kicker_pill_pad_x, cy + kicker_pill_pad_y + ky_shift - int(round(1 * u))),
                kicker_text,
                f_kicker,
                _with_alpha(theme.kicker_text, state.kicker_progress),
                tracking=k_track,
            )
        else:
            kx = tx
            if kicker_dot_w > 0:
                dr = max(3, int(round(4 * u)))
                dcy = cy + kh / 2.0 + ky_shift
                draw.rectangle([kx, dcy - dr, kx + dr * 2, dcy + dr], fill=_with_alpha(theme.accent, state.kicker_progress))
                kx += kicker_dot_w
            draw_tracked_text(
                draw,
                (kx, cy + ky_shift),
                kicker_text,
                f_kicker,
                _with_alpha(theme.kicker_text, state.kicker_progress),
                tracking=k_track,
            )
        cy += kicker_h + gap_kt

    # 2. Title
    ty_shift = int(round((1.0 - state.title_progress) * 10 * u))
    draw_tracked_text(
        draw,
        (tx, cy + ty_shift),
        title_text,
        f_title,
        _with_alpha(theme.title_color, state.title_progress),
    )
    cy += th

    # 3. Divider rule
    if divider_h > 0:
        rule_y = cy + divider_h // 2
        rule_len = int(round(min(content_w, max(tw, sw)) * clamp01(state.bar_progress)))
        if rule_len > 0:
            draw.line(
                [(tx, rule_y), (tx + rule_len, rule_y)],
                fill=_with_alpha(theme.divider_color, state.subtitle_progress),
                width=max(1, int(round((2.0 if layout == LayoutType.CHAPTER else 1.2) * u))),
            )
        cy += divider_h

    # 4. Subtitle
    if sub_text:
        sy_shift = int(round((1.0 - state.subtitle_progress) * 8 * u))
        draw_tracked_text(
            draw,
            (tx, cy + sy_shift),
            sub_text,
            f_sub,
            _with_alpha(theme.subtitle_color, state.subtitle_progress),
        )
        cy += sh + gap_sm

    # 5. Meta
    if meta_text:
        my_shift = int(round((1.0 - state.meta_progress) * 6 * u))
        draw_tracked_text(
            draw,
            (tx, cy + my_shift),
            meta_text,
            f_meta,
            _with_alpha(theme.meta_color, state.meta_progress),
        )

    return layer, pad


def render_frame(spec: LowerThirdSpec, time_s: float | None = None) -> Image.Image:
    """Render a single full-canvas RGBA frame of the lower-third at timestamp time_s."""
    t = spec.peak_time if time_s is None else time_s
    theme = get_theme(spec.theme, accent_override=spec.accent_color)
    state = compute_timeline_state(
        time_s=t,
        in_duration=spec.in_duration,
        hold_duration=spec.hold_duration,
        out_duration=spec.out_duration,
        animation=spec.animation,
    )

    canvas = Image.new("RGBA", (spec.width, spec.height), (0, 0, 0, 0))
    if spec.bg_color:
        bg_rgba = parse_hex_color(spec.bg_color)
        canvas = Image.new("RGBA", (spec.width, spec.height), bg_rgba)

    if state.global_alpha <= 0.002:
        return canvas

    u = (min(spec.width, spec.height) / 1080.0) * spec.scale
    margin_x = int(round(spec.width * (spec.safe_margin_pct / 100.0)))
    margin_y = int(round(spec.height * (spec.safe_margin_pct / 100.0)))
    max_card_w = max(280, spec.width - margin_x * 2)

    if theme.name == ThemeName.BREAKING_NEWS and spec.layout != LayoutType.CITATION:
        card_img, pad = _render_breaking_news_card(spec, theme, state, u, max_card_w)
    else:
        card_img, pad = _render_standard_card(spec, theme, state, u, max_card_w)

    # Apply wipe mask & global alpha
    card_img = _apply_wipe_mask(card_img, state.wipe_ratio, feather_px=max(2, int(round(5 * u))))
    card_img = _scale_rgba_alpha(card_img, state.global_alpha)

    card_w = card_img.width - pad * 2
    card_h = card_img.height - pad * 2

    # Compute anchor coordinates respecting title-safe margins
    pos = spec.position
    if pos == Position.BOTTOM_LEFT:
        x = margin_x
        y = spec.height - margin_y - card_h
    elif pos == Position.BOTTOM_CENTER:
        x = (spec.width - card_w) // 2
        y = spec.height - margin_y - card_h
    elif pos == Position.BOTTOM_RIGHT:
        x = spec.width - margin_x - card_w
        y = spec.height - margin_y - card_h
    elif pos == Position.TOP_LEFT:
        x = margin_x
        y = margin_y
    elif pos == Position.TOP_RIGHT:
        x = spec.width - margin_x - card_w
        y = margin_y
    else:  # CENTER
        x = (spec.width - card_w) // 2
        y = (spec.height - card_h) // 2

    # Apply horizontal slide animation offset
    slide_px = int(round(state.slide_offset_norm * max(card_w, int(round(360 * u)))))
    if pos in (Position.BOTTOM_RIGHT, Position.TOP_RIGHT):
        slide_px = -slide_px

    paste_x = x - pad + slide_px
    paste_y = y - pad

    # Safely clip composite onto canvas
    if paste_x < spec.width and paste_y < spec.height and paste_x + card_img.width > 0 and paste_y + card_img.height > 0:
        src_x0 = max(0, -paste_x)
        src_y0 = max(0, -paste_y)
        dst_x0 = max(0, paste_x)
        dst_y0 = max(0, paste_y)
        crop_w = min(card_img.width - src_x0, spec.width - dst_x0)
        crop_h = min(card_img.height - src_y0, spec.height - dst_y0)
        if crop_w > 0 and crop_h > 0:
            cropped = card_img.crop((src_x0, src_y0, src_x0 + crop_w, src_y0 + crop_h))
            canvas.alpha_composite(cropped, (dst_x0, dst_y0))

    return canvas


def render_cinematic_backdrop(width: int, height: int, tone: str = "studio") -> Image.Image:
    """Generate a subtle, realistic documentary video-frame backdrop for previews and demos."""
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    xn = (xx / max(1, width - 1)) - 0.5
    yn = (yy / max(1, height - 1)) - 0.5
    dist = np.sqrt(xn * xn * 1.4 + yn * yn * 1.8)

    if tone == "archival":
        base = np.array([34.0, 29.0, 24.0], dtype=np.float32)
        glow = np.array([72.0, 58.0, 44.0], dtype=np.float32)
    elif tone == "broadcast":
        base = np.array([15.0, 23.0, 38.0], dtype=np.float32)
        glow = np.array([38.0, 62.0, 98.0], dtype=np.float32)
    else:  # studio
        base = np.array([14.0, 18.0, 27.0], dtype=np.float32)
        glow = np.array([42.0, 56.0, 82.0], dtype=np.float32)

    radial = np.clip(1.0 - dist * 1.25, 0.0, 1.0)[:, :, None]
    # Soft off-center key light
    key = np.exp(-(((xn + 0.18) ** 2) * 3.8 + ((yn + 0.15) ** 2) * 4.5))[:, :, None]
    rgb = base[None, None, :] + (glow - base)[None, None, :] * (radial * 0.65 + key * 0.55)

    # Subtle architectural broadcast grid lines
    grid_step = max(48, min(width, height) // 14)
    gx = (xx.astype(np.int32) % grid_step) == 0
    gy = (yy.astype(np.int32) % grid_step) == 0
    grid_mask = (gx | gy).astype(np.float32)[:, :, None]
    rgb = np.clip(rgb + grid_mask * 5.0, 0, 255)

    alpha = np.full((height, width, 1), 255, dtype=np.uint8)
    rgba = np.concatenate([rgb.astype(np.uint8), alpha], axis=2)
    return Image.fromarray(rgba, mode="RGBA")


def render_on_backdrop(frame_rgba: Image.Image, tone: str = "studio") -> Image.Image:
    """Composite an RGBA lower-third frame onto a subtle cinematic documentary backdrop."""
    bg = render_cinematic_backdrop(frame_rgba.width, frame_rgba.height, tone=tone)
    return Image.alpha_composite(bg, frame_rgba)
