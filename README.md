# Tomb Raider (2013) – Hebrew (Tirgumim)

Full Hebrew translation of Tomb Raider (2013, Steam 203160): all subtitles (cinematics, dialogue, radio,
recordings and documents read aloud, enemy chatter), menus, options, HUD, skills and upgrades, objectives,
achievements, multiplayer. The Square Enix privacy notices and terms of service stay in English. Hebrew is
active only when the game is started from the Tirgumim launcher ("שחק בעברית"); a Steam start stays English.

## How it works
- `faultrep.dll` (tools/proxy, 32-bit): the game imports `faultrep.dll` and Windows loads it from the game
  folder; all 18 exports go to the system `faultrep.dll`. (Not `version.dll`: Windows applies an AppCompat
  shim to TombRaider.exe whose AcGenral.dll loads the system `version.dll` before the game's imports, so a
  `version.dll` in the game folder is never loaded.) Only with `-tirgumim-he` on the command line (the
  launcher starts `steam -applaunch 203160 -tirgumim-he`) it reads `tirgumim/he/tirgumim.cfg` and hooks
  the game's CreateFileA/W, ReadFile, CloseHandle and GetFileAttributesExA/W (the game opens its archives by
  bare relative names such as `PATCH3.000.tiger`, and takes each archive's size from GetFileAttributesExA):
  - opens `tirgumim/he/patch3.000.tiger` instead of `patch3.000.tiger` (made by the launcher: the player's
    own file with `work/build/patch3.append` added) and lays `patch3.ovl` over its index: the English entry
    of patch3's supplementary `locals.bin` (`L|`) points at the Hebrew one;
  - `patch2.000.ovl`: the main string table (`M|`: menus, options, HUD, skills, documents, multiplayer) is
    the English `locals.bin` of patch2. An index entry can only point into its own archive, so the Hebrew
    table is laid in place over patch2's run of `locals.bin` entries (other languages' tables there are
    overwritten while Hebrew is on) and the English index entry is pointed at it;
  - `patch.000.ovl`: DRM 0x7231FDEC (in patch.000) keeps its place; its font library section (Scaleform
    `fonts_un`: DIN-Bold, Arial, Times New Roman, OCRB, Eurostile, pixelmix with Hebrew from Rubik and
    Frank Ruhl Libre, OFL) is pointed at the CDRM appended to the patch3 copy (DRM section locators may
    name any archive). Moving the DRM itself into patch3 fails with "Error while reading game data", and
    the section must keep the 8 padding bytes after the movie or the game crashes;
  - lays the other `*.ovl` files over reads of the English archives: every subtitle block (all languages in
    one block) gets the Hebrew in the English slot, same block size. The game files are never changed.
- Text is stored left-to-right visual order (`tools/rtl.py`), as the game does for its own Arabic.
- Debugging: add `-tirgumim_debug` (opens and failed reads to `%TEMP%\tirgumim_proxy.log`) and
  `-tirgumim_debugreads` (every read of an overlaid file). `TIRGUMIM_DATA_DIR` points the proxy at another
  data folder.

## Known items
- The line "Please note that the Square Enix Membership services are disabled and no longer functional in
  the menu system." under the main menu stays English. It is a notice about a dead online service, and it
  is not stored as text anywhere the game reads (no string table, archive, compressed section, Scaleform
  movie or the exe, in UTF-8 or UTF-16), and it is not downloaded through WinINet either. It is most likely
  drawn into one of the textures added by the patch3 update; translating it would need a PCD9/DXT texture
  tool.

## Tools (`tools/`)
| file | what |
|---|---|
| tiger.py | TAFS v3 archives: index, CRC-32 (MSB-first) name hashes, entry reads |
| cdrm.py | CDRM zlib containers |
| subs.py | finds subtitle blocks in the archives → `work/en/subtitle_blocks.json` |
| extract.py | main `locals.bin` (patch2) + patch3 `locals.bin` + unique subtitle lines → `work/en/strings.json` (`M|n`, `L|n`, `S|sha1`) |
| font3.py | SWF DefineFont3 parse/rebuild and glyph adder (TrueType outlines) |
| find_movies.py, scan_cdrm.py, probe.py | research: Scaleform movies and fonts in the archives |
| rtl.py | logical → visual Hebrew |
| coverage.py | 100% check (`[codes]`, `%`, `<font>`, line breaks, `<`/`>`; `translation/keep.json`) |
| build.py | builds `work/pack` and `work/build` |
| proxy/ | `faultrep.dll` (`build.cmd`) |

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
