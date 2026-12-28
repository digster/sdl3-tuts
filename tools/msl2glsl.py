"""Translate the small MSL subset used by the 3D track into Vulkan GLSL.

SDL_GPU needs SPIR-V on every backend except Metal. Rather than maintain a second
copy of each shader by hand, we derive it from the MSL in the page. This is not a
general translator: it knows the constructs the recipes use and raises on anything
else, so a new shader either converts correctly or fails loudly.

Resource sets follow SDL_CreateGPUShader's documented SPIR-V layout:
  vertex   textures set 0, uniforms set 1      fragment  textures set 2, uniforms set 3
  compute  read-write buffers set 1, uniforms set 2
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# MSL type -> (size, alignment, GLSL name). float3 really is 16 bytes in MSL.
TYPES = {
    "float": (4, 4, "float"), "float2": (8, 8, "vec2"), "float3": (16, 16, "vec3"),
    "float4": (16, 16, "vec4"), "uint": (4, 4, "uint"), "int": (4, 4, "int"),
    "float4x4": (64, 16, "mat4"),
}
STAGES = {"vertex": "vert", "fragment": "frag", "kernel": "comp"}


class TranslationError(ValueError):
    """The shader uses something this translator doesn't understand (or a layout trap)."""


@dataclass(frozen=True)
class Shader:
    entry: str        # MSL entry point; also the file name
    ext: str          # vert / frag / comp, as glslangValidator expects
    glsl: str
    samplers: int
    uniform_buffers: int


@dataclass(frozen=True)
class Member:
    type: str
    name: str
    count: str | None     # array length, if any
    attr: str | None      # contents of [[...]]


def _members(body: str) -> list[Member]:
    out = []
    for decl in re.sub(r"//[^\n]*", "", body).split(";"):
        if not (decl := decl.strip()):
            continue
        type_, names = decl.split(None, 1)
        for name in names.split(","):
            m = re.fullmatch(r"\s*(\w+)\s*(?:\[(\d+)\])?\s*(?:\[\[(.*?)\]\])?\s*", name, re.S)
            if not m:
                raise TranslationError(f"cannot parse struct member: {decl!r}")
            out.append(Member(type_, m[1], m[2], m[3]))
    return out


def _size_align(type_: str, structs: dict[str, list[Member]]) -> tuple[int, int]:
    if type_ in TYPES:
        return TYPES[type_][:2]
    offset, align = 0, 4
    for m in structs[type_]:
        size, a = _size_align(m.type, structs)
        offset = -(-offset // a) * a + size * int(m.count or 1)
        align = max(align, a)
    return -(-offset // align) * align, align


def _check_uniform_layout(name: str, structs: dict[str, list[Member]]) -> None:
    """Reject a float3 followed by another member.

    MSL pads float3 to 16 bytes; the C++ float[3] beside it and std140 do not, so
    everything after it would be read from the wrong offset.
    """
    members = structs[name]
    for i, m in enumerate(members):
        if m.type == "float3" and i + 1 < len(members):
            raise TranslationError(
                f"{name}.{m.name}: float3 occupies 16 bytes in MSL, so {members[i + 1].name} will not "
                "line up with the C++ struct; use float4")


def _balanced(s: str, i: int, open_: str, close: str) -> int:
    """Index just past the bracket that closes the one opened before position i."""
    depth = 1
    while depth:
        depth += {open_: 1, close: -1}.get(s[i], 0)
        i += 1
    return i


def _glsl_types(s: str) -> str:
    s = s.replace("float3x3", "mat3")
    for msl, (_, _, glsl) in TYPES.items():
        s = re.sub(rf"\b{msl}\b", glsl, s)
    return s


def _struct_glsl(name: str, structs: dict[str, list[Member]], indent: str = "    ") -> str:
    return "".join(f"{indent}{TYPES[m.type][2] if m.type in TYPES else m.type} {m.name}"
                   f"{f'[{m.count}]' if m.count else ''};\n" for m in structs[name])


def translate(msl: str, *, local_size: int = 1, origin: str = "") -> Shader:
    src = re.sub(r"#include[^\n]*\n|using namespace metal;\n?", "", msl)
    structs = {m[1]: _members(m[2]) for m in re.finditer(r"struct (\w+)\s*\{(.*?)\};", src, re.S)}
    src = re.sub(r"struct \w+\s*\{.*?\};[^\n]*\n?", "", src, flags=re.S)

    head = re.search(r"\b(vertex|fragment|kernel)\s+(\w+)\s+(\w+)\s*\(", src)
    if not head:
        raise TranslationError("no vertex/fragment/kernel function found")
    stage, ret, entry = head.groups()
    end = _balanced(src, head.end(), "(", ")")
    params, helpers = src[head.end():end - 1], src[:head.start()].strip()
    open_ = src.index("{", end) + 1
    body = src[open_:_balanced(src, open_, "{", "}") - 1]

    tex_set, ubo_set = {"vertex": (0, 1), "fragment": (2, 3), "kernel": (0, 2)}[stage]
    decls: list[str] = []
    prologue: list[str] = []
    used: list[str] = []
    samplers = uniforms = 0

    for param in re.split(r",(?![^\[\]<>]*[\]>])", params):
        if not (param := param.strip()):
            continue
        attr = re.search(r"\[\[(.*?)\]\]", param)[1]
        decl = re.sub(r"\[\[.*?\]\]", "", param).strip()
        slot = int(n[0]) if (n := re.search(r"\d+", attr)) else 0

        if attr == "stage_in":
            struct, var = decl.split()
            for i, m in enumerate(structs[struct]):
                if m.attr == "position":
                    body = re.sub(rf"\b{var}\.{m.name}\b", "gl_FragCoord", body)
                elif m.attr != "point_size":
                    loc = int(re.search(r"\d+", m.attr)[0]) if m.attr else i
                    decls.append(f"layout(location = {loc}) in {TYPES[m.type][2]} in_{m.name};")
            body = re.sub(rf"\b{var}\.(\w+)", r"in_\1", body)
        elif attr == "vertex_id":
            prologue.append(f"uint {decl.split()[1]} = uint(gl_VertexIndex);")
        elif attr == "thread_position_in_grid":
            prologue.append(f"uint {decl.split()[1]} = gl_GlobalInvocationID.x;")
        elif attr.startswith("texture"):
            kind, var = re.match(r"(\w+)<\w+>\s+(\w+)", decl).groups()
            samplers += 1
            glsl = "samplerCube" if kind == "texturecube" else "sampler2D"
            decls.append(f"layout(set = {tex_set}, binding = {slot}) uniform {glsl} {var};")
            while call := re.search(rf"\b{var}\.sample\(\s*\w+\s*,\s*", body):
                stop = _balanced(body, call.end(), "(", ")")
                red = ".r" if kind == "depth2d" else ""      # MSL depth2d.sample returns a float
                body = f"{body[:call.start()]}texture({var}, {body[call.end():stop]}{red}{body[stop:]}"
        elif attr.startswith("sampler"):
            continue                                          # combined with its texture in GLSL
        elif attr.startswith("buffer"):
            space, struct, var = re.match(r"(constant|device)\s+(\w+)\s*[&*]\s*(\w+)", decl).groups()
            if space == "constant":
                uniforms += 1
                _check_uniform_layout(struct, structs)
                used += [m.type for m in structs[struct] if m.type in structs]
                decls.append(f"layout(set = {ubo_set}, binding = {slot}) uniform {struct} {{\n"
                             f"{_struct_glsl(struct, structs)}}} {var};")
            else:
                used.append(struct)
                decls.append(f"layout(std430, set = 1, binding = 0) buffer Storage {{ {struct} {var}[]; }};")
        else:
            raise TranslationError(f"unsupported parameter attribute [[{attr}]]")

    # ---- outputs ----
    if ret in structs:
        var = re.search(rf"\b{ret}\s+(\w+)\s*;", body)[1]
        body = re.sub(rf"(?m)^[ \t]*{ret}\s+{var}\s*;[ \t]*\n|\b{ret}\s+{var}\s*;[ \t]*", "", body)
        for i, m in enumerate(structs[ret]):
            builtin = {"position": "gl_Position", "point_size": "gl_PointSize"}.get(m.attr or "")
            if not builtin:
                loc = int(re.search(r"\d+", m.attr)[0]) if m.attr else i
                decls.append(f"layout(location = {loc}) out {TYPES[m.type][2]} out_{m.name};")
            body = re.sub(rf"\b{var}\.{m.name}\b", builtin or f"out_{m.name}", body)
        body = re.sub(rf"[ \t]*\breturn {var};[ \t]*", "", body)
    elif ret == "float4":
        target = "gl_Position" if stage == "vertex" else "out_color"
        if stage == "fragment":
            decls.append("layout(location = 0) out vec4 out_color;")
        last = body.rindex("return ")
        body = (re.sub(r"\breturn ([^;]+);", rf"{{ {target} = \1; return; }}", body[:last])
                + re.sub(r"\breturn ([^;]+);", rf"{target} = \1;", body[last:]))
    elif ret != "void":
        raise TranslationError(f"unsupported return type {ret}")

    body = body.replace("discard_fragment()", "discard").strip("\n").rstrip()
    helpers = re.sub(r"\bstatic ", "", helpers)
    parts = ["#version 450"]
    if origin:
        parts.append(f"// Generated from the MSL in {origin} by tools/build_shaders.py.")
    if stage == "kernel":
        decls.insert(0, f"layout(local_size_x = {local_size}) in;")
    parts += [f"struct {n} {{\n{_struct_glsl(n, structs)}}};" for n in dict.fromkeys(used)]
    parts.append("\n".join(decls))
    if helpers:
        parts.append(_glsl_types(helpers))
    lead = "".join(f"    {line}\n" for line in prologue)
    if body.strip() and not body.startswith((" ", "\t")):
        body = "    " + body.lstrip()
    parts.append(f"void main()\n{{\n{lead}{_glsl_types(body)}\n}}")
    text = re.sub(r"\n{3,}", "\n\n", "\n\n".join(p for p in parts if p) + "\n")
    return Shader(entry, STAGES[stage], text, samplers, uniforms)
