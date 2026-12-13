#!/usr/bin/env python3
"""Wrap an OpenWrt UBI in a TP-Link RE900XD stock-web container."""

import argparse
import hashlib
import struct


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


def entry(name, data_offset, next_offset, data):
    name = name.encode()
    return (
        name.ljust(32, b"\0")
        + struct.pack(">III", data_offset, next_offset, len(data))
        + data
    )


def build(ubi):
    support_data = ENTRY_SIZE
    soft_entry = support_data + len(SUPPORT_LIST)
    soft_data = soft_entry + ENTRY_SIZE
    table = bytearray()
    table += entry("support-list", support_data, soft_entry, SUPPORT_LIST)
    table += entry("soft-version", soft_data, 0, SOFT_VERSION)

    image = bytearray(b"\xff" * TABLE_OFFSET)
    image += table
    image += ubi
    struct.pack_into(">I", image, 0, len(image))
    image[4:20] = hashlib.md5(SALT + image[20:]).digest()
    return image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rootfs-ubi", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    with open(args.rootfs_ubi, "rb") as source:
        image = build(source.read())
    with open(args.output, "wb") as output:
        output.write(image)


if __name__ == "__main__":
    main()
