"""FFmpeg graph construction. All intermediate pipes carry opaque RGBA."""

from fractions import Fraction
import json
import math
import os
from pathlib import Path
import shutil
import subprocess as sp

from . import response

ROOT = Path(__file__).resolve().parents[1]
W, H = 924, 576
FF = [
    "ffmpeg",
    "-nostdin",
    "-hide_banner",
    "-v",
    "error",
    "-xerror",
    "-filter_threads",
    "4",
]
RAW = ["-pix_fmt", "rgba", "-f", "rawvideo", "pipe:1"]


def worker(name):
    local = (
        ROOT.parent / "plumbicon/build/pbtest"
        if name == "pbtest"
        else ROOT / "target/release" / name
    )
    return os.getenv(name.replace("-", "_").upper()) or (
        str(local) if local.exists() else shutil.which(name) or name
    )


def probe(path, count=False):
    cmd = ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json"]
    if count:
        cmd += ["-count_packets"]
    info = json.loads(sp.check_output([*cmd, str(path)]))
    videos = [
        s
        for s in info["streams"]
        if s["codec_type"] == "video" and not s["disposition"]["attached_pic"]
    ]
    if not videos:
        raise ValueError(f"no video in {path}")
    return (
        videos[0],
        [s for s in info["streams"] if s["codec_type"] == "audio"],
        info["format"],
    )


def raw_input(height=288):
    return [
        "-f",
        "rawvideo",
        "-pixel_format",
        "rgba",
        "-video_size",
        f"{W}x{height}",
        "-framerate",
        "50",
        "-i",
        "pipe:0",
    ]


def lut(expression):
    return "lutrgb=" + ":".join(f"{c}='{expression}'" for c in "rgb")


def direct(c):
    return not response.enabled(c) and not any(
        c[k]
        for k in (
            "camera",
            "pal",
            "optics",
            "registration",
            "aperture",
            "archive",
            "interlaced",
        )
    )


def prepare(c, cadence="fps=50"):
    w, h = map(int, c["size"].split("x"))
    # Compose on a square-pixel canvas at the requested display aspect first.
    width = 2 * round(H * w / h / 2)
    if not 72 <= width <= 4608:
        raise ValueError("aspect must be between 1:8 and 8:1")
    filters = [
        "bwdif=mode=send_field:deint=interlaced",
        "setpts=PTS-STARTPTS",
        cadence,
    ]
    if c["cadence"] == "50p":
        filters = ["setpts=PTS-STARTPTS"]
    elif c["cadence"].startswith("50i-"):
        parity = c["cadence"].split("-")[1]
        filters = [
            f"bwdif=mode=send_field:parity={parity}:deint=all",
            "setpts=PTS-STARTPTS",
        ]
    if direct(c):
        width = w
    height = h if direct(c) else H
    if c["aspect"] != "stretch":
        fit = c["aspect"] == "fit"
        mode = "decrease" if fit else "increase"
        filters += [
            f"scale={width}:{height}:force_original_aspect_ratio={mode}:force_divisible_by=2:reset_sar=1:flags=lanczos",
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2"
            if fit
            else f"crop={width}:{height}",
        ]
    if direct(c):
        return ",".join(
            filters
            + [f"scale={w}:{h}:flags=lanczos:out_color_matrix=bt709", "setsar=1"]
        )
    filters += [f"scale={W}:{H}:flags=lanczos", "setsar=1", "format=gbrp"]
    if c["optics"]:
        filters.append(f"gblur=sigma={c['optics']}:steps=2")
    optical_end = len(filters)
    if c["registration"]:
        shift = c["registration"]
        whole = math.trunc(shift)
        if whole:
            filters.append(f"rgbashift=rh={whole}")
        part = round(abs(shift - whole) * 1000)
        if part:
            # Planar GBR uses plane 2 for red. Match rgbashift's sign.
            a, b = (part, 0) if shift > 0 else (0, part)
            filters.append(
                f"convolution=2m={a} {1000 - part} {b}:2mode=row:2rdiv=0.001"
            )
    if c["camera"]:
        # Two exposures between visits. 0.63 ** 1.5 ~= 0.5, leaving beam headroom.
        drive = "val"
        if c["drive_knee"]:
            # Reduce peak incident charge before it can leave an unequal
            # residue on the three targets. A knee <= 0.5 stays monotone.
            drive = f"(val-{c['drive_knee']}*pow(max(val-150,0),2)/105)"
        filters.append(lut(drive + "*0.63"))
        if c["luma_pickup"]:
            # Tap the same optical image before RGB misregistration. Carry
            # the fourth drive in the unused alpha byte up to the tube pipe.
            shared = ",".join(filters[:optical_end])
            rgb = ",".join(filters[optical_end:])
            return (
                f"{shared},split=2[colour][mono];"
                f"[mono]format=gray,lut=y='{drive}*0.63'[light];"
                f"[colour]{rgb}[rgb];[rgb][light]alphamerge,format=rgba"
            )
    return ",".join(filters)


def cadence(video, c, seconds=None, cuts=()):
    """Interpolate progressive CFR shots independently, before camera processing."""
    repeat = "fps=50"
    mode = c["cadence"]
    if mode.startswith("50"):
        # Explicit acquisition modes are declarations. Do not retime
        # mismatched inputs or synthesize samples to meet the contract.
        target = 50 if mode == "50p" else 25
        try:
            rates = [Fraction(video[k]) for k in ("avg_frame_rate", "r_frame_rate")]
        except (KeyError, ValueError, ZeroDivisionError) as exc:
            raise ValueError("native mode requires known frame rates") from exc
        if any(rate != target for rate in rates):
            raise ValueError(f"{mode} requires {target} coded frames per second")
        if mode == "50p" and video.get("field_order") not in (
            "progressive",
            "unknown",
            None,
        ):
            raise ValueError("50p requires progressive input")
        return "null"
    if c["cadence"] != "mci" or video.get("field_order") not in (
        "progressive",
        "unknown",
        None,
    ):
        return repeat
    try:
        rate = Fraction(video["avg_frame_rate"])
        nominal = Fraction(video["r_frame_rate"])
    except (KeyError, ZeroDivisionError, ValueError):
        return repeat
    total = field_limit(video, seconds)
    if (
        not total
        or rate != nominal
        or not 0 < rate < 50
        or min(video["width"], video["height"]) < 32
    ):
        return repeat
    # Give the estimator its lookahead even at EOF. Limit each shot on the
    # output field clock, so padding never changes duration or crosses a cut.
    mci = (
        "minterpolate=fps=50:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:"
        "vsbmc=1:scd=fdiff:scd_threshold=8"
    )
    borders = [(0, 0)]
    for t in sorted(set(cuts)):
        frame, field = round(t * rate), round(t * 50)
        if field >= total:
            break
        if field > borders[-1][1] and frame > borders[-1][0]:
            borders.append((frame, field))
    borders.append((None, total))
    count = len(borders) - 1
    graph = []
    if count > 1:
        graph.append(f"split={count}" + "".join(f"[s{i}]" for i in range(count)))
    for i, ((start, first), (end, last)) in enumerate(zip(borders, borders[1:])):
        chain = ""
        if count > 1:
            chain = f"[s{i}]trim=start_frame={start}"
            if end is not None:
                chain += f":end_frame={end}"
            chain += ",setpts=PTS-STARTPTS,"
        chain += f"tpad=stop_mode=clone:stop=3,{mci},trim=end_frame={last - first}"
        if count > 1:
            chain += f"[o{i}]"
        graph.append(chain)
    if count > 1:
        graph.append(
            "".join(f"[o{i}]" for i in range(count))
            + f"concat=n={count}:v=1:a=0,setpts=N/(50*TB)"
        )
    return ";".join(graph)


def decode(path, video, c, seconds=None, cuts=()):
    if video.get("color_transfer") in ("smpte2084", "arib-std-b67"):
        raise ValueError("convert HDR to SDR before rendering")
    return [
        *FF,
        "-i",
        str(path),
        "-map",
        f"0:{video['index']}",
        "-vf",
        prepare(c, cadence(video, c, seconds, cuts)),
        *(["-t", str(seconds)] if seconds else []),
        *RAW,
    ]


def camera(c):
    controls = {
        "Type": 0,
        "Field Mode": 1,
        "Transfer Gamma": 1,
        "Dark Current": 0,
        "Sensitivity": c["sensitivity"],
        "Beam Current": c["beam"],
        "Lag Amount": c["lag"],
        "Target Capacity": c["capacity"],
        "Recovery": c["recovery"],
        "Burn Depth": c["burn"],
        "Halation": c["halation"],
        "Noise": c["noise"],
    }
    return [
        worker("pbtest"),
        "--pipe",
        "--size",
        f"{W}x{H}",
        *(["--require-hardware"] if c["hardware"] else []),
        *(a for name, value in controls.items() for a in ("--set", f"{name}={value}")),
    ]


def studio(c, cube=None):
    filters = []
    if c["camera"]:
        filters.append(lut(f"255*pow(val/255,{c['gamma']})"))
    if cube:
        filters += ["format=gbrp", f"lut3d=file={cube}:interp=tetrahedral"]
    if c["aperture"]:
        filters += ["format=yuv444p", f"unsharp=5:3:{c['aperture']}:3:3:0"]
    if filters:
        yield [*FF, *raw_input(), "-vf", ",".join(filters), *RAW]
    if c["pal"]:
        yield [
            worker("rasterel-pal"),
            str(c["delay"]).lower(),
            str(c["phase"] / 360),
            c["decoder"],
            *(
                [
                    str(c["comb_mix"]),
                    str(c["cross_colour_reduction"]),
                    str(c["cross_luma_reduction"]),
                    str(c["chroma_alignment"]),
                ]
                if c["decoder"] == "split"
                else []
            ),
        ]


def field_limit(video, seconds):
    """Trim a padded partner at EOF when the container gives a video duration."""
    duration = video.get("duration")
    if duration is None:
        stamp = video.get("tags", {}).get("DURATION", "")
        if stamp.count(":") == 2:
            h, m, s = map(float, stamp.split(":"))
            duration = h * 3600 + m * 60 + s - float(video.get("start_time", 0))
    fields = math.floor(float(duration) * 50 + 0.5) if duration else None
    if seconds is not None:
        preview = math.floor(seconds * 50 + 0.5)
        return min(preview, fields) if fields else preview
    return fields


def encode(path, dest, streams, c, seconds, cuts=()):
    video, audio, fmt = streams
    inputs = raw_input()
    mapping = ["-map", "0:v:0"]
    if audio and c["audio"] != "none":
        offset = float(fmt.get("start_time", 0)) - float(
            video.get("start_time", fmt.get("start_time", 0))
        )
        inputs += ["-itsoffset", str(offset), "-i", str(path)]
        mapping += ["-map", "1:a"]
        for i, stream in enumerate(audio):
            how = c["audio"]
            if how == "auto":
                ok = dest.suffix.lower() == ".mkv" or stream["codec_name"] in (
                    "aac",
                    "mp3",
                    "alac",
                    "ac3",
                    "eac3",
                )
                ok |= dest.suffix.lower() == ".mov" and stream["codec_name"].startswith(
                    "pcm_"
                )
                how = "copy" if ok else "aac"
            mapping += [f"-c:a:{i}", how]
            if how == "aac":
                mapping += [f"-b:a:{i}", "256k"]
    inter = c["interlaced"]
    codec = c["codec"]
    options = {
        "h264": ["libx264", "-crf", "15", "-preset", "fast", "-pix_fmt", "yuv420p"],
        "h265": [
            "libx265",
            "-crf",
            "17",
            "-x265-params",
            "log-level=error:pools=4" + (":interlace=tff" if inter else ""),
            "-pix_fmt",
            "yuv420p10le",
        ],
        "prores": ["prores_ks", "-profile:v", "3", "-pix_fmt", "yuv422p10le"],
        "ffv1": ["ffv1", "-level", "3", "-pix_fmt", "yuv444p"],
    }[codec]
    filters = ["format=gbrp"]
    if c["archive"]:
        filters += [f"gblur=sigma={c['archive']}:sigmaV=0"]
    filters += ["weave=first_field=top", "setfield=tff"]
    if inter:
        options += ["-flags", "+ildct+ilme", "-field_order", "tt"]
    else:
        filters += ["bwdif=mode=send_field:parity=tff"]
        limit = field_limit(video, seconds)
        if limit and limit % 2:
            filters += [f"trim=end_frame={limit}"]
    w, h = c["size"].split("x")
    filters += [
        f"scale={w}:{h}:interl={int(inter)}:flags=lanczos:out_color_matrix=bt709",
        "setsar=1",
    ]
    if direct(c):
        inputs = ["-i", str(path), *inputs[len(raw_input()) :]]
        mapping[1] = f"0:{video['index']}"
        filters = [prepare(c, cadence(video, c, seconds, cuts))]
    return [
        *FF,
        *inputs,
        *mapping,
        "-vf",
        ",".join(filters),
        "-c:v",
        *options,
        "-colorspace",
        "bt709",
        "-color_range",
        "tv",
        "-fps_mode",
        "passthrough",
        *(["-t", str(seconds)] if seconds else []),
        str(dest),
    ]
