/* A tiny libretro core used only to test richy-player without real emulator cores.
 * Frame (64x48 XRGB8888): R = 255 while RetroPad A is held else frame*4,
 * G = first byte of the ROM, B = 16 * (value of core option fake_gain, default 7).
 * Audio: 440 Hz tone (unless FAKECORE_SILENT is set).  SRAM: 1 KiB, byte 0 counts frames.
 * With FAKECORE_LOG=1 it uses the frontend's log function without checking that there is one, as the N64 core does.
 * With FAKECORE_HW=1 it requests an OpenGL context and clears it to green. */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>

struct retro_game_info { const char *path; const void *data; size_t size; const char *meta; };
struct retro_system_info { const char *library_name, *library_version, *valid_extensions; bool need_fullpath, block_extract; };
struct retro_game_geometry { unsigned base_width, base_height, max_width, max_height; float aspect_ratio; };
struct retro_system_timing { double fps, sample_rate; };
struct retro_system_av_info { struct retro_game_geometry geometry; struct retro_system_timing timing; };
struct retro_variable { const char *key, *value; };
struct retro_hw_render_callback {
    unsigned context_type; void (*context_reset)(void); size_t (*get_current_framebuffer)(void);
    void *(*get_proc_address)(const char *); bool depth, stencil, bottom_left_origin;
    unsigned version_major, version_minor; bool cache_context; void (*context_destroy)(void); bool debug_context;
};
typedef bool (*env_t)(unsigned, void *);
typedef void (*video_t)(const void *, unsigned, unsigned, size_t);
typedef void (*audio_t)(int16_t, int16_t);
typedef size_t (*audio_batch_t)(const int16_t *, size_t);
typedef void (*poll_t)(void);
typedef int16_t (*input_t)(unsigned, unsigned, unsigned, unsigned);

static env_t env; static video_t video; static audio_batch_t audio_batch; static poll_t poll; static input_t input;
static uint32_t frame; static uint8_t sram[1024]; static uint8_t sysram[2048]; static uint8_t first_byte; static uint32_t fb[64 * 48];
static struct retro_hw_render_callback hw; static bool use_hw;
typedef void (*glClearColor_t)(float, float, float, float); typedef void (*glClear_t)(unsigned);
typedef void (*glBindFramebuffer_t)(unsigned, unsigned);
static glClearColor_t p_clearcolor; static glClear_t p_clear; static glBindFramebuffer_t p_bindfb;

void retro_set_environment(env_t e) {
    env = e;
    static const struct retro_variable vars[] = { { "fake_gain", "Gain; 7|9" }, { NULL, NULL } };
    env(16, (void *)vars);
}
void retro_set_video_refresh(video_t v) { video = v; }
void retro_set_audio_sample(audio_t a) { (void)a; }
void retro_set_audio_sample_batch(audio_batch_t a) { audio_batch = a; }
void retro_set_input_poll(poll_t p) { poll = p; }
void retro_set_input_state(input_t i) { input = i; }
void retro_init(void) {}
void retro_deinit(void) {}
unsigned retro_api_version(void) { return 1; }
void retro_get_system_info(struct retro_system_info *i) {
    memset(i, 0, sizeof *i); i->library_name = "fakecore"; i->library_version = "1"; i->valid_extensions = "fake";
}
void retro_get_system_av_info(struct retro_system_av_info *i) {
    memset(i, 0, sizeof *i);
    i->geometry.base_width = 64; i->geometry.base_height = 48; i->geometry.max_width = 64; i->geometry.max_height = 48;
    i->geometry.aspect_ratio = 64.0f / 48.0f; i->timing.fps = 60.0; i->timing.sample_rate = 44100.0;
}
void retro_set_controller_port_device(unsigned p, unsigned d) { (void)p; (void)d; }
void retro_reset(void) { frame = 0; }
static void ctx_reset(void) {
    p_clearcolor = (glClearColor_t)hw.get_proc_address("glClearColor");
    p_clear = (glClear_t)hw.get_proc_address("glClear");
    p_bindfb = (glBindFramebuffer_t)hw.get_proc_address("glBindFramebuffer");
}
bool retro_load_game(const struct retro_game_info *g) {
    unsigned fmt = 1;
    frame = 0; memset(sram, 0, sizeof sram); memset(sysram, 0, sizeof sysram); use_hw = false;
    if (!env(10, &fmt)) return false;
    if (getenv("FAKECORE_LOG")) {
        void (*log)(int, const char *, ...) = NULL;
        env(27, &log);
        log(0, "fakecore: loading %s\n", g->path);
        log(3, "fakecore: something is wrong (%d)\n", 5);
    }
    first_byte = (g && g->data && g->size) ? ((const uint8_t *)g->data)[0] : 0;
    if (getenv("FAKECORE_HW")) {
        memset(&hw, 0, sizeof hw); hw.context_type = 1; hw.context_reset = ctx_reset; hw.depth = true; hw.bottom_left_origin = true;
        use_hw = env(14, &hw);
    }
    return true;
}
void retro_unload_game(void) {}
unsigned retro_get_region(void) { return 0; }
size_t retro_serialize_size(void) { return 4; }
bool retro_serialize(void *d, size_t n) { if (n < 4) return false; memcpy(d, &frame, 4); return true; }
bool retro_unserialize(const void *d, size_t n) { if (n < 4) return false; memcpy(&frame, d, 4); return true; }
void *retro_get_memory_data(unsigned id) { return id == 0 ? (void *)sram : id == 2 ? (void *)sysram : NULL; }
size_t retro_get_memory_size(unsigned id) { return id == 0 ? sizeof sram : id == 2 ? sizeof sysram : 0; }
void retro_cheat_reset(void) {}
void retro_cheat_set(unsigned i, bool e, const char *c) { (void)i; (void)e; (void)c; }
bool retro_load_game_special(unsigned t, const struct retro_game_info *g, size_t n) { (void)t; (void)g; (void)n; return false; }

void retro_run(void) {
    poll();
    bool a = input(0, 1, 0, 8) != 0;
    if (use_hw && p_clear) {
        p_bindfb(0x8D40, (unsigned)hw.get_current_framebuffer());
        p_clearcolor(0.f, 1.f, 0.f, 1.f); p_clear(0x4000);
        video((const void *)(intptr_t)-1, 64, 48, 0);
    } else {
        struct retro_variable v = { "fake_gain", NULL };
        unsigned gain = env(15, &v) && v.value ? (unsigned)atoi(v.value) : 8;
        uint32_t px = ((a ? 255u : (frame * 4) & 255u) << 16) | ((uint32_t)first_byte << 8) | (gain * 16);
        for (int i = 0; i < 64 * 48; i++) fb[i] = px;
        video(fb, 64, 48, 64 * 4);
    }
    if (!getenv("FAKECORE_SILENT")) {
        static int16_t pcm[735 * 2];
        for (int i = 0; i < 735; i++) pcm[2 * i] = pcm[2 * i + 1] = (int16_t)(3000 * sin(6.2831853 * 440 * (frame * 735 + i) / 44100.0));
        audio_batch(pcm, 735);
    }
    sram[0]++; sysram[0]++; frame++;
}
