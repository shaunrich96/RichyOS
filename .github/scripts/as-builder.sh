#!/usr/bin/env bash
# as-builder.sh COMMAND... : run a command in an Arch container as a normal user with sudo, which makepkg insists on.
set -euo pipefail
"$(dirname "$0")/enable-multilib.sh"
id builder >/dev/null 2>&1 || useradd -m builder
echo 'builder ALL=(ALL:ALL) NOPASSWD: ALL' > /etc/sudoers.d/builder
echo "MAKEFLAGS=\"-j$(nproc)\"" > /etc/makepkg.conf.d/jobs.conf
chown -R builder: .
# Some theme installers animate their progress and stop with an error when there is no terminal type at all.
sudo -u builder -H TERM=xterm-256color "$@"
