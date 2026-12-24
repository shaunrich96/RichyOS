#!/usr/bin/env bash
# published-packages.sh NAME... : fills build/repo with the packages of these AUR recipes that are online now. Used when one
# can't be built, for example because its download is gone for an hour: machines then simply keep the version they have.
set -euo pipefail
cd "$(dirname "$0")/../.."
url="${RICHY_REPO_URL:-https://github.com/shaunrich96/RichyOS/releases/download/packages}"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
curl -fsSL --retry 5 -o "$work/richy.db" "$url/richy.db"
mkdir "$work/db"
bsdtar -xf "$work/richy.db" -C "$work/db"
rm -rf build/repo
mkdir -p build/repo
for name in "$@"; do
  found=0
  for desc in "$work"/db/*/desc; do
    [ "$(sed -n '/^%BASE%$/{n;p}' "$desc")" = "$name" ] || continue
    file="$(sed -n '/^%FILENAME%$/{n;p}' "$desc")"
    curl -fsSL --retry 5 -o "build/repo/$file" "$url/$file"
    echo "$(sed -n '/^%SHA256SUM%$/{n;p}' "$desc")  build/repo/$file" | sha256sum -c -
    found=1
  done
  [ "$found" = 1 ] || { echo "::error::$name could not be built and has never been published"; exit 1; }
  echo "::warning::$name could not be built, so the version that is already published is used"
done
