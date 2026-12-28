# Learnings

Traps that have produced real bugs in these recipes. Details: `memory/2026-12-28.md`.

- **Listings can be compiled and run here.** conda-forge has SDL3, Mesa lavapipe (software
  Vulkan) and Vulkan validation layers; Xvfb provides the display. Do not ship a listing on
  "matches the existing pattern" alone.
- **bgfx breaks its API without notice.** Name the bgfx version a listing was tested against.
- **bgfx culling.** `BGFX_STATE_DEFAULT` with bx's default left-handed view needs triangles
  wound clockwise around the outward normal, as in recipe 07. The opposite renders inside out.
- **bx matrices.** `bx::mtxMul(out, a, b)` applies `a` first, so view-projection is
  `mtxMul(vp, view, proj)`. `mtxLookAt` is left-handed by default: view-space z grows with depth.
- **bgfx compute shaders.** `NUM_THREADS` must sit directly above `main`; a helper function in
  between silently gives a 1x1x1 workgroup. Write-only buffers are `BUFFER_WO`.
- **MSL `float3` is 16 bytes.** `float3` followed by a `float` pad does not match a C++
  `float[3]` plus pad. Use `float4` on both sides.
- **SDL3 renderers default to `SDL_BLENDMODE_NONE`** for draw colours; set BLEND for alpha.
- **Mouse events are in window coordinates**, not pixels. Scale by the pixel density when the
  window uses `SDL_WINDOW_HIGH_PIXEL_DENSITY`.
- **Check every handle.** Unchecked null devices turn a clear error into a silent segfault.
