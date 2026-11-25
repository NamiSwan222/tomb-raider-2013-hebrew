"""Logical Hebrew -> left-to-right visual order for Tomb Raider's Scaleform UI (no bidi in the engine;
the game's own Arabic text is stored the same way).

    visual(s, width=0, brk='\\n')

* Real line breaks are kept; lines longer than `width` (0 = never) are wrapped first, in logical order.
* Hebrew and neutral runs are reversed with mirrored brackets (so `<coughing>` sound notes stay in < >);
  Latin words, numbers, `[codes]`, `%s` and `<font ...>`/`</font>` spans stay left-to-right. The inside of a
  font span is converted on its own and the span is placed as one unit.
"""
import re

HEB = re.compile(r'[֐-׿יִ-ﭏ]')
FONT = re.compile(r'<font[^>]*>(.*?)</font>', re.S)
TOKEN = re.compile(r'﷐\d+﷑|\[[A-Za-z0-9_.]+\]|%[0-9.]*[a-z%]?|[-]'
                   r'|[A-Za-z0-9À-ɏ@#$]+(?:[.,:\'’/_\-+]+[A-Za-z0-9À-ɏ]+)*'
                   r'|[֐-׿יִ-ﭏ]+(?:["\'׳״][֐-׿]+)*[\'׳]?|\s+|.', re.S)
MIRROR = {'(': ')', ')': '(', '[': ']', ']': '[', '{': '}', '}': '{', '<': '>', '>': '<', '«': '»', '»': '«'}


def kind(t):
    if t.startswith('﷐'):
        return 'F'
    if HEB.search(t):
        return 'R'
    if t.isspace():
        return 'S'
    if (t.startswith('[') and t.endswith(']') and len(t) > 2) or t.startswith('%') or re.match(r'[A-Za-z0-9À-ɏ@#$-]', t):
        return 'L'
    return 'N'


def visual_line(line, spans=None):
    if not HEB.search(line) and not spans:
        return line
    toks = [(t, kind(t)) for t in TOKEN.findall(line)]
    runs = []
    i = 0
    while i < len(toks):
        t, k = toks[i]
        if k == 'L':
            j, last = i + 1, i
            while j < len(toks) and toks[j][1] not in ('R', 'F'):
                if toks[j][1] == 'L':
                    last = j
                j += 1
            runs.append((True, ''.join(x for x, _ in toks[i:last + 1])))
            i = last + 1
        else:
            runs.append((False, t))
            i += 1
    out = []
    for ltr, t in reversed(runs):
        if ltr:
            out.append(t)
        elif t.startswith('﷐'):
            out.append(spans[int(t[1:-1])])
        elif t in MIRROR:
            out.append(MIRROR[t])
        elif len(t) > 1 and not t.isspace():
            out.append(t[::-1])
        else:
            out.append(t)
    return ''.join(out)


def wrap(line, width):
    plain = lambda s: re.sub(r'<font[^>]*>|</font>|\[[A-Za-z0-9_.]+\]', '', s)  # noqa: E731
    if width <= 0 or len(plain(line)) <= width:
        return [line]
    lines, cur = [], ''
    for w in line.split(' '):
        cand = w if not cur else cur + ' ' + w
        if cur and len(plain(cand)) > width:
            lines.append(cur)
            cur = w
        else:
            cur = cand
    if cur:
        lines.append(cur)
    return lines


def convert(line):
    spans = []

    def keep(m):
        spans.append(m.group(0)[:m.start(1) - m.start(0)] + visual_line(m.group(1)) + '</font>')
        return f'﷐{len(spans) - 1}﷑'
    line2 = FONT.sub(keep, line)
    return visual_line(line2, spans)


def visual(s, width=0, brk='\n'):
    if not HEB.search(s):
        return s
    out = []
    for para in s.split('\n'):
        parts = wrap(para, width) if HEB.search(para) else [para]
        out.append(brk.join(convert(p) for p in parts))
    return '\n'.join(out)


if __name__ == '__main__':
    for t in ['<משתעלת>', 'רות\' (בקשר): לארה, את שומעת?', 'הרגי 25 אויבים.', '[c2i1d3.5]שלום', 'מצאי <font color="#FAA02D">שריד עתיק</font> במערה.',
              'נשארו %s שניות', 'שורה א\nשורה ב']:
        print(t, ' => ', visual(t))
