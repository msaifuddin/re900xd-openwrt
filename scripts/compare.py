"""Compare pinned vendor packages offline. No device access."""
from pathlib import Path
from struct import unpack_from
from hashlib import sha256
import re
from zipfile import ZipFile

root = Path(__file__).resolve().parents[1]
def digest(data):
    return sha256(data).hexdigest()

def partitions(blob):
    """Read direct label and reg properties of partition nodes in a flattened tree."""
    pos, strings = unpack_from(">II", blob, 8)
    stack, result = [], {}
    while pos < len(blob):
        tag, = unpack_from(">I", blob, pos)
        pos += 4
        if tag == 1:
            end = blob.index(b'\0', pos)
            stack.append((blob[pos:end], {}))
            pos = (end + 4) & ~3
        elif tag == 2:
            name, props = stack.pop()
            if name.startswith(b'partition@'):
                label = props['label'].rstrip(b'\0').decode()
                result[label] = unpack_from(">II", props['reg'])
        elif tag == 3:
            size, key = unpack_from(">II", blob, pos)
            pos += 8
            start = strings + key
            stack[-1][1][blob[start:blob.index(b'\0', start)].decode()] = blob[pos:pos+size]
            pos = (pos + size + 3) & ~3
        elif tag == 9:
            return result
        elif tag != 4:
            raise ValueError('Invalid tree')
    raise ValueError('Missing end marker')

for line in (root/'SHA256SUMS').read_text().splitlines():
    expected, path = line.split()
    if digest((root/path).read_bytes()) != expected:
        raise ValueError(path)
trees = []
print('# RE900XD V1 and RE6000XD V1 vendor comparison')
for path in sorted((root/'firmware').glob('RE*.zip'), reverse=True):
    with ZipFile(path) as archive:
        name, = [n for n in archive.namelist() if n.endswith('.bin')]
        data = archive.read(name)
    print(f'\n## {name}\n\n{len(data):,} bytes, SHA-256 `{digest(data)}`')
    found = {}
    for match in re.finditer(bytes.fromhex('d00dfeed'), data):
        offset = match.start()
        length, = unpack_from('>I', data, offset+4)
        if length in (8504, 17698):
            blob = data[offset:offset+length]
            found[length] = blob
            print(f'\nTree at byte {offset:,}, {length:,} bytes, SHA-256 `{digest(blob)}`')
    trees.append(found)
if len(trees)!=2 or trees[0]!=trees[1] or set(trees[0])!={8504,17698}:
    raise ValueError('Unexpected device trees')
print('\nBoth selected trees match byte for byte. The complete firmware images differ.')
stock = partitions(trees[0][17698])
src = (root/'reference/mt7986b-tplink-re6000xd.dts').read_text()
upstream = {label:(int(a,16),int(b,16)) for label,a,b in re.findall(
    r'label = "([^"]+)";\s+reg = <(0x\w+) (0x\w+)>;', src)}
print('\n## Vendor partitions compared with upstream RE6000XD\n')
print('| Label | Start (bytes) | Size (bytes) | Upstream match |\n|---|---:|---:|---|')
for label,(start,size) in stock.items():
    print(f'| {label} | {start:#x} | {size:#x} | {upstream.get(label)==(start,size)} |')
if not stock or stock != upstream:
    raise ValueError('Partition differences require review')
print('\nThese are declared layouts in published files. Actual hardware and recovery remain unverified.')
