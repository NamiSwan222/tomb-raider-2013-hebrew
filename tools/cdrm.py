"""CDRM containers (Crystal Dynamics): 'CDRM', version, block count, pad, then per block
(u32 type | uncompressed size << 8, u32 compressed size), data blocks aligned to 16 bytes.
type 1 = stored, 2 = zlib. Decompressed result is a DRM (section list) file.
"""
import struct, zlib


def is_cdrm(b):
    return b[:4] == b'CDRM'


def decompress(b):
    magic, ver, count, pad = struct.unpack_from('<4sIII', b, 0)
    assert magic == b'CDRM', magic
    heads = [struct.unpack_from('<II', b, 16 + 8 * i) for i in range(count)]
    p = 16 + 8 * count
    p = (p + 15) & ~15
    out = bytearray()
    for tu, cs in heads:
        typ, us = tu & 0xFF, tu >> 8
        blk = b[p:p + cs]
        if typ == 1:
            out += blk[:us]
        elif typ == 2:
            out += zlib.decompress(blk)
        else:
            raise ValueError(f'CDRM block type {typ}')
        p = (p + cs + 15) & ~15
    return bytes(out)


def compress_stored(data, block=0x40000):
    """CDRM with stored (type 1) blocks."""
    blocks = [data[i:i + block] for i in range(0, len(data), block)] or [b'']
    head = struct.pack('<4sIII', b'CDRM', 0, len(blocks), 0)
    head += b''.join(struct.pack('<II', 1 | (len(x) << 8), len(x)) for x in blocks)
    out = bytearray(head)
    out += b'\0' * (((len(out) + 15) & ~15) - len(out))
    for x in blocks:
        out += x
        out += b'\0' * (((len(out) + 15) & ~15) - len(out))
    return bytes(out)
