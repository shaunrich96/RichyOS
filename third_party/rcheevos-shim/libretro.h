/* Minimal stand-in for libretro.h: rc_libretro.c only needs these memory definitions.
 * Values follow the public libretro API (RETRO_MEMORY_* and RETRO_MEMDESC_*). */
#ifndef RICHY_LIBRETRO_SHIM_H
#define RICHY_LIBRETRO_SHIM_H

#include <stddef.h>
#include <stdint.h>

#define RETRO_MEMORY_SAVE_RAM    0
#define RETRO_MEMORY_RTC         1
#define RETRO_MEMORY_SYSTEM_RAM  2
#define RETRO_MEMORY_VIDEO_RAM   3

#define RETRO_MEMDESC_CONST      (1 << 0)
#define RETRO_MEMDESC_BIGENDIAN  (1 << 1)
#define RETRO_MEMDESC_SYSTEM_RAM (1 << 2)
#define RETRO_MEMDESC_SAVE_RAM   (1 << 3)
#define RETRO_MEMDESC_VIDEO_RAM  (1 << 4)
#define RETRO_MEMDESC_ALIGN_2    (1 << 16)
#define RETRO_MEMDESC_ALIGN_4    (2 << 16)
#define RETRO_MEMDESC_ALIGN_8    (3 << 16)
#define RETRO_MEMDESC_MINSIZE_2  (1 << 24)
#define RETRO_MEMDESC_MINSIZE_4  (2 << 24)
#define RETRO_MEMDESC_MINSIZE_8  (3 << 24)

struct retro_memory_descriptor {
   uint64_t flags;
   void *ptr;
   size_t offset;
   size_t start;
   size_t select;
   size_t disconnect;
   size_t len;
   const char *addrspace;
};

struct retro_memory_map {
   const struct retro_memory_descriptor *descriptors;
   unsigned num_descriptors;
};

#endif
