"""Properties every recipe must have, and the helpers that read them from the pages."""

import re

import build_shaders
import check_code
import check_site
import pytest
from recipes import ROOT, function_source, recipes
from scenarios import SCENARIOS

RUNNABLE = [r for r in recipes() if r.id != "bgfx/04"]        # 04 is about tooling


@pytest.mark.parametrize("r", RUNNABLE, ids=lambda r: r.id)
def test_listing_is_complete(r):
    for callback in ("SDL_AppInit(", "SDL_AppEvent(", "SDL_AppIterate(", "SDL_AppQuit("):
        assert callback in r.listing
    assert "extern const" not in r.listing, "data must be in the listing, not in another recipe"
    assert "&lt;" not in r.listing


@pytest.mark.parametrize("r", [r for r in RUNNABLE if r.track == "bgfx"], ids=lambda r: r.id)
def test_bgfx_pages_show_every_shader_they_load(r):
    calls = re.findall(r"load(?:Compute)?Program\((\s*\"[^)]*)\)", r.listing)
    wanted = {f"shaders/bgfx/{r.number}/{n}.sc" for c in calls for n in re.findall(r'"(\w+)"', c)}
    assert wanted <= set(r.files)
    assert not wanted or f"shaders/bgfx/{r.number}/varying.def.sc" in r.files
    for name, text in r.files.items():
        if "/cs_" in name:                                    # otherwise: a silent 1x1x1 workgroup
            assert re.search(r"NUM_THREADS\([^)]*\)[^\n]*\nvoid main\(", text), name


def test_shader_zips_are_up_to_date():
    glsl = build_shaders.glsl_sources()
    spv = {re.sub(r"\.\w+$", ".spv", n) for n in glsl}
    assert build_shaders.stale(ROOT / "3d/shaders.zip", glsl, spv) == []
    assert build_shaders.stale(ROOT / "bgfx/shaders.zip", build_shaders.bgfx_sources(), set()) == []


def test_scenarios_refer_to_real_recipes():
    assert set(SCENARIOS) <= {r.id for r in RUNNABLE}


def test_function_source_skips_declarations_and_strings_of_one_liners():
    code = ("static int f(int a);\n"
            "static int g(int a) { return a; }\n"
            "static int f(int a)\n{\n    if (a) { return 1; }\n    return 0;\n}\n")
    assert function_source(code, "g") == "static int g(int a) { return a; }"
    assert function_source(code, "f").startswith("static int f(int a)\n{") and function_source(code, "f").endswith("}")
    assert function_source(code, "h") == ""


@pytest.mark.parametrize("line, bad", [
    ("missing shaders/3d/09/vs.spv - unzip shaders.zip in the project root", True),
    ("==12==ERROR: AddressSanitizer: SEGV on unknown address", True),
    ("bgfx.cpp(4818): ASSERT NULL != _mem", True),
    ("Validation Error: [ VUID-vkCmdDraw-None-08600 ]", True),
    ("Validation layers enabled, expect debug level performance!", False),
    ("SDL_GPU Driver: Vulkan", False),
])
def test_failure_patterns(line, bad):
    assert bool(check_code.BAD_OUTPUT.search(line) and not check_code.NOISE.search(line)) is bad


def test_site_has_no_structural_problems(capsys):
    assert check_site.main() == 0


@pytest.mark.parametrize("snippet, expected", [
    ('<h2>No id</h2>', "has no id"),
    ('<p><div>x</div></p>', "<div> inside <p>"),
    ('<img src="a.png">', "needs alt"),
    ('<h2 id="a">A</h2><h2 id="a">B</h2>', "duplicate id"),
])
def test_page_parser_reports_markup_mistakes(tmp_path, monkeypatch, snippet, expected):
    monkeypatch.setattr(check_site, "ROOT", tmp_path)
    (f := tmp_path / "x.html").write_text(f"<html><body><h1>T</h1>{snippet}</body></html>")
    assert any(expected in e for e in check_site.Page(f).errors)
