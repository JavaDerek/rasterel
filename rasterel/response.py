"""Empirical SDR camera electronics, sampled once per render as an FFmpeg LUT."""

from contextlib import contextmanager
from tempfile import NamedTemporaryFile


def smooth(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def response(rgb, c):
    """Map gamma-corrected RGB through a neutral-preserving colour difference matrix."""
    r, g, b = rgb
    y = 0.299 * r + 0.587 * g + 0.114 * b
    spread = max(rgb) - min(rgb)
    # Favour red through gold. Reduce gain on already vivid colours and
    # near the rails. Treat the green difference as dependent to preserve Y.
    warm = smooth((r - b) / (0.04 + spread))
    middle = smooth(y / 0.18) * (1 - smooth((y - 0.52) / 0.41))
    strength = middle * (1 - smooth((spread - 0.22) / 0.64))
    base = 1 + strength * c["richness"]
    extra = strength * warm * c["warmth"]
    red = (r - y) * (base + extra)
    blue = (b - y) * (base + 1.12 * extra)
    # A small white-point shift is confined to light, low-chroma surfaces.
    cream = c["cream"] * smooth((y - 0.5) / 0.4) * (1 - smooth(spread / 0.25))
    red += 0.012 * cream
    blue -= 0.029 * cream
    green = -(0.299 * red + 0.114 * blue) / 0.587
    # Lift bright modelling gently, then turn over and lose colour towards
    # overload. The tube still owns local light scatter and stored charge.
    knee = c["highlight"] * smooth((y - 0.60) / 0.40)
    level = y + knee * (0.15 * (1 - y) - 0.022 * smooth((y - 0.86) / 0.14))
    gain = 1 - 0.6 * knee
    # Small optional trims in colour-difference space. Prefer already
    # chromatic warm surfaces and roll off towards diffuse white.
    if c["warm_chroma"] or c["bright_chroma"] or c["shadow_trim"]:
        vivid = smooth((spread - 0.21) / 0.30)
        gain *= 1 + c["warm_chroma"] * warm * vivid * middle
        gain *= 1 + c["bright_chroma"] * smooth((y - 0.60) / 0.19) * (
            1 - smooth((y - 0.86) / 0.12)
        )
        gain *= 1 - c["shadow_trim"] * (1 - smooth((y - 0.05) / 0.15))
    # Joint limiting avoids independent channel clipping and hue rotations.
    if max(red, green, blue) > 0:
        gain = min(gain, (1 - level) / max(red, green, blue))
    if min(red, green, blue) < 0:
        gain = min(gain, -level / min(red, green, blue))
    return tuple(level + gain * d for d in (red, green, blue))


def enabled(c):
    return any(
        c[key]
        for key in (
            "richness",
            "warmth",
            "cream",
            "highlight",
            "warm_chroma",
            "bright_chroma",
            "shadow_trim",
        )
    )


@contextmanager
def cube(c):
    if not enabled(c):
        yield None
        return
    # This temporary file must outlive FFmpeg's filter initialization.
    with NamedTemporaryFile(mode="w", suffix=".cube", dir="/tmp") as f:
        f.write("LUT_3D_SIZE 33\n")
        for b in range(33):
            for g in range(33):
                for r in range(33):
                    rgb = response((r / 32, g / 32, b / 32), c)
                    f.write("%.7f %.7f %.7f\n" % rgb)
        f.flush()
        yield f.name
