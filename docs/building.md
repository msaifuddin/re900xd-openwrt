# Building the firmware

You only need this if you want to rebuild the image yourself. The ready-to-use
file is on the [Releases](https://github.com/msaifuddin/re900xd-openwrt/releases) page.

There are two steps:

1. Build OpenWrt with the RE900XD profile. This produces a `sysupgrade.bin`.
2. Wrap its kernel and root filesystem, together with TP-Link's
   second-stage bootloader, into a container that the stock web page accepts.

## Inputs

| Input | Version | Notes |
|---|---|---|
| OpenWrt | First release: `v25.12.6`, commit `64900e756efa667774214f9c6b17c113222e01f7` (`r33311-981c978eff`) | Feed commits are pinned in that tag's `feeds.conf.default`. Newer stable tags build the same way |
| Official RE900XD firmware | [`RE900XD_v1_1.0.11_Build_20241230_rel.78718.zip`](https://static.tp-link.com/upload/firmware/2025/202506/20250620/RE900XD_v1_1.0.11_Build_20241230_rel.78718.zip) | SHA-256 `d748199d4c700a7374b8119feb7b880fea0859a4a3cf1a81b6bffa20042e8344`. Source of `seconduboot` |
| Official RE6000XD firmware (comparison only) | [`RE6000XD_v1_1.0.11_Build_20241230_rel.78713.zip`](https://static.tp-link.com/upload/firmware/2025/202506/20250611/RE6000XD_v1_1.0.11_Build_20241230_rel.78713.zip) | SHA-256 `b838bec49b044b0269b9f8333838f2705596eb1e7f1f6a641097a323f5ecbf48` |

Save the ZIPs as `firmware/RE900XD-78718.zip` and `firmware/RE6000XD-78713.zip`
in this repository, then check them with `shasum -a 256 -c SHA256SUMS`. The
`firmware/` folder is git-ignored.

## 1. Build OpenWrt

A Linux build host is the easiest. See the OpenWrt
[build system setup](https://openwrt.org/docs/guide-developer/toolchain/install-buildsystem).

```sh
git clone https://git.openwrt.org/openwrt/openwrt.git
cd openwrt
git checkout v25.12.6   # or a newer stable tag

# Apply the RE900XD patch
git apply /path/to/this/repo/patches/*.patch

./scripts/feeds update -a
./scripts/feeds install -a

cp /path/to/this/repo/config/re900xd.diffconfig .config
make defconfig
make download -j8
make -j"$(nproc)"
```

The output is
`bin/targets/mediatek/filogic/openwrt-mediatek-filogic-tplink_re900xd-squashfs-sysupgrade.bin`.

### Building on macOS

The published image was built on macOS. That needs:

- a case-sensitive APFS volume (a sparse bundle works) for the source tree;
- current GNU host tools first in `PATH`: bash, make, coreutils, tar,
  findutils, patch, diffutils, gawk and grep;
- the two adapters in [`tools/`](../tools/):
  - `gnugetopt` supplies the GNU `getopt` forms that fakeroot expects;
  - `wget` satisfies OpenWrt's wget check and passes downloads to curl.

Package generation must be allowed to create fakeroot's local Unix socket. In a
sandboxed shell, it fails with
`fakeroot daemon: listen (Operation not permitted)`.

## 2. Build the web-upload image

```sh
O=/path/to/openwrt
python3 scripts/build_web_persistent.py \
  --sysupgrade $O/bin/targets/mediatek/filogic/openwrt-mediatek-filogic-tplink_re900xd-squashfs-sysupgrade.bin \
  --stock-firmware firmware/RE900XD-78718.zip \
  --ubinize $O/staging_dir/host/bin/ubinize \
  --output openwrt-25.12.6-tplink_re900xd-luci-web-install.bin
```

The script:

1. takes `kernel` and `root` from the sysupgrade archive;
2. extracts `seconduboot` (volume 0) from the official TP-Link firmware;
3. builds a UBI image with `uboot`, `kernel` and `rootfs` as static volumes 0–2,
   and an empty autoresizing `rootfs_data` as volume 3;
4. wraps it in the TP-Link container with the stock support list and version,
   and the salted MD5;
5. reads the result back and checks every volume byte for byte.

The same inputs always give the same output file. An OpenWrt build on a
different host may not be bit-identical, so your SHA-256 can differ from the
release.

## Automated builds

[`.github/workflows/build.yml`](../.github/workflows/build.yml) runs on
GitHub Actions every Monday. When OpenWrt's newest stable release (25.12.x or
a later major version; release candidates are skipped) has no release in this
repository yet, it:

1. clones that OpenWrt tag and applies the patch (`git apply` fails, and so
   does the run, if upstream changed the files the patch touches);
2. builds with `config/re900xd.diffconfig`;
3. downloads the official RE900XD firmware, checks its SHA-256 and builds the
   web-upload image;
4. checks the container, and checks that `uboot` (volume 0) matches TP-Link's;
5. publishes the web-upload image, the sysupgrade image and `SHA256SUMS` as a
   **pre-release**.

A new major version changes more than a point release (kernel, defaults), so
its pre-release deserves a closer test. A pre-release becomes a normal release
after it has run on hardware. A build
can also be started by hand from the **Actions** tab (**Run workflow**), with
an optional version.

## Checking an image

```sh
python3 scripts/tplink_re900xd_factory.py inspect openwrt-25.12.6-tplink_re900xd-luci-web-install.bin
python3 scripts/extract_ubi.py openwrt-25.12.6-tplink_re900xd-luci-web-install.bin
```

Expected:

- `digest-ok: true` and `ubi-magic-ok: true`;
- `support-list` and `soft-version` entries;
- volumes `0 uboot` (746,896 bytes), `1 kernel`, `2 rootfs` and
  `3 rootfs_data`.

Add `--output-dir DIR` to `extract_ubi.py` to write the volumes out. `uboot`
must have SHA-256
`92754b9253f2c206ee39a1c81992a09f75c56fedc2cb8d2c7da0c82c480cc8a5`.

## Release image

Checksums of later releases are listed on each release page.

| File (first release, `v25.12.6-1`) | SHA-256 |
|---|---|
| `openwrt-25.12.6-tplink_re900xd-luci-web-install.bin` | `3b41291e50501ce2df9876e0fb890a244c368cd6fcaed220e3417fac298eb993` |

## Research tools

These were used during the investigation and are kept for reference:

| Script | Purpose |
|---|---|
| [`extract_ubi.py`](../scripts/extract_ubi.py) | List or extract UBI volumes from vendor ZIPs, containers or raw UBI |
| [`compare.py`](../scripts/compare.py) | Compare the RE900XD and RE6000XD vendor firmware ([result](vendor-comparison.md)) |
| [`tplink_re900xd_factory.py`](../scripts/tplink_re900xd_factory.py) | Build or inspect the TP-Link container |
| [`build_web_trial_squashfs.py`](../scripts/build_web_trial_squashfs.py) | Build the rollback trial image ([research.md §7](research.md#7-the-rollback-trial)) |
| [`build_web_trial.py`](../scripts/build_web_trial.py) | Holds the rollback hook source. Also builds the rejected initramfs trial, kept for analysis only |
| [`decode_tplink_backup.py`](../scripts/decode_tplink_backup.py) | Decrypt a stock `config.bin` ([backup-format.md](backup-format.md)) |

`build_web_trial_squashfs.py` needs the OpenWrt build tree, to rebuild the
squashfs exactly:

```sh
O=/path/to/openwrt; H=$O/staging_dir/host/bin
python3 scripts/build_web_trial_squashfs.py \
  --sysupgrade $O/bin/targets/mediatek/filogic/openwrt-mediatek-filogic-tplink_re900xd-squashfs-sysupgrade.bin \
  --stock-firmware firmware/RE900XD-78718.zip \
  --target-root $O/build_dir/target-aarch64_cortex-a53_musl/root-mediatek \
  --mksquashfs $H/mksquashfs4 --unsquashfs $H/unsquashfs4 --ubinize $H/ubinize \
  --output re900xd-web-trial.bin
```
