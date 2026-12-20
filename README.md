# linux-avf

An Arch Linux ARM kernel package for guests of the Android Virtualization Framework (AVF). It is
mainline Linux with Arch Linux ARM's configuration, minus the drivers for hardware such a guest can
never see, plus the few it needs that the stock kernel lacks.

## Building

```sh
git clone https://github.com/varappdev/linux-avf.git && cd linux-avf
./build.sh
```

This downloads Arch Linux ARM's generic root file system, checks its signature, builds the packages
inside a copy of it, and then makes a disk image from it and the new kernel. It needs no root. In `out/`:

| | |
| --- | --- |
| `linux-avf-*.pkg.tar.xz` | The kernel and its modules, for pacman. |
| `linux-avf-headers-*.pkg.tar.xz` | For building modules against it. |
| `root.img` | The disk: one ext4 file system without a partition table. 16 GB, but sparse. |
| `Image` | The kernel, to be given to the VM. The disk has no boot loader. |
| `vm_config.json` | An example for AVF's `vm run`, with both files in `/data/local/tmp/avf`. Add `--network-supported` for a network. |

`./build.sh package` and `./build.sh image` do one half each, and `./build.sh clean` removes the build
root. `JOBS` sets the number of compile jobs, and `SIZE` the size of the disk.

### Requirements

- Linux with unprivileged user namespaces, and a subordinate ID range for your user in `/etc/subuid`
  and `/etc/subgid`.
- bash, curl, GnuPG, GNU tar, util-linux, shadow's `newuidmap`, and e2fsprogs.
- On other machines than ARM ones, qemu-user with a binfmt handler that has the `F` flag. On Arch that
  is `qemu-user-static` and `qemu-user-static-binfmt`; on Debian, `qemu-user-static`.
- About 15 GB of free disk space. The compiler is emulated on other machines than ARM ones, so expect
  the build to take a long time there.

The root file system is kept in `cache/`, and is used again. Delete it to fetch a newer one, and run
`./build.sh clean` to start the build root afresh.

### The package alone, on Arch Linux ARM

```sh
gpg --import keys/pgp/*.asc   # once, to check the source's signature
makepkg -s
```

## Booting

Give virtmgr `/boot/Image-avf` as `kernel`. The drivers for virtio-blk, ext4 and the consoles are built
in, so a plain ext4 root needs no `initrd`, only `"params": "root=/dev/vda1 rw"` or similar. If
mkinitcpio is installed, `/boot/initramfs-linux-avf.img` is made as well.

## First login

Nothing but the kernel is changed in the image, so the logins are Arch Linux ARM's: `root` with password
`root`, and `alarm` with `alarm`, which also works over SSH. Change them. Before the first use of
pacman, run `pacman-key --init && pacman-key --populate archlinuxarm`.

## What is in it

| A guest can reach | Because |
| --- | --- |
| virtio devices, the GICv3, 8250 serial ports, PL030 clock, virtual cpufreq, stall detector, goldfish battery, pvpanic | crosvm emulates them |
| pKVM guest support, restricted DMA pool, Open DICE | protected VMs need them |
| FF-A and OP-TEE | a VM can be given access to secure services |
| the USB drivers of the stock kernel, and what sits behind USB: Wi-Fi, Bluetooth, SCSI disks, SD cards, cameras, TV tuners, serial input devices, network PHYs | virtmgr can attach any USB device |
| all file systems, networking, crypto, device mapper, USB gadgets over usbip, and other software | they need no hardware |
| all workarounds for CPU bugs | the guest runs on the phone's real cores |

Left out: every SoC platform, ACPI, and drivers for PCI cards and for I²C, SPI and other on-board
chips. virtmgr cannot pass PCI devices to a guest.

Two things are reachable in principle, and not included:

- **Platform devices passed through with VFIO.** Their drivers belong to the phone's SoC, and come
  from its vendor. Protected VMs also need Android's pKVM IOMMU driver for them, which is not upstream.
- **Chips wired to a USB-to-I²C or USB-to-SPI adapter.** The adapters work, and `i2c-dev` gives
  programs access to I²C chips, but there are no kernel drivers for the chips.

crosvm's Wayland, TPM, video and pvclock devices have no driver in mainline Linux.

## Updating

`config` is generated. `update-config.py` looks at which bus each module of the stock kernel binds to,
and drops those that nothing in a guest can reach. Its rules are at the top of the file.

```sh
export ARCH=arm64   # and CROSS_COMPILE, if this is not an ARM machine
./update-config.py linux-7.3.9 PKGBUILDs/core/linux-aarch64/config stock/usr/lib/modules/7.3.8-2-aarch64-ARCH
```

It reports reachable modules that got lost. The ones it lists now are libraries whose users are gone, or
need a device tree entry that no guest has.

For a new kernel version, set `pkgver`, `pkgrel` and the source's checksum in `PKGBUILD` as well.
