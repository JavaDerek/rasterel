# Rasterel

**Analogue colour television camera simulation for Linux**

Rasterel gives SDR video the look of a 1970s British television studio. A moving spotlight leaves a short trail as the simulated pickup tube discharges. Fine edges keep more definition in luminance than in colour. A change of camera clears the stored image.

Start with **`ogwt1974-studio`** for a live studio performance.

```sh
rasterel input.mp4 studio.mp4 --preset ogwt1974-studio
```

This writes a 768×576 H.264 file at 50 progressive frames per second, with square pixels and a 4:3 display shape. Rasterel fits the whole picture into that frame and copies compatible audio tracks. Choose a new output path for every render.

## How it works

1. FFmpeg prepares the picture on a 50 Hz clock and models optical softness and colour registration.
2. [Plumbicon](https://github.com/stoatworks-labs/plumbicon) simulates charge, beam readout, overload and halation. Each scan reads alternate lines of the image. The tube retains state between scans.
3. The camera applies gamma, colour response and aperture correction. A Rust worker runs a [PAL encoder and decoder](https://github.com/boris-timofeenko/ntsc-rs-pal) on each field.
4. FFmpeg weaves the fields for interlaced delivery or reconstructs 50p for progressive playback.

The presets are creative approximations. They model the active picture and field timing. They omit the RF channel, videotape transport and display. See [Signal path and limits](docs/pipeline.md) for the model and controls.

## Build from source

Start in the Rasterel checkout. The commands below use a sibling Plumbicon checkout and an editable Python install. Once built, Rasterel runs locally without a network connection or a display server.

| Requirement | Details |
| --- | --- |
| Linux graphics | EGL device enumeration, GLVND, desktop OpenGL 4.1 core and GLEW 2.2 |
| Build tools | Git, CMake 3.15+, C++17 compiler, zlib development files, Rust and Cargo with edition 2024 support |
| Media | FFmpeg and ffprobe, tested with 8.0.1 and libx264. H.265 also needs libx265 |
| Python | 3.11 or newer with venv and pip. For the optional NumPy tools use Python 3.11–3.13 |

The [Plumbicon Linux instructions](https://github.com/stoatworks-labs/plumbicon#on-linux) list the graphics development packages. Only the headless `pbtest` target is required. The commands pin a tested upstream revision.

```sh
git clone https://github.com/stoatworks-labs/plumbicon.git ../plumbicon
git -C ../plumbicon checkout --detach 841cebbd25eba292d83d0f0bc0b8688b298ab03d
git -C ../plumbicon submodule update --init --recursive
cmake -S ../plumbicon -B ../plumbicon/build -DCMAKE_BUILD_TYPE=Release
cmake --build ../plumbicon/build --target pbtest --parallel

cargo build --release --locked
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
rasterel --diagnostics
```

For an existing Plumbicon checkout with Linux support, start at the submodule step. To use separately built workers, set `PBTEST` and `RASTEREL_PAL` to their executable paths. Rasterel otherwise checks the local build paths and then `PATH`.

The camera requires hardware by default. To allow a software renderer such as Mesa llvmpipe, add `--set hardware=false` to diagnostics and render commands. This allows fallback when a GPU is unavailable.

## Try a test signal

Generate a two-second chart with colour bars, moving highlights and a timing pulse. The chart tools, tests and optional fourth pickup use NumPy. The normal rendering path uses the Python standard library and the external workers.

```sh
python -m pip install -e '.[studio]'
python -m rasterel.charts generate chart.mkv
rasterel chart.mkv test.mkv --preset ogwt1974-studio --cadence 50p --codec ffv1
python -m rasterel.charts measure test.mkv
```

To compare treatments, use a new directory. Each row in `comparison/contact.png` shows four times in the same clip. The directory also contains the videos and a row index.

```sh
python -m rasterel.compare chart.mkv comparison bypass bbc1975 ogwt1974-studio
```

## Render your footage

Use well-tagged SDR material. Native 50p or genuine 50-field interlaced input gives the camera a new motion sample at every scan. For 24p or 25p, the default timing repeats source pictures. Motion interpolation is optional and can distort fast movement. Convert HDR to SDR before rendering.

```sh
# Preview the first five seconds.
rasterel input.mov preview.mp4 --preset ogwt1974-studio --seconds 5

# Reset the pickup tubes on the first picture from each new camera.
rasterel input.mov edit.mp4 --preset ogwt1974-studio --cut 8.2 --cut 21.4

# Preserve the field order of a top-first 50i source for interlaced delivery.
rasterel input.mkv fields.mov --preset ogwt1974-studio --cadence 50i-tff --interlaced --codec prores

# Fine-tune a configuration or process several files.
rasterel input.mov stage.mkv --config examples/stage.toml --set beam=0.8 --codec ffv1
rasterel --batch examples/batch.json --preset ogwt1974-studio
```

Mark camera switches with `--cut`. Leave the tube running through flashes and lighting changes within a shot. The cut time is measured in seconds from the start of the input.

| Option | Use |
| --- | --- |
| `--cadence` | `repeat`, `50p`, `50i-tff`, `50i-bff` or `mci`. See [field handling](docs/studio.md) |
| `--aspect` | `fit` pads, `crop` fills the frame centrally, `stretch` changes the picture shape |
| `--size` | Even dimensions such as `768x576` or `1440x1080`. Interlaced heights must be divisible by four |
| `--codec` | `h264` or `h265` for MP4, `prores` for MOV, `ffv1` for lossless MKV |
| `--interlaced` | Deliver 25 top-first interlaced frames per second |
| `--audio` | `auto` copies compatible tracks or encodes AAC. Choose `copy`, `aac` or `none` to override |
| `--batch` | [JSON pairs](examples/batch.json) relative to the manifest. Jobs run in order and stop on failure |
| `--benchmark` | Measure local throughput with generated 1080p50 input |

Rasterel reads flat [TOML settings](examples/stage.toml). The command-line preset overrides the file's preset selection. File settings then override that base, followed by repeated `--set key=value` options and finally named flags. Use `rasterel --list-effects` for baseline values and `rasterel --help` for the full interface.

## Presets

| Preset | Character |
| --- | --- |
| **`ogwt1974-studio`** | Recommended. Warm midtones, controlled highlights and reduced PAL interference |
| `bbc1975` | Default. Balanced aperture and modest registration error |
| `ogwt1974` | Soft studio image with comb decoding |
| `ogwt1974-master` | Split decoding for clearer edges and shorter midtone integration |
| `ogwt1974-sharper` | Crisper optics and stronger aperture correction |
| `ogwt1974-experimental` | Earlier colour and highlight response used as the basis for Studio |
| `totp1976` | More beam headroom for bright sets |
| `studio1972` | Softer optics and wider registration offset |
| `concert1978` | Stronger overload and halation for moving stage lights |
| `archive1975` | Notch decoding and reduced horizontal bandwidth |
| `clean-plumbicon` | Tube response without composite encoding |
| `bypass` | Scale and retime without camera effects |

See [Studio settings](docs/studio.md), [colour and decoder controls](docs/experimental.md) and [contributing](CONTRIBUTING.md).

## Credits and licence

Rasterel is released under the [MIT licence](LICENSE). The camera simulation comes from Stoatworks Labs’ Plumbicon. The PAL worker uses the ntsc-rs core by valadaptive and contributors with PAL support by Boris Timofeenko. See [third-party credits and licences](THIRD_PARTY.md). Programme names describe stylistic references. No endorsement is implied.
