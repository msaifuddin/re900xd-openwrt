#!/usr/bin/env python3
"""Inspect or build a TP-Link RE900XD local-upgrade container.

This only constructs the outer stock-web container.  The input UBI image must
already contain a kernel and root filesystem suitable for the exact hardware.
"""

import argparse
import hashlib
import struct
from pathlib import Path


SALT = bytes.fromhex("7a2b15ed9b98596de504ab44ac2a9f4e")
TABLE_OFFSET = 0x1014
ENTRY_SIZE = 0x2C

SUPPORT_LIST = (
    "SupportList:\n"
    "{product_name:RE900XD,product_ver:1.0.0,special_id:55530000}\n"
    "{product_name:RE900XD,product_ver:1.0.0,special_id:45550000}\n"
    "{product_name:RE900XD,product_ver:1.0.0,special_id:4A500000}\n"
    "{product_name:RE900XD,product_ver:1.0.0,special_id:41550000}\n"
).encode()

SOFT_VERSION = (
    "soft_ver:1.0.11 Build 20241230 rel.78718\n"
    "fw_id:E6511C873E64389E8BEFDE50E84A1433\n\n"
).encode()


def _entry(name: str, data_offset: int, next_offset: int, data: bytes) -> bytes:
    encoded = name.encode()
    if len(encoded) >= 32:
        raise ValueError(f"metadata name is too long: {name!r}")
    return (
        encoded.ljust(32, b"\0")
        + struct.pack(">III", data_offset, next_offset, len(data))
        + data
    )


def build_image(ubi: bytes, support_list: bytes, soft_version: bytes) -> bytes:
    first_data = ENTRY_SIZE
    second_entry = first_data + len(support_list)
    second_data = second_entry + ENTRY_SIZE

    table = bytearray()
    table += _entry("support-list", first_data, second_entry, support_list)
    table += _entry("soft-version", second_data, 0, soft_version)

    image = bytearray(b"\xff" * TABLE_OFFSET)
    image += table
    image += ubi
    struct.pack_into(">I", image, 0, len(image))
    image[4:20] = hashlib.md5(SALT + image[20:]).digest()
    return bytes(image)


def parse_image(image: bytes) -> dict:
    if len(image) < TABLE_OFFSET + ENTRY_SIZE:
        raise ValueError("file is too small")
    declared = struct.unpack_from(">I", image, 0)[0]
    stored = image[4:20]
    calculated = hashlib.md5(SALT + image[20:declared]).digest()

    entries = []
    offset = 0
    while True:
        pos = TABLE_OFFSET + offset
        name_raw = image[pos:pos + 32]
        name = name_raw.split(b"\0", 1)[0].decode("ascii", "replace")
        data_offset, next_offset, size = struct.unpack_from(">III", image, pos + 32)
        start = TABLE_OFFSET + data_offset
        entries.append(
            {
                "name": name,
                "entry_offset": pos,
                "data_offset": start,
                "size": size,
                "data": image[start:start + size],
            }
        )
        if next_offset == 0:
            ubi_offset = start + size
            break
        offset = next_offset

    return {
        "declared_size": declared,
        "actual_size": len(image),
        "digest_ok": stored == calculated,
        "stored_digest": stored.hex(),
        "calculated_digest": calculated.hex(),
        "entries": entries,
        "ubi_offset": ubi_offset,
        "ubi_magic_ok": image[ubi_offset:ubi_offset + 4] == b"UBI#",
    }


def inspect(path: Path) -> None:
    info = parse_image(path.read_bytes())
    print(f"declared-size: {info['declared_size']}")
    print(f"actual-size: {info['actual_size']}")
    print(f"digest-ok: {str(info['digest_ok']).lower()}")
    print(f"stored-digest: {info['stored_digest']}")
    print(f"calculated-digest: {info['calculated_digest']}")
    for entry in info["entries"]:
        print(
            f"metadata: {entry['name']} offset=0x{entry['data_offset']:x} "
            f"size=0x{entry['size']:x}"
        )
    print(f"ubi-offset: 0x{info['ubi_offset']:x}")
    print(f"ubi-magic-ok: {str(info['ubi_magic_ok']).lower()}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    inspect_parser = sub.add_parser("inspect", help="inspect a stock-style image")
    inspect_parser.add_argument("image", type=Path)

    build_parser = sub.add_parser("build", help="wrap an already-built UBI image")
    build_parser.add_argument("--rootfs-ubi", required=True, type=Path)
    build_parser.add_argument("--output", required=True, type=Path)

    args = parser.parse_args()
    if args.command == "inspect":
        inspect(args.image)
        return

    result = build_image(
        args.rootfs_ubi.read_bytes(),
        SUPPORT_LIST,
        SOFT_VERSION,
    )
    args.output.write_bytes(result)
    inspect(args.output)


if __name__ == "__main__":
    main()
