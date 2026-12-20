#!/usr/bin/env python3
"""Derive `config` from Arch Linux ARM's kernel, keeping only what an AVF guest can reach.

    update-config.py SOURCE STOCK_CONFIG STOCK_MODULES

SOURCE         an unpacked kernel tree, used for its Makefiles and Kconfig
STOCK_CONFIG   `config` of core/linux-aarch64 in Arch Linux ARM's PKGBUILDs
STOCK_MODULES  usr/lib/modules/VERSION from the matching linux-aarch64 package

A stock module stays if it
  * is not a driver (file systems, networking, crypto, ...),
  * is a driver for something made in software (dm, tun, loop, ...),
  * binds to a bus in BUSES, or
  * is needed by one that stays.
Everything else becomes `n`, unless Kconfig selects it for something that stays. ENABLE then adds what
the guest needs and the stock kernel lacks. Set ARCH, LLVM or CROSS_COMPILE as for `make`.
"""
import os
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

# Buses a guest can have. crosvm gives it virtio and an xHCI controller, and the user can plug anything
# into the latter, which brings along the buses that exist behind USB adapters: SCSI, SD cards (SDIO),
# network PHYs (MDIO) and serial input devices (serio). `usbfunc` runs on usbip's virtual controller.
BUSES = {"usb", "hid", "virtio", "sdio", "mdio", "scsi", "serio", "usbfunc", "nd", "input", "ledtrig"}

HARDWARE_BUSES = BUSES | set(
    "acpi amba auxiliary bcma coreboot dmi fsl-mc hdaudio i2c i3c isa mhi of pci platform pnp rpmsg sdw slim spi "
    "ssb vchiq vfio_pci vfio-reset".split()
)

# Drivers without a bus, that do not need hardware or are a layer above something reachable.
SOFTWARE = re.compile(
    r"""drivers/(?:
      block|md|target|nvme/(?:host/nvme-(?:core|fabrics|tcp|rdma|fc)|target|common)|vhost|vdpa|usb|hid|w1|connector
    | nvdimm|mmc/core|memstick/core|pps|bluetooth|accessibility|leds/(?:trigger|uleds)|auxdisplay/charlcd
    | vfio/(?:vfio|pci/vfio-pci|vfio_iommu)|uio/uio(?:_pci_generic)?$|tty/n_|watchdog/softdog|video/fbdev/vfb
    | i2c/i2c-(?:dev|stub|smbus)|spi/spidev|iio/(?:trigger|common/hid)|hwmon/drivetemp|nfc/nfcsim
    | net/(?:[^/]+$|ppp|slip|team|bonding|wireguard|ipvlan|vxlan|ovpn|netdevsim|usb|phy|hamradio|wwan/wwan$
      |can/(?:dev|usb|vcan|vxcan|slcan)|wireless/virtual|ieee802154/fakelb|ethernet/qualcomm/rmnet)
    | infiniband/(?:core|sw|ulp)|media/(?:rc|v4l2-core|common|usb|mc|dvb-core|test-drivers|cec/(?:core|usb))
    | input/(?:[^/]+$|misc/uinput|joystick/[^/]+$)|char/(?:hw_random/(?:rng-core|virtio)|ppdev)
    | scsi/(?:device_handler|scsi_|sg$|sr_mod|sd_mod|st$|iscsi_tcp|fcoe)
    | mtd/(?:mtd|ubi|chips|maps/(?:physmap|map_funcs)|nand/raw/nandsim|parsers|tests)
    | staging/media/usb
    )|sound/(?:core|usb|drivers|soundcore|ac97_bus)""",
    re.VERBOSE,
)

# Platform drivers whose device is created by a USB or HID driver.
CHILDREN = re.compile(r"viperboard|dln2|hid-sensor|ljca")

# Unreachable hardware that the rules above miss: built in without IDs, or sharing an option with a library.
DISABLE = """
ACPI PCCARD EISA RAPIDIO SPMI SLIMBUS SOUNDWIRE HSI NTB FSL_MC_BUS MHI_BUS SURFACE_PLATFORMS XEN HYPERV
IPMI_HANDLER EDAC FPGA TYPEC EXTCON_GPIO MAILBOX I2C_DESIGNWARE_CORE MFD_MAX77620 TIFM_CORE
SATA_AHCI SATA_AHCI_PLATFORM AHCI_DWC SATA_ACARD_AHCI SCSI_UFSHCD BE2ISCSI SCSI_BNX2_ISCSI SCSI_QLA_ISCSI
MMC_SDHCI MMC_DW MMC_SPI MMC_TIFM_SD
USB_EHCI_HCD_PLATFORM USB_OHCI_HCD USB_UHCI_HCD USB_DWC2 USB_DWC3 USB_MUSB_HDRC USB_CHIPIDEA USB_ISP1760
MTD_SPI_NOR MTD_RAW_NAND IIO_BUFFER_DMA MPU3050_I2C SND_SOC SND_PCI SND_HDA DRM_ACCEL
SERIAL_8250_PCI SERIAL_8250_EXAR SERIAL_8250_DW SERIAL_8250_RSA SERIAL_8250_PNP
IMX_SCMI_BBM_EXT IMX_SCMI_CPU_EXT IMX_SCMI_LMM_EXT IMX_SCMI_MISC_EXT QCOM_PAS
""".split()

# What crosvm and virtmgr give a guest, and what the guest needs to boot without an initramfs.
ENABLE = {
    "y": """
    VIRT_DRIVERS VIRTIO_MENU VIRTIO_PCI VIRTIO_MMIO VIRTIO_BLK VIRTIO_NET VIRTIO_CONSOLE VIRTIO_BALLOON
    VIRTIO_FS FUSE_DAX HW_RANDOM_VIRTIO VSOCKETS VIRTIO_VSOCKETS VIRTIO_IOMMU
    PCI_HOST_GENERIC SERIAL_OF_PLATFORM RTC_DRV_PL030 RTC_DRV_PL031 HW_RANDOM_ARM_SMCCC_TRNG
    ARM_PKVM_GUEST DMA_RESTRICTED_POOL PARAVIRT_TIME_ACCOUNTING PTP_1588_CLOCK_KVM
    EXT4_FS EROFS_FS PVPANIC MEMORY_HOTPLUG MEMORY_HOTREMOVE ZONE_DEVICE FS_DAX PM_DEVFREQ ARM_SCMI_PROTOCOL SYSFB_SIMPLEFB
    """,
    "m": """
    VIRTIO_INPUT VIRTIO_PMEM VIRTIO_RTC SND_VIRTIO DRM_VIRTIO_GPU DRM_SIMPLEDRM SCSI_VIRTIO
    NET_9P_VIRTIO BT_VIRTIO GPIO_VIRTIO I2C_VIRTIO CPUFREQ_VIRT VCPU_STALL_DETECTOR OPEN_DICE
    BATTERY_GOLDFISH VFIO_PCI PVPANIC_PCI PVPANIC_MMIO FW_CFG_SYSFS PSTORE_RAM MTD_PHYSMAP
    ARM_FFA_TRANSPORT TEE OPTEE USB_XHCI_HCD USB_XHCI_PLATFORM
    USB_EHCI_HCD
    """,  # EHCI only because some USB display adapters' options depend on it
}
ENABLE = {symbol: value for value, symbols in ENABLE.items() for symbol in symbols.split()}


def read_config(path):
    config = {}
    for line in Path(path).read_text().splitlines():
        if match := re.match(r"CONFIG_(\w+)=(.*)", line):
            config[match[1]] = match[2]
    return config


def read_modules(root):
    """{path without kernel/ and .ko: (buses it binds to, dependencies)}"""
    modules, current = {}, None
    files = sorted(str(path) for path in root.rglob("*.ko*"))
    for start in range(0, len(files), 200):
        output = subprocess.run(["modinfo", "-0", *files[start : start + 200]], stdout=subprocess.PIPE, check=True)
        for field in output.stdout.decode(errors="replace").split("\0"):
            if field.strip().startswith("filename:"):
                path = field.split("/kernel/", 1)[1].split(".ko")[0]
                current = modules[path] = (set(), set())
            elif field.startswith("alias="):
                current[0].update(bus_of(field[6:]))
            elif field.startswith("depends=") and field[8:]:
                current[1].update(field[8:].split(","))
    for line in (root / "modules.builtin").read_text().split():
        modules[line.removeprefix("kernel/").removesuffix(".ko")] = ({"built-in"}, set())
    names = {Path(path).name.replace("-", "_"): path for path in modules}
    for field in (root / "modules.builtin.modinfo").read_bytes().decode(errors="replace").split("\0"):
        match = re.match(r"([^.=]+)\.alias=(.*)", field)
        if match and match[1].replace("-", "_") in names:
            modules[names[match[1].replace("-", "_")]][0].update(bus_of(match[2]))
    return modules


def bus_of(alias):
    bus, colon, _ = alias.partition(":")
    return {bus.rstrip("*")} if colon and bus.rstrip("*") in HARDWARE_BUSES else set()


def reachable(modules):
    """The modules to keep, first without and then with their dependencies"""
    names = {Path(path).name.replace("-", "_"): path for path in modules}
    queue = []
    for path, (buses, _) in modules.items():
        if (
            not path.startswith(("drivers/", "sound/"))
            or buses & BUSES
            or CHILDREN.search(path)
            or (not buses and SOFTWARE.match(path))
            or buses == {"built-in"}  # may be the core of a subsystem. The platforms take the others along.
        ):
            queue.append(path)
    direct, found = set(queue), set(queue)
    while queue:
        for name in modules[queue.pop()][1]:
            path = names.get(name.replace("-", "_"))
            if path and path not in found:
                found.add(path)
                queue.append(path)
    return direct, found


def module_symbols(source):
    """{directory/object: Kconfig symbols that build it}"""
    symbols = defaultdict(set)
    for makefile in [*source.rglob("Makefile"), *source.rglob("Kbuild")]:
        text = makefile.read_text(errors="replace").replace("\\\n", " ")
        for match in re.finditer(r"^\s*obj-\$\(CONFIG_(\w+)\)\s*[:+]?=([^#\n]*)", text, re.MULTILINE):
            for item in match[2].split():
                if item.endswith(".o"):
                    path = os.path.normpath(makefile.parent.relative_to(source) / item[:-2])
                    symbols[path.replace("-", "_")].add(match[1])
    return symbols


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    source, stock, root = (Path(argument).resolve() for argument in sys.argv[1:])
    modules, symbols, config = read_modules(root), module_symbols(source), read_config(stock)
    direct, keep = reachable(modules)

    kept, dropped = set(), set()
    for path in modules:
        (kept if path in keep else dropped).update(symbols.get(path.replace("-", "_"), ()))
    platforms = re.findall(r"^\s*(?:menu)?config (ARCH_\w+)", (source / "arch/arm64/Kconfig.platforms").read_text(), re.M)
    vendors = {symbol for symbol in config if symbol.startswith("NET_VENDOR_")} - {"NET_VENDOR_QUALCOMM"}  # rmnet
    for symbol in (dropped - kept) | vendors | set(platforms) | set(DISABLE):
        config[symbol] = "n"
    config.update(ENABLE)
    config["CMDLINE"] = '""'  # the stock one names a serial port that crosvm does not have

    target = source / ".config"
    target.write_text("".join(f"CONFIG_{symbol}={value}\n" for symbol, value in config.items()))
    subprocess.run(["make", "-s", "olddefconfig"], cwd=source, check=True)
    result = read_config(target)
    (Path(__file__).resolve().parent / "config").write_text(target.read_text())

    for symbol in sorted(ENABLE):
        if symbol not in result:
            print(f"not enabled: {symbol}")
    for path in sorted(direct):
        wanted = symbols.get(path.replace("-", "_"), set())
        if modules[path][0] != {"built-in"} and wanted and not wanted & result.keys():
            print(f"lost, though reachable: {path} ({', '.join(sorted(wanted))})")
    print(f"{len(keep)} of {len(modules)} stock modules are reachable")


if __name__ == "__main__":
    main()
