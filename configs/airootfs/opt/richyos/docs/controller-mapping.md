# RichyOS controller mapping (Xbox / PlayStation / 8BitDo Ultimate Wired 2C)
#
# Install the udev rule:
#   sudo cp controller/8bitdo-udev.rules /etc/udev/rules.d/99-richyos-controller.rules
#   sudo udevadm control --reload-rules && sudo udevadm trigger
#
# Add your user to the input group (required for evdev/uinput):
#   sudo gpasswd -a $USER input   (log out and back in)
#
# Start the mapper (auto-started by Hyprland via richyos-shell service):
#   python3 /opt/richyos/controller/controller-mouse.py
#
# Default mapping:
#   Right stick  -> mouse cursor
#   RB / R1      -> LEFT mouse click
#   LB / L1      -> RIGHT mouse click
#   A / Cross    -> Enter   (affirmative / confirm)
#   B / Circle   -> Escape  (back / negative)
#   Menu/Options -> Super+Space  -> RichyOS spotlight search
#
# Works identically for Xbox (ABXY/RB), PlayStation (Cross/Circle/R1), and
# 8BitDo Ultimate Wired 2C controllers — hot-plug detected automatically.
