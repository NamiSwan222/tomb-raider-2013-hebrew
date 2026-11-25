# Tomb Raider (2013) – Hebrew (Tirgumim)

Full Hebrew translation of Tomb Raider (2013, Steam 203160): all subtitles (cinematics, dialogue, radio,
recordings and documents read aloud, enemy chatter), menus, options, HUD, skills and upgrades, objectives,
achievements, multiplayer. The Square Enix privacy notices and terms of service stay in English. Hebrew is
active only when the game is started from the Tirgumim launcher ("שחק בעברית"); a Steam start stays English.

## How it works
- `version.dll` (tools/proxy, 32-bit): the game loads it from its folder; all calls go to the system
  `version.dll`. Only with `-tirgumim-he` on the command line (the launcher starts
  `steam -applaunch 203160 -tirgumim-he`) it reads `tirgumim/he/tirgumim.cfg` and:
  - opens `tirgumim/he/patch3.000.tiger` instead of `patch3.000.tiger` (made by the launcher: the player's
    own file with `work/build/patch3.append` added), and lays `patch3.ovl` over its index: the English
    `locals.bin` entry points at the Hebrew one, and a new entry adds a copy of DRM 0x7231FDEC whose font
    library section (Scaleform `fonts_un`: DIN-Bold, Arial, Times New Roman, OCRB, Eurostile, pixelmix with
    Hebrew from Rubik and Frank Ruhl Libre, OFL) is the appended CDRM;
  - lays the `*.ovl` files over reads of the English archives: every subtitle block (all languages in one
    block) gets the Hebrew in the English slot, same block size. The game files are never changed.
- Text is stored left-to-right visual order (`tools/rtl.py`), as the game does for its own Arabic.

## Tools (`tools/`)
| file | what |
|---|---|
| tiger.py | TAFS v3 archives: index, CRC-32 (MSB-first) name hashes, entry reads |
| cdrm.py | CDRM zlib containers |
| subs.py | finds subtitle blocks in the archives → `work/en/subtitle_blocks.json` |
| extract.py | `locals.bin` + unique subtitle lines → `work/en/strings.json` (`L|n`, `S|sha1`) |
| font3.py | SWF DefineFont3 parse/rebuild and glyph adder (TrueType outlines) |
| find_movies.py, scan_cdrm.py, probe.py | research: Scaleform movies and fonts in the archives |
| rtl.py | logical → visual Hebrew |
| coverage.py | 100% check (`[codes]`, `%`, `<font>`, line breaks, `<`/`>`; `translation/keep.json`) |
| build.py | builds `work/pack` and `work/build` |
| proxy/ | `version.dll` (`build.cmd`) |

Downloaded to `tools/bin/fonts` (not committed): Frank Ruhl Libre from github.com/google/fonts (OFL), Rubik
(OFL, from our It Takes Two tools); static instances made with fontTools.

## Build
```
python tools/subs.py scan
python tools/extract.py
python tools/coverage.py
tools\proxy\build.cmd
python tools/build.py
tools\make-pack.cmd 1.0.0
```
