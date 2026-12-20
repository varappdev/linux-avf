#!/bin/bash
# Build the linux-avf packages and a disk image that runs them.
#
#   build.sh [all | package | image | clean]
#
# all      what follows, both of them (the default)
# package  the kernel and headers packages, in out/
# image    out/root.img, out/Image and out/vm_config.json, from the packages in out/
# clean    remove the build root. Downloads and out/ stay.
#
# Environment:
#   JOBS  parallel compile jobs, all CPUs by default
#   SIZE  of the disk image, 16G by default
#
# The package is built by makepkg in an Arch Linux ARM root of its own, in cache/buildroot. That needs
# no root: it uses a user namespace, and on other machines than ARM ones, qemu-user's binfmt handler.
set -euo pipefail
shopt -s extglob

self=$(realpath "${BASH_SOURCE[0]}")
top=${self%/*}
cache=$top/cache
out=$top/out

rootfs_name=ArchLinuxARM-aarch64-latest.tar.gz
rootfs_url=http://os.archlinuxarm.org/os/$rootfs_name
rootfs=$cache/$rootfs_name
rootfs_key=68B3537F39A313B3E574D06777193F152BDBE6A6 # Arch Linux ARM Build System

die() { printf 'build.sh: %s\n' "$*" >&2; exit 1; }
say() { printf '\n==> %s\n' "$*"; }
namespace() { unshare --map-auto --map-root-user --mount --pid --fork --kill-child "$@"; }

# Runs in the namespace, where this script's user is root.
inside() {
  local view=$1 jobs=$2
  local root=$cache/buildroot
  local ready=$cache/buildroot.ready

  run() { chroot "$view" /usr/bin/env -i PATH=/usr/bin LANG=C.UTF-8 "$@"; }
  build_user() { run runuser -u builder -- env HOME=/build "$@"; }

  if [[ ! -e $ready ]]; then
    say 'Unpacking Arch Linux ARM into the build root'
    rm -rf --one-file-system "$root"
    mkdir -p "$root"
    tar -xpf "$rootfs" -C "$root" --numeric-owner --xattrs --xattrs-include='*' --exclude='./dev/*' \
      --warning=no-unknown-keyword
  fi

  # Commands run in a second view of the root, so that nothing is mounted in the root itself.
  mount --bind "$root" "$view"
  mount -t proc proc "$view/proc"
  mount --rbind /dev "$view/dev"
  mount -t tmpfs tmpfs "$view/tmp"
  rm -f "$root/etc/resolv.conf"
  cp -L /etc/resolv.conf "$root/etc/resolv.conf"

  run true || die 'cannot run ARM programs here. Install qemu-user-static and its binfmt handler.'

  if [[ ! -e $ready ]]; then
    say 'Setting up pacman'
    # pacman cannot find mount points in a chroot.
    sed -i 's/^CheckSpace/#CheckSpace/' "$root/etc/pacman.conf"
    run pacman-key --init
    run pacman-key --populate archlinuxarm
    # The root has no use for a kernel or firmware, and they are large to upgrade.
    local unused
    mapfile -t unused < <(run pacman -Qq | grep -E '^(linux-aarch64|linux-firmware.*)$')
    if ((${#unused[@]})); then
      run pacman -Rdd --noconfirm --disable-sandbox "${unused[@]}"
    fi
    run useradd --create-home --home-dir /build builder
    touch "$ready"
  fi

  say 'Installing build tools'
  local makedepends
  mapfile -t makedepends < <(bash -c 'source "$1"; printf "%s\n" "${makedepends[@]}"' _ "$top/PKGBUILD")
  run pacman -Syu --needed --noconfirm --disable-sandbox base-devel "${makedepends[@]}"

  say "Building the packages with $jobs jobs"
  mkdir -p "$root/etc/makepkg.conf.d"
  echo "MAKEFLAGS=-j$jobs" > "$root/etc/makepkg.conf.d/jobs.conf"
  rm -rf "$root/build/pkg" "$root/build/out"
  mkdir -p "$root/build/pkg" "$root/build/out" "$root/build/sources"
  cp -R "$top/PKGBUILD" "$top/config" "$top/linux.preset" "$top/keys" "$root/build/pkg/"
  run chown -R builder:builder /build
  build_user sh -c 'gpg --quiet --import /build/pkg/keys/pgp/*.asc'
  build_user env PKGDEST=/build/out SRCDEST=/build/sources \
    sh -c 'cd /build/pkg && makepkg --force --clean --cleanbuild --noconfirm'

  mkdir -p "$out"
  rm -f "$out"/linux-avf-*.pkg.tar.*
  # Plain cp, so that the copies belong to the user rather than to the namespace's builder.
  cp "$root"/build/out/*.pkg.tar.* "$out/"
}

need() {
  local program
  for program; do
    command -v "$program" >/dev/null || die "$program is not installed"
  done
}

fetch_rootfs() {
  need curl gpg
  mkdir -p "$cache"
  if [[ ! -e $rootfs || ! -e $rootfs.sig ]]; then
    say 'Downloading Arch Linux ARM'
    curl -fL -o "$rootfs.part" "$rootfs_url"
    curl -fL -o "$rootfs.sig" "$rootfs_url.sig"
    mv "$rootfs.part" "$rootfs"
  fi

  say 'Checking its signature'
  local home status
  home=$(mktemp -d)
  GNUPGHOME=$home gpg --batch --quiet --import "$top/keys/archlinuxarm.asc"
  status=$(GNUPGHOME=$home gpg --batch --status-fd 1 --verify "$rootfs.sig" "$rootfs") || status=
  GNUPGHOME=$home gpgconf --kill all
  rm -rf "$home"
  [[ $status == *"VALIDSIG $rootfs_key "* ]] ||
    die "bad signature on $rootfs. Delete it and $rootfs.sig to download them again."
}

build_package() {
  local view status=0
  view=$(mktemp -d "$cache/view.XXXXXX")
  namespace bash "$self" --inside "$view" "${JOBS:-$(nproc)}" || status=$?
  rmdir "$view" # The mounts went with the namespace.
  ((status == 0)) || exit "$status"
}

build_image() {
  local packages
  shopt -s nullglob
  packages=("$out"/linux-avf-[0-9]*.pkg.tar.!(*.sig))
  ((${#packages[@]} == 1)) || die "expected one linux-avf package in $out, found ${#packages[@]}"
  say 'Making the disk image'
  "$top/build-image.sh" "$rootfs" "${packages[0]}" "$out" "${SIZE:-16G}"
}

if [[ ${1-} == --inside ]]; then
  inside "$2" "$3"
  exit
fi

[[ $# -le 1 ]] || die 'too many arguments'
target=${1:-all}
case $target in
  all | package | image)
    ((EUID != 0)) || die 'run it as an ordinary user'
    need unshare newuidmap newgidmap tar
    [[ $target == package ]] || need mkfs.ext4
    fetch_rootfs
    [[ $target == image ]] || build_package
    [[ $target == package ]] || build_image
    say "Done. Results are in $out"
    ;;
  clean)
    if [[ -d $cache/buildroot ]]; then
      # Its files belong to the namespace's users.
      namespace rm -rf --one-file-system "$cache/buildroot"
    fi
    rm -f "$cache/buildroot.ready"
    ;;
  -h | --help)
    sed -n '2,/^set/{/^#/s/^# \?//p}' "$self"
    ;;
  *) die "unknown target: $target (see --help)" ;;
esac
