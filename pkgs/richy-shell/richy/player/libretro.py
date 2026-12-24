"""ctypes definitions for the parts of the libretro API the player uses."""
import ctypes as C

# environment commands
ENV_GET_CAN_DUPE = 3
ENV_SET_MESSAGE = 6
ENV_SHUTDOWN = 7
ENV_SET_PERFORMANCE_LEVEL = 8
ENV_GET_SYSTEM_DIRECTORY = 9
ENV_SET_PIXEL_FORMAT = 10
ENV_SET_INPUT_DESCRIPTORS = 11
ENV_SET_HW_RENDER = 14
ENV_GET_VARIABLE = 15
ENV_SET_VARIABLES = 16
ENV_GET_VARIABLE_UPDATE = 17
ENV_SET_SUPPORT_NO_GAME = 18
ENV_GET_LIBRETRO_PATH = 19
ENV_GET_LOG_INTERFACE = 27
ENV_GET_CORE_ASSETS_DIRECTORY = 30
ENV_GET_SAVE_DIRECTORY = 31
ENV_SET_SYSTEM_AV_INFO = 32
ENV_SET_CONTROLLER_INFO = 35
ENV_SET_GEOMETRY = 37
ENV_GET_CORE_OPTIONS_VERSION = 52
ENV_GET_PREFERRED_HW_RENDER = 56
ENV_SET_MESSAGE_EXT = 60

PIXEL_0RGB1555, PIXEL_XRGB8888, PIXEL_RGB565 = 0, 1, 2
MEMORY_SAVE_RAM = 0
LOG_WARN = 2
DEVICE_JOYPAD, DEVICE_ANALOG = 1, 5
HW_FRAME_BUFFER_VALID = C.c_void_p(-1).value
HW_CONTEXT_OPENGL, HW_CONTEXT_OPENGLES2, HW_CONTEXT_OPENGL_CORE, HW_CONTEXT_OPENGLES3 = 1, 2, 3, 4

# RetroPad button ids
(PAD_B, PAD_Y, PAD_SELECT, PAD_START, PAD_UP, PAD_DOWN, PAD_LEFT, PAD_RIGHT,
 PAD_A, PAD_X, PAD_L, PAD_R, PAD_L2, PAD_R2, PAD_L3, PAD_R3) = range(16)


class GameInfo(C.Structure):
    _fields_ = [("path", C.c_char_p), ("data", C.c_void_p), ("size", C.c_size_t), ("meta", C.c_char_p)]


class SystemInfo(C.Structure):
    _fields_ = [("library_name", C.c_char_p), ("library_version", C.c_char_p),
                ("valid_extensions", C.c_char_p), ("need_fullpath", C.c_bool), ("block_extract", C.c_bool)]


class Geometry(C.Structure):
    _fields_ = [("base_width", C.c_uint), ("base_height", C.c_uint), ("max_width", C.c_uint),
                ("max_height", C.c_uint), ("aspect_ratio", C.c_float)]


class Timing(C.Structure):
    _fields_ = [("fps", C.c_double), ("sample_rate", C.c_double)]


class AVInfo(C.Structure):
    _fields_ = [("geometry", Geometry), ("timing", Timing)]


class Variable(C.Structure):
    _fields_ = [("key", C.c_char_p), ("value", C.c_char_p)]


ENV_CB = C.CFUNCTYPE(C.c_bool, C.c_uint, C.c_void_p)
VIDEO_CB = C.CFUNCTYPE(None, C.c_void_p, C.c_uint, C.c_uint, C.c_size_t)
AUDIO_CB = C.CFUNCTYPE(None, C.c_int16, C.c_int16)
AUDIO_BATCH_CB = C.CFUNCTYPE(C.c_size_t, C.c_void_p, C.c_size_t)
POLL_CB = C.CFUNCTYPE(None)
INPUT_CB = C.CFUNCTYPE(C.c_int16, C.c_uint, C.c_uint, C.c_uint, C.c_uint)
LOG_CB = C.CFUNCTYPE(None, C.c_int, C.c_char_p)     # printf-like in C; the extra arguments are not read
HW_RESET_CB = C.CFUNCTYPE(None)
HW_GET_FB_CB = C.CFUNCTYPE(C.c_size_t)
HW_PROC_CB = C.CFUNCTYPE(C.c_void_p, C.c_char_p)


class HWRender(C.Structure):
    _fields_ = [("context_type", C.c_uint), ("context_reset", HW_RESET_CB),
                ("get_current_framebuffer", HW_GET_FB_CB), ("get_proc_address", HW_PROC_CB),
                ("depth", C.c_bool), ("stencil", C.c_bool), ("bottom_left_origin", C.c_bool),
                ("version_major", C.c_uint), ("version_minor", C.c_uint), ("cache_context", C.c_bool),
                ("context_destroy", HW_RESET_CB), ("debug_context", C.c_bool)]
