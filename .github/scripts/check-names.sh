#!/usr/bin/env bash
# Fails, listing them all, if a package we depend on exists neither in the Arch repositories, nor in iso/aur-packages.txt,
# nor in pkgs/. Run in an Arch container.
set -euo pipefail
cd "$(dirname "$0")/../.."
.github/scripts/enable-multilib.sh >/dev/null
ours=" $(basename -a pkgs/*/ | tr '\n' ' ') $(awk '!/^[[:space:]]*(#|$)/ { printf "%s ", $1 }' iso/aur-packages.txt) "
wanted() {
  for f in pkgs/*/PKGBUILD; do
    # shellcheck source=/dev/null
    ( depends=(); makedepends=(); source "$f"; printf '%s\n' "${depends[@]}" "${makedepends[@]}" )
  done
  grep -vE '^[[:space:]]*(#|$)' iso/packages.extra
}
missing=0
while read -r name; do
  [[ "$ours" == *" $name "* ]] && continue
  if ! pacman -Sddp "$name" >/dev/null 2>&1; then echo "::error::no package called $name"; missing=1; fi
done < <(wanted | sed 's/[<>=].*//' | sort -u)
exit "$missing"
