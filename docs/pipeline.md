# Signal path and limits

1. FFmpeg selects the first non-cover video stream. It reconstructs flagged interlaced inputs with BWDIF and rounds timestamps to a 50 Hz clock. Scale, pad or crop at the requested display shape before resampling to 924×576. FFmpeg interprets the source matrix and range. Use properly tagged SDR. Missing tags rely on FFmpeg heuristics. Tagged PQ and HLG are rejected. No gamut conversion, scene-linear recovery, HDR reconstruction or alpha compositing is attempted.
2. A Gaussian optical response precedes a red-channel registration offset relative to the green and blue tubes. Both operate on the prepared RGB signal. Opaque RGBA8 crosses the camera boundary. The tube shader uses a 1.5 power as a compromise partial linearization of SDR code values. Reducing drive to 0.63 gives about half charge per exposure because 0.63^1.5 ≈ 0.5. Two fields contribute between beam visits. This choice limits dark-tone quantization before the power operation. It cannot restore clipped stage lights.
3. One pbtest process stores the GPU charge and held signal in full-float textures throughout a shot. Custom mode starts from Plumbicon-like values. Sensitivity sets incident charge, beam and lag jointly limit discharge, capacity caps charge, recovery leaks excess, and burn changes sensitivity. The plugin handles halation, gain and overload. There is no second tail generator. A startup draw primes the bottom field because the GL origin is at the bottom. Subsequent instants extract only freshly scanned rows, starting at the top. A camera change starts fresh charge and burn using the incoming picture for priming, with an extra draw for odd field parity. Hard lighting changes in one shot retain state. Returning to a previous camera does not restore its earlier store.
4. A post-read RGB power law approximates camera gamma. Studio applies a colour lookup table before FFmpeg luma unsharp masking, which approximates aperture correction. This ordering keeps electronic edge emphasis out of stored light. The progressive bypass skips the field path. All the electronics settings are empirical.
5. A Rust worker calls the pinned PAL core on each active 924×288 field with a monotonically increasing field number, including across camera cuts. The core uses its Butterworth filters, full chroma low-pass, decoder-dependent input luma notch, V switching and optional delay line. The default uses the PAL comb decoder. One row corresponds to one scanned line, so delay operates within the same field. The 625-line system is represented by its 576 active lines and field timing. Horizontal phase, blanking, sync, burst, half-lines, exact eight-field colour framing and a physical PAL-I transmission channel are incomplete or absent. There is no RF, CRT, VHS, film, grading or soundtrack synthesis.
6. Optional archive softening acts on recovered fields. FFmpeg weaves top then bottom, optionally reconstructs 50p with BWDIF, scales with Lanczos and signals limited-range BT.709 delivery. More delivery pixels cannot recreate detail beyond PAL. An 8-bit worker interface bounds precision even with a 10-bit output codec.
7. Audio comes from the source in a separate FFmpeg input. The offset accounts for the difference between container and video start times. Rate conversion keeps playback speed. At 25p each picture normally contributes two instants. At 24p and 30p the repetition pattern varies. Higher rates drop excess samples. Variable rates follow input timestamps. Only genuine field-rate input supplies 50 original motions per second. Bad interlace flags and telecine require preparation upstream.
8. A final odd field gets a repeated partner for weaving. Progressive output trims the extra picture if video duration or preview length identifies the final field. Without duration metadata it can retain up to one extra field. Interlaced duration is quantized to field pairs. Test unusual audio offsets and edited VFR timelines on a preview. FFmpeg exits, partial raw frames, frame counts and mapped audio streams are checked before publication. A video ending over a field pair short of its declared duration also fails. Incorrect duration tags can cause rejection. Without reliable metadata, a demuxer reporting clean EOF can hide pre-existing truncation. Temporary files live under the destination directory. Atomic no-replace publication requires hard links. The pipeline buffers a bounded number of frames, excluding buffers managed internally by demuxers and codecs.

## Parameters

See `rasterel --list-effects` for the exact baseline. Numeric ranges below refer to input settings.

| Keys | Units and domain |
| --- | --- |
| camera, pal, delay, interlaced, hardware | Boolean switches. Hardware applies to the camera |
| optics, archive | Gaussian sigma 0–4 in working samples. Archive is horizontal only |
| registration | Signed red shift −8 to 8 working samples. Fractional values interpolate adjacent red samples |
| sensitivity, beam, capacity, lag, recovery, burn, halation, noise | Normalized 0–1 plugin controls. Burn adjusts depth. Noise is camera noise |
| gamma | Post-tube exponent 0.25–2 |
| aperture | Luma enhancement 0–2, zero disables |
| shutter | 0–1, bias toward the most recent exposure. Zero keeps equal weights |
| decoder, phase | comb, notch, single-notch or split, phase error −180 to 180 degrees |
| comb_mix | 0–1, fraction of comb luma in split mode. Zero uses only single-notch luma |

See [Studio and native field handling](studio.md) and [experimental controls](experimental.md) for colour, highlight, crosstalk and optional motion interpolation settings.

## OGWT controls

With the camera enabled, `shutter` weights the previous and current 20 ms contributions by 1 − shutter and 1 + shutter before readout. Row parity selects the weight. The drive lookup compensates for the 1.5 power. Total nominal exposure stays constant, subject to quantization, leakage and saturation. This approximates a shorter integration on pre-recorded material. It does not specify a shutter angle or change the beam model.

Both `comb` and `notch` apply a luma notch at the encoder. The latter also applies a receiver notch. The `single-notch` path uses only the receiver notch. The `split` path runs single-notch and comb decoding on identical input at the same field number, retaining comb colour and mixing luma before RGB conversion. This costs a second PAL pass per field without advancing camera time. For example, `--preset ogwt1974-master --set comb_mix=0.25` restores a quarter of the comb contribution.

The presets are starting points. For calibration select legally supplied excerpts with similar lighting, motion and framing. Identify field dominance, deinterlacing, tape generation and compression first. Compare edge profiles, neutral steps, saturation, flare and highlight recovery at native scale. Vary one parameter in each TOML file. Use --reference for visual comparison and check moving clips for trails. The chart analyser assumes the generated layout and does not estimate physical equipment parameters from arbitrary footage.
