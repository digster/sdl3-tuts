# Learnings

Traps that have produced real bugs in these recipes. Background: `memory/2026-12-28.md`.

## Process

- **Compile and run every listing.** `tools/check_code.py` does it. "Matches the existing
  pattern" is how the same bug ended up in eight recipes.
- **Then look at the picture.** Inside-out cubes, a missing depth buffer, invisible text and a
  quad facing away from its light all passed every automatic check.
- **Never write `cmake --build … --parallel` without a number.** With Makefiles that means
  unlimited jobs; bgfx's 700 files will exhaust the machine's memory.

## bgfx

- **The API changes without notice.** The version is pinned in `tools/setup_bgfx.sh`.
- **Fill in `init.swapChain`, don't assign to it.** `bgfx::Init` pre-fills defaults such as the
  depth buffer; a fresh `SwapChain` has none, and depth testing silently stops.
- **On Wayland, set `platformData.type`**, or bgfx treats the surface as an X11 window and crashes.
- **Winding.** `BGFX_STATE_DEFAULT` keeps faces that run counter-clockwise on screen, and bx's
  view is left-handed. Data from a right-handed source comes out inside out: swap two indices
  per triangle.
- **`bx::mtxMul(out, a, b)` applies `a` first**, so view-projection is `mtxMul(vp, view, proj)`.
- **Left-handed view space: smaller z is nearer.** Depth comparisons copied from the 3D track
  (right-handed) must be reversed.
- **`NUM_THREADS` must sit directly above `main`.** A helper function in between silently gives
  a 1x1x1 workgroup.
- **A compute-writable buffer can't be filled from the CPU.** Seed it in the first dispatch.
- **Points need `gl_PointSize`** in the vertex shader on Vulkan.
- **`createShader(nullptr)` and `shutdown()` before a successful `init()` both crash.**

## SDL3 and shaders

- **`SDL_CreateGPUDevice` returns null when no backend takes your shader formats.** Unchecked,
  that becomes a silent segfault. Check every handle.
- **MSL `float3` is 16 bytes.** `float3` + pad doesn't match a C++ `float[3]` + pad. Use `float4`
  on both sides. (`tools/msl2glsl.py` rejects the bad layout.)
- **Renderers default to `SDL_BLENDMODE_NONE`**; textures with alpha default to BLEND.
- **`gfx::clear` and friends leave their colour set.** Set the draw colour before drawing text.
- **Mouse events are in window units**, not pixels. Divide by `SDL_GetWindowSize`.
- **`SDL_min` / `SDL_max` / `SDL_clamp` are macros.** An argument with side effects, such as
  `SDL_rand()`, runs twice.
- **`SDL_GetAudioStreamAvailable` counts bytes in the device's format.** To see how much of your
  own data is left, use `SDL_GetAudioStreamQueued`.
