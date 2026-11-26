"""Build the Hebrew pack data for Tomb Raider (2013).

    python tools/build.py [--allow-missing] [--width N]

work/pack/files/ (shipped as is):
  faultrep.dll                        launcher-only proxy (tools/proxy)
  tirgumim/he/tirgumim.cfg            redirect + overlay list for the proxy
  tirgumim/he/*.ovl                   subtitle blocks rewritten in place (same length) per archive file,
                                      and the patch3 index with the new entries
work/build/patch3.append              appended by the launcher to a copy of patch3.000.tiger
                                      (-> tirgumim/he/patch3.000.tiger, opened instead of the original):
                                      Hebrew locals.bin, the font library section with Hebrew glyphs (CDRM),
                                      and a copy of the DRM that lists that section, pointing at it.
Subtitle blocks hold every language; the English slot gets the Hebrew, the other slots are emptied and the
last one padded with spaces so the block keeps its size.
"""
import argparse, json, os, re, shutil, struct, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'life-is-strange', 'tools'))
import cdrm, extract, font3, rtl, subs, swf, tiger  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, 'work')
FONTS = os.path.join(ROOT, 'tools', 'bin', 'fonts')
FONTLIB_DRM = 0x7231FDEC
FONT_SOURCE = {b'DIN-Bold\0': 'Rubik-Bold.ttf', b'Arial\0': 'Rubik-Regular.ttf', b'OCRB\0': 'Rubik-Regular.ttf',
               b'Eurostile Next LT Pro\0': 'Rubik-Medium.ttf', b'Times New Roman\0': 'FrankRuhl-Medium.ttf',
               b'pixelmix\0': 'Rubik-Regular.ttf'}
PATCH3 = 'patch3.000.tiger'
PATCH3_ID = 69
ALIGN = 0x800


def pad_to(b, n=ALIGN):
    return b + b'\0' * ((-len(b)) % n)


def build_locals(raw, he_vis, prefix):
    lang, n1, n2, strings = extract.parse_locals(raw)
    head = raw[:12 + 4 * n1]
    body = bytearray()
    start = len(head) + 4 * n2
    offs = []
    for i, s in enumerate(strings):
        t = he_vis.get(f'{prefix}|{i}', s)
        if t is None:
            offs.append(0)
            continue
        offs.append(start + len(body))
        body += t.encode('utf-8') + b'\0'
    return head + struct.pack(f'<{n2}I', *offs) + bytes(body)


def rewrite_block(block, text):
    ents = subs.parse_block(block)
    out = []
    for lang, codes, t in ents:
        out.append([lang, codes.encode('latin-1'), text.encode('utf-8') if lang == 0 else b''])
    data = lambda: b''.join(str(l).encode() + b'\r' + c + t + b'\r' for l, c, t in out)  # noqa: E731
    # drop other-language entries while the Hebrew does not fit (short blocks with few languages)
    while len(data()) > len(block) and any(e[0] != 0 for e in out):
        out.remove(next(e for e in reversed(out) if e[0] != 0))
    short = len(block) - len(data())
    if short < 0:
        raise ValueError('Hebrew subtitle does not fit its block')
    others = [i for i in range(len(out)) if out[i][0] != 0]
    if others:
        out[others[-1]][2] = b' ' * short
    else:
        en = next(e for e in out if e[0] == 0)
        en[2] = en[2] + b' ' * short  # trailing spaces, not drawn
    b = data()
    assert len(b) == len(block)
    return b


def write_overlay(path, patches):
    with open(path, 'wb') as f:
        for off, b in sorted(patches):
            f.write(struct.pack('<QI', off, len(b)) + b)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--allow-missing', action='store_true')
    ap.add_argument('--width', type=int, default=0, help='subtitle line width in characters (0 = game wraps)')
    a = ap.parse_args()
    if not a.allow_missing and subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'coverage.py')]).returncode:
        sys.exit('coverage is not 100%: not building')
    he = json.load(open(os.path.join(ROOT, 'translation', 'he', 'strings.json'), encoding='utf-8'))
    vis = {k: rtl.visual(v, width=a.width if k.startswith('S|') else 0) for k, v in he.items()}
    pack = os.path.join(WORK, 'pack')
    build = os.path.join(WORK, 'build')
    shutil.rmtree(pack, ignore_errors=True)
    shutil.rmtree(build, ignore_errors=True)
    data = os.path.join(pack, 'files', 'tirgumim', 'he')
    os.makedirs(data)
    os.makedirs(build)
    ixs = tiger.all_indexes()

    # 1. subtitles: in-place overlays per archive part file
    blocks = json.load(open(os.path.join(WORK, 'en', 'subtitle_blocks.json'), encoding='utf-8'))
    per_file = {}
    for b in blocks:
        h = vis.get(extract.sub_id(b['en']))
        if not h:
            continue
        fn = f"{b['archive']}.{b['part']:03d}.tiger"
        with open(os.path.join(tiger.GAME, fn), 'rb') as f:
            f.seek(b['offset'])
            raw = f.read(b['length'])
        per_file.setdefault(fn, []).append((b['offset'], rewrite_block(raw, h)))
    cfg = ['TIRGUMIM-TR 1', f'redirect {PATCH3}={PATCH3}']
    for fn, patches in sorted(per_file.items()):
        name = fn.replace('.tiger', '.ovl')
        write_overlay(os.path.join(data, name), patches)
        cfg.append(f'overlay {fn}={name}')
        print(fn, len(patches), 'subtitle blocks')

    # 2. locals.bin: the supplementary table (patch3, L|) and the main table (M|, patch2: menus and HUD)
    lix, le = tiger.find(ixs, tiger.name_hash(extract.LOCALS), extract.ENGLISH_BIT)
    assert os.path.basename(lix['path']).lower() == PATCH3, lix['path']
    locals_he = build_locals(tiger.read_entry(lix, le), vis, 'L')
    mix, me = extract.main_locals(ixs)
    main_he = build_locals(tiger.read_entry(mix, me), vis, 'M')

    # 3. font library section with Hebrew glyphs
    dix, de = tiger.find(ixs, FONTLIB_DRM)
    drm = bytearray(tiger.read_entry(dix, de))
    nsec = struct.unpack_from('<I', drm, 24)[0]
    hl = 32 + 20 * nsec + struct.unpack_from('<I', drm, 4)[0] + struct.unpack_from('<I', drm, 8)[0]
    k = None
    for i in range(nsec):
        size, typ = struct.unpack_from('<IB', drm, 32 + 20 * i)
        if typ == 7 and size > 100000:
            k = i
    loc = list(struct.unpack_from('<4I', drm, hl + 16 * k))
    aid = (loc[1] >> 4) & 0x7F
    src_ix = next(x for x in ixs if x['id'] == aid and '_' not in os.path.basename(x['path']))
    with open(tiger.part_path(src_ix, loc[1] & 0xF), 'rb') as f:
        f.seek(loc[1] & ~0x7FF)
        sec = cdrm.decompress(f.read(loc[2]))
    glen = struct.unpack_from('<I', sec, 0)[0]
    gfx, trail = sec[4:4 + glen], sec[4 + glen:]
    head, tags = swf.parse(gfx)
    chars = {ord(c) for v in vis.values() for c in v}
    for t in tags:
        if t[0] == 75:
            fo = font3.parse(t[1])
            src = FONT_SOURCE.get(fo['name'])
            if src:
                added = font3.add_glyphs(fo, os.path.join(FONTS, src), chars)
                print(' ', fo['name'].rstrip(b'\0').decode(), '+', len(added), 'glyphs from', src)
                t[1] = font3.build(fo)
    new_gfx = swf.write(head, tags)
    # the section ends with padding after the movie; without it the game crashes
    new_sec = struct.pack('<I', len(new_gfx)) + new_gfx + trail
    sec_cdrm = cdrm.compress_stored(new_sec)

    # 4. patch3 copy: append data, new index (overlay on the copy's header)
    p3 = os.path.join(tiger.GAME, PATCH3)
    base = os.path.getsize(p3)
    end = base + (-base % ALIGN)
    app = bytearray(b'\0' * (end - base))
    packed = lambda off: off | (PATCH3_ID << 4)  # noqa: E731

    def put(b):
        nonlocal app
        off = base + len(app)
        assert off % ALIGN == 0
        app += pad_to(b)
        return off
    locals_off = put(locals_he)
    sec_off = put(sec_cdrm)
    open(os.path.join(build, 'patch3.append'), 'wb').write(bytes(app))
    p3ix = tiger.read_index(p3)
    ents = []
    for e in p3ix['entries']:
        if e['hash'] == le['hash'] and e['locale'] == le['locale']:
            ents.append((e['hash'], e['locale'], len(locals_he), packed(locals_off)))
        else:
            ents.append((e['hash'], e['locale'], e['size'], e['packed']))
    table = b''.join(struct.pack('<IIII', *x) for x in ents)
    write_overlay(os.path.join(data, 'patch3.ovl'), [(52, table)])
    cfg.append(f'overlay {PATCH3}=patch3.ovl')

    # 5. the font DRM stays where it is (an archive index entry can only point into its own archive, and a
    # DRM moved to another archive fails to load): its section k is pointed at our CDRM in the patch3 copy
    # (section locators may name any archive)
    dfile = os.path.basename(tiger.part_path(dix, de['part']))
    dpatches = [(de['offset'] + 32 + 20 * k, struct.pack('<I', len(new_sec))),
                (de['offset'] + hl + 16 * k + 4, struct.pack('<II', packed(sec_off), len(sec_cdrm)))]

    # 6. main string table: written in place over the locals.bin entries of the same archive that end where
    # the English one's run of locals entries ends (other languages' tables are overwritten while Hebrew is
    # on), and the English index entry pointed at it
    mfile = os.path.basename(tiger.part_path(mix, me['part']))
    run = sorted((e for e in mix['entries'] if e['hash'] == me['hash'] and e['part'] == me['part']), key=lambda e: e['offset'])
    limit = run[-1]['offset'] + run[-1]['size']
    start = max(e['offset'] for e in run if e['offset'] + len(main_he) <= limit)
    k_me = mix['entries'].index(me)
    mpatches = [(start, main_he), (52 + 16 * k_me, struct.pack('<IIII', me['hash'], me['locale'], len(main_he), start | (me['packed'] & 0x7FF)))]
    print(f'main table {len(main_he)} bytes at {mfile} {start:#x} (English was {me["size"]} at {me["offset"]:#x})')
    assert dfile != mfile and dfile not in per_file and mfile not in per_file
    for fn, patches in ((dfile, dpatches), (mfile, mpatches)):
        name = fn.replace('.tiger', '.ovl')
        write_overlay(os.path.join(data, name), patches)
        cfg.append(f'overlay {fn}={name}')
    with open(os.path.join(data, 'tirgumim.cfg'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(cfg) + '\n')
    shutil.copy(os.path.join(WORK, 'files', 'faultrep.dll'), os.path.join(pack, 'files', 'faultrep.dll'))
    old = os.path.join(pack, 'files', 'version.dll')  # the proxy's old name (never loaded: see tools/proxy)
    if os.path.exists(old):
        os.remove(old)
    print('patch3 append', len(app), 'bytes; locals', len(locals_he), '; font section', len(new_sec))


if __name__ == '__main__':
    main()
