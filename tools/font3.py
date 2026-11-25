"""SWF DefineFont3 (tag 75): parse, add glyphs from a TrueType font, rebuild.

Glyph coordinates are in 1/20 of a 1024-unit EM (20480 per EM), y down. Glyphs are kept sorted by code
(the code table must be ascending); the font library movie has no static text that indexes glyphs.
"""
import struct


class Bits:
    def __init__(self, d, p=0):
        self.d, self.bit = d, p * 8

    def u(self, n):
        v = 0
        for _ in range(n):
            v = (v << 1) | ((self.d[self.bit >> 3] >> (7 - (self.bit & 7))) & 1)
            self.bit += 1
        return v

    def s(self, n):
        v = self.u(n)
        return v - (1 << n) if n and v >> (n - 1) else v

    def align(self):
        self.bit = (self.bit + 7) & ~7
        return self.bit >> 3


class BitW:
    def __init__(self):
        self.out = bytearray()
        self.acc = 0
        self.n = 0

    def u(self, v, n):
        for i in range(n - 1, -1, -1):
            self.acc = (self.acc << 1) | ((v >> i) & 1)
            self.n += 1
            if self.n == 8:
                self.out.append(self.acc)
                self.acc = self.n = 0

    def s(self, v, n):
        self.u(v & ((1 << n) - 1), n)

    def flush(self):
        if self.n:
            self.out.append(self.acc << (8 - self.n))
            self.acc = self.n = 0
        return bytes(self.out)


def sbits(*vals):
    """Bits needed to store every value as a signed number."""
    m = 1
    for v in vals:
        v = int(v)
        n = (v.bit_length() if v >= 0 else (-v - 1).bit_length()) + 1
        m = max(m, n)
    return m


def read_rect(d, p):
    b = Bits(d, p)
    n = b.u(5)
    r = [b.s(n) for _ in range(4)]
    return r, b.align()


def write_rect(xmin, xmax, ymin, ymax):
    n = sbits(xmin, xmax, ymin, ymax)
    w = BitW()
    w.u(n, 5)
    for v in (xmin, xmax, ymin, ymax):
        w.s(v, n)
    return w.flush()


def parse(body):
    f = {}
    f['id'], f['flags'], f['lang'], nl = struct.unpack_from('<HBBB', body, 0)
    f['name'] = body[5:5 + nl]
    p = 5 + nl
    n = struct.unpack_from('<H', body, p)[0]; p += 2
    wide_off = f['flags'] & 0x08
    wide_codes = f['flags'] & 0x04
    assert wide_codes, 'expects WideCodes'
    base = p
    fmt = '<I' if wide_off else '<H'
    sz = 4 if wide_off else 2
    offs = [struct.unpack_from(fmt, body, p + i * sz)[0] for i in range(n)]
    p += n * sz
    code_off = struct.unpack_from(fmt, body, p)[0]
    shapes = []
    for i in range(n):
        a = base + offs[i]
        b = base + (offs[i + 1] if i + 1 < n else code_off)
        shapes.append(body[a:b])
    p = base + code_off
    codes = list(struct.unpack_from(f'<{n}H', body, p)); p += 2 * n
    f['has_layout'] = bool(f['flags'] & 0x80)
    if f['has_layout']:
        f['ascent'], f['descent'], f['leading'] = struct.unpack_from('<HHh', body, p); p += 6
        f['adv'] = list(struct.unpack_from(f'<{n}h', body, p)); p += 2 * n
        f['bounds'] = []
        for _ in range(n):
            start = p
            _, p = read_rect(body, p)
            f['bounds'].append(body[start:p])
        nk = struct.unpack_from('<H', body, p)[0]; p += 2
        f['kerning'] = body[p:p + 6 * nk]; f['nk'] = nk; p += 6 * nk
    f['tail'] = body[p:]
    f['shapes'], f['codes'] = shapes, codes
    return f


def build(f):
    n = len(f['codes'])
    shapes = f['shapes']
    total = sum(map(len, shapes))
    wide = (2 * n + 2 + total) > 0xFFFF
    flags = (f['flags'] | 0x08) if wide else (f['flags'] & ~0x08)
    sz = 4 if wide else 2
    fmt = '<I' if wide else '<H'
    out = bytearray(struct.pack('<HBBB', f['id'], flags, f['lang'], len(f['name'])) + f['name'])
    out += struct.pack('<H', n)
    table = (n + 1) * sz
    pos = table
    offs = []
    for s in shapes:
        offs.append(pos)
        pos += len(s)
    out += b''.join(struct.pack(fmt, o) for o in offs) + struct.pack(fmt, pos)
    out += b''.join(shapes)
    out += struct.pack(f'<{n}H', *f['codes'])
    if f['has_layout']:
        out += struct.pack('<HHh', f['ascent'], f['descent'], f['leading'])
        out += struct.pack(f'<{n}h', *f['adv'])
        out += b''.join(f['bounds'])
        out += struct.pack('<H', f['nk']) + f['kerning']
    out += f['tail']
    return bytes(out)


def shape_bytes(contours):
    """contours: [(sx, sy, [('L', x, y) | ('Q', cx, cy, x, y)])] absolute twips-in-EM coordinates.
    SHAPE with NumFillBits=1, NumLineBits=0; each contour starts with a move (fill style 0 = 1)."""
    w = BitW()
    w.u(1, 4)  # NumFillBits
    w.u(0, 4)  # NumLineBits
    first = True
    x = y = 0
    for sx, sy, segs in contours:
        # StyleChangeRecord: TypeFlag 0, NewStyles 0, LineStyle 0, FillStyle1 first?, FillStyle0 0, MoveTo 1
        w.u(0, 1); w.u(0, 1); w.u(0, 1); w.u(0, 1); w.u(1 if first else 0, 1); w.u(1, 1)
        mb = sbits(sx, sy)
        w.u(mb, 5); w.s(sx, mb); w.s(sy, mb)
        if first:
            w.u(1, 1)  # FillStyle0 = 1 (as Flash writes font glyphs)
            first = False
        x, y = sx, sy
        pts = list(segs)
        last = pts[-1] if pts else None
        if last and (last[-2], last[-1]) != (sx, sy):
            pts.append(('L', sx, sy))
        for s in pts:
            if s[0] == 'L':
                dx, dy = s[1] - x, s[2] - y
                if dx == 0 and dy == 0:
                    continue
                nb = max(sbits(dx, dy), 2)
                w.u(1, 1); w.u(1, 1); w.u(nb - 2, 4)
                if dx != 0 and dy != 0:
                    w.u(1, 1); w.s(dx, nb); w.s(dy, nb)
                elif dx == 0:
                    w.u(0, 1); w.u(1, 1); w.s(dy, nb)
                else:
                    w.u(0, 1); w.u(0, 1); w.s(dx, nb)
                x, y = s[1], s[2]
            else:
                cdx, cdy, adx, ady = s[1] - x, s[2] - y, s[3] - s[1], s[4] - s[2]
                nb = max(sbits(cdx, cdy, adx, ady), 2)
                w.u(1, 1); w.u(0, 1); w.u(nb - 2, 4)
                w.s(cdx, nb); w.s(cdy, nb); w.s(adx, nb); w.s(ady, nb)
                x, y = s[3], s[4]
    w.u(0, 6)  # EndShapeRecord
    return w.flush()


def shape_bounds(data):
    """(xmin, ymin, xmax, ymax) of a glyph SHAPE (NumFillBits/NumLineBits from its first byte)."""
    b = Bits(data)
    nf, nl = b.u(4), b.u(4)
    x = y = 0
    xs, ys = [], []
    while True:
        if b.u(1) == 0:
            flags = b.u(5)
            if flags == 0:
                break
            if flags & 1:
                n = b.u(5); x = b.s(n); y = b.s(n); xs.append(x); ys.append(y)
            if flags & 2:
                b.u(nf)
            if flags & 4:
                b.u(nf)
            if flags & 8:
                b.u(nl)
            if flags & 16:
                raise ValueError('new styles in a glyph')
        elif b.u(1) == 1:
            n = b.u(4) + 2
            if b.u(1):
                x += b.s(n); y += b.s(n)
            elif b.u(1):
                y += b.s(n)
            else:
                x += b.s(n)
            xs.append(x); ys.append(y)
        else:
            n = b.u(4) + 2
            x += b.s(n); y += b.s(n); xs.append(x); ys.append(y)
            x += b.s(n); y += b.s(n); xs.append(x); ys.append(y)
    return (min(xs), min(ys), max(xs), max(ys)) if xs else (0, 0, 0, 0)


def add_glyphs(f, ttf_path, codes, cap_ratio=None, ref_code=ord('H')):
    """Adds the missing `codes` from a TrueType font; scale so that the source 'H' height matches this font's
    'H' (or cap_ratio * EM)."""
    from fontTools.ttLib import TTFont
    from fontTools.pens.boundsPen import BoundsPen
    import sys, os
    sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'life-is-strange', 'tools'))
    import gfxfont  # ttf_contours
    tt = TTFont(ttf_path)
    cmap = tt.getBestCmap()
    gs = tt.getGlyphSet()
    bp = BoundsPen(gs)
    gs[cmap[ord('H')]].draw(bp)
    src_cap = bp.bounds[3]
    if ref_code in f['codes']:
        target_cap = -shape_bounds(f['shapes'][f['codes'].index(ref_code)])[1]  # ymin: above baseline is negative
    else:
        target_cap = (cap_ratio or 0.7) * 20480
    scale = target_cap / src_cap
    have = set(f['codes'])
    added = []
    for code in sorted(codes):
        if code in have or code not in cmap:
            continue
        name = cmap[code]
        conts = gfxfont.ttf_contours(gs, name, scale)
        data = shape_bytes(conts)
        xs = [c[0] for c in conts] + [v for c in conts for s in c[2] for v in s[1::2]]
        ys = [c[1] for c in conts] + [v for c in conts for s in c[2] for v in s[2::2]]
        rect = write_rect(min(xs), max(xs), min(ys), max(ys)) if xs else write_rect(0, 0, 0, 0)
        i = 0
        while i < len(f['codes']) and f['codes'][i] < code:
            i += 1
        f['codes'].insert(i, code)
        f['shapes'].insert(i, data)
        if f['has_layout']:
            f['adv'].insert(i, round(tt['hmtx'][name][0] * scale))
            f['bounds'].insert(i, rect)
        added.append(code)
    return added
