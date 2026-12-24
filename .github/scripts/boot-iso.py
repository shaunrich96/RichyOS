#!/usr/bin/env python3
"""boot-iso.py ISO OUTDIR disc|console|games|install [GAMES.iso]: start the image in a virtual machine and check it.

"disc": boots like a PC would (UEFI, boot menu, no help) and takes pictures of the screen.
"console": boots the same image with a serial console added, logs in there and asks what is running.
"games": starts one game per system from GAMES.iso (see make-test-games.sh) the way the dock does, and quits it again.
"install": installs to an empty virtual disk the way the README says, starts that disk without the image, and signs in.
Pictures, the console log and the report end up in OUTDIR; the exit code is 1 if something essential isn't running."""
import base64
import json
import re
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

iso, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
out.mkdir(parents=True, exist_ok=True)
KERNEL, INITRD = "arch/boot/x86_64/vmlinuz-linux", "arch/boot/x86_64/initramfs-linux.img"
DESKTOP_WAIT = 180      # seconds between the login prompt and a settled desktop, first-login changes included
OVMF = "/usr/share/ovmf/OVMF.fd"
USER, PASSWORD = "player", "richytest"       # the account made on the virtual disk
ESSENTIAL = {"login screen service": "systemctl is-active sddm",
             "window manager": "pgrep -u richy -x kwin_wayland",
             "desktop": "pgrep -u richy -x plasmashell",
             "dock": "pgrep -u richy -f richy-xmb",
             "search": "pgrep -u richy -f richy-search",
             "network": "systemctl is-active NetworkManager",
             "sounds": "richy-sounds play select && richy-sounds play startup",
             "icons": "kreadconfig6 --file kdeglobals --group Icons --key Theme | grep -x Richy",
             "notification sounds": "kreadconfig6 --file kdeglobals --group Sounds --key Theme | grep -x Richy"}
INSTALLER = "command -v archinstall richy-finish-install"
REPORT = ["systemctl --failed --no-legend --plain", "systemctl --user --failed --no-legend --plain",
          "systemctl --user is-active richy-padmouse richy-presence", "coredumpctl list --no-pager --no-legend",
          "id", "sudo -n true && echo sudo works", "ls -la ~ ~/.config", "ls ~/.local/state/richy", "free -m", "df -h / /run/archiso/cowspace",
          "nmcli -t general", "pacman -Q | grep -E '^(richy|linux |plasma-desktop|mesa )'",
          "sudo journalctl -b -p warning --no-pager -o short-monotonic | tail -150",
          "journalctl --user -b --no-pager -o short-monotonic | grep -iE 'richy|error|fail|traceback' | tail -120"]


class Machine:
    def __init__(self, name, extra, cdrom=True):
        self.asked = 0
        self.name, self.qmp_path, self.serial_path = name, out / f"{name}.qmp", out / f"{name}.serial"
        self.proc = subprocess.Popen(
            ["qemu-system-x86_64", "-enable-kvm", "-cpu", "host", "-smp", "4", "-m", "12288", "-machine", "q35",
             "-device", "virtio-vga,xres=1280,yres=800", "-display", "none", "-device", "virtio-net-pci,netdev=n",
             "-netdev", "user,id=n", "-audiodev", "none,id=a", "-device", "intel-hda", "-device", "hda-duplex,audiodev=a",
             "-device", "qemu-xhci", "-device", "usb-tablet",
             *(["-drive", f"file={iso},media=cdrom,readonly=on"] if cdrom else []),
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

    def key(self, name):
        self.command("send-key", keys=[{"type": "qcode", "data": k} for k in name.split("+")])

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
        self.asked += 1                 # numbered, so that a late answer isn't taken for the next one's
        self.serial.sendall(f"{command}; echo \"<<{self.asked}:$?>>\"\n".encode())
        m = self.wait_for(rb"(?s)(?:.*<<%d:\d+>>)?(.*?)<<%d:(\d+)>>" % (self.asked - 1, self.asked), seconds)
        return (int(m[2]), m[1].decode(errors="replace").replace("\r", "").strip()) if m else (-1, "(no answer)")

    def stop(self):
        self.proc.kill()
        self.proc.wait()


def disc():
    vm = Machine("disc", ["-bios", OVMF])
    try:
        for wait, label in ((25, "1-menu"), (60, "2-starting"), (60, "3-desktop"), (120, "4-settled")):
            time.sleep(wait)
            vm.picture(label)
    finally:
        vm.stop()


def boot_with_console(name, extra=()):
    """The image with a serial console added, logged in as the live user once the desktop had time to settle."""
    boot = out / "boot"
    boot.mkdir(exist_ok=True)
    subprocess.run(["bsdtar", "-xf", str(iso), "-C", str(boot)] + [KERNEL, INITRD, "loader"], check=False)
    subprocess.run(["chmod", "-R", "u+w", str(boot)], check=True)
    entries = [f.read_text() for f in sorted((boot / "loader/entries").glob("*linux.conf"))]
    options = re.search(r"(?m)^options +(.*archisosearchuuid=.*)$", "\n".join(entries))
    if not options:
        sys.exit("no archiso boot options found in the image")
    print("boot options:", options[1], flush=True)
    vm = Machine(name, ["-kernel", str(boot / KERNEL), "-initrd", str(boot / INITRD),
                        "-append", options[1] + " console=tty0 console=ttyS0,115200", *extra])
    if not vm.wait_for(rb"login: ", 240):
        vm.picture("no-login")
        print(vm.log.decode(errors="replace")[-6000:])
        sys.exit("no login prompt after four minutes; the end of the console log is above")
    time.sleep(DESKTOP_WAIT)
    log_in(vm, "richy")
    return vm


def log_in(vm, user, password=None):
    vm.serial.sendall(f"{user}\n".encode())
    if password:
        vm.wait_for(rb"assword: ", 20)
        vm.serial.sendall(f"{password}\n".encode())
    vm.wait_for(rb"[$#] ", 20)
    vm.serial.sendall(b"exec env TERM=dumb bash --norc --noprofile\n")      # no colours, no terminal escape codes
    time.sleep(2)
    code, _ = vm.ask("stty -echo cols 200; bind 'set enable-bracketed-paste off'; export PS1= PS2= PAGER=cat SYSTEMD_COLORS=0 TERM=dumb")
    if code != 0:
        print(vm.log.decode(errors="replace")[-4000:])
        sys.exit("could not log in on the serial console; the end of its log is above")


def check(vm, user):
    """Asks for everything that must be running, prints and saves the report, and returns what is missing."""
    broken = []
    with open(out / "report.txt", "w") as report:
        for what, command in ESSENTIAL.items():
            code, text = vm.ask(command.replace("-u richy ", f"-u {user} "))
            line = f"{'ok     ' if code == 0 else 'MISSING'} {what}: {text!r}"
            print(line, flush=True)
            report.write(line + "\n")
            broken += [what] if code else []
        for command in REPORT:
            code, text = vm.ask(command)
            print(f"\n$ {command}\n{text}", flush=True)
            report.write(f"\n$ {command}   [{code}]\n{text}\n")
    return broken


def console():
    vm = boot_with_console("console")
    try:
        vm.picture("1-desktop")
        broken = check(vm, "richy") + ([] if vm.ask(INSTALLER)[0] == 0 else ["installer"])
        for label, command in (("2-xmb", "richy-xmb --toggle"), ("3-search", "richy-search --toggle")):
            print(command, vm.ask(f"systemd-run --user --collect {command}"), flush=True)
            time.sleep(6)
            vm.picture(label)
            vm.key("esc")
            time.sleep(3)
        return broken
    finally:
        vm.stop()


MIB = {"unit": "MiB", "sector_size": {"unit": "B", "value": 512}}


def answers(folder):
    """What a person would choose in archinstall: whole disk, minimal profile, NetworkManager, one user."""
    def partition(mountpoint, fs, start, size, flags):
        return {"btrfs": [], "dev_path": None, "flags": flags, "fs_type": fs, "mount_options": [], "mountpoint": mountpoint,
                "obj_id": str(uuid.uuid4()), "start": {**MIB, "value": start}, "size": {**MIB, "value": size},
                "status": "create", "type": "primary"}
    hashed = subprocess.run(["openssl", "passwd", "-6", PASSWORD], capture_output=True, text=True, check=True).stdout.strip()
    config = {"archinstall-language": "English", "bootloader": "Systemd-boot",
              "bootloader_config": {"bootloader": "Systemd-boot", "uki": False, "removable": False},
              "disk_config": {"config_type": "default_layout", "device_modifications": [{"device": "/dev/vda", "wipe": True, "partitions": [
                  partition("/boot", "fat32", 1, 1024, ["boot", "esp"]), partition("/", "ext4", 1025, 60000, [])]}]},
              "hostname": "richytest", "kernels": ["linux"], "network_config": {"type": "nm"}, "ntp": True, "packages": [],
              "locale_config": {"kb_layout": "us", "sys_enc": "UTF-8", "sys_lang": "en_US"},
              "profile_config": {"profile": {"main": "Minimal", "details": [], "custom_settings": {}}, "gfx_driver": None, "greeter": None},
              "swap": {"enabled": True, "algorithm": "zstd"}, "timezone": "Asia/Kolkata"}
    creds = {"root_enc_password": hashed, "users": [{"username": USER, "enc_password": hashed, "sudo": True, "groups": []}]}
    folder.mkdir(exist_ok=True)
    (folder / "config.json").write_text(json.dumps(config))
    (folder / "creds.json").write_text(json.dumps(creds))


def install():
    answers(out / "answers")
    disk, disc_image = out / "disk.qcow2", out / "answers.iso"
    subprocess.run(["genisoimage", "-quiet", "-J", "-r", "-V", "ANSWERS", "-o", str(disc_image), str(out / "answers")], check=True)
    subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", str(disk), "64G"], check=True)
    drive = ["-bios", OVMF, "-drive", f"file={disk},if=virtio,cache=unsafe"]
    vm = boot_with_console("install", [*drive, "-drive", f"file={disc_image},media=cdrom,readonly=on"])
    try:
        print(vm.ask("test -d /sys/firmware/efi && sudo mkdir -p /tmp/answers && sudo mount -L ANSWERS /tmp/answers && lsblk"), flush=True)
        for what, command, seconds in (
                ("archinstall", "sudo archinstall --config /tmp/answers/config.json --creds /tmp/answers/creds.json --silent", 1500),
                ("richy-finish-install", "sudo richy-finish-install /mnt", 1800)):
            started = time.time()
            code, _ = vm.ask(f"{command} > /tmp/{what}.log 2>&1", seconds)
            print(f"{what}: exit {code} after {time.time() - started:.0f} s\n", vm.ask(f"tail -n {25 if code == 0 else 120} /tmp/{what}.log")[1], flush=True)
            if code != 0:
                vm.picture(what)
                print(vm.ask("sudo tail -n 60 /var/log/archinstall/install.log; lsblk; df -h; free -m")[1], flush=True)
                return [what]
        # only for this test: a console to ask the installed system questions on
        print(vm.ask("sudo arch-chroot /mnt systemctl enable serial-getty@ttyS0; df -h /mnt | tail -1; cat /mnt/etc/fstab; "
                     "sudo grep -r '' /mnt/boot/loader; sudo umount -R /mnt; sync", 120)[1], flush=True)
    finally:
        vm.stop()

    vm = Machine("installed", drive, cdrom=False)
    try:
        if not vm.wait_for(rb"login: ", 240):
            vm.picture("no-login")
            return ["starting the installed system"]
        time.sleep(30)
        vm.picture("1-sign-in")
        for letter in PASSWORD:
            vm.key(letter)
        vm.key("ret")
        time.sleep(DESKTOP_WAIT)
        vm.picture("2-desktop")
        log_in(vm, USER, PASSWORD)
        vm.ask(f"echo {PASSWORD} | sudo -S -v")          # the report uses sudo, which must not stop to ask
        broken = check(vm, USER)
        print(vm.ask(f"echo {PASSWORD} | sudo -S pacman -Sy 2>&1 | tail; grep -A4 '^.richy' /etc/pacman.conf; systemctl list-timers --no-pager | cat; "
                     "systemctl is-enabled NetworkManager bluetooth sddm; localectl; timedatectl | head -4; id", 120)[1], flush=True)
        vm.ask("systemd-run --user --collect richy-xmb --toggle")
        time.sleep(6)
        vm.picture("3-menu")
        return broken
    finally:
        vm.stop()


ROMS = "$HOME/Games/ROMs"
GAMES = [("nes", f'richy-rom "{ROMS}/nes/240p Test.nes"', 12), ("snes", f'richy-rom "{ROMS}/snes/Hello World.sfc"', 12),
         ("gb", f'richy-rom "{ROMS}/gb/240p Test GB.gb"', 12), ("gbc", f'richy-rom "{ROMS}/gbc/240p Test GBC.gbc"', 12),
         ("gba", f'richy-rom "{ROMS}/gba/240p Test GBA.gba"', 12), ("genesis", f'richy-rom "{ROMS}/genesis/Colours.md"', 12),
         ("n64", f'richy-rom "{ROMS}/n64/Hello RDP.z64"', 25),
         ("n64-cpu", f'richy-rom "{ROMS}/n64/Hello CPU.z64"', 25), ("psp", f'richy-rom "{ROMS}/psp/Tilefinch/EBOOT.PBP"', 25),
         ("nds", f'richy-rom "{ROMS}/nds/GodMode9i.nds"', 25),
         # the same options richy-rom gives Dolphin, on a program that isn't a disc image
         ("dolphin", 'dolphin-emu --batch "--exec=/tmp/games/homebrew.dol" --config=Dolphin.Display.Fullscreen=True '
                     '--config=Dolphin.Interface.ConfirmStop=False', 30),
         ("windows", 'richy-run "/tmp/games/windows/Hello.exe"', 240)]
EXPLAINED = [("ps1", f'richy-rom "{ROMS}/ps1/No BIOS.cue"'), ("ps2", f'richy-rom "{ROMS}/ps2/No BIOS.iso"'),
             ("xbox", f'richy-rom "{ROMS}/xbox/No BIOS.xiso"')]


def games(disc_image):
    vm = boot_with_console("games", ["-drive", f"file={Path(disc_image).resolve()},media=cdrom,readonly=on"])
    broken = []

    def start(name, command):
        vm.ask(f"systemctl --user reset-failed t-{name} 2>/dev/null; systemd-run --user --unit=t-{name} -p RemainAfterExit=no {command}")

    def running(name):
        return vm.ask(f"systemctl --user is-active t-{name}")[1].splitlines()[-1:] == ["active"]

    def log_of(name):
        return vm.ask(f"journalctl --user -u t-{name} --no-pager -o cat | tail -25")[1]
    try:
        print(vm.ask("sudo mkdir -p /tmp/games && sudo mount -L RICHYTEST /tmp/games && mkdir -p ~/Games/ROMs && "
                     "cp -r /tmp/games/ROMs/. ~/Games/ROMs/ && chmod -R u+w ~/Games && find ~/Games/ROMs -type f | wc -l"), flush=True)
        for name, command, seconds in GAMES:
            start(name, command)
            time.sleep(seconds)
            alive = running(name)
            vm.picture(name)
            vm.key({"windows": "ret", "nds": "alt+f4"}.get(name, "esc"))
            time.sleep(6)
            if name in ("psp", "nds", "dolphin"):
                vm.picture(f"{name}-after-quit-key")
            left = running(name)
            print(f"{'ok    ' if alive else 'FAILED'} {name}: {'running' if alive else 'not running'} after {seconds} s, "
                  f"{'still there after' if left else 'closed by'} the quit key\n{log_of(name)}", flush=True)
            broken += [] if alive else [name]
            vm.ask(f"systemctl --user kill -s KILL t-{name}")     # some emulators take their time over a plain stop
            time.sleep(2)
        for name, command in EXPLAINED:
            start(name, command)
            time.sleep(6)
            vm.picture(name)
            print(f"message for {name}:\n{log_of(name)}", flush=True)
            vm.key("esc")
            vm.ask(f"systemctl --user stop t-{name}")
        # the way a person does it: open the full screen menu, go to Retro, open the first game
        vm.ask("systemd-run --user --collect richy-xmb --toggle")
        time.sleep(5)
        vm.picture("menu-1")
        for step, key in enumerate(("right", "right", "ret"), 2):
            vm.key(key)
            time.sleep(2)
            vm.picture(f"menu-{step}")
        vm.key("ret")
        time.sleep(12)
        vm.picture("menu-5-launched")
        print(vm.ask("pgrep -af 'richy-player|richy-rom'"), flush=True)
        print(vm.ask("wpctl status | head -40"), vm.ask("df -h / | tail -1"), vm.ask("coredumpctl list --no-pager --no-legend"), flush=True)
        return broken
    finally:
        vm.stop()


mode = sys.argv[3]
if mode == "disc":
    disc()
    missing = []
elif mode == "games":
    missing = games(sys.argv[4])
elif mode == "install":
    missing = install()
else:
    missing = console()
if missing:
    sys.exit("not working: " + ", ".join(missing))
