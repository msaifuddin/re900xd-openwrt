#!/usr/bin/env python3
"""Build a rollback-armed RE900XD stock-web trial image.

The result keeps TP-Link's byte-exact second-stage U-Boot, replaces the stock
kernel with an OpenWrt initramfs FIT, and injects a preinit hook which points
the *next* boot back to the untouched stock slot.  It is an experimental risk
reduction image, not a guarantee against failures before Linux preinit runs.
"""

import argparse
import hashlib
import lzma
import os
import stat
import struct
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZipFile, is_zipfile

from extract_ubi import (
    find_geometry,
    read_volume_table,
    scan_blocks,
    volume_bytes,
)
from tplink_re900xd_factory import (
    SOFT_VERSION,
    SUPPORT_LIST,
    build_image,
    parse_image,
)


SOURCE_DATE_EPOCH = "1792313138"

PREINIT_HOOK = r'''#!/bin/sh

. /lib/functions.sh

re900xd_web_trial_report() {
	local state="$1"
	shift
	local message="RE900XD WEB TRIAL: $state: $*"
	printf '%s\n' "$message" > /tmp/re900xd-web-trial.status
	printf '%s\n' "$message" > /dev/console
}

re900xd_web_trial_first_error() {
	head -n 1 "$1" 2>/dev/null
}

re900xd_web_trial_arm_rollback() {
	[ -e /etc/re900xd-web-trial ] || return 0

	local board
	board="$(cat /tmp/sysinfo/board_name 2>/dev/null)"
	if [ "$board" != "tplink,re900xd" ]; then
		re900xd_web_trial_report UNSAFE "unexpected board $board; boot selector unchanged"
		return 0
	fi

	local mtd_index config env_before env_after env_before_err env_after_err
	local env_before_clean env_after_clean env_set_err trial_slot rollback_slot
	mtd_index="$(find_mtd_index u-boot-env)"
	if [ -z "$mtd_index" ] || [ ! -c "/dev/mtd$mtd_index" ]; then
		re900xd_web_trial_report UNSAFE "u-boot-env MTD device not found; boot selector unchanged"
		return 0
	fi

	config=/tmp/re900xd-fw-env.config
	printf '/dev/mtd%s 0x0 0x20000 0x20000 1\n' "$mtd_index" > "$config"
	env_before=/tmp/re900xd-fw-env.before
	env_before_err=/tmp/re900xd-fw-env.before.err
	if ! fw_printenv -c "$config" > "$env_before" 2> "$env_before_err"; then
		re900xd_web_trial_report UNSAFE "cannot read U-Boot environment: $(re900xd_web_trial_first_error "$env_before_err"); boot selector unchanged"
		return 0
	fi
	if [ -s "$env_before_err" ]; then
		re900xd_web_trial_report UNSAFE "fw_printenv warning before write: $(re900xd_web_trial_first_error "$env_before_err"); boot selector unchanged"
		return 0
	fi

	case "$(cat /proc/cmdline)" in
		*ubi.mtd=ubi1*|*mtd=ubi1*)
			trial_slot=ubi1
			rollback_slot=ubi0
			if [ "$(grep -c '^tp_boot_idx=' "$env_before")" -ne 1 ] ||
			   ! grep -qx 'tp_boot_idx=1' "$env_before"; then
				re900xd_web_trial_report UNSAFE "unexpected tp_boot_idx before ubi1 rollback; boot selector unchanged"
				return 0
			fi
			;;
		*ubi.mtd=ubi0*|*mtd=ubi0*)
			trial_slot=ubi0
			rollback_slot=ubi1
			if grep -q '^tp_boot_idx=' "$env_before"; then
				re900xd_web_trial_report UNSAFE "unexpected tp_boot_idx before ubi0 rollback; boot selector unchanged"
				return 0
			fi
			;;
		*)
			re900xd_web_trial_report UNSAFE "cannot identify the trial slot; boot selector unchanged"
			return 0
			;;
	esac

	env_set_err=/tmp/re900xd-fw-setenv.err
	case "$rollback_slot" in
		ubi0)
			if ! fw_setenv -c "$config" tp_boot_idx 2> "$env_set_err"; then
				re900xd_web_trial_report UNSAFE "failed to select stock ubi0: $(re900xd_web_trial_first_error "$env_set_err")"
				return 0
			fi
			;;
		ubi1)
			if ! fw_setenv -c "$config" tp_boot_idx 1 2> "$env_set_err"; then
				re900xd_web_trial_report UNSAFE "failed to select stock ubi1: $(re900xd_web_trial_first_error "$env_set_err")"
				return 0
			fi
			;;
	esac
	if [ -s "$env_set_err" ]; then
		re900xd_web_trial_report UNSAFE "fw_setenv warning: $(re900xd_web_trial_first_error "$env_set_err")"
		return 0
	fi

	env_after=/tmp/re900xd-fw-env.after
	env_after_err=/tmp/re900xd-fw-env.after.err
	if ! fw_printenv -c "$config" > "$env_after" 2> "$env_after_err"; then
		re900xd_web_trial_report UNSAFE "cannot verify U-Boot environment after update: $(re900xd_web_trial_first_error "$env_after_err")"
		return 0
	fi
	if [ -s "$env_after_err" ]; then
		re900xd_web_trial_report UNSAFE "fw_printenv warning after write: $(re900xd_web_trial_first_error "$env_after_err")"
		return 0
	fi

	case "$rollback_slot" in
		ubi0)
			if grep -q '^tp_boot_idx=' "$env_after"; then
				re900xd_web_trial_report UNSAFE "tp_boot_idx still exists after rollback update"
				return 0
			fi
			;;
		ubi1)
			if ! grep -qx 'tp_boot_idx=1' "$env_after"; then
				re900xd_web_trial_report UNSAFE "tp_boot_idx=1 was not verified after rollback update"
				return 0
			fi
			;;
	esac

	env_before_clean=/tmp/re900xd-fw-env.before.without-tp_boot_idx
	env_after_clean=/tmp/re900xd-fw-env.after.without-tp_boot_idx
	sed '/^tp_boot_idx=/d' "$env_before" > "$env_before_clean"
	sed '/^tp_boot_idx=/d' "$env_after" > "$env_after_clean"
	if ! cmp -s "$env_before_clean" "$env_after_clean"; then
		re900xd_web_trial_report UNSAFE "U-Boot environment changed beyond tp_boot_idx"
		return 0
	fi

	re900xd_web_trial_report ARMED "running from $trial_slot; next boot returns to stock $rollback_slot; only tp_boot_idx changed"
}

boot_hook_add preinit_main re900xd_web_trial_arm_rollback
'''.encode()

TRIAL_STATUS = r'''#!/bin/sh

if [ -r /tmp/re900xd-web-trial.status ]; then
	cat /tmp/re900xd-web-trial.status
else
	echo "RE900XD WEB TRIAL: status is not available"
fi

echo "This system is RAM-only. Do not run sysupgrade from this trial."
echo "A normal reboot should return to the preserved TP-Link stock slot only when status says ARMED."
'''.encode()

PROFILE_WARNING = r'''[ -r /tmp/re900xd-web-trial.status ] && {
	echo
	cat /tmp/re900xd-web-trial.status
	echo "RAM-only trial: do not run sysupgrade here. Run re900xd-trial-status for details."
	echo
}
'''.encode()


def run(command: list[str], **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(command, check=True, text=True, **kwargs)


def align(value: int, boundary: int = 4) -> int:
    return (value + boundary - 1) & ~(boundary - 1)


def parse_newc_until_trailer(archive: bytes) -> tuple[int, int]:
    """Return (trailer offset, next inode) for a single newc archive."""
    offset = 0
    max_inode = 0
    while offset + 110 <= len(archive):
        entry_start = offset
        header = archive[offset:offset + 110]
        if header[:6] not in (b"070701", b"070702"):
            raise ValueError(f"invalid newc magic at offset 0x{offset:x}")
        try:
            fields = [int(header[6 + i * 8:14 + i * 8], 16) for i in range(13)]
        except ValueError as exc:
            raise ValueError(f"invalid newc header at offset 0x{offset:x}") from exc
        inode, file_size, name_size = fields[0], fields[6], fields[11]
        max_inode = max(max_inode, inode)
        offset += 110
        if name_size < 1 or offset + name_size > len(archive):
            raise ValueError("invalid newc filename length")
        name = archive[offset:offset + name_size - 1]
        if archive[offset + name_size - 1] != 0:
            raise ValueError("newc filename is not NUL-terminated")
        offset = align(offset + name_size)
        if offset + file_size > len(archive):
            raise ValueError("truncated newc file data")
        offset = align(offset + file_size)
        if name == b"TRAILER!!!":
            return entry_start, max_inode + 1
    raise ValueError("newc TRAILER!!! entry not found")


def newc_entry(name: str, data: bytes, mode: int, inode: int) -> bytes:
    name_bytes = name.encode() + b"\0"
    fields = (
        inode,
        mode,
        0,
        0,
        1,
        int(SOURCE_DATE_EPOCH),
        len(data),
        0,
        0,
        0,
        0,
        len(name_bytes),
        0,
    )
    header = b"070701" + b"".join(f"{value:08x}".encode() for value in fields)
    result = bytearray(header)
    result += name_bytes
    result += b"\0" * (align(len(result)) - len(result))
    result += data
    result += b"\0" * (align(len(result)) - len(result))
    return bytes(result)


def inject_trial_files(initrd_xz: bytes) -> bytes:
    archive = lzma.decompress(initrd_xz, format=lzma.FORMAT_XZ)
    trailer_offset, inode = parse_newc_until_trailer(archive)
    output = bytearray(archive[:trailer_offset])
    additions = (
        ("etc/re900xd-web-trial", b"rollback-armed initramfs trial\n", stat.S_IFREG | 0o644),
        ("lib/preinit/03_re900xd_web_trial", PREINIT_HOOK, stat.S_IFREG | 0o755),
        ("usr/sbin/re900xd-trial-status", TRIAL_STATUS, stat.S_IFREG | 0o755),
        ("etc/profile.d/re900xd-web-trial.sh", PROFILE_WARNING, stat.S_IFREG | 0o644),
    )
    for name, data, mode in additions:
        output += newc_entry(name, data, mode, inode)
        inode += 1
    output += newc_entry("TRAILER!!!", b"", stat.S_IFREG, inode)
    output += b"\0" * (align(len(output), 512) - len(output))
    return lzma.compress(
        bytes(output),
        format=lzma.FORMAT_XZ,
        check=lzma.CHECK_CRC32,
        preset=9,
    )


def extract_stock_uboot(path: Path) -> bytes:
    if is_zipfile(path):
        with ZipFile(path) as archive:
            candidates = [name for name in archive.namelist() if name.lower().endswith(".bin")]
            if len(candidates) != 1:
                raise ValueError(f"expected one .bin in vendor ZIP, found {len(candidates)}")
            image = archive.read(candidates[0])
    else:
        image = path.read_bytes()
    ubi_offset, peb_size, _ = find_geometry(image)
    blocks = scan_blocks(image, ubi_offset, peb_size)
    volumes = read_volume_table(image, blocks)
    uboot = next((volume for volume in volumes.values() if volume["name"] == "uboot"), None)
    if uboot is None or uboot["id"] != 0 or uboot["volume_type"] != 2:
        raise ValueError("vendor UBI does not contain the expected static id-0 uboot volume")
    return volume_bytes(image, blocks, uboot, peb_size)


def make_its(kernel: Path, initrd: Path, dtb: Path) -> str:
    return f'''/dts-v1/;

/ {{
    description = "ARM64 OpenWrt RE900XD rollback-armed web trial";
    #address-cells = <1>;
    images {{
        kernel-1 {{
            description = "ARM64 OpenWrt Linux-6.12.112";
            data = /incbin/("{kernel}");
            type = "kernel";
            arch = "arm64";
            os = "linux";
            compression = "lzma";
            load = <0x48000000>;
            entry = <0x48000000>;
            hash-1 {{ algo = "crc32"; }};
            hash-2 {{ algo = "sha1"; }};
        }};
        initrd-1 {{
            description = "ARM64 OpenWrt tplink_re900xd rollback initrd";
            data = /incbin/("{initrd}");
            type = "ramdisk";
            arch = "arm64";
            os = "linux";
            hash-1 {{ algo = "crc32"; }};
            hash-2 {{ algo = "sha1"; }};
        }};
        fdt-1 {{
            description = "ARM64 OpenWrt tplink_re900xd device tree blob";
            data = /incbin/("{dtb}");
            type = "flat_dt";
            arch = "arm64";
            compression = "none";
            hash-1 {{ algo = "crc32"; }};
            hash-2 {{ algo = "sha1"; }};
        }};
    }};
    configurations {{
        default = "config-1";
        config-1 {{
            description = "OpenWrt tplink_re900xd rollback-armed web trial";
            kernel = "kernel-1";
            fdt = "fdt-1";
            ramdisk = "initrd-1";
        }};
    }};
}};
'''


def round_up_1024(size: int) -> int:
    return (size + 1023) // 1024 * 1024


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--initramfs-fit", type=Path, required=True)
    parser.add_argument("--stock-firmware", type=Path, required=True)
    parser.add_argument("--dumpimage", type=Path, required=True)
    parser.add_argument("--mkimage", type=Path, required=True)
    parser.add_argument("--dtc", type=Path, required=True)
    parser.add_argument("--ubinize", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    for path in (
        args.initramfs_fit,
        args.stock_firmware,
        args.dumpimage,
        args.mkimage,
        args.dtc,
        args.ubinize,
    ):
        if not path.is_file():
            parser.error(f"file not found: {path}")

    with tempfile.TemporaryDirectory(prefix="re900xd-web-trial-") as temporary:
        work = Path(temporary)
        kernel = work / "kernel.lzma"
        initrd = work / "initrd.cpio.xz"
        dtb = work / "re900xd.dtb"
        for position, destination in enumerate((kernel, initrd, dtb)):
            run([
                str(args.dumpimage), "-T", "flat_dt", "-p", str(position),
                "-o", str(destination), str(args.initramfs_fit),
            ], stdout=subprocess.DEVNULL)

        initrd.write_bytes(inject_trial_files(initrd.read_bytes()))
        its = work / "trial.its"
        its.write_text(make_its(kernel, initrd, dtb))
        trial_fit = work / "trial.fit"
        env = os.environ.copy()
        env["SOURCE_DATE_EPOCH"] = SOURCE_DATE_EPOCH
        env["PATH"] = f"{args.dtc.parent}{os.pathsep}{env.get('PATH', '')}"
        run([str(args.mkimage), "-f", str(its), str(trial_fit)], env=env, stdout=subprocess.DEVNULL)

        stock_uboot = work / "stock-seconduboot.bin"
        stock_uboot.write_bytes(extract_stock_uboot(args.stock_firmware))
        ubi_config = work / "ubinize.cfg"
        ubi_config.write_text(
            "[uboot]\n"
            "mode=ubi\n"
            "vol_id=0\n"
            "vol_type=static\n"
            "vol_name=uboot\n"
            f"image={stock_uboot}\n"
            f"vol_size={round_up_1024(stock_uboot.stat().st_size)}\n"
            "[kernel]\n"
            "mode=ubi\n"
            "vol_id=1\n"
            "vol_type=static\n"
            "vol_name=kernel\n"
            f"image={trial_fit}\n"
            f"vol_size={round_up_1024(trial_fit.stat().st_size)}\n"
        )
        trial_ubi = work / "trial.ubi"
        run([
            str(args.ubinize), "-Q", SOURCE_DATE_EPOCH, "-E", "5",
            "-o", str(trial_ubi), "-p", "128KiB", "-m", "2048",
            str(ubi_config),
        ], stdout=subprocess.DEVNULL)

        output = build_image(trial_ubi.read_bytes(), SUPPORT_LIST, SOFT_VERSION)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(output)

        outer = parse_image(output)
        if not outer["digest_ok"] or not outer["ubi_magic_ok"]:
            raise ValueError("final TP-Link container validation failed")
        ubi_offset, peb_size, _ = find_geometry(output)
        blocks = scan_blocks(output, ubi_offset, peb_size)
        volumes = read_volume_table(output, blocks)
        expected = {0: ("uboot", stock_uboot.read_bytes()), 1: ("kernel", trial_fit.read_bytes())}
        for volume_id, (name, expected_data) in expected.items():
            volume = volumes.get(volume_id)
            if not volume or volume["name"] != name or volume["volume_type"] != 2:
                raise ValueError(f"missing expected static id-{volume_id} {name} volume")
            actual = volume_bytes(output, blocks, volume, peb_size)
            if actual != expected_data:
                raise ValueError(f"extracted {name} volume differs from its source")

    digest = hashlib.sha256(args.output.read_bytes()).hexdigest()
    print(f"output: {args.output}")
    print(f"size: {args.output.stat().st_size}")
    print(f"sha256: {digest}")
    print("volumes: id=0 uboot static (vendor exact), id=1 kernel static (rollback-armed initramfs)")
    print("warning: rollback is armed only after Linux reaches the injected preinit hook")


if __name__ == "__main__":
    main()
