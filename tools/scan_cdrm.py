"""Decompresses every CDRM stream in the given tiger files and lists Scaleform movies (with fonts) and
other interesting payloads.

    python tools/scan_cdrm.py title.000 patch.000 ...   -> work/cdrm_movies.json
"""
import json, mmap, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cdrm, find_movies, tiger  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    out = []
    for name in sys.argv[1:]:
        path = os.path.join(tiger.GAME, name + '.tiger')
        with open(path, 'rb') as f:
            m = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
            n = bad = 0
            pos = m.find(b'CDRM')
            while pos != -1:
                if pos % 16 == 0:
                    try:
                        u = cdrm.decompress(memoryview(m)[pos:])
                        n += 1
                        for mt in re.finditer(rb'(GFX|CFX|FWS|CWS)[\x06-\x0b]', u):
                            try:
                                fonts = find_movies.movie_fonts(u[mt.start():])
                            except Exception:  # noqa: BLE001
                                continue
                            if fonts:
                                rec = {'file': name, 'cdrm': pos, 'size': len(u), 'movie_at': mt.start(), 'fonts': fonts}
                                out.append(rec)
                                print(rec, flush=True)
                    except Exception:  # noqa: BLE001
                        bad += 1
                pos = m.find(b'CDRM', pos + 4)
            print(name, n, 'streams', bad, 'bad', flush=True)
    json.dump(out, open(os.path.join(ROOT, 'work', 'cdrm_movies.json'), 'w'), indent=0)


if __name__ == '__main__':
    main()
