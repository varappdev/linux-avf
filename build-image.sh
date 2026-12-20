#!/bin/bash
# Build an Arch Linux ARM disk image that has linux-avf in place of the stock kernel.
#
#   build-image.sh ROOTFS PACKAGE [OUTPUT_DIR] [SIZE]
#
# ROOTFS   ArchLinuxARM-aarch64-latest.tar.gz from http://os.archlinuxarm.org/os/ (check its signature)
# PACKAGE  linux-avf-*.pkg.tar.*
# SIZE     of the disk, 16G by default. The file is sparse, so it takes only what is used.
#
# Needs no root: it uses a user namespace, and on other machines than ARM ones, qemu-user's binfmt handler.
set -euo pipefail

if [[ ${1-} != --inside ]]; then
  [[ $# -ge 2 && $# -le 4 ]] || { sed -n '2,/^set/{/^#/s/^# \?//p}' "$0"; exit 1; }
  out=$(realpath -m "${3:-out}")
  mkdir -p "$out"
  exec unshare --map-auto --map-root-user --mount --pid --fork --kill-child \
    bash "$(realpath "$0")" --inside "$(realpath "$1")" "$(realpath "$2")" "$out" "${4:-16G}"
fi

rootfs=$2 package=$3 out=$4 size=$5
work=$(mktemp -d "$out/.work.XXXXXX")
root=$work/root
# Commands run in a second view of the root, so that nothing is mounted in what becomes the disk.
view=$work/view
trap 'umount -l "$view" 2>/dev/null; rm -rf --one-file-system "$work"' EXIT

mkdir "$root" "$view"
echo 'Unpacking Arch Linux ARM...'
tar -xpf "$rootfs" -C "$root" --numeric-owner --xattrs --xattrs-include='*' --exclude='./dev/*' \
  --warning=no-unknown-keyword

mount --bind "$root" "$view"
mount -t proc proc "$view/proc"
mount --rbind /dev "$view/dev"
mount -t tmpfs tmpfs "$view/tmp"
cp "$package" "$view/tmp/"
run() { chroot "$view" /usr/bin/env -i PATH=/usr/bin LANG=C.UTF-8 "$@"; }

echo 'Replacing the kernel...'
run pacman -Rdd --noconfirm --disable-sandbox linux-aarch64
run pacman -U --noconfirm --disable-sandbox "/tmp/${package##*/}"
run pacman -Dk
rm -rf "$root/boot/dtbs"

cp "$root/boot/Image-avf" "$out/Image"

echo 'Writing the disk...'
truncate -s "$size" "$work/root.img"
mkfs.ext4 -q -L root -d "$root" "$work/root.img"
mv "$work/root.img" "$out/root.img"

cat > "$out/vm_config.json" <<'JSON'
{
    "name": "archlinuxarm",
    "kernel": "/data/local/tmp/avf/Image",
    "params": "root=/dev/vda rw",
    "disks": [
        {
            "image": "/data/local/tmp/avf/root.img",
            "writable": true
        }
    ],
    "protected": false,
    "cpu_topology": "match_host",
    "platform_version": "~1.0",
    "memory_mib": 4096,
    "debuggable": true,
    "console_out": true,
    "console_input_device": "ttyS0",
    "network": true,
    "auto_memory_balloon": true
}
JSON
ls -lhs "$out"
