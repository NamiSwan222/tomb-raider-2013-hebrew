"""Diagnostics: count CDRM entries and signatures in decompressed data of one archive."""
import collections, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cdrm, tiger  # noqa: E402

a = sys.argv[1]
limit = int(sys.argv[2]) if len(sys.argv) > 2 else 10**9
ix = tiger.read_index(os.path.join(tiger.GAME, a + '.000.tiger'))
c = collections.Counter()
hits = []
for e in ix['entries'][:limit]:
    try:
        d = tiger.read_entry(ix, e)
    except OSError:
        c['oserr'] += 1
        continue
    c['cdrm' if cdrm.is_cdrm(d) else 'raw:' + repr(d[:4])] += 1
    parts = []
    for m in re.finditer(rb'CDRM', d):
        try:
            parts.append(cdrm.decompress(d[m.start():]))
        except Exception:  # noqa: BLE001
            c['bad cdrm'] += 1
    u = b''.join(parts) if parts else d
    for sig in (b'GFX', b'CFX', b'FWS', b'CWS', b'DefineFont', b'font', b'Font'):
        n = u.count(sig)
        if n:
            c[sig] += 1
            if sig in (b'GFX', b'CFX', b'FWS', b'CWS') and len(hits) < 30:
                i = u.find(sig)
                hits.append((hex(e['hash']), e['size'], len(u), sig, i, u[i:i + 12]))
print(c.most_common(30))
for h in hits:
    print(h)
