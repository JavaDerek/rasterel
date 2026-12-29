"""Build an optional local probe against a sibling CMake Makefiles release build."""

from pathlib import Path
import shlex
import subprocess as sp

from rasterel.media import camera
from rasterel.config import settings

root = Path(__file__).resolve().parents[1]
pb = root.parent / "plumbicon"
build = pb / "build"
target = build / "CMakeFiles/pbtest.dir"
args = shlex.split((target / "link.txt").read_text())
for line in (target / "flags.make").read_text().splitlines():
    if line.startswith(("CXX_INCLUDES =", "CXX_FLAGS =", "CXX_DEFINES =")):
        args += shlex.split(line.partition("=")[2])
args = [s for s in args if "--dependency-file" not in s]
args[args.index("CMakeFiles/pbtest.dir/tools/pbtest/main.cpp.o")] = str(
    root / "tests/transfer.cpp"
)
args[args.index("-o") + 1] = "transfer"
sp.run([*args, "-I", str(pb / "tools/pbtest")], cwd=build, check=True)
cmd = camera(settings())
sp.run([str(build / "transfer"), *cmd[cmd.index("--set") + 1 :: 2]], check=True)
