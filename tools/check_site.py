"""Structural checks for the static site. No browser or C++ toolchain needed.

  uv run tools/check_site.py

Covers what's easy to get wrong when adding or editing a page: broken links and
anchors, unescaped code, recipe counts, index/page mismatches, the Next chain,
missing metadata or alt text, syntax-highlighter load order, and shared helper
code drifting apart between listings.
"""

from __future__ import annotations

import logging
import re
import sys
from collections import defaultdict
from html.parser import HTMLParser
from pathlib import Path

from PIL import Image

from recipes import ROOT, TRACKS, Recipe, function_source, recipes, setup_logging
from scenarios import BLANK_OK

log = logging.getLogger("site")
BASE_URL = "https://digster.github.io/sdl3-tuts/"
THUMB = (84, 56)          # list thumbnails are cropped by CSS on purpose
VOID = {"meta", "link", "br", "hr", "img", "input"}
BLOCK_TAGS = {"div", "ul", "ol", "section", "pre", "p", "h1", "h2", "h3", "table", "figure"}
SECTIONS = ["What you'll learn", "Prerequisites", "Walkthrough", "Complete listing", "Try it yourself"]
# Prism grammars that extend another one, which must therefore load first.
EXTENDS = {"cpp": "c", "glsl": "c", "hlsl": "c"}
# Helpers copied into many listings so each stays self-contained. The copies must match.
SHARED = {
    "3d": ["mat4_identity", "mat4_mul", "mat4_translate", "mat4_rotate_y",
           "mat4_perspective", "mat4_look_at", "load_spirv", "make_shader"],
    "bgfx": ["describeWindow", "initBgfx", "loadShader", "loadProgram", "loadComputeProgram"],
}


class Page(HTMLParser):
    """Collects what the checks need and validates nesting along the way."""

    def __init__(self, path: Path):
        super().__init__(convert_charrefs=True)
        self.path = path
        self.rel = path.relative_to(ROOT).as_posix()
        self.html = path.read_text(encoding="utf-8")
        self.stack: list[str] = []
        self.ids: set[str] = set()
        self.links: list[tuple[str, int]] = []
        self.images: list[dict] = []
        self.meta: dict[str, str] = {}
        self.scripts: list[dict] = []
        self.headings: list[int] = []
        self.errors: list[str] = []
        self.feed(self.html)
        self.close()
        if self.stack:
            self.error(f"unclosed tags: {self.stack}")

    def error(self, msg: str) -> None:
        self.errors.append(f"{self.rel}:{self.getpos()[0]}: {msg}")

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if (i := a.get("id")) is not None:
            if i in self.ids:
                self.error(f"duplicate id {i!r}")
            self.ids.add(i)
        for key in ("href", "src"):
            if a.get(key):
                self.links.append((a[key], self.getpos()[0]))
        if tag == "img":
            self.images.append(a)
            if "alt" not in a or not a.get("width") or not a.get("height"):
                self.error("<img> needs alt, width and height")
        if tag == "meta":
            self.meta[a.get("name") or a.get("property") or ""] = a.get("content", "")
        if tag == "link" and a.get("rel") in ("canonical", "icon"):
            self.meta[a["rel"]] = a["href"]
        if tag == "script":
            self.scripts.append(a)
        external = (a.get("src") or a.get("href") or "") if tag in ("script", "link") else ""
        if external.startswith("https://cdnjs") and not a.get("integrity"):
            self.error(f"{external} has no integrity hash")
        if re.fullmatch("h[1-6]", tag):
            level = int(tag[1])
            if self.headings and level > self.headings[-1] + 1:
                self.error(f"heading jumps from h{self.headings[-1]} to h{level}")
            if tag in ("h2", "h3") and "id" not in a:
                self.error(f"<{tag}> has no id to link to")
            self.headings.append(level)
        if tag in BLOCK_TAGS and any(t in self.stack for t in ("p", "span")):
            self.error(f"<{tag}> inside <{'p' if 'p' in self.stack else 'span'}>")
        if tag not in VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if not self.stack or self.stack[-1] != tag:
            self.error(f"unexpected </{tag}>")
        if tag in self.stack:
            while self.stack.pop() != tag:
                pass


def check_links(pages: dict[str, Page]) -> list[str]:
    out = []
    sizes = {(p.rel, i["src"]): (int(i["width"]), int(i["height"])) for p in pages.values() for i in p.images
             if i.get("width") and i.get("height")}
    for page in pages.values():
        for link, line in page.links:
            if re.match(r"https?:|mailto:|data:", link):
                continue
            path, _, frag = link.partition("#")
            target = (page.path.parent / path).resolve() if path else page.path
            where = f"{page.rel}:{line}: {link}"
            if not target.is_relative_to(ROOT):
                out.append(f"{where} points outside the site")
            elif not target.is_file():
                out.append(f"{where} does not exist")
            elif target.suffix == ".webp" and (size := sizes.get((page.rel, path))):
                with Image.open(target) as im:
                    if im.size != size and size != THUMB:
                        out.append(f"{where} is {im.size[0]}x{im.size[1]}, but the page says {size[0]}x{size[1]}")
            elif frag and frag not in pages[target.relative_to(ROOT).as_posix()].ids:
                out.append(f"{where} has no such anchor")
    return out


def check_head(page: Page) -> list[str]:
    out = [f"{page.rel}: missing {k}" for k in
           ("description", "canonical", "icon", "og:title", "og:description", "og:image") if not page.meta.get(k)]
    want = BASE_URL + ("" if page.rel == "index.html" else page.rel.removesuffix("index.html"))
    if page.meta.get("canonical") not in (None, want):
        out.append(f"{page.rel}: canonical should be {want}")
    if not (ROOT / page.meta.get("og:image", "").removeprefix(BASE_URL)).is_file():
        out.append(f"{page.rel}: og:image does not exist")
    if page.headings.count(1) != 1:
        out.append(f"{page.rel}: needs exactly one h1")

    loaded = re.findall(r"components/prism-(\w+)\.min\.js", " ".join(s.get("src", "") for s in page.scripts))
    for lang in sorted(set(re.findall(r'class="language-(\w+)"', page.html))):
        if lang == "text":
            continue
        if lang not in loaded:
            out.append(f"{page.rel}: language-{lang} is used but its Prism grammar isn't loaded")
        elif (base := EXTENDS.get(lang)) and (base not in loaded or loaded.index(base) > loaded.index(lang)):
            out.append(f"{page.rel}: prism-{base} must load before prism-{lang}")
    return out


def check_code_blocks(r: Recipe) -> list[str]:
    out = []
    for m in re.finditer(r"<pre[^>]*><code[^>]*>(.*?)</code></pre>", r.html, re.S):
        line = r.html[:m.start()].count("\n") + 1
        if re.search(r"<(?!/?(?:strong|em|mark)\b)|&(?!(?:lt|gt|amp|quot|#\d+);)", m[1]):
            out.append(f"{r.track}/{r.path.name}:{line}: unescaped <, > or & in a code block")
        if "language-" not in m[0][:m[0].index(">", 5) + 60]:
            out.append(f"{r.track}/{r.path.name}:{line}: code block without a language class")
        if re.match(r"# \S+\.(sc|cpp|sh)\b", m[1]):
            out.append(f"{r.track}/{r.path.name}:{line}: put the file name in data-file, not in the code")
    if r.html.count("<pre") != len(r.blocks):
        out.append(f"{r.track}/{r.path.name}: a <pre> doesn't contain exactly one <code>")
    return out


def check_track(track: str, pages: dict[str, Page]) -> list[str]:
    """Index page, recipe pages, footer chain and stated counts agree with each other."""
    out, found = [], recipes(track)
    index = pages[f"{track}/index.html"].html
    rows = [(re.search(r'<a href="([^"]+)">(.*?)</a>', li, re.S), re.search(r"badge-(\w+)", li))
            for li in re.findall(r"<li>(.*?)</li>", index[index.index("recipe-list"):], re.S)]
    if [a[1] for a, _ in rows] != [r.path.name for r in found]:
        out.append(f"{track}/index.html: the recipe list doesn't match the files on disk")
        return out

    following = {"2d": "../3d/index.html", "3d": "../bgfx/index.html", "bgfx": "../index.html"}[track]
    for i, (r, (link, badge)) in enumerate(zip(found, rows)):
        where = f"{track}/{r.path.name}"
        if re.search(r"badge-(\w+)", r.html)[1] != badge[1]:
            out.append(f"{where}: difficulty badge differs from the index page")
        if link[2] not in re.search(r"<h1>(.*?)</h1>", r.html, re.S)[1]:
            out.append(f"{where}: title differs from the index page")
        for section in SECTIONS:
            if f">{section}</h2>" not in r.html:
                out.append(f"{where}: no “{section}” section")
        footer = re.findall(r'href="([^"]+)"', re.search(r'class="footnav".*?</nav>', r.html, re.S)[0])
        if footer[-1] != (found[i + 1].path.name if i + 1 < len(found) else following):
            out.append(f"{where}: the footer's Next link breaks the chain")
        if i and footer[0] != found[i - 1].path.name:
            out.append(f"{where}: the footer's Prev link breaks the chain")
        has_image = f'src="img/{r.number}.webp"' in r.html
        if has_image == (r.id in BLANK_OK or not r.listing):
            out.append(f"{where}: {'unexpected' if has_image else 'missing'} screenshot")

    home = pages["index.html"].html
    if f"{len(found)} recipes ·" not in home[home.index(f'href="{track}/index.html"'):][:600]:
        out.append(f"index.html: the {track} card should say {len(found)} recipes")
    return out


def check_shared_code(track: str) -> list[str]:
    """Copies of the same helper must match, ignoring whitespace, comments and the recipe number."""
    out = []
    for name in SHARED.get(track, []):
        variants = defaultdict(list)
        for r in recipes(track):
            if source := function_source(r.listing, name):
                # shader paths contain the recipe number: shaders/3d/09/..., build.sh 09
                source = re.sub(rf"(shaders/\w+/|build\.sh ){r.number}\b", r"\1NN", source)
                variants[re.sub(r"//[^\n]*|\s+", "", source)].append(r.id)
        if len(variants) > 1:
            groups = sorted(variants.values(), key=len)
            out.append(f"{name}() differs in {', '.join(sum(groups[:-1], []))} from the other {len(groups[-1])} copies")
    return out


def main() -> int:
    setup_logging()
    paths = [ROOT / "index.html"] + [p for t in TRACKS for p in sorted((ROOT / t).glob("*.html"))]
    pages = {p.relative_to(ROOT).as_posix(): Page(p) for p in paths}

    problems = [e for p in pages.values() for e in p.errors]
    problems += check_links(pages)
    for p in pages.values():
        problems += check_head(p)
    for r in recipes():
        problems += check_code_blocks(r)
    for track in TRACKS:
        problems += check_track(track, pages) + check_shared_code(track)
    tag = re.search(r"BGFX_CMAKE_TAG=(\S+)", (ROOT / "tools/setup_bgfx.sh").read_text())[1]
    if pages["bgfx/index.html"].html.count(tag) < 2:
        problems.append(f"bgfx/index.html: setup should pin {tag}, the version tools/setup_bgfx.sh tests")
    total = len(recipes())
    if f"{total} recipes" not in pages["index.html"].html:
        problems.append(f"index.html: the introduction should say {total} recipes")

    for p in problems:
        log.error(p)
    log.info("%d pages, %d recipes, %d problem(s)", len(pages), total, len(problems))
    return bool(problems)


if __name__ == "__main__":
    sys.exit(main())
