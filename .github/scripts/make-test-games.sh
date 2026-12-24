#!/usr/bin/env bash
# make-test-games.sh OUT.iso : a disc with one small free homebrew program per system, and a Windows program, for the
# launch test in the virtual machine. Nothing here ends up in RichyOS.
set -euo pipefail
out="$(realpath -m "${1:?usage: make-test-games.sh OUT.iso}")"
work="$(mktemp -d)"
roms="$work/disc/ROMs"
mkdir -p "$roms"/{nes,snes,gb,gbc,gba,genesis,n64,psp,gamecube,ps1,ps2,xbox,nds} "$work/disc/windows"
fetch="curl -fsSL --retry 8 --retry-all-errors --retry-max-time 300"
get() { $fetch -o "$2" "https://github.com/$1"; }

get pinobatch/240p-test-mini/releases/download/v0.23/240pee.nes "$roms/nes/240p Test.nes"
get pinobatch/240p-test-mini/releases/download/v0.23/gb240p.gb "$roms/gb/240p Test GB.gb"
cp "$roms/gb/240p Test GB.gb" "$roms/gbc/240p Test GBC.gbc"
get pinobatch/240p-test-mini/releases/download/v0.23/240pee_mb.gba "$roms/gba/240p Test GBA.gba"
get donth77/snes-homebrew/releases/download/v1.0.0/hello-world-region.sfc "$roms/snes/Hello World.sfc"
# standard boot code only: the N64 core can't run homebrew that brings its own (most of what libdragon makes today)
n64=https://raw.githubusercontent.com/PeterLemon/N64/master/HelloWorld/32BPP
$fetch -o "$roms/n64/Hello RDP.z64" "$n64/HelloWorldRDP320x240/HelloWorldRDP32BPP320X240.N64"
$fetch -o "$roms/n64/Hello CPU.z64" "$n64/HelloWorldCPU320x240/HelloWorldCPU32BPP320X240.N64"
get stjanovitz/tilefinch/releases/download/v0.1.68/tilefinch-v0.1.68-psp.zip "$work/psp.zip"
unzip -q "$work/psp.zip" -d "$work/psp"
mkdir -p "$roms/psp/Tilefinch"
cp -r "$(dirname "$(find "$work/psp" -iname eboot.pbp | head -n1)")/." "$roms/psp/Tilefinch/"
get DS-Homebrew/GodMode9i/releases/latest/download/GodMode9i.nds "$roms/nds/GodMode9i.nds"
get saulfabregwiivc/FCEUXTX/releases/download/1.1.7/FCEUXTX-1.1.7-GameCube.zip "$work/gc.zip"
unzip -q "$work/gc.zip" -d "$work/gc"
cp "$(find "$work/gc" -iname '*.dol' | head -n1)" "$work/disc/homebrew.dol"      # not a disc image: started by hand in the test

# Mega Drive: our own few instructions, a screen that keeps changing colour
cat > "$work/md.s" <<'ASM'
    .long 0x00FFFE00, start
    .rept 62
    .long start
    .endr
    .ascii "SEGA MEGA DRIVE (C)RICHY 2026.DEC"
    .org 0x200
start:
    move.b 0xA10001, %d0
    andi.b #0x0F, %d0
    beq.s 1f
    move.l #0x53454741, 0xA14000
1:  move.w 0xC00004, %d0
    move.w #0x8004, 0xC00004
    move.w #0x8144, 0xC00004
    move.w #0x8700, 0xC00004
    move.w #0x0E80, %d1
2:  move.l #0xC0000000, 0xC00004
    move.w %d1, 0xC00000
    addi.w #0x0022, %d1
    ori.w #0x0800, %d1
    move.l #300000, %d2
3:  subq.l #1, %d2
    bne.s 3b
    bra.s 2b
    .org 0x20000
ASM
m68k-linux-gnu-as -m68000 -o "$work/md.o" "$work/md.s"
m68k-linux-gnu-ld -Ttext=0 --oformat=binary -e 0 -o "$roms/genesis/Colours.md" "$work/md.o"

# Windows: a plain window with a line of text
cat > "$work/hello.c" <<'C'
#include <windows.h>
int WINAPI WinMain(HINSTANCE a, HINSTANCE b, LPSTR c, int d) {
    MessageBoxA(NULL, "A Windows program is running on RichyOS.", "RichyOS test", MB_OK | MB_ICONINFORMATION);
    return 0;
}
C
x86_64-w64-mingw32-gcc -mwindows -o "$work/disc/windows/Hello.exe" "$work/hello.c"

# Consoles that need your own BIOS or firmware: starting a game without it must explain that, not fail silently
printf 'FILE "disc.bin" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n' > "$roms/ps1/No BIOS.cue"
head -c 2352000 /dev/zero > "$roms/ps1/disc.bin"
truncate -s 1M "$roms/ps2/No BIOS.iso"
truncate -s 1M "$roms/xbox/No BIOS.xiso"

genisoimage -quiet -J -r -V RICHYTEST -o "$out" "$work/disc"
find "$work/disc" -type f -printf '%10s %P\n'
