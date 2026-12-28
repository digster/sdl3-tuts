#!/usr/bin/env bash
# Build SDL_shadercross, which only recipe 3d/13 needs, for tools/check_code.py.
#
#   tools/setup_shadercross.sh <install-prefix>
#
# Run inside the environment from tools/environment.yml, which provides SDL3 and
# SPIRV-Cross. DXC is left out: the recipe's default mode doesn't use it.
set -euo pipefail

COMMIT=45ffcfb83004651755c816c196666d0d7456ee63   # no releases yet, so pin

prefix=$(mkdir -p "${1:?usage: setup_shadercross.sh <install-prefix>}" && cd "$1" && pwd)
deps=${CONDA_PREFIX:?activate the environment from tools/environment.yml first}
src=$(mktemp -d)
trap 'rm -rf "$src"' EXIT

git init --quiet "$src"
git -C "$src" fetch --quiet --depth 1 https://github.com/libsdl-org/SDL_shadercross "$COMMIT"
git -C "$src" checkout --quiet FETCH_HEAD
cmake -S "$src" -B "$src/build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH="$deps" \
      -DSDLSHADERCROSS_DXC=OFF -DSDLSHADERCROSS_VENDORED=OFF -DSDLSHADERCROSS_SPIRVCROSS_SHARED=ON \
      -DSDLSHADERCROSS_INSTALL=ON -DCMAKE_INSTALL_PREFIX="$prefix"
cmake --build "$src/build" --parallel "$(nproc)"
cmake --install "$src/build"
