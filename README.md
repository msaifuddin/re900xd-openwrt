# OpenWrt for the TP-Link RE900XD V1

OpenWrt for the TP-Link RE900XD V1 (AX6000 Wi-Fi 6 range extender), installed
through the extender's own TP-Link web page. No serial cable, no opening the
case, no TFTP. New OpenWrt releases are built automatically and published on
the [Releases](https://github.com/msaifuddin/re900xd-openwrt/releases) page.

This repository is also a research record. It documents how the stock firmware
was taken apart (boot chain, A/B firmware slots, upgrade-file format, settings
backup encryption) and how the install method was designed and tested, so that
others can learn from it and apply it to related devices.

> **Unofficial.** Not affiliated with TP-Link or the OpenWrt project. Installing
> third-party firmware can make a device unusable and may void its warranty.
> The method relies on undocumented behaviour of TP-Link's firmware.

## Why this exists

The RE900XD is a fast MediaTek Filogic (MT7986) device with three Ethernet
ports, but its stock firmware has no VLAN support. Its sibling, the RE6000XD,
has been supported by OpenWrt since 2024, but installing it needs a serial
(UART) connection to the circuit board. At the time of writing, OpenWrt has no
RE900XD build, and we found no published way to install OpenWrt on either model
from the stock web page.

This project adds an RE900XD build and a ready-to-upload image that the stock
**Firmware Upgrade** page accepts. OpenWrt ends up in one firmware slot, and the
original TP-Link firmware stays untouched in the other, so you can switch back.

## OpenWrt vs the stock TP-Link firmware

| | Stock TP-Link firmware | This OpenWrt build |
|---|---|---|
| Software base | OpenWrt 12.09 (2012) heavily modified by TP-Link, Linux 5.4 | Current OpenWrt release (25.12: Linux 6.12) |
| Wi-Fi driver | Closed-source MediaTek `mt_wifi` | Open-source `mt76` |
| VLANs | None | 802.1Q tagging on all Ethernet ports |
| Wi-Fi networks | One main + one guest per band | Up to 16 per radio, each with its own name, security and VLAN |
| Guest network | Client isolation on your main network | A truly separate network on its own VLAN, so your router or firewall handles it |
| Wi-Fi security (access-point mode) | WPA/WPA2 only, no WPA3 option | WPA2, WPA3, WPA2/WPA3 mixed, 802.11r fast roaming |
| Management | Web page and TP-Link app | Web interface (LuCI), SSH, plain-text configuration files |
| Extra software | None | OpenWrt packages installable from the web interface |
| Monitoring | Basic status page | Per-client signal and speed, system log, live traffic graphs |
| Vendor cloud | TP-Link cloud and remote-upgrade services built in | None |
| Updates | When TP-Link releases them | New OpenWrt releases are built automatically and published here |

What you give up compared with stock: TP-Link OneMesh/EasyMesh pairing with
TP-Link routers, setup through the TP-Link Tether app, and the one-click
wireless "extender" mode. OpenWrt can repeat wirelessly, but this guide sets
the RE900XD up as a wired access point.

## Compatibility

| Device / firmware | Status |
|---|---|
| RE900XD **V1**, stock `1.0.11 Build 20241230 rel.78718` | **Tested** on an AU unit |
| RE900XD V1 from other regions (US, EU, JP) on `1.0.11` | Expected to work: the image lists all four regions |
| RE900XD V1 on stock `1.0.12` or newer | Untested. TP-Link may have changed the upgrade checks |
| RE6000XD V1 | **Do not use this image.** Same hardware, but a different model ID |
| Any other model | Will not work |

### Hardware support

| Part | Status |
|---|---|
| Install from the stock web page, and going back to stock | Working |
| 2.4 GHz and 5 GHz Wi-Fi (4x4 Wi-Fi 6), per-unit calibration | Working |
| Ethernet: 1x 2.5 GbE and 2x 1 GbE | Working (2.5 GbE port links at 2.5 Gbps) |
| VLAN-aware bridge | Working |
| Web interface (LuCI) | Built in |
| LEDs, Reset and WPS buttons | Supported (from the RE6000XD port) |
| Upgrading OpenWrt in place (sysupgrade), settings kept | Working |

## Install (short version)

The full beginner guide, with every step and what to expect, is in
**[INSTALL.md](INSTALL.md)**. Read it first.

1. Download `openwrt-<version>-tplink_re900xd-luci-web-install.bin` from the
   latest [release](https://github.com/msaifuddin/re900xd-openwrt/releases/latest)
   and check its SHA-256.
2. In the extender's TP-Link page, open **Settings > System Tools > Firmware
   Upgrade**, choose the file, and click **Upgrade**.
3. Connect a computer to the extender with a network cable and open
   `http://192.168.1.1`. Log in as `root` with no password, then set one.
4. Configure it as an access point (LAN address, DHCP off, Wi-Fi). INSTALL.md
   has the exact settings.

## Going back to stock firmware

The original TP-Link firmware is kept in the second slot. Switching back takes
two commands over SSH; see [INSTALL.md](INSTALL.md#going-back-to-tp-link-firmware).

## How it works

The stock upgrade page accepts files in a TP-Link container: a salted MD5
checksum, a model and version table, then a UBI flash image. Inside is the
TP-Link file layout:

- volume 0: TP-Link's second-stage bootloader, copied byte-for-byte from the
  official firmware;
- volume 1: the OpenWrt kernel;
- volume 2: the OpenWrt root filesystem;
- volume 3: an empty volume for settings.

The stock updater writes the file to the inactive A/B slot and switches the boot
selector (`tp_boot_idx`) to it, exactly as it would for a TP-Link update.

The full analysis is in [docs/research.md](docs/research.md):

- the boot chain;
- what does and doesn't get checked;
- why the first image design was rejected;
- the rollback trial used to test it safely;
- the hardware results.

## Repository layout

| Path | Contents |
|---|---|
| [INSTALL.md](INSTALL.md) | Beginner install and setup guide |
| [docs/research.md](docs/research.md) | Technical research write-up |
| [docs/building.md](docs/building.md) | How to rebuild the firmware and the upload image |
| [docs/releasing.md](docs/releasing.md) | How new OpenWrt versions are built, tested and published |
| [docs/backup-format.md](docs/backup-format.md) | Stock `config.bin` settings-backup format and its security weakness |
| [docs/vendor-comparison.md](docs/vendor-comparison.md) | RE900XD vs RE6000XD firmware comparison |
| [patches/](patches/) | The OpenWrt source change that adds the `tplink_re900xd` profile |
| [.github/workflows/build.yml](.github/workflows/build.yml) | Automated build of new OpenWrt releases |
| [config/re900xd.diffconfig](config/re900xd.diffconfig) | OpenWrt build configuration (LuCI included) |
| [scripts/](scripts/) | Image builders and analysis tools (Python 3, no dependencies) |
| [reference/](reference/) | Unmodified upstream OpenWrt files used for comparison |
| [tools/](tools/) | Two small adapters needed to build OpenWrt on macOS |

## Credits

- **[OpenWrt](https://openwrt.org/)**: the operating system, kernel, build
  system and host tools (GPL-2.0 and others).
- **Dirk Buchwalder**: the OpenWrt
  [RE6000XD port](https://github.com/openwrt/openwrt/commit/9e49593ff7f9860fc7901c17977ce2ec976adb4c)
  ([PR #15517](https://github.com/openwrt/openwrt/pull/15517)). The RE900XD
  profile reuses its device tree, LED, network, MAC-address and
  Wi-Fi-calibration support. That port credits **csharper2005** for the
  groundwork on the closely related Mercusys MR90X V1.
- **OpenWrt firmware-utils
  ([`tplink-safeloader`](https://git.openwrt.org/?p=project/firmware-utils.git))**:
  the TP-Link salted-MD5 scheme and salt value. The RE900XD uses a different,
  compact metadata table, which was worked out from the official firmware file.
- **OpenWrt support for the TP-Link
  [Archer AX80 v1](https://github.com/openwrt/openwrt/commit/8b24289a5267e486abd9ccbf4b4ad82f14d545ae)
  and the [Archer AX55 v1 wiki page](https://openwrt.org/toh/tp-link/archer_ax55_v1)**:
  earlier public notes on `seconduboot` and `tp_boot_idx` A/B slots on TP-Link
  MediaTek devices. The RE900XD boot logic was confirmed independently by
  disassembly.
- **Prior config-backup research**: the AES key used for `config.bin` was
  already published for the TP-Link
  [RE200](https://www.lisenet.com/2023/gaining-ssh-access-to-tp-link-re200-wi-fi-range-extender/)
  and the [Archer AX10](https://github.com/manalejandro/archer-ax10-root-exploit).
  This project confirms that the RE900XD firmware still uses it.
- **TP-Link**: the second-stage bootloader included in the image is TP-Link's
  binary, taken unmodified from the official RE900XD firmware.

## License

The scripts and documentation in this repository are under the license in
[LICENSE](LICENSE). Files in `patches/` and `reference/` are, or are
derived from, OpenWrt sources and stay under OpenWrt's licenses (mainly
GPL-2.0). The firmware image contains OpenWrt (GPL-2.0 and others) and
TP-Link's bootloader binary.
