#!/usr/bin/env python3
"""List or extract volumes from a raw UBI image or TP-Link web container.

The parser is intentionally small and read-only.  It supports the UBI layout
used by the RE900XD vendor and OpenWrt images and does not attempt NAND error
correction or UBIFS file extraction.
"""

import argparse
import struct
from pathlib import Path
from zipfile import ZipFile, is_zipfile


UBI_MAGIC = b"UBI#"
VID_MAGIC = b"UBI!"
LAYOUT_VOLUME_ID = 0x7FFFEFFF
VTBL_RECORD_SIZE = 172
VTBL_NAME_SIZE = 128


def find_geometry(image: bytes) -> tuple[int, int, int]:
    """Return (UBI offset, eraseblock size, data offset)."""
    ubi_offset = image.find(UBI_MAGIC)
    if ubi_offset < 0:
        raise ValueError("UBI erase-counter header not found")

    eraseblock_size = next(
        (
            size
            for size in (1 << power for power in range(14, 25))
            if image[ubi_offset + size:ubi_offset + size + 4] == UBI_MAGIC
        ),
        None,
    )
    if eraseblock_size is None:
        raise ValueError("cannot infer a power-of-two eraseblock size")

    data_offset = struct.unpack_from(">I", image, ubi_offset + 20)[0]
    if not 64 <= data_offset < eraseblock_size:
        raise ValueError(f"implausible UBI data offset: {data_offset}")
    return ubi_offset, eraseblock_size, data_offset


def scan_blocks(
    image: bytes, ubi_offset: int, eraseblock_size: int
) -> dict[tuple[int, int], dict]:
    """Select the newest physical block for each (volume, logical block)."""
    blocks = {}
    for peb, start in enumerate(range(ubi_offset, len(image), eraseblock_size)):
        block = image[start:start + eraseblock_size]
        if len(block) < 64 or block[:4] != UBI_MAGIC:
            continue
        vid_offset = struct.unpack_from(">I", block, 16)[0]
        data_offset = struct.unpack_from(">I", block, 20)[0]
        if not 64 <= vid_offset <= len(block) - 64:
            continue
        if not vid_offset + 64 <= data_offset < len(block):
            continue
        if block[vid_offset:vid_offset + 4] != VID_MAGIC:
            continue

        volume_type = block[vid_offset + 5]
        if volume_type not in (1, 2):
            continue
        volume_id, lnum = struct.unpack_from(">II", block, vid_offset + 8)
        data_size, used_ebs, data_pad = struct.unpack_from(">III", block, vid_offset + 20)
        sequence = struct.unpack_from(">Q", block, vid_offset + 40)[0]
        record = {
            "peb": peb,
            "start": start,
            "data_offset": data_offset,
            "volume_type": volume_type,
            "volume_id": volume_id,
            "lnum": lnum,
            "data_size": data_size,
            "used_ebs": used_ebs,
            "data_pad": data_pad,
            "sequence": sequence,
        }
        key = (volume_id, lnum)
        if key not in blocks or sequence > blocks[key]["sequence"]:
            blocks[key] = record
    return blocks


def read_volume_table(image: bytes, blocks: dict[tuple[int, int], dict]) -> dict[int, dict]:
    layouts = [record for (volume_id, _), record in blocks.items() if volume_id == LAYOUT_VOLUME_ID]
    if not layouts:
        raise ValueError("UBI layout volume not found")
    layout = max(layouts, key=lambda record: record["sequence"])
    start = layout["start"] + layout["data_offset"]

    volumes = {}
    for volume_id in range(128):
        pos = start + volume_id * VTBL_RECORD_SIZE
        reserved_pebs, alignment, data_pad = struct.unpack_from(">III", image, pos)
        volume_type = image[pos + 12]
        name_len = struct.unpack_from(">H", image, pos + 14)[0]
        if reserved_pebs == 0 or not 0 < name_len <= VTBL_NAME_SIZE:
            continue
        raw_name = image[pos + 16:pos + 16 + name_len]
        name = raw_name.decode("utf-8", "replace")
        if name in (".", "..") or "/" in name or "\\" in name:
            raise ValueError(f"unsafe volume name: {name!r}")
        volumes[volume_id] = {
            "id": volume_id,
            "name": name,
            "reserved_pebs": reserved_pebs,
            "alignment": alignment,
            "data_pad": data_pad,
            "volume_type": volume_type,
        }
    return volumes


def volume_bytes(
    image: bytes,
    blocks: dict[tuple[int, int], dict],
    volume: dict,
    eraseblock_size: int,
) -> bytes:
    records = sorted(
        (record for (volume_id, _), record in blocks.items() if volume_id == volume["id"]),
        key=lambda record: record["lnum"],
    )
    logical_blocks = [record["lnum"] for record in records]
    if logical_blocks != list(range(len(records))):
        raise ValueError(
            f"volume {volume['name']!r} has non-contiguous logical blocks: "
            f"{logical_blocks}"
        )
    output = bytearray()
    for record in records:
        start = record["start"] + record["data_offset"]
        if record["volume_type"] == 2:  # static volume
            size = record["data_size"]
        else:  # dynamic volume
            size = eraseblock_size - record["data_offset"] - record["data_pad"]
        chunk = image[start:start + size]
        if len(chunk) != size:
            raise ValueError(f"truncated data for volume {volume['name']!r}")
        output += chunk
    return bytes(output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output-dir", type=Path, help="extract each populated volume")
    args = parser.parse_args()

    if is_zipfile(args.image):
        with ZipFile(args.image) as archive:
            candidates = [name for name in archive.namelist() if name.lower().endswith(".bin")]
            if len(candidates) != 1:
                raise ValueError(f"expected one .bin in archive, found {len(candidates)}")
            image = archive.read(candidates[0])
    else:
        image = args.image.read_bytes()
    ubi_offset, eraseblock_size, data_offset = find_geometry(image)
    blocks = scan_blocks(image, ubi_offset, eraseblock_size)
    volumes = read_volume_table(image, blocks)

    print(f"ubi-offset: 0x{ubi_offset:x}")
    print(f"eraseblock-size: {eraseblock_size}")
    print(f"data-offset: {data_offset}")
    for volume in volumes.values():
        populated = sum(1 for volume_id, _ in blocks if volume_id == volume["id"])
        data = volume_bytes(image, blocks, volume, eraseblock_size)
        print(
            f"volume: id={volume['id']} name={volume['name']} "
            f"type={'static' if volume['volume_type'] == 2 else 'dynamic'} "
            f"blocks={populated}/{volume['reserved_pebs']} bytes={len(data)}"
        )
        if args.output_dir and populated:
            args.output_dir.mkdir(parents=True, exist_ok=True)
            output = args.output_dir / f"{volume['id']:03d}-{volume['name']}.bin"
            output.write_bytes(data)
            print(f"extracted: {output}")


if __name__ == "__main__":
    main()
