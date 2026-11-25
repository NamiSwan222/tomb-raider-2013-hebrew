"""Tomb Raider (2013) English text -> work/en/strings.json [{id, en}] in game order.

    python tools/subs.py scan && python tools/extract.py

L|<n>  : locals.bin (menus, HUD, documents, skills, multiplayer), English entry of the winning archive
S|<h>  : subtitle line text (without its leading [codes]); h = first 12 hex of sha1(English text).
         The same English line in several blocks/archives is translated once.
"""
import hashlib, json, os, struct, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tiger  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCALS = 'pc-w\\local\\locals.bin'
ENGLISH_BIT = 0x1


def parse_locals(d):
    lang, n1, n2 = struct.unpack_from('<3I', d, 0)
    offs = struct.unpack_from(f'<{n2}I', d, 12 + 4 * n1)
    return lang, n1, n2, [d[o:d.index(b'\0', o)].decode('utf-8') if o else None for o in offs]


def sub_id(text):
    return 'S|' + hashlib.sha1(text.encode('utf-8')).hexdigest()[:12]


def main():
    ixs = tiger.all_indexes()
    ix, e = tiger.find(ixs, tiger.name_hash(LOCALS), ENGLISH_BIT)
    lang, n1, n2, strings = parse_locals(tiger.read_entry(ix, e))
    rows = [{'id': f'L|{i}', 'en': s} for i, s in enumerate(strings) if s and any(c.isalpha() for c in s)]
    blocks = json.load(open(os.path.join(ROOT, 'work', 'en', 'subtitle_blocks.json'), encoding='utf-8'))
    seen = set()
    for b in blocks:
        t = b['en']
        if t in seen or not any(c.isalpha() for c in t):
            continue
        seen.add(t)
        rows.append({'id': sub_id(t), 'en': t})
    json.dump(rows, open(os.path.join(ROOT, 'work', 'en', 'strings.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print(len(rows), 'strings', sum(len(r['en'].split()) for r in rows), 'words')


if __name__ == '__main__':
    main()
