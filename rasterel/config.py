import math
import re
import tomllib

PRESETS = {
    "bbc1975": {},
    "ogwt1974": dict(sensitivity=0.365, halation=0.37, aperture=0.32),
    "totp1976": dict(aperture=0.78, optics=0.46, beam=0.78),
    "studio1972": dict(optics=0.83, registration=2, aperture=0.36, recovery=0.1),
    "concert1978": dict(halation=0.49, sensitivity=0.39, beam=0.76),
    "archive1975": dict(archive=0.52, decoder="notch"),
    "clean-plumbicon": dict(
        pal=False, registration=0, aperture=0.0, optics=0.0, halation=0.12
    ),
    "bypass": dict(camera=False, pal=False, optics=0.0, registration=0, aperture=0.0),
}
PRESETS["ogwt1974-master"] = PRESETS["ogwt1974"] | dict(
    decoder="split", optics=0.46, shutter=0.44, aperture=0.20
)
PRESETS["ogwt1974-sharper"] = PRESETS["ogwt1974-master"] | dict(
    optics=0.36, aperture=0.32
)
PRESETS["ogwt1974-experimental"] = PRESETS["ogwt1974-master"] | dict(
    warmth=0.145,
    richness=0.105,
    cream=0.36,
    registration=0.70,
    cross_colour_reduction=0.78,
    cross_luma_reduction=0.75,
    chroma_alignment=0.95,
    highlight=0.72,
    drive_knee=0.13,
    halation=0.44,
)
PRESETS["ogwt1974-studio"] = PRESETS["ogwt1974-experimental"] | dict(
    drive_knee=0.145,
    warm_chroma=0.035,
    bright_chroma=0.012,
    shadow_trim=0.032,
    cream=0.351,
)
DEFAULTS = dict(
    camera=True,
    pal=True,
    optics=0.62,
    registration=1.0,
    luma_pickup=0.0,
    warm_chroma=0.0,
    bright_chroma=0.0,
    shadow_trim=0.0,
    warmth=0.0,
    richness=0.0,
    cream=0.0,
    highlight=0.0,
    drive_knee=0.0,
    cross_colour_reduction=0.0,
    cross_luma_reduction=0.0,
    chroma_alignment=0.0,
    cadence="repeat",
    beam=0.77,
    sensitivity=0.315,
    capacity=0.45,
    lag=0.22,
    recovery=0.15,
    shutter=0.0,
    burn=0.18,
    halation=0.26,
    noise=0.0,
    gamma=0.67,
    aperture=0.53,
    delay=True,
    phase=0.0,
    decoder="comb",
    comb_mix=0.0,
    archive=0.0,
    size="768x576",
    aspect="fit",
    codec="h264",
    audio="auto",
    interlaced=False,
    hardware=True,
)
CHOICES = dict(
    cadence=("repeat", "mci", "50p", "50i-tff", "50i-bff"),
    aspect=("fit", "crop", "stretch"),
    decoder=("comb", "notch", "single-notch", "split"),
    codec=("h264", "h265", "prores", "ffv1"),
    audio=("auto", "copy", "aac", "none"),
)
RANGES = dict(
    optics=(0, 4),
    drive_knee=(0, 0.5),
    warm_chroma=(0, 0.1),
    bright_chroma=(0, 0.1),
    shadow_trim=(0, 0.1),
    registration=(-8, 8),
    gamma=(0.25, 2),
    aperture=(0, 2),
    phase=(-180, 180),
    archive=(0, 4),
)


def settings(preset=None, config=None, overrides=()):
    supplied = tomllib.loads(config.read_text()) if config else {}
    name = supplied.pop("preset", "bbc1975")
    name = preset or name
    if name not in PRESETS:
        raise ValueError(f"unknown preset {name}")
    values = DEFAULTS | PRESETS[name]
    for item in overrides:
        key, sep, raw = item.partition("=")
        if not sep or key not in DEFAULTS:
            raise ValueError(f"expected known key=value, got {item}")
        supplied[key] = (
            raw if isinstance(DEFAULTS[key], str) else tomllib.loads("x=" + raw)["x"]
        )
    for key, v in supplied.items():
        if key not in DEFAULTS:
            raise ValueError(f"unknown parameter {key}")
        kind = type(DEFAULTS[key])
        if kind is float and type(v) is int:
            v = float(v)
        if type(v) is not kind:
            raise ValueError(f"{key} requires {kind.__name__}")
        if key in CHOICES and v not in CHOICES[key]:
            raise ValueError(f"{key} must be one of {CHOICES[key]}")
        if kind in (float, int):
            lo, hi = RANGES.get(key, (0, 1))
            if not math.isfinite(v) or not lo <= v <= hi:
                raise ValueError(f"{key} outside {lo}..{hi}")
        values[key] = v
    if values["luma_pickup"] and not values["camera"]:
        raise ValueError("luma_pickup requires camera")
    if values["chroma_alignment"] and values["decoder"] != "split":
        raise ValueError("chroma_alignment requires split")
    if (values["cross_colour_reduction"] or values["cross_luma_reduction"]) and (
        values["decoder"] != "split" or values["comb_mix"]
    ):
        raise ValueError("crosstalk reduction requires split and comb_mix=0")
    size = values["size"]
    if not re.fullmatch(r"[0-9]+x[0-9]+", size) or any(
        d % 2 or not 16 <= d <= 8192 for d in map(int, size.split("x"))
    ):
        raise ValueError("size must be even WxH, 16..8192")
    if values["interlaced"] and int(size.split("x")[1]) % 4:
        raise ValueError("interlaced height must be divisible by four")
    return values
