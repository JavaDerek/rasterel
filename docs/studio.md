# OGWT 1974 Studio

Use `ogwt1974-studio` for a 1970s colour studio look. It keeps the timing and optical response of `ogwt1974-experimental` with small changes to highlights and colour. The earlier settings remain available under their original preset names.

The five changes from Experiment are all flat TOML keys. The additional colour operations share the existing camera LUT after gamma, before aperture correction. They use signal level, channel spread and colour differences across the whole picture. There is no tracking or masking.

| Control | Experiment | Studio | Range and role |
|---|---:|---:|---|
| drive_knee | .13 | .145 | 0–.5, compress the upper input drive before tube charging |
| cream | .36 | .351 | 0–1, tint of light near-neutrals |
| warm_chroma | 0 | .035 | 0–.1, extra gain for already colourful warm midtones |
| bright_chroma | 0 | .012 | 0–.1, protect upper midtone colour before the white shoulder |
| shadow_trim | 0 | .032 | 0–.1, reduce near-black colour differences |

`luma_pickup` (0–1, default zero) is an independent trial. A second headless Plumbicon process receives a monochrome version of the shared optical raster before red registration. The mono drive temporarily travels in the alpha byte. Each process receives opaque RGBA and runs at the same parity, exposure and field number. The readout correction adds the selected fraction of mono minus RGB-derived luma equally to all channels before gamma, with 8-bit limiting. Both stores restart at cuts. This approximates a fourth channel without measured spectral sensitivities. It costs another GPU store, transfer, draw and host combination. It needs NumPy from the studio extra and is disabled in Studio.

## Timing and field order

`--cadence` takes the same values as the TOML key `cadence`. `--interlaced` independently selects output format. The default `repeat` uses the existing timestamp-driven conversion. It deinterlaces flagged material, repeats or drops pictures on the 50 Hz clock, and never invokes motion interpolation.

| Mode | Intended input | Action |
|---|---|---|
| 50p | Confirmed CFR 50 progressive pictures/s | Keep each picture once, bypass input deinterlacing and frame-rate conversion |
| 50i-tff | 25 coded frames/s, top field first | Force FFmpeg BWDIF to emit the top field first, then the bottom |
| 50i-bff | 25 coded frames/s, bottom field first | Force BWDIF in the opposite order |
| repeat | Existing footage or uncertain cadence | Use the original path |
| mci | Lower-rate progressive CFR | Opt in to FFmpeg minterpolate before the camera |

The native modes check nominal and average frame rate. A forced field order is an explicit declaration, including when metadata is missing or incorrect. Only use it on real fields. A 25p file with interlace flags can still have only 25 original instants. Use known acquisition history for such cases. Studio always scans top first internally and emits top-first 25i or progressive 50p. A 50i input and 50p output both need reconstruction of missing lines, once for input acquisition and once for the simulated camera. A native 50p input avoids the first reconstruction.

For MCI, use `--cut` at actual edits. FFmpeg also detects large changes. Use separate shots if cuts are uncertain. The existing MCI guard falls back to the timestamp path for high rates, flagged field material and unsuitable metadata. See [the experimental guide](experimental.md). Do not interpolate a 50p file made from repeated frames. Use the original lower-rate input to perform a deliberate trial.

## Headless examples

Run in the checkout using the existing build and a fresh destination. The playback mode is independent of the historical accuracy of the source.

```bash
unset DISPLAY WAYLAND_DISPLAY
cam=.venv/bin/rasterel
"$cam" take24.mp4 studio.mp4 --preset ogwt1974-studio
"$cam" take50.mp4 native.mp4 --preset ogwt1974-studio --cadence 50p
"$cam" top.mkv top-view.mp4 --preset ogwt1974-studio --cadence 50i-tff
"$cam" bottom.mkv bottom-view.mp4 --preset ogwt1974-studio --cadence 50i-bff
"$cam" shot24.mp4 trial.mp4 --preset ogwt1974-studio --cadence mci
"$cam" take50.mp4 fields.mkv --preset ogwt1974-studio --cadence 50p --interlaced --codec ffv1
ffmpeg -n -i fields.mkv -vf bwdif=mode=send_field:parity=tff -c:v libx264 -crf 15 -pix_fmt yuv420p -c:a aac view.mp4
```

For tests and fourth-channel experiments use the pinned NumPy in requirements-validation.txt or install the optional dependency with `python -m pip install -e '.[studio]'`. Existing runtime paths use the standard library. The extra is optional. NumPy is BSD-3-Clause. The program continues to invoke local FFmpeg, the MIT Plumbicon harness and the same PAL worker as separate commands. See [notices](../THIRD_PARTY.md).

```bash
python -m rasterel.field_chart fields-test.mkv
python -m unittest discover -s tests -v
```
