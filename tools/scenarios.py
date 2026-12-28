"""How to drive each recipe for its screenshot and smoke run.

frames: which frame to capture. script: SHIM_INPUT (see tools/support/shim.cpp), so
interactive recipes show something. Anything not listed uses the defaults.
"""

from __future__ import annotations

DEFAULT_FRAMES = {"2d": 90, "3d": 60, "bgfx": 60}

# recipe id -> (frames, input script)
SCENARIOS: dict[str, tuple[int, str]] = {
    # ---- 2D ----
    "2d/03": (60, "2:tap Space;4:tap Space;6:tap Space;8:down Right;20:down Down;30:click 470 200;40:move 560 250"),
    "2d/08": (60, "57:tap Space"),
    "2d/09": (60, "5:tap Space;9:tap Space;13:tap Space"),
    "2d/10": (70, "2:down Right;2:down Down"),
    "2d/11": (90, "50:click 250 200;62:click 560 160;74:click 420 330"),
    "2d/12": (150, ""),
    "2d/13": (30, ""),
    "2d/14": (60, "10:tap Up;14:tap Up;57:tap Space"),
    "2d/15": (30, "12:move 100 190"),
    "2d/18": (75, ""),
    "2d/21": (150, ""),
    "2d/22": (110, "2:down Right"),
    "2d/23": (70, "30:tap Space"),
    "2d/24": (60, "4:tap Return;6:down Right;8:down Down;40:up Right;40:up Down;50:tap P"),
    "2d/25": (420, "300:move 300 200;301:press;360:move 520 260;400:release"),
    "2d/26": (75, "5:click 700 480"),
    "2d/28": (110, "4:down Up;24:down Right;44:up Right;40:tap Space;52:tap Space;64:tap Space;76:tap Space;90:tap Space;102:tap Space"),
    # ---- 3D ----
    "3d/09": (120, ""),
    "3d/14": (50, ""),
    "3d/15": (90, ""),
    "3d/27": (240, ""),
    # ---- bgfx ----
    "bgfx/06": (80, ""),
    "bgfx/14": (30, "5:move 560 270"),
    "bgfx/16": (300, ""),
    "bgfx/17": (30, "3:move 600 300;4:press;8:move 760 240;9:release"),
    "bgfx/20": (40, ""),
    "bgfx/22": (150, "60:move 860 260;61:press"),
}

# Recipes whose correct output is a plain cleared window.
BLANK_OK = {"2d/01", "bgfx/01"}
