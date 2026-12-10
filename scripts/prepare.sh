#!/usr/bin/env bash
# Copies JWNR2000 board support into a freshly cloned OpenWrt/LEDE tree
# (rlx-router/lede-rtl8196c, branch "realtek") and applies patches.
set -euo pipefail

SRC="${1:-openwrt}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"

if [ ! -d "$SRC/target/linux/realtek" ]; then
  echo "ERROR: $SRC does not look like the rlx-router/lede-rtl8196c tree" >&2
  exit 1
fi

echo "==> copying device files into $SRC"
cp -av "$HERE/device/jwnr2000/files/." "$SRC/"

echo "==> applying patches"
patch -d "$SRC" -p1 < "$HERE/device/jwnr2000/patches/001-setup-unknown-soc-soft-fail.patch"

echo "==> enabling JWNR2000 kernel support"
echo 'CONFIG_REALTEK_MACH_JWNR2000=y' >> "$SRC/target/linux/realtek/lexra/config-default"

echo "==> done"
