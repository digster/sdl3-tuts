"""Read code out of the recipe pages.

The HTML pages are the single source of truth: there is no separate copy of any
listing or shader in the repo. Everything the other tools compile, run or zip is
pulled from the pages through this module.
"""

from __future__ import annotations

import html
import logging
import re
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRACKS = ("2d", "3d", "bgfx")

# <pre data-file="..."><code class="language-x">...</code></pre>
_BLOCK = re.compile(r'<pre(?P<attrs>[^>]*)><code(?P<cls>[^>]*)>(?P<body>.*?)</code></pre>', re.S)


def setup_logging(verbose: bool = False) -> None:
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO,
                        format="%(levelname)-7s %(message)s")


@dataclass(frozen=True)
class Block:
    """One code block on a page, already HTML-unescaped."""

    start: int            # character offset in the page
    language: str         # "cpp", "bash", "glsl", ...
    file: str | None      # data-file attribute: where a reader should save it
    code: str


@dataclass(frozen=True)
class Recipe:
    track: str
    path: Path

    @property
    def number(self) -> str:
        return self.path.name[:2]

    @property
    def id(self) -> str:                     # e.g. "3d/09"
        return f"{self.track}/{self.number}"

    @property
    def name(self) -> str:                   # e.g. "09-phong-lighting"
        return self.path.stem

    @cached_property
    def html(self) -> str:
        return self.path.read_text(encoding="utf-8")

    @cached_property
    def blocks(self) -> list[Block]:
        out = []
        for m in _BLOCK.finditer(self.html):
            lang = re.search(r"language-(\w+)", m["cls"])
            file = re.search(r'data-file="([^"]+)"', m["attrs"])
            code = html.unescape(re.sub(r"<[^>]+>", "", m["body"]))
            out.append(Block(m.start(), lang[1] if lang else "", file[1] if file else None, code))
        return out

    @cached_property
    def listing(self) -> str:
        """The drop-in C++ file, or "" when the page has none (bgfx/04 is about tooling)."""
        start = self.html.index('id="complete-listing"')
        return next((b.code for b in self.blocks
                     if b.start > start and b.language == "cpp" and "SDL_AppInit" in b.code), "")

    @cached_property
    def files(self) -> dict[str, str]:
        """Extra files the page tells the reader to save, keyed by path (data-file)."""
        return {b.file: b.code for b in self.blocks if b.file}

    @cached_property
    def msl(self) -> list[str]:
        """Metal shader sources embedded in the listing as R"msl(...)msl" strings."""
        return re.findall(r'R"msl\((.*?)\)msl"', self.listing, re.S)


def recipes(*tracks: str) -> list[Recipe]:
    return [Recipe(t, p) for t in (tracks or TRACKS) for p in sorted((ROOT / t).glob("[0-9][0-9]-*.html"))]


def function_source(code: str, name: str) -> str:
    """The definition of one top-level static function, or "" if the listing has none."""
    for m in re.finditer(rf"(?m)^static [^\n;{{]*\b{name}\(", code):
        body, semi = code.find("{", m.end()), code.find(";", m.end())
        if body == -1 or -1 < semi < body:
            continue                                  # a forward declaration
        depth, i = 1, body + 1
        while depth:
            depth += {"{": 1, "}": -1}.get(code[i], 0)
            i += 1
        return code[m.start():i]
    return ""
