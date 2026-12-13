# RE900XD V1: research and analysis

This document records how OpenWrt was brought to the TP-Link RE900XD V1 and
installed through the stock web page. It covers what was found, how each
finding was established, which ideas failed, and what is still unknown. Every
claim is tagged with how it was established:

- **[firmware]**: read from the official firmware file (extraction,
  disassembly, string and structure analysis);
- **[upstream]**: from OpenWrt sources or documentation;
- **[hardware]**: observed on a real RE900XD V1 (one AU unit, stock
  `1.0.11 Build 20241230 rel.78718`);
- **[inference]**: reasoned from the above, not directly observed.

Contents:

1. [Hardware identity: RE900XD vs RE6000XD](#1-hardware-identity-re900xd-vs-re6000xd)
2. [Flash layout](#2-flash-layout)
3. [Boot chain and A/B slots](#3-boot-chain-and-ab-slots)
4. [The stock upgrade file format](#4-the-stock-upgrade-file-format)
5. [What the stock updater checks](#5-what-the-stock-updater-checks)
6. [Designing an image the stock updater will boot](#6-designing-an-image-the-stock-updater-will-boot)
7. [The rollback trial](#7-the-rollback-trial)
8. [Hardware results](#8-hardware-results)
9. [OpenWrt profile changes](#9-openwrt-profile-changes)
10. [Settings backup encryption](#10-settings-backup-encryption)
11. [Practical lessons](#11-practical-lessons)
12. [Open questions](#12-open-questions)
13. [Applying this to other TP-Link devices](#13-applying-this-to-other-tp-link-devices)

## 1. Hardware identity: RE900XD vs RE6000XD

OpenWrt supports the RE6000XD V1
([commit 9e49593](https://github.com/openwrt/openwrt/commit/9e49593ff7f9860fc7901c17977ce2ec976adb4c)),
but not the RE900XD. The port's author noted that the RE900XD looks like the
same device but did not test it. **[upstream]**

The evidence that they are the same hardware:

- TP-Link groups both names under one V1 user guide and the same regulatory
  declarations, and publishes the same specifications for them. **[vendor
  documentation]**
- The two official firmware files (`rel.78718` for RE900XD and `rel.78713` for
  RE6000XD) contain byte-identical device trees and identical partition
  layouts. See [vendor-comparison.md](vendor-comparison.md). **[firmware]**
- Their second-stage bootloader (`uboot` volume) and `kernel` volumes are
  byte-identical. Only the root filesystems differ, which carry the model
  identity. **[firmware]**
- On hardware, OpenWrt reports 495,096 kB of usable memory with the 512 MiB
  device tree. Both radios are detected, and the per-unit calibration loads.
  **[hardware]**

Both vendor device trees declare only 256 MiB of memory, yet OpenWrt runs the
RE6000XD with 512 MiB. The vendor value is a static placeholder, likely
corrected by the bootloader at runtime. It is not a measurement of the fitted
RAM. **[firmware]**, **[inference]**

The SoC is a MediaTek MT7986B (Filogic 830), with 128 MiB SPI-NAND, an MT7531
switch and a 2.5 GbE PHY. The radios are 4x4 MT7975 on 2.4 and 5 GHz.
**[upstream]**

### Stock software

These details come from the stock root filesystem (`rel.78718`). **[firmware]**

- **Base:** TP-Link's userspace is built on **OpenWrt 12.09 "Attitude
  Adjustment" (2012)**, according to its `/etc/openwrt_release`, with a Linux
  5.4.124 kernel.
- **Wi-Fi driver:** MediaTek's closed-source `mt_wifi` driver.
- **Cloud tools:** the TP-Link cloud and remote-upgrade tools are included
  (`cloud_*`, `api_client`, `dut_auto_upgrade`).
- **No VLANs:** none of the 28 web pages has a VLAN setting.
- **No WPA3 in AP mode:** a unit's settings store Wi-Fi security as
  `psk_wpaVersion` 1, 2 or 3 (WPA, WPA2, WPA/WPA2), and a real backup contains
  no WPA3 or SAE field. The firmware does include WPA3 code (`psk_sae`,
  `sae_only`), but it is attached to a settings page that uses a different
  settings format, apparently shared with other TP-Link products. Extender-mode
  pages also mention `wpa3`. That mode was not examined on hardware.

## 2. Flash layout

From the vendor device tree, identical to upstream RE6000XD **[firmware]**,
**[upstream]**:

| Partition | Offset | Size | Contents |
|---|---:|---:|---|
| `boot` | `0x0` | 2 MiB | Main bootloader (never included in vendor updates) |
| `u-boot-env` | `0x200000` | 1 MiB | Bootloader environment (`tp_boot_idx`) |
| `ubi0` | `0x300000` | 50 MiB | Firmware slot A |
| `ubi1` | `0x3500000` | 50 MiB | Firmware slot B |
| `userconfig` | `0x6700000` | 8 MiB | Stock settings |
| `tp_data` | `0x6f00000` | 4 MiB | Per-unit data: MAC address, Wi-Fi calibration (`MT7986_EEPROM.bin`) |

Each firmware slot is a UBI device holding these volumes **[firmware]**:

| ID | Name | Type | Stock size | SHA-256 (stock 78718) |
|---:|---|---|---:|---|
| 0 | `uboot` | static | 746,896 | `92754b92…` |
| 1 | `kernel` | static | 3,356,064 | `9727f7be…` |
| 2 | `rootfs` | static | 9,990,144 | `001768fa…` |

The UBI geometry is 128 KiB eraseblocks, 2 KiB pages, a VID header at 2048 and
data at 4096. [`scripts/extract_ubi.py`](../scripts/extract_ubi.py) rebuilds
these volumes from the vendor ZIP.

## 3. Boot chain and A/B slots

```text
main bootloader (boot partition, not auditable)
  ├─ selects slot, loads "uboot" volume (seconduboot)
  └─ loads "kernel" volume to 0x46000000
seconduboot (volume 0 of the slot)
  ├─ reads tp_boot_idx: exactly "1" → ubi1, anything else → ubi0
  ├─ rewrites ubi.mtd= in bootargs
  └─ bootm 0x46000000
Linux → mounts rootfs from the slot named in ubi.mtd=
```

How this was established:

- **`seconduboot` was disassembled** (AArch64). It is extracted from volume 0.
  Its boot routine reads `tp_boot_idx`, rewrites `ubi.mtd=`, prints
  `second uboot to boot kernel @%lx` and calls `bootm` on `0x46000000`. It never
  reads the kernel volume from flash. If `bootm` fails, it returns the error;
  there is no alternate-slot branch. `CONFIG_SYS_BOOTM_LEN` is 128 MiB.
  **[firmware]**
- A full string scan found no `bootcount`, `bootlimit`, rollback or fallback
  logic, and no button-driven recovery. The MediaTek boot menu and TFTP are
  serial-console features. **[firmware]**
- The **main bootloader** must therefore load both `seconduboot` and the kernel
  volume. It lives in the `boot` partition, which TP-Link updates do not
  include, so its limits (for example, the largest kernel volume it can read)
  could not be checked. **[inference]**
- The stock updater (`nvrammanager`) checks `/proc/cmdline` for `mtd=ubi1`. When
  running from `ubi0`, it writes the new image to `ubi1` with `ubiformat` and
  sets `tp_boot_idx=1`. When running from `ubi1`, it writes `ubi0` and deletes
  `tp_boot_idx`. It never touches the running slot. The environment
  configuration is `/dev/mtd1 0x0 0x20000 0x20000`. **[firmware]**, confirmed
  **[hardware]**.
- Nothing in stock userspace marks a new image as good or clears a boot
  counter. There is no automatic rollback protocol. **[firmware]**

Earlier OpenWrt work on TP-Link MediaTek devices already documented
`seconduboot` and `tp_boot_idx`:

- [Archer AX80 v1 commit](https://github.com/openwrt/openwrt/commit/8b24289a5267e486abd9ccbf4b4ad82f14d545ae)
- [Archer AX55 v1 wiki page](https://openwrt.org/toh/tp-link/archer_ax55_v1)

The RE900XD behaviour above was confirmed independently from its own firmware.

**Consequence:** a firmware upload never overwrites the working system. As long
as the next boot can be pointed back at the old slot, the old firmware comes
back. The risk is a new slot that fails before anything can repoint the
selector.

## 4. The stock upgrade file format

The official update file (`re900xdv1-up-us-1.0.11_Build_20241230_rel.78718_nosign.bin`)
has this layout. **[firmware]**

| Offset | Size | Contents |
|---|---:|---|
| `0x0000` | 4 | Total file size, big-endian |
| `0x0004` | 16 | Salted MD5 |
| `0x0014` | `0x1000` | `0xff` padding |
| `0x1014` | variable | Metadata table |
| `0x11be` | rest | Raw UBI image (the slot contents) |

**Checksum.** The updater temporarily puts this salt in bytes `0x04–0x13`:

```text
7a2b15ed9b98596de504ab44ac2a9f4e
```

It then computes MD5 from `0x04` to the end of the file. That is equivalent to
`MD5(salt + file[0x14:])`. The same salt is used by OpenWrt's `tplink-safeloader`
for other TP-Link devices. **[upstream]** Recomputing it gives the exact stock
digest `71e03f04…`. **[firmware]**

**Metadata table.** It is a compact variant not handled by `tplink-safeloader`.
Each entry has a 32-byte NUL-padded name and three big-endian 32-bit values:
data offset, next-entry offset (0 for the last), and data size. Offsets are
relative to `0x1014`. There are two entries **[firmware]**:

- `support-list`: four lines, `{product_name:RE900XD,product_ver:1.0.0,special_id:XXXXXXXX}`,
  with the special IDs `55530000` (US), `45550000` (EU), `4A500000` (JP) and
  `41550000` (AU);
- `soft-version`: the firmware version string.

[`scripts/tplink_re900xd_factory.py`](../scripts/tplink_re900xd_factory.py)
builds and inspects this container. Given the official file's UBI payload, it
reproduces the official file byte-for-byte (SHA-256 `eb94e396…`). That check
serves as the format's regression test. **[firmware]**

## 5. What the stock updater checks

The stock web UI saves the upload as `/tmp/firmware.bin` and runs
`nvrammanager -c` to check it, then `nvrammanager -u` to write it. Reverse
engineering `nvrammanager` (AArch64) gave these checks, in order **[firmware]**:

1. The declared size matches the uploaded size, within limits.
2. The salted MD5 matches.
3. The support list contains this unit's product and special ID.
4. The new **major.minor** version is not lower than the running one. The patch
   level is not compared.
5. The UBI payload is written to the inactive slot, and the selector switches.

The local upload path has **no signature check**. An RSA verification path
exists in the firmware, but it belongs to other update types (cloud delivery).
So a custom image only has to carry the stock metadata. It does not need a
forged version such as `9.9.9`. **[firmware]** The stock page accepting a
custom image was confirmed on hardware. **[hardware]**

## 6. Designing an image the stock updater will boot

### Attempt 1: ordinary OpenWrt UBI (rejected before upload)

A first `factory-webflash.bin` wrapped OpenWrt's normal UBI layout (`kernel`
as volume 0, `rootfs` as 1, `rootfs_data` as 2) in the container. Analysis of
the boot chain showed that the main bootloader expects `seconduboot` in volume
0. That image would most likely not have booted, and the unit has no recovery
path short of serial access. It was retired without being uploaded.
**[firmware]**, **[inference]**

### Attempt 2: hybrid layout (used)

Keep TP-Link's slot layout and replace only what Linux uses:

| ID | Name | Type | Contents |
|---:|---|---|---|
| 0 | `uboot` | static | TP-Link `seconduboot`, byte-exact from the official firmware |
| 1 | `kernel` | static | OpenWrt FIT image (kernel and RE900XD DTB), 4,506,132 bytes |
| 2 | `rootfs` | static | OpenWrt squashfs |
| 3 | `rootfs_data` | dynamic, autoresize | Empty; OpenWrt formats it as UBIFS for settings on first boot |

[`scripts/build_web_persistent.py`](../scripts/build_web_persistent.py) builds
this layout. It takes the kernel and root filesystem from OpenWrt's
`sysupgrade.bin`. After building, it extracts every volume again and checks it
byte for byte. The build is reproducible: a fixed `SOURCE_DATE_EPOCH` is used
as the UBI image sequence number.

### Kernel size

The main bootloader's read limit for the kernel volume is unknown, so kernel
size mattered:

| Kernel volume | Size | Relative to stock |
|---|---:|---:|
| Stock 78718 | 3,356,064 | 1.00x |
| OpenWrt regular kernel (used) | 4,506,132 | 1.34x |
| OpenWrt initramfs kernel (rejected for trial use) | 8,876,840 | 2.65x |

A RAM-only (initramfs) trial image was built first and then rejected, because
it would make the unauditable bootloader read a volume 2.65 times the stock
size. The trial was rebuilt around the regular kernel instead (section 7).
**[inference]**, then confirmed: the 4.5 MB kernel loads. **[hardware]**

## 7. The rollback trial

With no serial access, a first boot that failed would have left the unit
stuck. The trial image was designed so that, once OpenWrt reaches early boot,
it switches the selector back to the stock slot. The image is exactly the final
layout. The only difference is four small files added to the squashfs root:

- `/lib/preinit/03_re900xd_web_trial`: the rollback hook
- `/etc/re900xd-web-trial`: a marker that enables the hook
- `/usr/sbin/re900xd-trial-status`: a status command
- `/etc/profile.d/re900xd-web-trial.sh`: a login banner

When OpenWrt reaches preinit, the hook (source: `PREINIT_HOOK` in
[`scripts/build_web_trial.py`](../scripts/build_web_trial.py)) does this:

1. Requires the board name `tplink,re900xd`.
2. Uses the stock environment layout (`u-boot-env`, `0x0 0x20000 0x20000`).
3. Reads the environment. It stops as `UNSAFE`, writing nothing, if
   `fw_printenv` fails or prints anything on stderr (for example, `Bad CRC`).
4. Works out its own slot from `ubi.mtd=`. It requires the selector state that
   the stock updater leaves: `tp_boot_idx=1` when running from `ubi1`, absent
   when running from `ubi0`.
5. Writes exactly what the stock updater would write to switch back: it deletes
   `tp_boot_idx`, or sets it to `1`.
6. Re-reads the environment. It removes the `tp_boot_idx` line from both
   snapshots and reports `ARMED` only if everything else is byte-identical
   (`cmp`).

The hook was first run in a sandbox, with stub `fw_printenv` and `fw_setenv`
working on a text file:

| Case | Result |
|---|---|
| Trial in `ubi1`, `tp_boot_idx=1` | `ARMED`, variable removed |
| Trial in `ubi0`, no variable | `ARMED`, variable set to `1` |
| `fw_printenv` prints `Bad CRC` | `UNSAFE`, nothing written |
| The write changes another variable | `UNSAFE` |
| Unexpected starting state (either direction) | `UNSAFE`, nothing written |
| Wrong board | `UNSAFE`, nothing written |

The trial root was built by rebuilding the OpenWrt squashfs from the build tree
and checking that it matches the `sysupgrade` root byte for byte. Only then
were the four files added
([`scripts/build_web_trial_squashfs.py`](../scripts/build_web_trial_squashfs.py)).
This proves that the trial differs from the final image only by those files.

The window the trial cannot cover runs from the main bootloader to Linux
preinit: kernel loading, FIT verification, early kernel start, and the UBI and
squashfs mount. The final image goes through the same steps with the same
kernel, so a passing trial covers them.

## 8. Hardware results

All on one RE900XD V1 (AU), stock `1.0.11 Build 20241230 rel.78718`,
2026-12-13. **[hardware]**

**Trial (rollback image):**

| Check | Result |
|---|---|
| Stock page accepts custom container | Yes |
| Boot from the newly written slot | Yes, OpenWrt 25.12.6, first attempt |
| Rollback hook | `ARMED`; `cmp` confirmed only `tp_boot_idx` changed |
| Memory | 495,096 kB (512 MiB device tree correct) |
| Wi-Fi calibration | `MT7986_EEPROM.bin` from `tp_data` loaded, byte-identical |
| Radios | 2.4 GHz and 5 GHz detected |
| Ethernet | `lan1` and `eth1` linked (`lan2` unused) |
| Reboot | Came back to stock, settings intact |

The kernel message `eeprom load fail, use default bin` is normal. The driver
then asks for `mediatek/mt7986_eeprom_mt7975_dual.bin`, which the hotplug
script links to the `tp_data` calibration.

**Final image (uploaded from the restored stock system):**

- **Slot switch:** the updater wrote the other slot and cleared `tp_boot_idx`.
  OpenWrt now boots by default, and stock stays intact in the second slot.
- **Settings storage:** `rootfs_data` grew automatically to about 31 MB of
  UBIFS for settings.
- **Network:** a static management address with DHCP off. Bridge VLAN
  filtering is on, with VLAN 1 untagged and VLAN 2 tagged on all ports, and a
  guest interface on `br-lan.2`.
- **Wi-Fi:** 2.4 GHz and 5 GHz access points with WPA2-PSK/CCMP, country AU.
  They used the same names and passphrases as stock, so about 20 clients
  reconnected without changes.
- **5 GHz channel:** automatic selection chose DFS channel 100. In AU that
  means a 60-second radar check before the network appears. Channels 36–48
  start immediately.
- **LuCI:** installed from the official 25.12.6 repositories with `apk` (29
  packages, about 1 MB). The published image has LuCI built in, with the same
  packages.

**In-place upgrade (sysupgrade), 2026-12-14.** The LuCI build's
`sysupgrade.bin` was applied from the running system with settings kept:

- **Volumes:** OpenWrt's standard NAND upgrade removed and recreated `kernel`,
  `rootfs` and `rootfs_data` in the running slot (`ubi0`). `uboot` (volume 0)
  and `tp_boot_idx` were left alone.
- **Kernel volume type:** OpenWrt recreates the kernel volume as **dynamic**,
  while TP-Link and the web image use static. The main bootloader loaded it
  normally, so it accepts both volume types.
- **After the upgrade:** all settings were kept (network, VLANs, Wi-Fi, root
  password, SSH keys), and clients reconnected within a minute.
- **Built-in LuCI and environment config:** LuCI ran from the image, and
  `31_re900xd_ubootenv` created `/etc/fw_env.config` on first boot, so
  `fw_printenv` works without extra options.

## 9. OpenWrt profile changes

All changes are in one patch, [`patches/0001-mediatek-filogic-add-TP-Link-RE900XD-V1.patch`](../patches/0001-mediatek-filogic-add-TP-Link-RE900XD-V1.patch),
which applies to OpenWrt 25.12:

- **Device tree:** `dts/mt7986b-tplink-re900xd.dts` includes the upstream
  RE6000XD device tree. It sets `compatible = "tplink,re900xd"` and the model
  name, and makes `ubi1` writable as well as `ubi0`.
- **Image definition:** `image/filogic.mk` gains a `tplink_re900xd` device
  (MT7986B, 128 KiB blocks, 2 KiB pages, 50 MiB UBI) that produces
  `sysupgrade.bin`.
- **Board scripts:** the RE900XD is added next to the RE6000XD in the existing
  scripts for:
  - LEDs (`01_leds`);
  - network ports (`02_network`);
  - Wi-Fi calibration (`11-mt76-caldata`);
  - Wi-Fi MAC address (`11_fix_wifi_mac`);
  - config partition mount (`09_mount_cfg_part`);
  - Ethernet MAC address (`10_fix_eth_mac.sh`).
- **`uci-defaults/31_re900xd_ubootenv`:** creates `/etc/fw_env.config` for
  `u-boot-env`, so `fw_printenv` and `fw_setenv` work. Needed to switch back to
  stock. Present in the published image, but added after the tested build.
- **`lib/upgrade/platform.sh`:** a `sysupgrade` from OpenWrt writes to the slot
  currently running (`ubi.mtd=` in `/proc/cmdline`), so `tp_boot_idx` stays
  correct. Confirmed on hardware (section 8).

The published image is built with LuCI selected
([`config/re900xd.diffconfig`](../config/re900xd.diffconfig)), and all
official package feeds are enabled in `/etc/apk/repositories.d/distfeeds.list`.

## 10. Settings backup encryption

The stock `config.bin` backup uses a fixed AES key built into the firmware,
the same on every unit. The Wi-Fi passphrases inside are therefore readable by
anyone who has the file. See [backup-format.md](backup-format.md).

## 11. Practical lessons

- **Keep the unit off the home network during first boot.** OpenWrt's default
  LAN is `192.168.1.1` with a DHCP server. In a bridge, that would be offered
  to the whole home network.
- **Finding the device without changing IP settings:** run `ping6 ff02::1%<if>`
  on the wired interface. The device answers from its IPv6 link-local address,
  and SSH works there whatever the IPv4 setup.
- **macOS:** with Ethernet ranked above Wi-Fi, a cable to a device that is
  starting up, or a cable with no DHCP, can take over the default route.
  Putting Wi-Fi first in the service order keeps internet access while working
  on the cable side.
- **Busybox has no `diff`** in this image; use `cmp`.
- **Package feeds:** a custom build only lists the target and `base` feeds
  unless the other feeds are enabled in the build configuration. LuCI needs
  the `luci` and `packages` feeds (`cgi-io` is in `packages`).
- **Kernel modules** (`kmod-*`) from the official repositories are built for
  the official kernel and are not expected to install on a custom build.

## 12. Open questions

- **Main bootloader behaviour.** The bootloader in `boot` could not be
  checked: its kernel-size limit, and any fallback behaviour. A serial console
  or a dump of the `boot` partition would answer this. TP-Link's GPL Code
  Center did not list the RE900XD or RE6000XD when checked (2026-12-13). The
  U-Boot source can be requested from `GPL@tp-link.com`.
- **Port mapping.** Which physical jack is `lan1`, `lan2` and `eth1`. The
  upstream port maps switch port 1 to `lan2` and port 2 to `lan1`.
- **Newer stock firmware.** TP-Link has published `1.0.12` for some regions.
  Its updater has not been examined.

## 13. Applying this to other TP-Link devices

The approach should carry over to other TP-Link devices with the same A/B
`seconduboot` design:

1. Extract the official update, then locate the container's salt, metadata
   table and UBI.
2. Rebuild the official file byte-for-byte with your own tool before trusting
   it.
3. Disassemble the slot selector, and find out what the updater writes.
4. Keep the vendor's volume 0. Replace only the kernel and root filesystem.
5. Test with an image that points the selector back at stock as early as
   possible, and confirm the return to stock before installing for good.

The RE6000XD would need its own support list (its model name and special IDs)
in the container. That has not been built or tested here.
