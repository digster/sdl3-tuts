#!/usr/bin/env bash
# Build the bgfx version the recipes target, for tools/check_code.py.
#
#   tools/setup_bgfx.sh <install-prefix>
#
# Same steps as the setup section of bgfx/index.html, with one difference: bgfx's own
# assertions are switched on, so API misuse in a listing fails the check.
# Takes about ten minutes. On Debian/Ubuntu it needs: libgl-dev libx11-dev libwayland-dev
set -euo pipefail

# Keep in step with bgfx/index.html (tools/check_site.py compares them).
BGFX_CMAKE_TAG=v1.178.9699-627

prefix=$(mkdir -p "${1:?usage: setup_bgfx.sh <install-prefix>}" && cd "$1" && pwd)
src=$(mktemp -d)
trap 'rm -rf "$src"' EXIT

git clone --quiet --depth 1 --branch "$BGFX_CMAKE_TAG" https://github.com/bkaradzic/bgfx.cmake "$src/bgfx.cmake"
cmake -S "$src/bgfx.cmake" -B "$src/build" -DCMAKE_BUILD_TYPE=Release -DBX_CONFIG_DEBUG=ON \
      -DBGFX_BUILD_EXAMPLES=OFF -DBGFX_BUILD_TOOLS_GEOMETRY=OFF -DBGFX_BUILD_TOOLS_TEXTURE=OFF \
      -DBGFX_BUILD_TOOLS_BIN2C=OFF -DCMAKE_INSTALL_PREFIX="$prefix"
cmake --build "$src/build" --parallel "$(nproc)"
cmake --install "$src/build"
echo "bgfx $BGFX_CMAKE_TAG installed in $prefix"
