"""Subtitle blocks inside Tomb Raider (2013) sound/cinematic data.

A block is: u32 length, then `length` bytes of `<lang id>\\r<[codes]text>\\r` entries for every language
(0 English, 1 French, 2 German, 3 Italian, 4 Spanish, 5 Japanese, 6 Portuguese, 7 Polish, 9 Russian,
10 Czech, 11 Dutch, 13 Arabic, 14 Korean, 15 Chinese...), followed by a NUL byte.

    python tools/subs.py scan     -> work/en/subtitles.json  [{key, archive, offset, length, en, codes}]

key = sha1 of the English line + its block's other-language texts (stable id across duplicate copies).
"""
import hashlib, json, mmap, os, re, struct, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tiger  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
START = re.compile(rb'(?<=[\x00-\xff]{4})\d{1,2}\r\[')
ENTRY = re.compile(rb'(\d{1,2})\r(\[[A-Za-z0-9]*\])?([^\r]*)\r', re.S)


def parse_block(b):
    """-> list of (lang, codes, text) or None if b is not a well-formed block."""
    out, p = [], 0
    while p < len(b):
        m = ENTRY.match(b, p)
        if not m:
            return None
        out.append((int(m.group(1)), (m.group(2) or b'').decode('latin-1'), m.group(3)))
        p = m.end()
    return out


def scan_file(path):
    with open(path, 'rb') as f:
        m = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        last_end = -1
        for mt in START.finditer(m):
            s = mt.start()
            if s < last_end:
                continue
            L = struct.unpack_from('<I', m, s - 4)[0]
            if not (8 <= L < 200000) or s + L >= len(m) or m[s + L - 1] != 13 or m[s + L] != 0:
                continue
            ents = parse_block(m[s:s + L])
            if not ents or not any(lang == 0 for lang, _, _ in ents):
                continue
            last_end = s + L
            yield s, L, ents


def main():
    rows = []
    for a in tiger.ARCHIVES:
        n = 0
        for part in range(10):
            p = os.path.join(tiger.GAME, f'{a}.{part:03d}.tiger')
            if not os.path.exists(p) or os.path.getsize(p) < 100:
                continue
            for s, L, ents in scan_file(p):
                en = next(t for lang, _, t in ents if lang == 0)
                codes = next(c for lang, c, _ in ents if lang == 0)
                text = en.decode('utf-8', 'replace')
                rows.append({'archive': a, 'part': part, 'offset': s, 'length': L, 'en': text, 'codes': codes,
                             'langs': [lang for lang, _, _ in ents]})
                n += 1
        print(a, n, 'blocks')
    os.makedirs(os.path.join(ROOT, 'work', 'en'), exist_ok=True)
    json.dump(rows, open(os.path.join(ROOT, 'work', 'en', 'subtitle_blocks.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    uniq = sorted({r['en'] for r in rows})
    print(len(rows), 'blocks,', len(uniq), 'unique English lines,', sum(len(u.split()) for u in uniq), 'words')


if __name__ == '__main__':
    main()
