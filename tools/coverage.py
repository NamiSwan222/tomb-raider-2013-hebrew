"""Coverage check for Tomb Raider (2013): every English string needs Hebrew with the same markup.

    python tools/coverage.py [--list]

Per id: same multiset of `[codes]`, `%` tokens, `<font`/`</font>`, line breaks, same number of `<` and `>`,
no U+FFFD, Hebrew letters. translation/keep.json = ids that stay English (legal documents).
"""
import collections, json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HEB = re.compile(r'[֐-׿]')


def marks(s):
    return (collections.Counter(re.findall(r'\[[A-Za-z0-9_.]+\]', s)), collections.Counter(re.findall(r'%[0-9.]*[a-z]?', s)),
            s.count('<font'), s.count('</font>'), s.count('\n'), s.count('<'), s.count('>'))


def main():
    en = json.load(open(os.path.join(ROOT, 'work', 'en', 'strings.json'), encoding='utf-8'))
    p = os.path.join(ROOT, 'translation', 'he', 'strings.json')
    he = json.load(open(p, encoding='utf-8')) if os.path.exists(p) else {}
    kp = os.path.join(ROOT, 'translation', 'keep.json')
    keep = set(json.load(open(kp, encoding='utf-8')).get('ids', [])) if os.path.exists(kp) else set()
    done, missing, broken = 0, [], []
    for r in en:
        i, src = r['id'], r['en']
        if i in keep:
            done += 1
            continue
        h = he.get(i)
        if not h:
            missing.append(i)
        elif marks(src) != marks(h):
            broken.append((i, 'markup'))
        elif '�' in h:
            broken.append((i, 'U+FFFD'))
        elif not HEB.search(h):
            broken.append((i, 'no Hebrew'))
        else:
            done += 1
    for i, w in broken[:50]:
        print('BROKEN', i, w)
    if '--list' in sys.argv:
        for i in missing:
            print('MISSING', i)
    print(f'coverage: {done}/{len(en)} = {100 * done / len(en):.2f}%  missing {len(missing)}  broken {len(broken)}')
    sys.exit(0 if not missing and not broken else 1)


if __name__ == '__main__':
    main()
