"""Build the shader downloads that accompany the listings.

  3d/shaders.zip    GLSL + SPIR-V twins of every MSL shader in the 3D track
  bgfx/shaders.zip  the .sc sources shown on the bgfx pages, plus build.sh

  uv run tools/build_shaders.py            rebuild both (needs glslangValidator)
  uv run tools/build_shaders.py --check    fail if the committed zips are out of date
  uv run tools/build_shaders.py --out DIR  also write the files, unzipped, into DIR
"""

from __future__ import annotations

import argparse
import logging
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from msl2glsl import translate
from recipes import ROOT, recipes, setup_logging

log = logging.getLogger("shaders")


def glsl_sources() -> dict[str, str]:
    """shaders/3d/NN/<entry>.<stage> -> GLSL, for every MSL shader in the 3D track."""
    out = {}
    for r in recipes("3d"):
        threads = re.search(r"threadcount_x\s*=\s*(\d+)", r.listing)
        for msl in r.msl:
            sh = translate(msl, local_size=int(threads[1]) if threads else 1, origin=f"3d/{r.path.name}")
            key = f"shaders/3d/{r.number}/{sh.entry}.{sh.ext}"
            if key in out:
                raise SystemExit(f"{r.id}: entry point {sh.entry} is used twice")
            out[key] = sh.glsl
    return out


def bgfx_sources() -> dict[str, str]:
    """Every file a bgfx page asks the reader to save (paths come from data-file)."""
    out: dict[str, str] = {}
    for r in recipes("bgfx"):
        out |= r.files
    return out


def compile_spirv(glsl: dict[str, str]) -> dict[str, bytes]:
    exe = shutil.which("glslangValidator") or shutil.which("glslang")
    if not exe:
        raise SystemExit("glslangValidator not found (package glslang-tools / glslang)")
    out = {}
    with tempfile.TemporaryDirectory() as tmp:
        for name, text in glsl.items():
            src, spv = Path(tmp) / Path(name).name, Path(tmp) / "out.spv"
            src.write_text(text)
            r = subprocess.run([exe, "-V", "--target-env", "vulkan1.0", src, "-o", spv],
                               capture_output=True, text=True)
            if r.returncode:
                raise SystemExit(f"{name} does not compile:\n{r.stdout}")
            out[str(Path(name).with_suffix(".spv"))] = spv.read_bytes()
    return out


def write_zip(path: Path, files: dict[str, bytes]) -> None:
    # Fixed timestamps and order: rebuilding without changes leaves git clean.
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o755 if name.endswith(".sh") else 0o644) << 16
            z.writestr(info, files[name])
    log.info("%s: %d files, %.0f KB", path.relative_to(ROOT), len(files), path.stat().st_size / 1024)


def stale(path: Path, want: dict[str, str], extra: set[str]) -> list[str]:
    """Differences between a committed zip and what the pages say it should hold."""
    if not path.exists():
        return [f"{path.relative_to(ROOT)} is missing"]
    with zipfile.ZipFile(path) as z:
        have = set(z.namelist())
        msgs = [f"missing {n}" for n in sorted((set(want) | extra) - have)]
        msgs += [f"unexpected {n}" for n in sorted(have - set(want) - extra)]
        msgs += [f"outdated {n}" for n in sorted(set(want) & have) if z.read(n).decode() != want[n]]
    return [f"{path.relative_to(ROOT)}: {m}" for m in msgs]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="verify the committed zips instead of writing them")
    ap.add_argument("--out", type=Path, help="also write the files unzipped into this directory")
    args = ap.parse_args()
    setup_logging()

    glsl, sc = glsl_sources(), bgfx_sources()
    spv_names = {str(Path(n).with_suffix(".spv")) for n in glsl}
    zip3d, zipbgfx = ROOT / "3d/shaders.zip", ROOT / "bgfx/shaders.zip"

    if args.check:
        problems = stale(zip3d, glsl, spv_names) + stale(zipbgfx, sc, set())
        for p in problems:
            log.error(p)
        if not problems:
            log.info("shader zips match the pages (%d GLSL, %d bgfx files)", len(glsl), len(sc))
        return bool(problems)

    files3d = {n: t.encode() for n, t in glsl.items()} | compile_spirv(glsl)
    filesb = {n: t.encode() for n, t in sc.items()}
    if args.out:
        for name, data in (files3d | filesb).items():
            (dst := args.out / name).parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(data)
    else:
        write_zip(zip3d, files3d)
        write_zip(zipbgfx, filesb)
    return 0


if __name__ == "__main__":
    sys.exit(main())
