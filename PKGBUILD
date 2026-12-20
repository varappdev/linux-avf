# Kernel for Arch Linux ARM guests of the Android Virtualization Framework.
# Based on core/linux-aarch64 by Kevin Mihelich and graysky.

pkgbase=linux-avf
pkgname=("$pkgbase" "$pkgbase-headers")
pkgver=7.3.9
pkgrel=1
pkgdesc='Android Virtualization Framework guests'
arch=('aarch64')
url='https://www.kernel.org/'
license=('GPL-2.0-only')
makedepends=('bc' 'cpio' 'kmod' 'libelf' 'openssl' 'python' 'xz')
options=('!strip' '!debug')
_srcname=linux-$pkgver
source=("https://cdn.kernel.org/pub/linux/kernel/v${pkgver%%.*}.x/$_srcname.tar."{xz,sign}
        'config'
        'linux.preset')
sha256sums=('0b4e36affa68dcfe85fee4575e1760060fbf5d47b1794d63f9509c1a5dcc34ae'
            'SKIP'
            'SKIP'
            'SKIP')
validpgpkeys=('647F28654894E3BD457199BE38DBBDC86092693E')  # Greg Kroah-Hartman

export KBUILD_BUILD_HOST=archlinux
export KBUILD_BUILD_USER=$pkgbase
export KBUILD_BUILD_TIMESTAMP="$(date -Ru${SOURCE_DATE_EPOCH:+d @$SOURCE_DATE_EPOCH})"

prepare() {
  cd "$_srcname"
  echo "-$pkgrel" > localversion.10-pkgrel
  echo "${pkgbase#linux}" > localversion.20-pkgname
  cp ../config .config
  make olddefconfig
  diff -u ../config .config || :
  make -s kernelrelease > version
}

build() {
  cd "$_srcname"
  make Image modules
}

package_linux-avf() {
  pkgdesc="The Linux kernel and modules for $pkgdesc"
  depends=('coreutils' 'kmod')
  optdepends=('mkinitcpio: to build an initramfs, which the default configuration does not need'
              'linux-firmware: firmware for USB devices such as Wi-Fi adapters'
              'wireless-regdb: to set the correct wireless channels of your country')
  backup=("etc/mkinitcpio.d/$pkgbase.preset")
  provides=("linux=$pkgver" 'KSMBD-MODULE' 'WIREGUARD-MODULE')

  cd "$_srcname"
  local version=$(<version)
  local modules=$pkgdir/usr/lib/modules/$version

  # crosvm takes the uncompressed image.
  install -Dm644 arch/arm64/boot/Image "$pkgdir/boot/Image-avf"
  make INSTALL_MOD_PATH="$pkgdir/usr" INSTALL_MOD_STRIP=1 DEPMOD=/doesnt/exist modules_install
  rm -f "$modules/build"

  echo "$pkgbase" | install -Dm644 /dev/stdin "$modules/pkgbase"
  sed "s|%PKGBASE%|$pkgbase|g; s|%KERNVER%|$version|g" ../linux.preset |
    install -Dm644 /dev/stdin "$pkgdir/etc/mkinitcpio.d/$pkgbase.preset"
  # Makes mkinitcpio's own hook build the initramfs, if mkinitcpio is installed.
  echo "$version" | install -Dm644 /dev/stdin "$pkgdir/usr/lib/initcpio/$version"
}

package_linux-avf-headers() {
  pkgdesc="Headers and scripts for building modules for the $pkgbase kernel"
  provides=("linux-headers=$pkgver")

  cd "$_srcname"
  local build=$pkgdir/usr/lib/modules/$(<version)/build

  install -Dt "$build" -m644 .config Makefile Module.symvers System.map localversion.* version vmlinux
  install -Dt "$build/kernel" -m644 kernel/Makefile
  install -Dt "$build/arch/arm64" -m644 arch/arm64/Makefile
  install -Dt "$build/arch/arm64/kernel" -m644 arch/arm64/kernel/asm-offsets.s
  cp -t "$build" -a scripts include
  cp -t "$build/arch/arm64" -a arch/arm64/include
  install -d "$build/arch/arm"
  cp -t "$build/arch/arm" -a arch/arm/include
  install -Dt "$build/drivers/md" -m644 drivers/md/*.h
  install -Dt "$build/net/mac80211" -m644 net/mac80211/*.h
  find . -name 'Kconfig*' -exec install -Dm644 {} "$build/{}" \;
  if [[ -x tools/bpf/resolve_btfids/resolve_btfids ]]; then
    install -Dt "$build/tools/bpf/resolve_btfids" tools/bpf/resolve_btfids/resolve_btfids
  fi

  local arch
  for arch in "$build"/arch/*/; do
    [[ $arch == */arm64/ || $arch == */arm/ ]] || rm -r "$arch"
  done
  rm -rf "$build/Documentation"
  find -L "$build" -type l -delete
  find "$build" -type f -name '*.o' -delete

  local file
  while read -rd '' file; do
    case "$(file -Sib "$file")" in
      application/x-sharedlib\;*) strip -v $STRIP_SHARED "$file" ;;
      application/x-archive\;*) strip -v $STRIP_STATIC "$file" ;;
      application/x-executable\;*) strip -v $STRIP_BINARIES "$file" ;;
      application/x-pie-executable\;*) strip -v $STRIP_SHARED "$file" ;;
    esac
  done < <(find "$build" -type f -perm -u+x ! -name vmlinux -print0)
  strip -v $STRIP_STATIC "$build/vmlinux"

  install -d "$pkgdir/usr/src"
  ln -sr "$build" "$pkgdir/usr/src/$pkgbase"
}
