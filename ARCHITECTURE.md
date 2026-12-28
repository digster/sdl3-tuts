# Architecture

The "big picture" of the **SDL3 Recipes** site: how the pages fit together, how they are
checked, and the conventions to follow when extending them. For what the site teaches and
how to run a recipe, see the [README](README.md).

## What kind of project this is

A **zero-build static website**, served by GitHub Pages straight from `main`. The
deliverable *is* the set of `.html` files plus `style.css` and `site.js`. Nothing has to be
generated to view or publish it.

Around that sits **developer tooling** (`tools/`, `tests/`, the GitHub Actions workflow) that
proves the pages work: it extracts each C++ listing from the HTML, compiles it, runs it
headlessly and looks at the result.

**The HTML pages are the single source of truth.** There is no second copy of any listing or
shader in the repo. Two things are generated *from* the pages and committed, because Pages
has no build step:

| Generated | From | By |
|-----------|------|----|
| `3d/shaders.zip`, `bgfx/shaders.zip` | shader code in the pages | `uv run tools/build_shaders.py` |
| `2d/img/`, `3d/img/`, `bgfx/img/` | running the listings | `uv run tools/check_code.py --shots` |

CI fails if a zip is out of date.

The only runtime dependency is [Prism.js](https://prismjs.com/) from a CDN (version-pinned,
with integrity hashes). `site.js` adds copy buttons and heading links; every page works
without JavaScript.

## Relationship to the sdl3-2d template

The 2D and 3D listings are drop-in replacements for files in
[digster/sdl3-2d](https://github.com/digster/sdl3-2d), a separate starter repo that holds
the build. The 2D track also uses its `gfx.hpp` helpers. Pages link to it on GitHub with
absolute URLs; **no link may point outside this repo with `../`**, because on the live site
that resolves to a different project.

The bgfx track does not use the template. Its setup section carries a `CMakeLists.txt` that
works on every platform.

## Page topology

```
index.html
  ├── 2d/index.html    → 2d/01-*.html … 2d/28-*.html
  ├── 3d/index.html    → 3d/01-*.html … 3d/31-*.html
  └── bgfx/index.html  → bgfx/01-*.html … bgfx/28-*.html
```

- Each recipe's footer links to the previous and next recipe. The *last* recipe of a track
  links to the next track instead, forming one 2D → 3D → bgfx reading order.
- Recipe pages have a fixed shape: What you'll learn, Prerequisites, Walkthrough, Complete
  listing, (Shader files, bgfx only), Try it yourself.

## How shaders work

**3D track.** Listings embed Metal source (MSL), because it reads well next to the C++ and
needs no tooling on macOS. Every other backend needs SPIR-V, so each listing's
`make_shader()` loads `shaders/3d/NN/<entry point>.spv` instead. Those files come from
`tools/msl2glsl.py`, which translates the page's MSL to GLSL, and `glslangValidator`. The
translator knows only the constructs the recipes use and fails loudly on anything else. It
also rejects a `float3` followed by another member in a uniform block, a layout trap that
once broke recipe 09.

**bgfx track.** Pages show complete `.sc` files. A block that is a file to save carries
`<pre data-file="shaders/bgfx/NN/name.sc">`; the tools and the zip use that attribute, and
the page shows it as the block's header. Readers compile with `shaders/bgfx/build.sh NN`,
which itself lives in recipe 04.

## Conventions a contributor must follow

`tools/check_site.py` enforces most of these.

- **Append, don't renumber.** New recipes go *after* a track's last recipe. Re-wire the
  previous last recipe's footer and closing paragraph; existing numbers never shift.
- **Self-contained listings.** Each Complete listing must compile as a single file: no
  "elided" helpers, no `extern` data, no asset files. (The exceptions are `gfx.hpp` in 2D
  and compiled shaders.)
- **Shared helpers stay identical.** Because listings are self-contained, helpers such as
  `mat4_mul`, `make_shader` or `describeWindow` are copied into many pages. Change one, change
  all; the check compares them.
- **HTML-escape code blocks** (`&lt;` `&gt;` `&amp;`), give each a `language-*` class, and put
  a file's name in `data-file`, never in the code itself, where it would break pasting.
- **Prism load order.** Grammars that extend another (`cpp`, `glsl`, `hlsl`) need `prism-c`
  loaded first.
- **Keep counts, titles and badges in sync** between a recipe, its track index and the home
  page.
- **Every heading has an `id`, every image has `alt`, `width` and `height`**, and every page
  has a description, canonical URL and Open Graph tags. Copy the `<head>` of an existing page.
- **Colours come from the tokens** at the top of `style.css`, which is what makes dark mode
  work. Text tokens meet WCAG AA in both themes.
- **bgfx version.** The tag in `tools/setup_bgfx.sh` and the one in `bgfx/index.html` must
  match. bgfx changes its API often, so moving the pin means re-running the whole track.

### Adding a recipe

1. Copy an existing page of the same track and write it.
2. Add it to the track's `index.html`; update the footer chain and counts.
3. If it needs input to show something, add it to `tools/scenarios.py`.
4. `uv run tools/build_shaders.py`, then
   `uv run tools/check_code.py <track>/<NN> --shots`. **Look at the screenshot**: a program can
   pass every check and still draw the wrong thing.
5. Write the image's alt text, then run `uv run tools/check_site.py` and `uv run pytest`.

## Checking the listings

`tools/check_code.py` compiles each listing unmodified with `-Wall -Wextra -Werror`, links it
with a small shim, and runs it:

| Track | Runs on | Extra checks |
|-------|---------|--------------|
| 2D   | SDL's software renderer | AddressSanitizer, UBSan |
| 3D   | SDL_GPU on lavapipe (software Vulkan), under Xvfb | Vulkan validation layers, sanitizers |
| bgfx | bgfx's Vulkan backend on lavapipe | bgfx's assertions, validation layers; shaders built by the page's own `build.sh` |

`tools/support/shim.cpp` uses the linker's `--wrap` to intercept a few calls. It counts
frames, replays input from `tools/scenarios.py`, saves the last frame and then quits through
the normal event path. It also replaces the clock with a 60 Hz one driven by the frame
counter, so results and screenshots don't depend on the machine's speed.

`--fuzz` swaps the script for random input, stalls and window resizes; CI runs both modes.

What this **cannot** cover: Metal, D3D12, macOS, Windows, real gamepads and audio devices.

Setup on Linux:

```sh
micromamba create -f tools/environment.yml && micromamba activate sdl3-recipes
sudo apt install xvfb imagemagick libgl-dev libegl-dev libx11-dev libwayland-dev
git clone https://github.com/digster/sdl3-2d ../sdl3-2d
tools/setup_shadercross.sh .deps/shadercross     # only for 3d/13; seconds
tools/setup_bgfx.sh .deps/bgfx                   # only for the bgfx track; ~10 minutes

export SHADERCROSS_PREFIX=.deps/shadercross BGFX_PREFIX=.deps/bgfx
uv run tools/check_code.py                       # everything
uv run tools/check_code.py 3d/09 bgfx            # one recipe, or a whole track
uv run tools/check_code.py 2d/28 --keep /tmp/x   # keep the build to debug it
```

## Working-notes workflow

- **`memory/YYYY-MM-DD.md`**: a dated log per work session. Read the most recent entries to
  pick up context.
- **`LEARNINGS.md`**: traps that have produced real bugs. Read it before writing graphics code.
- **`PROMPT.md`**: a running log of the prompts that drove each change.
