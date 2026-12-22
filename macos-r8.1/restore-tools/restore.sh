#!/bin/bash
set -euo pipefail
umask 077
tool_root=$(cd "$(dirname "$0")" && pwd)
[[ $(uname -s) == Darwin && $(uname -m) == arm64 && $(id -u) != 0 ]] || exit 2
[[ $# == 2 ]] || { echo 'Usage: restore.sh public-r8.tar.zst NEW_DIRECTORY' >&2; exit 2; }
archive=$1
destination=$2
[[ -f "$archive" && ! -L "$archive" && ! -e "$destination" && ! -L "$destination" ]] || exit 2
[[ "$destination" =~ ^/[A-Za-z0-9_./-]+$ && $destination != *'/../'* && $# == 2 ]] || exit 2
[[ $(/usr/bin/shasum -a 256 "$archive" | /usr/bin/awk '{print $1}') == 96a069fe07eae1098e2f9741e4e54a191f3fdc39ba77bed9a1f0d7c77b9ec948 ]] || {
  echo 'Wrong r8 base archive' >&2
  exit 2
}
mkdir -m 700 "$destination"
"$tool_root/zstd" -d -q -c "$archive" | /usr/bin/bsdtar --no-same-owner -xpf - -C "$destination"
echo 'Base extracted. Do not open in Finder until setup_macos.py verifies it.'
