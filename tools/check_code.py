"""Compile and run every listing on the site.

Each page's Complete listing is extracted unmodified, compiled with warnings as
errors, linked against a small test shim, and run headlessly:

  2d    SDL's software renderer, with AddressSanitizer + UBSan
  3d    SDL_GPU on software Vulkan (lavapipe) with the validation layers, + sanitizers
  bgfx  bgfx's Vulkan backend on lavapipe; shaders compiled by the page's own build.sh

A recipe fails if it doesn't build, crashes, logs an error, trips a sanitizer,
assertion or validation layer, or draws nothing.

  uv run tools/check_code.py                      all tracks
  uv run tools/check_code.py 2d 3d/09 bgfx/2      by track, recipe or prefix
  uv run tools/check_code.py --no-run             compile only
  uv run tools/check_code.py 2d --fuzz            random input, stalls and resizes
  uv run tools/check_code.py --shots              refresh the page screenshots

Native dependencies come from tools/environment.yml plus Xvfb and ImageMagick; see
"Checking the listings" in ARCHITECTURE.md for the template and bgfx checkouts.
"""

from __future__ import annotations

import argparse
import logging
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

import build_shaders
from recipes import ROOT, Recipe, recipes, setup_logging
from scenarios import BLANK_OK, DEFAULT_FRAMES, SCENARIOS

log = logging.getLogger("check")
SUPPORT = ROOT / "tools/support"
SHOT_WIDTH = 960
FUZZ_FRAMES = {"2d": 400, "3d": 150, "bgfx": 150}     # software Vulkan is slow

WRAPS = {
    "2d": ("SHIM_2D", ["SDL_GetTicksNS", "SDL_GetKeyboardState", "SDL_RenderPresent"]),
    "3d": ("SHIM_GPU", ["SDL_GetTicksNS", "SDL_GetKeyboardState", "SDL_ClaimWindowForGPUDevice",
                        "SDL_WaitAndAcquireGPUSwapchainTexture", "SDL_SubmitGPUCommandBuffer"]),
    "bgfx": ("SHIM_BGFX", ["SDL_GetTicksNS", "SDL_GetKeyboardState", "SDL_CreateWindow", "_ZN4bgfx5frameEh"]),
}
# Anything here in a recipe's output is a failure even if it exits with 0.
BAD_OUTPUT = re.compile(
    r"VUID-|Validation Error|runtime error:|AddressSanitizer|LeakSanitizer|ASSERT|BGFX FATAL"
    r"|SHIM-ERROR|missing |unsupported|No supported|Assertion", re.I)
# ...except these, which are about the test machine rather than the recipe.
NOISE = re.compile(r"librenderdoc|enabledLayerCount|Validation layers? (enabled|available)", re.I)


@dataclass
class Env:
    sdl: Path                 # prefix with include/ lib/ share/vulkan
    template: Path            # checkout of digster/sdl3-2d (for gfx.hpp / gfx.cpp)
    bgfx: Path | None         # bgfx.cmake install prefix
    bgfx_lib: Path | None     # optional: directory with debug (asserting) bgfx libs
    shadercross: Path | None  # SDL_shadercross install prefix, for 3d/13
    work: Path
    run: bool
    fuzz: bool
    shots: bool


@dataclass
class Result:
    recipe: Recipe
    problem: str = ""         # empty means it passed
    detail: str = ""


def sh(cmd: list, **kw) -> subprocess.CompletedProcess:
    log.debug("$ %s", " ".join(map(str, cmd)))
    return subprocess.run([str(c) for c in cmd], capture_output=True, text=True, errors="replace", **kw)


def compile_recipe(r: Recipe, env: Env, dst: Path) -> tuple[Path, str]:
    """Build one listing. Returns (binary, error text)."""
    src = dst / f"{r.name}.cpp"
    src.write_text(r.listing)
    define, wraps = WRAPS[r.track]
    sanitize = [] if r.track == "bgfx" else ["-fsanitize=address,undefined", "-fno-sanitize-recover=undefined"]
    inc = [f"-I{env.sdl}/include"]
    libs = [f"-L{env.sdl}/lib", f"-Wl,-rpath,{env.sdl}/lib", f"-Wl,-rpath-link,{env.sdl}/lib", "-lSDL3"]
    extra: list = []
    if r.track == "2d":
        inc.append(f"-I{env.template}/examples/cpp")
        extra.append(env.template / "examples/cpp/gfx.cpp")
    if r.id == "3d/13":
        inc.append(f"-I{env.shadercross}/include")
        libs = [f"-L{env.shadercross}/lib", f"-Wl,-rpath,{env.shadercross}/lib", "-lSDL3_shadercross", *libs]
    if r.track == "bgfx":
        inc += [f"-I{env.bgfx}/include", "-DBX_CONFIG_DEBUG=0"]   # what bgfx's CMake package sets
        if platform.machine() in ("x86_64", "AMD64"):
            inc.append("-msse4.2")
        libs = [f"-L{env.bgfx_lib or env.bgfx / 'lib'}", "-lbgfx", "-lbimg", "-lbx", *libs,
                "-lGL", "-lEGL", "-lX11", "-lwayland-egl", "-ldl", "-lpthread"]

    cxx = os.environ.get("CXX", "c++")
    std = "-std=c++20" if r.track == "bgfx" else "-std=c++17"      # bgfx's headers require 20
    obj, exe = dst / f"{r.name}.o", dst / r.name
    # The listing itself: warnings are errors, because readers see them too.
    p = sh([cxx, std, "-Wall", "-Wextra", "-Werror", "-g", "-O1", *sanitize, *inc, "-c", src, "-o", obj])
    if p.returncode:
        return exe, p.stderr
    p = sh([cxx, std, "-g", "-O1", *sanitize, *inc, f"-D{define}", obj, *extra, SUPPORT / "shim.cpp",
            *[f"-Wl,--wrap={w}" for w in wraps], *libs, "-o", exe])
    return exe, p.stderr if p.returncode else ""


def prepare_shaders(r: Recipe, env: Env, cwd: Path) -> str:
    """Put the shaders where the page tells the reader to. Returns error text."""
    for name, text in r.files.items():
        (f := cwd / name).parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)
    if r.id == "3d/13":                                    # uses the template's own GLSL sources
        folder = "examples/cpp-gpu-shadercross/shaders"
        (cwd / folder / "build").mkdir(parents=True, exist_ok=True)
        for stage in ("vert", "frag"):
            p = sh(["glslangValidator", "-V", "-S", stage, env.template / folder / f"triangle.{stage}.glsl",
                    "-o", cwd / folder / "build" / f"triangle.{stage}.spv"])
            if p.returncode:
                return p.stdout
    elif r.track == "3d":
        shutil.copytree(env.work / "spirv/shaders", cwd / "shaders", dirs_exist_ok=True)
    elif r.track == "bgfx" and r.files:
        build = next(x for x in recipes("bgfx") if x.number == "04").files["shaders/bgfx/build.sh"]
        (script := cwd / "shaders/bgfx/build.sh").write_text(build)
        p = sh(["bash", script, r.number], cwd=cwd, env=os.environ | {
            "BGFX_PREFIX": str(env.bgfx), "TARGETS": "spirv"})
        if p.returncode:
            return p.stdout + p.stderr
    return ""


def run_recipe(r: Recipe, env: Env, exe: Path, cwd: Path) -> tuple[str, str]:
    """Run one binary headlessly. Returns (problem, detail)."""
    if err := prepare_shaders(r, env, cwd):
        return "shaders do not compile", err
    frames, script = SCENARIOS.get(r.id, (DEFAULT_FRAMES[r.track], ""))
    shot = cwd / "shot.png"
    e = os.environ | {
        "SHIM_FRAMES": str(FUZZ_FRAMES[r.track]) if env.fuzz else str(frames), "SHIM_INPUT": "" if env.fuzz else script,
        "SHIM_SHOT": str(shot), "SDL_AUDIO_DRIVER": "dummy", "XDG_DATA_HOME": str(cwd), "HOME": str(cwd),
        "LD_LIBRARY_PATH": f"{env.sdl}/lib", "VK_LAYER_PATH": f"{env.sdl}/share/vulkan/explicit_layer.d",
        "VK_DRIVER_FILES": str(next((env.sdl / "share/vulkan/icd.d").glob("lvp_icd*.json"), "")),
    }
    if env.fuzz:
        e["SHIM_FUZZ"] = "1"
    xvfb = None
    if r.track == "2d":
        e |= {"SDL_VIDEO_DRIVER": "dummy", "SDL_RENDER_DRIVER": "software"}
    else:
        # LeakSanitizer reports the Vulkan driver's own allocations, so it's off here.
        rd, wr = os.pipe()
        xvfb = subprocess.Popen(["Xvfb", "-displayfd", str(wr), "-screen", "0", "1400x1000x24", "-nolisten", "tcp"],
                                pass_fds=[wr], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(wr)
        with os.fdopen(rd) as f:
            display = f.readline().strip()
        e |= {"SDL_VIDEO_DRIVER": "x11", "DISPLAY": f":{display}", "ASAN_OPTIONS": "detect_leaks=0"}
    try:
        p = sh([exe], cwd=cwd, env=e, timeout=120)
        out, code = p.stdout + p.stderr, p.returncode
    except subprocess.TimeoutExpired as t:
        out, code = (t.stdout or b"").decode(errors="replace"), "timeout"
    finally:
        if xvfb:
            xvfb.terminate()
            xvfb.wait()

    bad = [line for line in out.splitlines() if BAD_OUTPUT.search(line) and not NOISE.search(line)]
    tail = "\n".join(out.splitlines()[-25:])
    if code != 0:
        return f"exit code {code}", "\n".join(bad[:8]) or tail
    if bad:
        return "errors in output", "\n".join(bad[:8])
    if "SHIM-DONE" not in out or not shot.exists():
        return "never reached the last frame", tail
    with Image.open(shot) as im:
        im = im.convert("RGB")
        if not env.fuzz and r.id not in BLANK_OK and len(im.getcolors(maxcolors=1 << 24) or [0, 0]) < 2:
            return "drew nothing", ""
        if env.shots and r.id not in BLANK_OK:
            im.thumbnail((SHOT_WIDTH, SHOT_WIDTH))
            (dst := ROOT / r.track / "img").mkdir(exist_ok=True)
            im.save(dst / f"{r.number}.webp", quality=82, method=6)
    return "", ""


def check(r: Recipe, env: Env) -> Result:
    dst = env.work / r.track / r.number
    (cwd := dst / "cwd").mkdir(parents=True, exist_ok=True)
    exe, err = compile_recipe(r, env, dst)
    if err:
        return Result(r, "does not compile", err)
    if not env.run:
        return Result(r)
    return Result(r, *run_recipe(r, env, exe, cwd))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("only", nargs="*", help="track, recipe id or prefix; default: everything")
    ap.add_argument("--sdl", type=Path, default=os.environ.get("SDL3_PREFIX") or os.environ.get("CONDA_PREFIX"))
    ap.add_argument("--template", type=Path, default=os.environ.get("SDL3_TEMPLATE", ROOT.parent / "sdl3-2d"))
    ap.add_argument("--bgfx", type=Path, default=os.environ.get("BGFX_PREFIX"))
    ap.add_argument("--bgfx-lib", type=Path, default=os.environ.get("BGFX_LIB"))
    ap.add_argument("--shadercross", type=Path, default=os.environ.get("SHADERCROSS_PREFIX"),
                    help="SDL_shadercross install prefix; without it 3d/13 is skipped")
    ap.add_argument("--no-run", action="store_true", help="compile only")
    ap.add_argument("--fuzz", action="store_true", help="random input instead of the scripted scenario")
    ap.add_argument("--shots", action="store_true", help="write <track>/img/NN.webp")
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    ap.add_argument("--keep", type=Path, help="build here and keep the files")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    setup_logging(args.verbose)

    todo = [r for r in recipes() if r.listing and (not args.only or any(r.id.startswith(o) for o in args.only))]
    if not args.shadercross and any(r.id == "3d/13" for r in todo):
        log.warning("skipping 3d/13: no --shadercross prefix")
        todo = [r for r in todo if r.id != "3d/13"]
    if not todo:
        ap.error("nothing matches")
    if not args.sdl:
        ap.error("pass --sdl or activate the environment from tools/environment.yml")
    if any(r.track == "bgfx" for r in todo) and not args.bgfx:
        ap.error("the bgfx track needs --bgfx (a bgfx.cmake install prefix)")

    with tempfile.TemporaryDirectory(prefix="recipes-") as tmp:
        work = (args.keep or Path(tmp)).resolve()
        work.mkdir(parents=True, exist_ok=True)
        env = Env(Path(args.sdl).resolve(), args.template.resolve(), args.bgfx and args.bgfx.resolve(),
                  args.bgfx_lib and args.bgfx_lib.resolve(), args.shadercross and args.shadercross.resolve(), work, not args.no_run, args.fuzz, args.shots)
        if env.run and any(r.track == "3d" for r in todo):
            glsl = build_shaders.glsl_sources()
            for name, data in build_shaders.compile_spirv(glsl).items():
                (f := work / "spirv" / name).parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(data)
        with ThreadPoolExecutor(args.jobs) as pool:
            results = list(pool.map(lambda r: check(r, env), todo))

    failed = [x for x in results if x.problem]
    for x in failed:
        log.error("%s: %s\n%s", x.recipe.id, x.problem, x.detail.rstrip()[:3000])
    log.info("%d of %d recipes passed", len(results) - len(failed), len(results))
    return bool(failed)


if __name__ == "__main__":
    sys.exit(main())
