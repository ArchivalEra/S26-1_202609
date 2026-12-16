#!/usr/bin/env python3
"""
Reusable primitives for authentic hand-drawn plots (no grids, single shared '0',
ruler-straight axes + varied-length hand ticks, straight dashed horizontal/vertical
reference lines, organic hand-tapped ink blobs, and halo-free freehand curves).
"""
import numpy as np
from scipy.interpolate import PchipInterpolator

PEN_COLOR = '#161a24'


def hand_wobble(n_pts: int, amp: float, seed: int, pin_mask=None) -> np.ndarray:
    rng = np.random.default_rng(seed)
    t = np.linspace(0.0, 1.0, n_pts)
    w = (
        0.55 * np.sin(2 * np.pi * (1.7 * t + rng.random()))
        + 0.30 * np.sin(2 * np.pi * (4.3 * t + rng.random()))
        + 0.15 * np.sin(2 * np.pi * (9.1 * t + rng.random()))
    )
    if pin_mask is not None:
        w = w * pin_mask
    return w * amp


def setup_single_zero_arrow_axes(ax, xlim, ylim, xticks, yticks, seed=10):
    """Hide grid & spines; draw ruler-straight L-axes, arrowheads, and varied-length hand ticks."""
    rng = np.random.default_rng(seed)
    ax.grid(False)
    for sp in ax.spines.values():
        sp.set_visible(False)
    ax.set_xlim(xlim)
    ax.set_ylim(ylim)
    ax.set_xticks([])
    ax.set_yticks([])

    x0, x1 = xlim
    y0, y1 = ylim
    dx, dy = x1 - x0, y1 - y0

    ax.plot([x0, x1], [y0, y0], color=PEN_COLOR, lw=2.1, solid_capstyle='round', clip_on=False, zorder=3)
    ax.plot([x0, x0], [y0, y1], color=PEN_COLOR, lw=2.1, solid_capstyle='round', clip_on=False, zorder=3)

    ah_x, ah_y = dx * 0.032, dy * 0.036
    ax.plot([x1 - ah_x * rng.uniform(0.92, 1.08), x1, x1 - ah_x * rng.uniform(0.92, 1.08)],
            [y0 + ah_y * rng.uniform(0.58, 0.72), y0, y0 - ah_y * rng.uniform(0.58, 0.72)],
            color=PEN_COLOR, lw=2.0, solid_capstyle='round', clip_on=False, zorder=3)
    ax.plot([x0 - ah_x * rng.uniform(0.58, 0.72), x0, x0 + ah_x * rng.uniform(0.58, 0.72)],
            [y1 - ah_y * rng.uniform(0.92, 1.08), y1, y1 - ah_y * rng.uniform(0.92, 1.08)],
            color=PEN_COLOR, lw=2.0, solid_capstyle='round', clip_on=False, zorder=3)

    for xt in xticks:
        if xt == 0: continue
        t_len = dy * 0.025 * rng.uniform(0.68, 1.45)
        yb = y0 + dy * rng.uniform(-0.003, 0.002)
        ax.plot([xt, xt + dx * rng.uniform(-0.0025, 0.0025)], [yb, yb + t_len],
                color=PEN_COLOR, lw=rng.uniform(1.5, 1.9), solid_capstyle='round', clip_on=False, zorder=3)
    for yt in yticks:
        if yt == 0: continue
        t_len = dx * 0.019 * rng.uniform(0.68, 1.45)
        xb = x0 + dx * rng.uniform(-0.003, 0.002)
        ax.plot([xb, xb + t_len], [yt, yt + dy * rng.uniform(-0.0025, 0.0025)],
                color=PEN_COLOR, lw=rng.uniform(1.5, 1.9), solid_capstyle='round', clip_on=False, zorder=3)


def draw_hand_dashed_ruler(ax, x_const: float, y0: float, y1: float, lw: float = 1.6, seed: int = 0, zorder: int = 1):
    """Straight vertical ruler-guided dashed line with human-varied dash lengths and gaps."""
    rng = np.random.default_rng(seed)
    span, y = y1 - y0, y0
    while y < y1:
        y_end = min(y1, y + span * rng.uniform(0.042, 0.072))
        ax.plot([x_const, x_const], [y, y_end], color=PEN_COLOR, lw=lw * rng.uniform(0.92, 1.08),
                solid_capstyle='round', clip_on=False, zorder=zorder)
        y = y_end + span * rng.uniform(0.028, 0.048)


def draw_hand_hline_dashed(ax, y_const: float, x0: float, x1: float, lw: float = 1.5, seed: int = 0, zorder: int = 1):
    """Straight horizontal ruler-guided dashed line with human-varied dash lengths and gaps."""
    rng = np.random.default_rng(seed)
    span, x = x1 - x0, x0
    while x < x1:
        x_end = min(x1, x + span * rng.uniform(0.042, 0.072))
        ax.plot([x, x_end], [y_const, y_const], color=PEN_COLOR, lw=lw * rng.uniform(0.92, 1.08),
                solid_capstyle='round', clip_on=False, zorder=zorder)
        x = x_end + span * rng.uniform(0.028, 0.048)


def draw_hand_dots(fig, ax, x, y, xlim, ylim, r_min=2.3, r_max=3.0, seed=0):
    """Organic irregular hand-tapped black gel-pen blobs (never identical vector circles)."""
    rng = np.random.default_rng(seed)
    W_in, H_in = fig.get_size_inches()
    pos = ax.get_position()
    pt2dx = (xlim[1] - xlim[0]) / (W_in * pos.width * 72.0)
    pt2dy = (ylim[1] - ylim[0]) / (H_in * pos.height * 72.0)
    phi = np.linspace(0.0, 2.0 * np.pi, 16, endpoint=False)
    for xi, yi in zip(x, y):
        r0 = rng.uniform(r_min, r_max)
        sx, sy = rng.uniform(0.80, 1.22), rng.uniform(0.80, 1.22)
        rot = rng.uniform(0.0, np.pi)
        p1, p2 = rng.uniform(0.0, 2.0 * np.pi, 2)
        rad = r0 * (1.0 + 0.16 * np.sin(2.0 * phi + p1) + 0.11 * np.cos(3.0 * phi + p2) + rng.normal(0.0, 0.07, len(phi)))
        lx, ly = rad * sx * np.cos(phi), rad * sy * np.sin(phi)
        rx = lx * np.cos(rot) - ly * np.sin(rot) + rng.uniform(-0.35, 0.35)
        ry = lx * np.sin(rot) + ly * np.cos(rot) + rng.uniform(-0.35, 0.35)
        ax.fill(xi + rx * pt2dx, yi + ry * pt2dy, color=PEN_COLOR, edgecolor=PEN_COLOR,
                lw=0.6, clip_on=False, zorder=4)


def draw_hand_curve(ax, x_pts, y_pts, x_dense, wobble_amp_y: float = 0.0, seed: int = 0, lw: float = 2.3):
    """Smooth freehand curve pinned near measured dots, zero white path_effects halo."""
    y_interp = PchipInterpolator(x_pts, y_pts)(np.clip(x_dense, min(x_pts), max(x_pts)))
    pin = np.ones_like(x_dense)
    span_x = max(1e-6, max(x_pts) - min(x_pts))
    for xp in x_pts:
        pin *= (1.0 - np.exp(-((x_dense - xp) / (0.05 * span_x)) ** 2))
    y_out = y_interp + hand_wobble(len(x_dense), wobble_amp_y, seed=seed, pin_mask=pin)
    ax.plot(x_dense, y_out, color=PEN_COLOR, lw=lw, solid_capstyle='round', path_effects=[], clip_on=False, zorder=2)


# --- Notebook freehand style (no ruler, slight bow/overshoot, uneven dashes) ---

def draw_notebook_line(ax, x0: float, y0: float, x1: float, y1: float, lw: float = 0.90,
                       bow: float = 0.018, jitter: float = 0.008, overshoot: float = 0.012, seed: int = 0, zorder: int = 3):
    """Freehand pen line without ruler: gentle arc bow, micro-jitter, and tiny endpoint overshoot."""
    rng = np.random.default_rng(seed)
    dx, dy = x1 - x0, y1 - y0
    L = max(1e-6, float(np.hypot(dx, dy)))
    ux, uy = dx / L, dy / L
    nx, ny = -uy, ux
    ext0 = rng.uniform(-0.3, 1.0) * overshoot
    ext1 = rng.uniform(-0.3, 1.0) * overshoot
    s = np.linspace(-ext0, 1.0 + ext1, 28)
    arc = rng.uniform(-bow, bow) * L * np.sin(np.pi * np.clip(s, 0.0, 1.0))
    wob = hand_wobble(len(s), jitter * min(L, 1.5), seed=seed + 7)
    xs = x0 + s * dx + (arc + wob) * nx
    ys = y0 + s * dy + (arc + wob) * ny
    ax.plot(xs, ys, color=PEN_COLOR, lw=lw * rng.uniform(0.94, 1.06), solid_capstyle='round', clip_on=False, zorder=zorder)


def draw_notebook_rect(ax, x0: float, y0: float, x1: float, y1: float, lw: float = 0.95, seed: int = 0):
    """Freehand rectangle with 4 independent strokes and slight corner overshoot/gap."""
    draw_notebook_line(ax, x0, y0, x1, y0, lw=lw, seed=seed + 1)
    draw_notebook_line(ax, x1, y0, x1, y1, lw=lw, seed=seed + 2)
    draw_notebook_line(ax, x1, y1, x0, y1, lw=lw, seed=seed + 3)
    draw_notebook_line(ax, x0, y1, x0, y0, lw=lw, seed=seed + 4)


def draw_notebook_dashed(ax, x0: float, y0: float, x1: float, y1: float, lw: float = 0.65,
                         n_dashes: int = 16, seed: int = 0, zorder: int = 1):
    """Hand-sketched dashed alignment line with uneven dash lengths and slight lateral drift."""
    rng = np.random.default_rng(seed)
    dx, dy = x1 - x0, y1 - y0
    L = max(1e-6, float(np.hypot(dx, dy)))
    nx, ny = -dy / L, dx / L
    drift = rng.uniform(-0.012, 0.012) * min(L, 3.0)
    t = 0.0
    step = 1.0 / max(1, n_dashes)
    while t < 0.99:
        dt = step * rng.uniform(0.45, 0.85)
        t_end = min(1.0, t + dt)
        off0 = drift * t + rng.uniform(-0.008, 0.008)
        off1 = drift * t_end + rng.uniform(-0.008, 0.008)
        ax.plot([x0 + t * dx + off0 * nx, x0 + t_end * dx + off1 * nx],
                [y0 + t * dy + off0 * ny, y0 + t_end * dy + off1 * ny],
                color=PEN_COLOR, lw=lw * rng.uniform(0.85, 1.12), alpha=0.68,
                solid_capstyle='round', clip_on=False, zorder=zorder)
        t = t_end + step * rng.uniform(0.35, 0.72)


def draw_notebook_wave(ax, x_edges, levels, y_lo: float, y_hi: float, lw: float = 0.95,
                       slope_frac: float = 0.14, seed: int = 0, zorder: int = 3):
    """Hand-drawn digital logic waveform with slightly sloped edges and subtle flat-level bow."""
    rng = np.random.default_rng(seed)
    xs, ys = [], []
    n_slots = len(levels)
    for i in range(n_slots):
        t0, t1 = float(x_edges[i]), float(x_edges[i + 1])
        dt = t1 - t0
        y_lvl = y_hi if levels[i] else y_lo
        y_mid = y_lvl + rng.uniform(-0.025, 0.025) * (y_hi - y_lo)
        if i == 0:
            xs.append(t0)
            ys.append(y_lvl + rng.uniform(-0.015, 0.015) * (y_hi - y_lo))
        else:
            prev_lvl = y_hi if levels[i - 1] else y_lo
            if prev_lvl != y_lvl:
                sl = dt * rng.uniform(0.08, slope_frac)
                xs.extend([t0 - sl * 0.3, t0 + sl * 0.7])
                ys.extend([prev_lvl + rng.uniform(-0.02, 0.02) * (y_hi - y_lo),
                           y_lvl + rng.uniform(-0.02, 0.02) * (y_hi - y_lo)])
        xs.append(0.5 * (t0 + t1))
        ys.append(y_mid)
        if i == n_slots - 1:
            xs.append(t1)
            ys.append(y_lvl + rng.uniform(-0.02, 0.02) * (y_hi - y_lo))
    ax.plot(xs, ys, color=PEN_COLOR, lw=lw, solid_capstyle='round', solid_joinstyle='round', clip_on=False, zorder=zorder)


def draw_notebook_loop(ax, cx: float, cy: float, rx: float, ry: float, lw: float = 0.90, seed: int = 0):
    """Asymmetric freehand Karnaugh-map loop with slight start/end overlap."""
    rng = np.random.default_rng(seed)
    th = np.linspace(0.0, 2.0 * np.pi + rng.uniform(0.08, 0.25), 48)
    p1, p2 = rng.uniform(0.0, 2.0 * np.pi, 2)
    r_mod = 1.0 + 0.055 * np.sin(2.0 * th + p1) + 0.035 * np.cos(3.0 * th + p2)
    xs = cx + rx * r_mod * np.cos(th)
    ys = cy + ry * r_mod * np.sin(th)
    ax.plot(xs, ys, color=PEN_COLOR, lw=lw, solid_capstyle='round', clip_on=False, zorder=4)
