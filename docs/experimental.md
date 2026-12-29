# OGWT 1974 experimental controls

This guide describes the controls shared by `ogwt1974-experimental` and the recommended [Studio preset](studio.md). The table lists the experimental values. Both use the split decoder introduced in `ogwt1974-master`.

```sh
rasterel in.mp4 studio.mp4 --preset ogwt1974-experimental
rasterel in.mp4 restrained.mp4 --preset ogwt1974-experimental --set warmth=0.068 --set richness=0.042 --set cream=0.17
rasterel in.mp4 motion-trial.mp4 --preset ogwt1974-experimental --set cadence=mci
```

The controls work as flat TOML keys or repeated `--set key=value` options. New numerical amounts default to zero and accept 0–1 except where specified. Optical sigma, aperture, target capacity, beam current, leakage, burn, lag, gamma and shutter stay at the master settings.

| Stage in signal order | Experimental settings | Meaning |
|---|---|---|
| Cadence | cadence="repeat" | Keep timestamp-based 50 Hz conversion. Optional "mci" uses FFmpeg motion estimation before optics |
| Registration | registration=0.70 | Horizontal red offset in working pixels from −8 to 8. Fractional remainder uses a two-tap linear interpolation |
| Camera input | drive_knee=0.13 | Per-channel compression above SDR code 150 before charging. Range 0–0.5 keeps the curve monotonic |
| Camera readout | halation=0.44 | Increase the existing local scatter from 0.37 |
| Gamma-corrected colour | warmth=0.145, richness=0.105, cream=0.36 | Extra gain for red through gold, general midtone chroma gain and a small shift of light near-neutrals |
| Bright output | highlight=0.72 | Upper-tone lift, peak compression and desaturation |
| Split PAL | cross_colour_reduction=0.78, cross_luma_reduction=0.75 | Reduce luma entering the colour decoder and carrier entering luma independently. Both require comb_mix=0 |
| Split PAL | chroma_alignment=0.95 | Blend in opposite two-sample U and V shifts to compensate measured differential delay |

Camera electronics use a temporary 33³ FFmpeg tetrahedral LUT after gamma and before aperture. It operates in SDR code space. The grading choices and the split decoder are creative approximations. No sensor spectra, illuminant, exact camera settings or period master were available for calibration. The model cannot retrieve clipped light or real motion absent in the input.

## Motion

Prefer true progressive 50p. Both modes use the existing timing path for 50p and higher rates, flagged interlaced material, differing average and nominal rates, absent rate metadata, unavailable output length and dimensions under 32. For suitable lower-rate progressive sources, MCI uses adaptive overlapped blocks, bidirectional estimation and frame-difference cut detection. Specify each known camera switch with `--cut SECONDS` on a source picture boundary. For example, `--cut 2.4 --cut 5.6` splits estimation into independent shots and resets the camera at each edit. Use the original cadence for unreliable timestamps or unmarked edits. Automatic detection can miss subtle cuts. Rapid hands and occlusions may distort.

For a deterministic 14-second test with the validation dependencies installed, run the following.

```sh
python -m rasterel.studio_chart studio-test.mkv
rasterel studio-test.mkv master.mp4 --preset ogwt1974-master
rasterel studio-test.mkv experimental.mp4 --preset ogwt1974-experimental
```

Each section runs for two seconds. Inspect patch colours and ramp, five moving intensities, a moving glint, a stick over a disc, panning lights, illumination steps and colour patches behind strings. The chart is silent. Test audio separately with `python -m rasterel.charts`.
