#!/usr/bin/env python3
"""Decode an RE900XD (stock 1.0.11 rel.78718) settings backup, config.bin.

Layout, as found on 2026-12-13:

    config.bin = AES-256-CBC( zlib( MID ) )            outer layer
    MID        = HEADER(16 bytes) + AES-256-CBC( zlib( XML ) )

Both AES layers use the same key and IV, which are hard-coded in the stock
firmware at /usr/lib/lua/luci/model/crypto.lua and are therefore identical
on every unit running this firmware. The 16-byte header is not an MD5 of any
layer; its meaning was not determined.

By default every value whose tag looks like a secret (Wi-Fi passwords, the
admin password, keys, WPS PIN) is masked. Use --show-secrets only on a trusted
terminal. Requires the `openssl` command line tool.
"""

import argparse
import re
import subprocess
import sys
import zlib
from pathlib import Path

KEY = "2EB38F7EC41D4B8E1422805BCD5F740BC3B95BE163E39D67579EB344427F7836"
IV = "360028C9064242F81074F4C127D299F6"
SECRET_TAG = re.compile(r"(password|passwd|pwd|psk_key|wep_key|^key\d*$|hiddenapkey|pincode|^pin$|secret|token)", re.I)


def aes_decrypt(data: bytes) -> bytes:
    return subprocess.run(
        ["openssl", "aes-256-cbc", "-d", "-K", KEY, "-iv", IV],
        input=data, capture_output=True, check=True,
    ).stdout


def decode(blob: bytes) -> str:
    mid = zlib.decompress(aes_decrypt(blob))
    inner = zlib.decompress(aes_decrypt(mid[16:]))
    return inner.decode("utf-8", "replace")


def flatten(xml: str):
    """Yield (path, tag, value). The stock XML is not strictly well-formed
    (it contains tags such as <1 name="...">), so parse it line by line."""
    stack = []
    for raw in xml.splitlines():
        line = raw.strip()
        m = re.match(r'^<([^/\s>?!]+)(?:\s+name="([^"]*)")?>$', line)
        if m:
            stack.append(m.group(1) + (f"[{m.group(2)}]" if m.group(2) else ""))
            continue
        if re.match(r"^</[^>]+>$", line):
            if stack:
                stack.pop()
            continue
        m = re.match(r"^<([^/\s>]+)>(.*)</\1>$", line)
        if m:
            yield "/".join(stack[1:]), m.group(1), m.group(2)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("backup", type=Path)
    parser.add_argument("--xml", type=Path, help="also write the decrypted XML here (contains secrets)")
    parser.add_argument("--show-secrets", action="store_true")
    args = parser.parse_args()

    xml = decode(args.backup.read_bytes())
    if args.xml:
        args.xml.write_text(xml)
        args.xml.chmod(0o600)
    for path, tag, value in flatten(xml):
        if value and SECRET_TAG.search(tag) and not args.show_secrets:
            value = f"<masked len={len(value)}>"
        print(f"{path}/{tag} = {value}")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError:
        sys.exit("decryption failed: not an RE900XD 1.0.11 backup, or a different key")
