#!/usr/bin/env python3
"""Build the squashfs-backed RE900XD rollback trial for the stock web updater.

This replaces the superseded initramfs trial, whose 8,876,840-byte kernel
volume was far larger than anything known to load through the main bootloader.
The result is the persistent candidate's exact layout and kernel, with only the
rollback hook files added to the squashfs root:

    id 0  uboot        static   byte-exact vendor seconduboot
    id 1  kernel       static   regular OpenWrt FIT from the sysupgrade archive
    id 2  rootfs       static   OpenWrt squashfs + rollback hook files
    id 3  rootfs_data  dynamic  autoresize overlay (lives only in the trial slot)

The builder first rebuilds the unmodified squashfs from the OpenWrt target root
and refuses to continue unless it is byte-identical to the sysupgrade rootfs.
That proves the only difference in the trial rootfs is the injected files.
"""

import argparse
import hashlib
import os
import subprocess
import tarfile
import tempfile
from pathlib import Path

from build_web_persistent import sysupgrade_member
from build_web_trial import PREINIT_HOOK, SOURCE_DATE_EPOCH, extract_stock_uboot, round_up_1024
from extract_ubi import find_geometry, read_volume_table, scan_blocks, volume_bytes
from tplink_re900xd_factory import SOFT_VERSION, SUPPORT_LIST, build_image, parse_image

# SOURCE_DATE_EPOCH of the OpenWrt v25.12.6 build tree (version.date); needed
# to reproduce its squashfs byte-for-byte.
ROOTFS_EPOCH = "1792273538"

SQUASHFS_OPTIONS = [
    "-nopad", "-noappend", "-root-owned",
    "-comp", "xz", "-Xpreset", "9", "-Xe", "-Xlc", "0", "-Xlp", "2", "-Xpb", "2",
    "-b", "256k",
    "-p", "/dev d 755 0 0", "-p", "/dev/console c 600 0 0 5 1",
    "-no-xattrs", "-block-readers", "4", "-small-readers", "4", "-quiet",
]

TRIAL_MARKER = b"rollback-armed squashfs trial\n"

TRIAL_STATUS = r'''#!/bin/sh

if [ -r /tmp/re900xd-web-trial.status ]; then
	cat /tmp/re900xd-web-trial.status
else
	echo "RE900XD WEB TRIAL: status is not available"
fi

echo "This is a disposable rollback trial. Do not run sysupgrade or configure production settings here."
echo "A normal reboot should return to the preserved TP-Link stock slot only when status says ARMED."
'''.encode()

PROFILE_WARNING = r'''[ -r /tmp/re900xd-web-trial.status ] && {
	echo
	cat /tmp/re900xd-web-trial.status
	echo "Disposable rollback trial: do not run sysupgrade here. Run re900xd-trial-status for details."
	echo
}
'''.encode()

TRIAL_FILES = (
    ("etc/re900xd-web-trial", TRIAL_MARKER, "644"),
    ("lib/preinit/03_re900xd_web_trial", PREINIT_HOOK, "755"),
    ("usr/sbin/re900xd-trial-status", TRIAL_STATUS, "755"),
    ("etc/profile.d/re900xd-web-trial.sh", PROFILE_WARNING, "644"),
)


def mksquashfs(tool: Path, root: Path, output: Path, extra: list[str]) -> bytes:
    env = os.environ.copy()
    env["SOURCE_DATE_EPOCH"] = ROOTFS_EPOCH
    subprocess.run(
        [str(tool), str(root), str(output), *SQUASHFS_OPTIONS, *extra],
        check=True, env=env, stdout=subprocess.DEVNULL,
    )
    return output.read_bytes()


def pad_like_sysupgrade(squashfs: bytes) -> bytes:
    padded = squashfs + b"\0" * (round_up_1024(len(squashfs)) - len(squashfs))
    return padded


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sysupgrade", type=Path, required=True)
    parser.add_argument("--stock-firmware", type=Path, required=True)
    parser.add_argument("--target-root", type=Path, required=True,
                        help="OpenWrt build_dir/target-*/root-mediatek")
    parser.add_argument("--mksquashfs", type=Path, required=True)
    parser.add_argument("--unsquashfs", type=Path, required=True)
    parser.add_argument("--ubinize", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    for path in (args.sysupgrade, args.stock_firmware, args.mksquashfs, args.unsquashfs, args.ubinize):
        if not path.is_file():
            parser.error(f"file not found: {path}")
    if not (args.target_root / "lib/preinit").is_dir():
        parser.error(f"not an OpenWrt target root: {args.target_root}")

    with tarfile.open(args.sysupgrade, "r:*") as archive:
        kernel_data = sysupgrade_member(archive, "kernel")
        sysupgrade_root = sysupgrade_member(archive, "root")
    if kernel_data[:4] != b"\xd0\x0d\xfe\xed":
        raise ValueError("sysupgrade kernel is not a FIT image")

    with tempfile.TemporaryDirectory(prefix="re900xd-web-trial-sqfs-") as temporary:
        work = Path(temporary)

        # 1. Prove the build tree reproduces the shipped rootfs exactly.
        plain = mksquashfs(args.mksquashfs, args.target_root, work / "plain.sqfs", [])
        if pad_like_sysupgrade(plain) != sysupgrade_root:
            raise ValueError("target root does not reproduce the sysupgrade rootfs; build tree drifted")

        # 2. Same command plus the trial files as pseudo definitions.
        pseudo_lines = []
        for name, data, mode in TRIAL_FILES:
            if (args.target_root / name).exists():
                raise ValueError(f"{name} already exists in the target root")
            source = work / name.replace("/", "_")
            source.write_bytes(data)
            pseudo_lines.append(f"{name} f {mode} 0 0 cat {source}")
        pseudo = work / "trial.pseudo"
        pseudo.write_text("\n".join(pseudo_lines) + "\n")
        trial_sqfs = mksquashfs(args.mksquashfs, args.target_root, work / "trial.sqfs", ["-pf", str(pseudo)])
        rootfs_data = pad_like_sysupgrade(trial_sqfs)

        # 3. Check the injected files read back exactly and nothing else changed.
        for name, data, mode in TRIAL_FILES:
            out = subprocess.run([str(args.unsquashfs), "-cat", str(work / "trial.sqfs"), name],
                                 check=True, capture_output=True).stdout
            if out != data:
                raise ValueError(f"{name} does not read back from the trial squashfs")
        def listing(image: Path) -> set[str]:
            # Directory sizes legitimately grow when entries are added, so
            # directories compare by mode, owner and name only.
            text = subprocess.run([str(args.unsquashfs), "-lls", "-n", str(image)],
                                  check=True, capture_output=True, text=True).stdout
            entries = set()
            for line in text.splitlines():
                if not line.startswith(("-", "d", "l", "c", "b")):
                    continue
                if line.startswith("d"):
                    fields = line.split()
                    line = f"{fields[0]} {fields[1]} {fields[-1]}"
                entries.add(line)
            return entries
        plain_list = listing(work / "plain.sqfs")
        trial_list = listing(work / "trial.sqfs")
        removed = plain_list - trial_list
        added = trial_list - plain_list
        added_names = sorted(line.split()[-1] for line in added)
        expected = sorted(f"squashfs-root/{name}" for name, _, _ in TRIAL_FILES)
        if removed or added_names != expected:
            raise ValueError(f"unexpected rootfs differences: removed={sorted(removed)} added={added_names}")

        # 4. Same UBI layout as the persistent candidate.
        sources = {
            "uboot": extract_stock_uboot(args.stock_firmware),
            "kernel": kernel_data,
            "rootfs": rootfs_data,
        }
        sections = []
        for volume_id, name in enumerate(("uboot", "kernel", "rootfs")):
            path = work / f"{name}.bin"
            path.write_bytes(sources[name])
            sections.append(
                f"[{name}]\nmode=ubi\nvol_id={volume_id}\nvol_type=static\n"
                f"vol_name={name}\nimage={path}\nvol_size={round_up_1024(path.stat().st_size)}\n"
            )
        sections.append(
            "[rootfs_data]\nmode=ubi\nvol_id=3\nvol_type=dynamic\n"
            "vol_name=rootfs_data\nvol_size=1MiB\nvol_flags=autoresize\n"
        )
        config = work / "ubinize.cfg"
        config.write_text("".join(sections))
        ubi = work / "trial.ubi"
        subprocess.run(
            [str(args.ubinize), "-Q", SOURCE_DATE_EPOCH, "-E", "5",
             "-o", str(ubi), "-p", "128KiB", "-m", "2048", str(config)],
            check=True, stdout=subprocess.DEVNULL,
        )
        result = build_image(ubi.read_bytes(), SUPPORT_LIST, SOFT_VERSION)

        # 5. Validate the final container by re-extracting every volume.
        outer = parse_image(result)
        if not outer["digest_ok"] or not outer["ubi_magic_ok"]:
            raise ValueError("final TP-Link container validation failed")
        ubi_offset, peb_size, _ = find_geometry(result)
        blocks = scan_blocks(result, ubi_offset, peb_size)
        volumes = read_volume_table(result, blocks)
        for volume_id, name in enumerate(("uboot", "kernel", "rootfs")):
            volume = volumes.get(volume_id)
            if not volume or volume["name"] != name or volume["volume_type"] != 2:
                raise ValueError(f"missing expected static id-{volume_id} {name} volume")
            if volume_bytes(result, blocks, volume, peb_size) != sources[name]:
                raise ValueError(f"extracted {name} volume differs from its source")
        data_volume = volumes.get(3)
        if not data_volume or data_volume["name"] != "rootfs_data":
            raise ValueError("missing id-3 rootfs_data autoresize volume")

        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(result)

    digest = hashlib.sha256(args.output.read_bytes()).hexdigest()
    print(f"output: {args.output}")
    print(f"size: {args.output.stat().st_size}")
    print(f"sha256: {digest}")
    print(f"kernel volume: {len(kernel_data)} bytes (same as persistent candidate)")
    print(f"rootfs volume: {len(rootfs_data)} bytes (sysupgrade rootfs {len(sysupgrade_root)} + trial files)")
    print("rootfs check: rebuilt plain squashfs is byte-identical to sysupgrade; only trial files added")
    print("warning: experimental; not hardware-tested")


if __name__ == "__main__":
    main()
