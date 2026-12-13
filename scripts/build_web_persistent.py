#!/usr/bin/env python3
"""Build the RE900XD OpenWrt image for the stock TP-Link web upgrade page.

The vendor updater expects each A/B UBI slot to retain TP-Link's second-stage
U-Boot as volume 0.  This builder combines that exact vendor volume with the
kernel and root filesystem from an OpenWrt sysupgrade archive.
"""

import argparse
import hashlib
import os
import subprocess
import tarfile
import tempfile
from pathlib import Path

from build_web_trial import SOURCE_DATE_EPOCH, extract_stock_uboot, round_up_1024
from extract_ubi import find_geometry, read_volume_table, scan_blocks, volume_bytes
from tplink_re900xd_factory import (
    SOFT_VERSION,
    SUPPORT_LIST,
    build_image,
    parse_image,
)


def sysupgrade_member(archive: tarfile.TarFile, leaf: str) -> bytes:
    matches = [member for member in archive.getmembers() if member.name.endswith(f"/{leaf}")]
    if len(matches) != 1:
        raise ValueError(f"expected one sysupgrade {leaf!r} member, found {len(matches)}")
    stream = archive.extractfile(matches[0])
    if stream is None:
        raise ValueError(f"cannot read sysupgrade member {matches[0].name!r}")
    return stream.read()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sysupgrade", type=Path, required=True)
    parser.add_argument("--stock-firmware", type=Path, required=True)
    parser.add_argument("--ubinize", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    for path in (args.sysupgrade, args.stock_firmware, args.ubinize):
        if not path.is_file():
            parser.error(f"file not found: {path}")

    with tarfile.open(args.sysupgrade, "r:*") as archive:
        kernel_data = sysupgrade_member(archive, "kernel")
        rootfs_data = sysupgrade_member(archive, "root")
    if kernel_data[:4] != b"\xd0\x0d\xfe\xed":
        raise ValueError("sysupgrade kernel is not a FIT image")
    if rootfs_data[:4] != b"hsqs":
        raise ValueError("sysupgrade root is not a little-endian squashfs image")

    with tempfile.TemporaryDirectory(prefix="re900xd-web-persistent-") as temporary:
        work = Path(temporary)
        sources = {
            "uboot": extract_stock_uboot(args.stock_firmware),
            "kernel": kernel_data,
            "rootfs": rootfs_data,
        }
        paths = {}
        for name, data in sources.items():
            path = work / f"{name}.bin"
            path.write_bytes(data)
            paths[name] = path

        config = work / "ubinize.cfg"
        sections = []
        for volume_id, name in enumerate(("uboot", "kernel", "rootfs")):
            path = paths[name]
            sections.append(
                f"[{name}]\n"
                "mode=ubi\n"
                f"vol_id={volume_id}\n"
                "vol_type=static\n"
                f"vol_name={name}\n"
                f"image={path}\n"
                f"vol_size={round_up_1024(path.stat().st_size)}\n"
            )
        sections.append(
            "[rootfs_data]\n"
            "mode=ubi\n"
            "vol_id=3\n"
            "vol_type=dynamic\n"
            "vol_name=rootfs_data\n"
            "vol_size=1MiB\n"
            "vol_flags=autoresize\n"
        )
        config.write_text("".join(sections))

        ubi = work / "persistent.ubi"
        subprocess.run(
            [
                str(args.ubinize), "-Q", SOURCE_DATE_EPOCH, "-E", "5",
                "-o", str(ubi), "-p", "128KiB", "-m", "2048", str(config),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            env=os.environ.copy(),
        )
        result = build_image(ubi.read_bytes(), SUPPORT_LIST, SOFT_VERSION)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(result)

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

    digest = hashlib.sha256(args.output.read_bytes()).hexdigest()
    print(f"output: {args.output}")
    print(f"size: {args.output.stat().st_size}")
    print(f"sha256: {digest}")
    print("volumes: id=0 uboot, id=1 kernel, id=2 rootfs (static), id=3 rootfs_data (autoresize)")
    print("note: upload only through the stock TP-Link page of an RE900XD V1; see INSTALL.md")


if __name__ == "__main__":
    main()
