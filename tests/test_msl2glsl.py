"""The MSL -> GLSL translator behind 3d/shaders.zip."""

import pytest
from msl2glsl import TranslationError, translate

HEADER = "#include <metal_stdlib>\nusing namespace metal;\n"


def test_vertex_shader_maps_inputs_outputs_and_uniforms():
    sh = translate(HEADER + """
struct VSIn  { float3 pos [[attribute(0)]]; float2 uv [[attribute(1)]]; };
struct VSOut { float4 position [[position]]; float2 uv; };
struct UBO   { float4x4 mvp; };
vertex VSOut vs(VSIn in [[stage_in]], constant UBO &u [[buffer(0)]]) {
    VSOut o;
    o.position = u.mvp * float4(in.pos, 1.0);
    o.uv = in.uv;
    return o;
}
""")
    assert (sh.entry, sh.ext, sh.uniform_buffers, sh.samplers) == ("vs", "vert", 1, 0)
    assert "layout(location = 1) in vec2 in_uv;" in sh.glsl
    assert "layout(set = 1, binding = 0) uniform UBO" in sh.glsl       # SDL_GPU: vertex uniforms, set 1
    assert "gl_Position = u.mvp * vec4(in_pos, 1.0);" in sh.glsl
    assert "return" not in sh.glsl


def test_fragment_early_return_and_nested_sample_call():
    sh = translate(HEADER + """
struct VSOut { float4 position [[position]]; float2 uv; };
fragment float4 fs(VSOut in [[stage_in]],
                   texture2d<float> a [[texture(0)]], sampler sa [[sampler(0)]],
                   depth2d<float> d [[texture(1)]], sampler sd [[sampler(1)]]) {
    if (in.uv.x < 0.0) return float4(0.0);
    float z = d.sample(sd, clamp(in.uv, float2(0.0), float2(1.0)));
    return a.sample(sa, in.uv) * z;
}
""")
    assert sh.samplers == 2
    assert "{ out_color = vec4(0.0); return; }" in sh.glsl
    assert "texture(d, clamp(in_uv, vec2(0.0), vec2(1.0))).r;" in sh.glsl     # depth reads are scalar
    assert "layout(set = 2, binding = 1) uniform sampler2D d;" in sh.glsl     # fragment textures, set 2


def test_compute_shader_uses_the_listing_thread_count():
    sh = translate(HEADER + """
struct Particle { float4 pos; float4 vel; };
struct Params   { float4 p0; };
kernel void cs(constant Params &u [[buffer(0)]], device Particle *pt [[buffer(1)]],
               uint id [[thread_position_in_grid]]) {
    pt[id].pos += pt[id].vel * u.p0.x;
}
""", local_size=64)
    assert sh.ext == "comp"
    assert "layout(local_size_x = 64) in;" in sh.glsl
    assert "uint id = gl_GlobalInvocationID.x;" in sh.glsl


def test_float3_followed_by_a_member_is_rejected():
    """The recipe 09 bug: MSL pads float3 to 16 bytes, the C++ struct doesn't."""
    with pytest.raises(TranslationError, match="float3 occupies 16 bytes"):
        translate(HEADER + """
struct VSOut { float4 position [[position]]; };
struct FUBO { float3 light_pos; float pad0; float3 view_pos; float pad1; };
fragment float4 fs(VSOut in [[stage_in]], constant FUBO &u [[buffer(0)]]) { return float4(u.view_pos, 1.0); }
""")


def test_unknown_constructs_fail_loudly():
    with pytest.raises(TranslationError):
        translate(HEADER + "fragment float4 fs(uint2 p [[pixel_position]]) { return float4(1.0); }")
