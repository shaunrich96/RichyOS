#!/usr/bin/env bash
# Publish build/repo as the pacman repository behind the release tag "packages". Machines update from it unattended, so its
# database must never name a file that isn't there: packages go up first, the database last, and old files go after that.
set -euo pipefail
cd "$(dirname "$0")/../.."
tag=packages
repo=build/repo

if ! gh release view "$tag" >/dev/null 2>&1; then
  gh release create "$tag" --target "$GITHUB_SHA" --prerelease --title "RichyOS packages" \
    --notes "The package repository that RichyOS updates itself from. It is replaced on every build."
fi

online() { gh release view "$tag" --json assets --jq '.assets[].name' | sort; }
packages() { find "$repo" -maxdepth 1 -name '*.pkg.tar.zst' -printf '%f\n' | sort; }

# A file that is already online stays as it is: the same version built again has other bytes, and the live database
# has the checksum of the old ones.
before="$(online)"
while read -r f; do
  gh release download "$tag" --pattern "$f" --dir "$repo" --clobber
done < <(comm -12 <(packages) <(echo "$before"))
while read -r f; do
  gh release upload "$tag" "$repo/$f"
done < <(comm -23 <(packages) <(echo "$before"))

missing="$(comm -23 <(packages) <(online))"
[ -z "$missing" ] || { echo "::error::GitHub changed these file names: $missing"; exit 1; }

docker run --rm -v "$PWD:/src" -w /src archlinux:base-devel ./build.sh index
mkdir -p build/db
for kind in db files; do cp -L "$repo/richy.$kind.tar.zst" "build/db/richy.$kind"; done
gh release upload "$tag" build/db/richy.files build/db/richy.db --clobber

while read -r f; do
  gh release delete-asset "$tag" "$f" --yes
done < <(comm -13 <({ packages; printf 'richy.db\nrichy.files\n'; } | sort) <(online))
