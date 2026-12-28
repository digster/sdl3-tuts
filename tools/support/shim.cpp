/*
 * Test shim, linked into a listing by tools/check_code.py. Never shown to readers.
 *
 * The linker's --wrap option redirects a few library calls here, so an unmodified
 * listing can be driven without a person: count frames, replay scripted input (or
 * random input), save a screenshot, then quit through the normal SDL_EVENT_QUIT path.
 *
 * Environment:
 *   SHIM_FRAMES  quit after this many frames
 *   SHIM_SHOT    where to save the final frame (PNG)
 *   SHIM_INPUT   "frame:action[ args]" items separated by ';' - see run_script()
 *   SHIM_FUZZ    if set, random keyboard/mouse input, stalls and resizes every frame
 *
 * Build with exactly one of -DSHIM_2D, -DSHIM_GPU, -DSHIM_BGFX.
 */
#include <SDL3/SDL.h>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>

static bool g_keys[SDL_SCANCODE_COUNT];
static float g_mx, g_my;
static bool g_pressed;
static int g_frame;

/* Same random numbers every run (runs before main, so SDL_AppInit sees it too). */
[[maybe_unused]] static const bool g_seeded = (SDL_srand(1), true);

static int env_int(const char *name, int fallback)
{
    const char *v = SDL_getenv(name);
    return v ? SDL_atoi(v) : fallback;
}

static void push_key(SDL_Window *w, SDL_Scancode code, bool down)
{
    SDL_Event e{};
    e.type = down ? SDL_EVENT_KEY_DOWN : SDL_EVENT_KEY_UP;
    e.key.windowID = SDL_GetWindowID(w);
    e.key.scancode = code;
    e.key.key = SDL_GetKeyFromScancode(code, SDL_KMOD_NONE, false);
    e.key.down = down;
    g_keys[code] = down;
    SDL_PushEvent(&e);
}

static void push_motion(SDL_Window *w, float x, float y)
{
    SDL_Event e{};
    e.type = SDL_EVENT_MOUSE_MOTION;
    e.motion.windowID = SDL_GetWindowID(w);
    e.motion.x = x; e.motion.y = y;
    e.motion.state = g_pressed ? SDL_BUTTON_LMASK : 0;
    e.motion.xrel = x - g_mx; e.motion.yrel = y - g_my;
    g_mx = x; g_my = y;
    SDL_PushEvent(&e);
}

static void push_button(SDL_Window *w, Uint8 button, bool down)
{
    SDL_Event e{};
    e.type = down ? SDL_EVENT_MOUSE_BUTTON_DOWN : SDL_EVENT_MOUSE_BUTTON_UP;
    e.button.windowID = SDL_GetWindowID(w);
    e.button.button = button; e.button.down = down;
    e.button.x = g_mx; e.button.y = g_my;
    if (button == SDL_BUTTON_LEFT) g_pressed = down;
    SDL_PushEvent(&e);
}

/* Actions: tap KEY | down KEY | up KEY | move X Y | press | release | click X Y */
static void run_script(SDL_Window *w, int frame)
{
    const char *script = SDL_getenv("SHIM_INPUT");
    if (!script) return;
    std::string s(script);
    size_t at = 0;
    while (at < s.size()) {
        size_t end = s.find(';', at);
        if (end == std::string::npos) end = s.size();
        const std::string item = s.substr(at, end - at);
        at = end + 1;
        int when = -1; char verb[16] = "", rest[64] = "";
        if (std::sscanf(item.c_str(), "%d:%15s %63[^\n]", &when, verb, rest) < 2 || when != frame) continue;
        float x = 0, y = 0; std::sscanf(rest, "%f %f", &x, &y);
        const SDL_Scancode key = SDL_GetScancodeFromName(rest);
        if (!std::strcmp(verb, "tap"))          { push_key(w, key, true); push_key(w, key, false); }
        else if (!std::strcmp(verb, "down"))    push_key(w, key, true);
        else if (!std::strcmp(verb, "up"))      push_key(w, key, false);
        else if (!std::strcmp(verb, "move"))    push_motion(w, x, y);
        else if (!std::strcmp(verb, "press"))   push_button(w, SDL_BUTTON_LEFT, true);
        else if (!std::strcmp(verb, "release")) push_button(w, SDL_BUTTON_LEFT, false);
        else if (!std::strcmp(verb, "click"))   { push_motion(w, x, y); push_button(w, SDL_BUTTON_LEFT, true); push_button(w, SDL_BUTTON_LEFT, false); }
        else std::printf("SHIM-ERROR unknown action '%s'\n", item.c_str());
    }
}

static void fuzz(SDL_Window *w)
{
    static unsigned s = 12345;                      /* fixed seed: failures reproduce */
    auto rnd = [&](unsigned n) { s ^= s << 13; s ^= s >> 17; s ^= s << 5; return s % n; };
    static const SDL_Scancode codes[] = {
        SDL_SCANCODE_SPACE, SDL_SCANCODE_UP, SDL_SCANCODE_DOWN, SDL_SCANCODE_LEFT, SDL_SCANCODE_RIGHT,
        SDL_SCANCODE_W, SDL_SCANCODE_A, SDL_SCANCODE_S, SDL_SCANCODE_D, SDL_SCANCODE_R, SDL_SCANCODE_P,
        SDL_SCANCODE_RETURN, SDL_SCANCODE_TAB, SDL_SCANCODE_1, SDL_SCANCODE_2, SDL_SCANCODE_3, SDL_SCANCODE_F1,
    };
    for (int i = 0; i < 2; ++i) push_key(w, codes[rnd(SDL_arraysize(codes))], rnd(2) != 0);
    int ww = 800, wh = 600; SDL_GetWindowSize(w, &ww, &wh);
    push_motion(w, (float)rnd((unsigned)ww + 200) - 100.0f, (float)rnd((unsigned)wh + 200) - 100.0f);
    if (rnd(3) == 0)   push_button(w, (Uint8)(1 + rnd(3)), rnd(2) != 0);
    if (rnd(150) == 0) SDL_Delay(400);              /* a stall: dragged window, breakpoint... */
    if (rnd(60) == 0)  SDL_SetWindowSize(w, 200 + (int)rnd(900), 150 + (int)rnd(700));
}

/* Called once per presented frame. Returns true on the frame to capture. */
static bool on_frame(SDL_Window *w)
{
    static const int last = env_int("SHIM_FRAMES", 60);
    const int frame = ++g_frame;
    if (frame < last) {
        run_script(w, frame);
        if (SDL_getenv("SHIM_FUZZ")) fuzz(w);
        return false;
    }
    if (frame == last) {
        SDL_Event q{}; q.type = SDL_EVENT_QUIT; SDL_PushEvent(&q);
        return true;
    }
    return false;
}

/* GPU back buffers can't be read back once presented, so ask the X server instead. */
[[maybe_unused]] static void capture_x11(SDL_Window *w)
{
    if (const char *shot = SDL_getenv("SHIM_SHOT")) {
        SDL_Delay(120);                             /* let the last present land */
        const Sint64 id = SDL_GetNumberProperty(SDL_GetWindowProperties(w), SDL_PROP_WINDOW_X11_WINDOW_NUMBER, 0);
        char cmd[512];
        std::snprintf(cmd, sizeof(cmd), "env -u LD_LIBRARY_PATH import -silent -window 0x%llx '%s'", (unsigned long long)id, shot);
        if (std::system(cmd) != 0) std::printf("SHIM-ERROR capture failed\n");
    }
    std::printf("SHIM-DONE\n"); std::fflush(stdout);
}

extern "C" const bool *__wrap_SDL_GetKeyboardState(int *n)
{
    if (n) *n = SDL_SCANCODE_COUNT;
    return g_keys;                                  /* pushed events don't update SDL's own table */
}

/* A 60 Hz clock driven by the frame counter: results don't depend on how fast the
 * machine is. Fuzzing keeps the real clock, because stalls are part of the test. */
extern "C" Uint64 __real_SDL_GetTicksNS(void);
extern "C" Uint64 __wrap_SDL_GetTicksNS(void)
{
    static const bool real = SDL_getenv("SHIM_FUZZ") != nullptr;
    return real ? __real_SDL_GetTicksNS() : SDL_NS_PER_SECOND + (Uint64)g_frame * SDL_NS_PER_SECOND / 60;
}

#if defined(SHIM_2D)
extern "C" bool __real_SDL_RenderPresent(SDL_Renderer *);
extern "C" bool __wrap_SDL_RenderPresent(SDL_Renderer *r)
{
    if (on_frame(SDL_GetRenderWindow(r))) {
        if (const char *shot = SDL_getenv("SHIM_SHOT")) {
            SDL_Surface *s = SDL_RenderReadPixels(r, nullptr);
            if (!s || !SDL_SavePNG(s, shot)) std::printf("SHIM-ERROR capture: %s\n", SDL_GetError());
            SDL_DestroySurface(s);
        }
        std::printf("SHIM-DONE\n"); std::fflush(stdout);
    }
    return __real_SDL_RenderPresent(r);
}

#elif defined(SHIM_GPU)
static SDL_Window *g_window;
extern "C" bool __real_SDL_ClaimWindowForGPUDevice(SDL_GPUDevice *, SDL_Window *);
extern "C" bool __wrap_SDL_ClaimWindowForGPUDevice(SDL_GPUDevice *d, SDL_Window *w)
{
    g_window = w;
    return __real_SDL_ClaimWindowForGPUDevice(d, w);
}
extern "C" bool __real_SDL_WaitAndAcquireGPUSwapchainTexture(SDL_GPUCommandBuffer *, SDL_Window *, SDL_GPUTexture **, Uint32 *, Uint32 *);
static bool g_presenting;
extern "C" bool __wrap_SDL_WaitAndAcquireGPUSwapchainTexture(SDL_GPUCommandBuffer *c, SDL_Window *w, SDL_GPUTexture **t, Uint32 *x, Uint32 *y)
{
    g_presenting = true;                            /* the next submit presents; uploads don't count */
    return __real_SDL_WaitAndAcquireGPUSwapchainTexture(c, w, t, x, y);
}
extern "C" bool __real_SDL_SubmitGPUCommandBuffer(SDL_GPUCommandBuffer *);
extern "C" bool __wrap_SDL_SubmitGPUCommandBuffer(SDL_GPUCommandBuffer *c)
{
    const bool ok = __real_SDL_SubmitGPUCommandBuffer(c);
    if (!ok) std::printf("SHIM-ERROR submit: %s\n", SDL_GetError());
    if (g_presenting) { g_presenting = false; if (on_frame(g_window)) capture_x11(g_window); }
    return ok;
}

#elif defined(SHIM_BGFX)
#include <bgfx/bgfx.h>
static SDL_Window *g_window;
extern "C" SDL_Window *__real_SDL_CreateWindow(const char *, int, int, SDL_WindowFlags);
extern "C" SDL_Window *__wrap_SDL_CreateWindow(const char *t, int w, int h, SDL_WindowFlags f)
{
    return g_window = __real_SDL_CreateWindow(t, w, h, f);
}
/* bgfx::frame(uint8_t) by its Itanium-ABI name, so --wrap can find it. */
extern "C" uint32_t real_frame(uint8_t) __asm__("__real__ZN4bgfx5frameEh");
extern "C" uint32_t wrap_frame(uint8_t) __asm__("__wrap__ZN4bgfx5frameEh");
extern "C" uint32_t wrap_frame(uint8_t flags)
{
    const uint32_t r = real_frame(flags);
    if (on_frame(g_window)) capture_x11(g_window);
    return r;
}
#else
#error "define SHIM_2D, SHIM_GPU or SHIM_BGFX"
#endif
