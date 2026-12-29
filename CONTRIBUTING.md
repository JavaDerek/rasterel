# Contributing

Build both workers as described in README.md. In the activated environment run the following from the repository root. With uv, substitute uv pip for python -m pip.

```sh
python -m pip install -r requirements-validation.txt
cargo build --release --locked
unset DISPLAY WAYLAND_DISPLAY
python -m unittest discover -s tests -v
```

The integration suite requires Linux EGL, both workers, FFmpeg 8 with libx264 and NumPy. It allows software rendering. Use the Mesa vendor selection in the Plumbicon guide to force llvmpipe. The failure-path test intentionally breaks a pipe. Check the final unittest status. Keep hardware-required diagnostics separate.

Keep signal algorithms in their upstream projects where possible. Send changes to the Linux harness separately. Include a synthetic reproduction, settings, driver and before/after measurements for signal changes. Check field transitions and audio offsets. Avoid committing footage, render outputs, build trees or local environments. Do not change numerical tolerances to conceal a regression. Describe empirical choices and cite measurements before claiming a specific camera or programme match.

Keep Cargo.lock and the validation pins current with changes. Check source notices before adopting new components. Format Python with Ruff and Rust with rustfmt. Contributions are under the project's MIT license.
