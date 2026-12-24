#!/usr/bin/env python3
"""boot-iso.py ISO OUTDIR: start the image in a virtual machine and check that it reaches the RichyOS desktop.

1. "disc": boots like a PC would (UEFI, boot menu, no help) and takes pictures of the screen.
2. "console": boots the same image with a serial console added, logs in there and asks what is running.
Pictures, the console log and the report end up in OUTDIR; the exit code is 1 if something essential isn't running."""
import base64
import json
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

iso, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
out.mkdir(parents=True, exist_ok=True)
KERNEL, INITRD = "arch/boot/x86_64/vmlinuz-linux", "arch/boot/x86_64/initramfs-linux.img"
DESKTOP_WAIT = 180      # seconds between the login prompt and a settled desktop, first-login changes included
ESSENTIAL = {"login screen service": "systemctl is-active sddm",
             "window manager": "pgrep -u richy -x kwin_wayland",
             "desktop": "pgrep -u richy -x plasmashell",
             "dock": "pgrep -u richy -f richy-xmb",
             "search": "pgrep -u richy -f richy-search",
             "network": "systemctl is-active NetworkManager",
             "installer": "command -v archinstall richy-finish-install"}
REPORT = ["systemctl --failed --no-legend --plain", "systemctl --user --failed --no-legend --plain",
          "systemctl --user is-active richy-padmouse richy-presence", "coredumpctl list --no-pager --no-legend",
          "id", "sudo -n true && echo sudo works", "ls -la ~ ~/.config", "ls ~/.local/state/richy", "free -m", "df -h / /run/archiso/cowspace",
          "nmcli -t general", "pacman -Q | grep -E '^(richy|linux |plasma-desktop|mesa )'",
          "sudo journalctl -b -p warning --no-pager -o short-monotonic | tail -150",
          "journalctl --user -b --no-pager -o short-monotonic | grep -iE 'richy|error|fail|traceback' | tail -120"]


class Machine:
    def __init__(self, name, extra):
        self.name, self.qmp_path, self.serial_path = name, out / f"{name}.qmp", out / f"{name}.serial"
        self.proc = subprocess.Popen(
            ["qemu-system-x86_64", "-enable-kvm", "-cpu", "host", "-smp", "4", "-m", "8192", "-machine", "q35",
             "-device", "virtio-vga,xres=1280,yres=800", "-display", "none", "-device", "virtio-net-pci,netdev=n",
             "-netdev", "user,id=n", "-device", "qemu-xhci", "-device", "usb-tablet",
             "-drive", f"file={iso},media=cdrom,readonly=on",
             "-qmp", f"unix:{self.qmp_path},server=on,wait=off",
             "-serial", f"unix:{self.serial_path},server=on,wait=off", *extra])
        self.qmp, self.serial = self.connect(self.qmp_path), self.connect(self.serial_path)
        self.replies = self.qmp.makefile("r")
        self.replies.readline()
        self.command("qmp_capabilities")
        self.log = b""

    @staticmethod
    def connect(path):
        for _ in range(100):
            s = socket.socket(socket.AF_UNIX)
            try:
                s.connect(str(path))
                return s
            except OSError:
                time.sleep(0.1)
        sys.exit(f"the virtual machine did not start ({path})")

    def command(self, execute, **arguments):
        self.qmp.sendall(json.dumps({"execute": execute, "arguments": arguments}).encode() + b"\n")
        while True:
            reply = json.loads(self.replies.readline())
            if "return" in reply or "error" in reply:
                return reply

    def picture(self, label):
        """Saved as PNG; a small JPEG also goes into the job's log, so the result can be seen without the download."""
        png = out / f"{self.name}-{label}.png"
        print(self.name, "picture", label, self.command("screendump", filename=str(png), format="png"), flush=True)
        jpeg = subprocess.run(["convert", str(png), "-resize", "960x", "-quality", "60", "jpeg:-"], capture_output=True).stdout
        print(f"::group::{png.stem}.jpg\n" + base64.encodebytes(jpeg).decode() + "::endgroup::", flush=True)

    def wait_for(self, pattern, seconds):
        """Read the console until the pattern shows up after what was already read; None if it doesn't."""
        start, end = len(self.log), time.time() + seconds
        while time.time() < end:
            self.serial.settimeout(1)
            try:
                self.log += self.serial.recv(65536)
            except TimeoutError:
                pass
            (out / f"{self.name}.log").write_bytes(self.log)
            if m := re.search(pattern, self.log[start:]):
                return m
        return None

    def ask(self, command, seconds=60):
        self.serial.sendall(f"{command}; echo \"<<$?>>\"\n".encode())
        m = self.wait_for(rb"(?s)\n(.*?)<<(\d+)>>", seconds)
        return (int(m[2]), m[1].decode(errors="replace").replace("\r", "").strip()) if m else (-1, "(no answer)")

    def stop(self):
        self.proc.kill()
        self.proc.wait()


def disc():
    vm = Machine("disc", ["-bios", "/usr/share/ovmf/OVMF.fd"])
    try:
        for wait, label in ((18, "1-menu"), (60, "2-starting"), (60, "3-desktop"), (120, "4-settled")):
            time.sleep(wait)
            vm.picture(label)
    finally:
        vm.stop()


def console():
    boot = out / "boot"
    boot.mkdir(exist_ok=True)
    subprocess.run(["bsdtar", "-xf", str(iso), "-C", str(boot)] + [KERNEL, INITRD, "boot", "loader"], check=False)
    subprocess.run(["chmod", "-R", "u+w", str(boot)], check=True)
    entries = [f.read_text() for f in sorted((boot / "loader/entries").glob("*linux.conf"))]
    options = re.search(r"(?m)^options +(.*archisosearchuuid=.*)$", "\n".join(entries))
    if not options:
        sys.exit("no archiso boot options found in the image")
    print("boot options:", options[1], flush=True)
    vm = Machine("console", ["-kernel", str(boot / KERNEL), "-initrd", str(boot / INITRD),
                             "-append", options[1] + " console=tty0 console=ttyS0,115200"])
    try:
        if not vm.wait_for(rb"login: ", 240):
            vm.picture("no-login")
            print(vm.log.decode(errors="replace")[-6000:])
            sys.exit("no login prompt after four minutes; the end of the console log is above")
        time.sleep(DESKTOP_WAIT)
        vm.picture("1-desktop")
        vm.serial.sendall(b"richy\n")
        vm.wait_for(rb"[$#] ", 20)
        vm.serial.sendall(b"exec env TERM=dumb bash --norc --noprofile\n")      # no colours, no terminal escape codes
        time.sleep(2)
        code, _ = vm.ask("stty -echo cols 200; bind 'set enable-bracketed-paste off'; export PS1= PS2= PAGER=cat SYSTEMD_COLORS=0 TERM=dumb")
        if code != 0:
            print(vm.log.decode(errors="replace")[-4000:])
            sys.exit("could not log in on the serial console; the end of its log is above")
        broken = []
        with open(out / "report.txt", "w") as report:
            for what, command in ESSENTIAL.items():
                code, text = vm.ask(command)
                line = f"{'ok     ' if code == 0 else 'MISSING'} {what}: {text!r}"
                print(line, flush=True)
                report.write(line + "\n")
                broken += [what] if code else []
            for command in REPORT:
                code, text = vm.ask(command)
                print(f"\n$ {command}\n{text}", flush=True)
                report.write(f"\n$ {command}   [{code}]\n{text}\n")
        env = "XDG_RUNTIME_DIR=/run/user/1000 WAYLAND_DISPLAY=wayland-0 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus"
        for label, command in (("2-xmb", "richy-xmb --toggle"), ("3-search", "richy-search --toggle")):
            vm.command("send-key", keys=[{"type": "qcode", "data": "shift"}])      # wakes a screen that went dark
            time.sleep(2)
            print(command, vm.ask(f"{env} timeout 10 {command}"), flush=True)
            time.sleep(6)
            vm.picture(label)
            vm.command("send-key", keys=[{"type": "qcode", "data": "esc"}])
            time.sleep(3)
        return broken
    finally:
        vm.stop()


disc()
missing = console()
if missing:
    sys.exit("not running: " + ", ".join(missing))
