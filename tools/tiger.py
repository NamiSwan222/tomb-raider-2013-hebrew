"""Tomb Raider (2013) .tiger archives (TAFS v3): index, file lookup by path, extraction.

    python tools/tiger.py list [filter-hash]
    python tools/tiger.py get <path inside archive> <locale mask hex|any> <out file>

Header: 'TAFS', version 3, part count, entry count, archive id (priority: higher wins), platform[32].
Entry (16 bytes): name hash (CRC-32 MSB-first of the lower-case path), locale mask, size,
packed offset (offset = packed & ~0x7FF; packed & 0xF = part file; bits 4..10 = archive id).
"""
import os, struct, sys

GAME = r'D:\SteamLibrary\steamapps\common\Tomb Raider'
ARCHIVES = ['bigfile', 'bigfile_ENGLISH', 'title', 'title_ENGLISH', 'jcontent', 'jcontent_ENGLISH',
            'patch', 'patch_ENGLISH', 'patch2', 'patch2_ENGLISH', 'patch3']


def crc32_be(data):
    c = 0xFFFFFFFF
    for b in data:
        c ^= b << 24
        for _ in range(8):
            c = ((c << 1) ^ 0x04C11DB7) & 0xFFFFFFFF if c & 0x80000000 else (c << 1) & 0xFFFFFFFF
    return c ^ 0xFFFFFFFF


def name_hash(path):
    return crc32_be(path.lower().replace('/', '\\').encode('latin-1'))


def read_index(path):
    with open(path, 'rb') as f:
        head = f.read(52)
        magic, ver, parts, count, aid = struct.unpack_from('<4sIIII', head, 0)
        assert magic == b'TAFS' and ver == 3, path
        tab = f.read(16 * count)
    ents = []
    for i in range(count):
        h, loc, size, packed = struct.unpack_from('<IIII', tab, 16 * i)
        ents.append({'hash': h, 'locale': loc, 'size': size, 'offset': packed & ~0x7FF, 'part': packed & 0xF,
                     'packed': packed, 'archive': os.path.basename(path)})
    return {'id': aid, 'parts': parts, 'entries': ents, 'path': path}


def all_indexes(game=GAME):
    out = []
    for a in ARCHIVES:
        p = os.path.join(game, a + '.000.tiger')
        if os.path.exists(p):
            out.append(read_index(p))
    return sorted(out, key=lambda x: x['id'])


def part_path(ix, part):
    return ix['path'].replace('.000.tiger', f'.{part:03d}.tiger')


def read_entry(ix, e):
    with open(part_path(ix, e['part']), 'rb') as f:
        f.seek(e['offset'])
        return f.read(e['size'])


def find(indexes, h, locale_bit=None):
    """Winning entry (highest archive id) for hash h whose locale mask has locale_bit (None: any)."""
    best = None
    for ix in indexes:
        for e in ix['entries']:
            if e['hash'] == h and (locale_bit is None or e['locale'] & locale_bit):
                best = (ix, e)
    return best


if __name__ == '__main__':
    ixs = all_indexes()
    if sys.argv[1] == 'list':
        flt = int(sys.argv[2], 16) if len(sys.argv) > 2 else None
        for ix in ixs:
            print(ix['path'], 'id', ix['id'], 'entries', len(ix['entries']))
            for e in ix['entries']:
                if flt is not None and e['hash'] == flt:
                    print('  ', hex(e['hash']), hex(e['locale']), e['size'], hex(e['packed']))
    elif sys.argv[1] == 'get':
        h = name_hash(sys.argv[2])
        bit = None if sys.argv[3] == 'any' else int(sys.argv[3], 16)
        ix, e = find(ixs, h, bit)
        open(sys.argv[4], 'wb').write(read_entry(ix, e))
        print(ix['path'], hex(e['locale']), e['size'])
