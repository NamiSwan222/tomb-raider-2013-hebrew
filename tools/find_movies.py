"""Finds Scaleform movies (GFX/CFX) in the winning DRM files and lists their fonts.

    python tools/find_movies.py [archive ...]   -> work/movies.json
"""
import json, os, re, struct, sys, zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cdrm, tiger  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def movie_fonts(g):
    """Font names from DefineFont2/3 (48/75) and DefineCompactedFont (1005) tags."""
    sig = g[:3]
    if sig in (b'CFX', b'CWS'):
        g = (b'GFX' if sig == b'CFX' else b'FWS') + g[3:8] + zlib.decompressobj().decompress(g[8:])
    ln = struct.unpack_from('<I', g, 4)[0]
    nbits = g[8] >> 3
    p = 8 + (5 + 4 * nbits + 7) // 8 + 4
    fonts = []
    while p < min(len(g), ln):
        cl = struct.unpack_from('<H', g, p)[0]
        code, L = cl >> 6, cl & 0x3f
        hl = 2
        if L == 0x3f:
            L = struct.unpack_from('<I', g, p + 2)[0]
            hl = 6
        body = g[p + hl:p + hl + L]
        if code in (48, 75):
            nl = body[4]
            fonts.append((code, struct.unpack_from('<H', body, 0)[0], body[5:5 + nl].decode('latin-1'),
                          struct.unpack_from('<H', body, 5 + nl)[0]))
        elif code == 1005:
            e = body.index(b'\0', 2)
            fonts.append((code, struct.unpack_from('<H', body, 0)[0], body[2:e].decode('latin-1'), None))
        elif code == 0:
            break
        p += hl + L
    return fonts


def main():
    archives = sys.argv[1:] or ['title', 'patch', 'patch2', 'patch3', 'bigfile', 'title_ENGLISH', 'patch_ENGLISH']
    out = []
    for a in archives:
        ix = tiger.read_index(os.path.join(tiger.GAME, a + '.000.tiger'))
        for e in ix['entries']:
            try:
                d = tiger.read_entry(ix, e)
            except OSError:
                continue
            u = d
            if cdrm.is_cdrm(d):
                try:
                    u = cdrm.decompress(d)
                except Exception as x:  # noqa: BLE001
                    print('ERR', a, hex(e['hash']), x)
                    continue
            for m in re.finditer(rb'(GFX|CFX|FWS|CWS)[\x06-\x0b]', u):
                i = m.start()
                try:
                    fonts = movie_fonts(u[i:])
                except Exception:  # noqa: BLE001
                    continue
                if fonts:
                    out.append({'archive': a, 'hash': e['hash'], 'locale': e['locale'], 'pos': i, 'fonts': fonts})
                    print(a, hex(e['hash']), hex(e['locale']), i, fonts[:8])
    json.dump(out, open(os.path.join(ROOT, 'work', 'movies.json'), 'w'), indent=0)


if __name__ == '__main__':
    main()
