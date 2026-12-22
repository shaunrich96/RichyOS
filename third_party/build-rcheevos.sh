#!/usr/bin/env bash
# Build the rcheevos shared library (RetroAchievements runtime) used by richy-player.
#   third_party/build-rcheevos.sh OUTPUT.so
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
out="${1:?usage: build-rcheevos.sh OUTPUT.so}"
src="$here/rcheevos/src"
files=()
for d in api client hash libretro runtime util; do
  while IFS= read -r f; do files+=("$f"); done < <(find "$src/$d" -name '*.c' | sort)
done
"${CC:-gcc}" -shared -fPIC -O2 -std=gnu99 -D_GNU_SOURCE -D_FILE_OFFSET_BITS=64 -DRC_CLIENT_SUPPORTS_HASH \
  -fvisibility=default -I"$here/rcheevos/include" -I"$src/api" -I"$src/hash" -I"$src/client" -I"$src/runtime" \
  -I"$src/util" -I"$src/libretro" -I"$here/rcheevos-shim" \
  -o "$out" "${files[@]}"
