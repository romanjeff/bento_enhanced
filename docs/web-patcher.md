# The web patcher

`web/` is a single static page that makes the same flashing kit as `tools/make_kit.py`, in the browser,
from the user's own stock firmware, with nothing to install. It is meant for GitHub Pages
(`.github/workflows/pages.yml`, inert until enabled, deployed by hand: see Deploying).

The site contains none of 1010music's firmware: no patch holds a run of 8 or more bytes from either stock file
of the base it is made from (`bento1.bin`, `bento2.bin`), or a near-copy of a stock region, only short sequences any
two pieces of ARM code share (the rule and its checks are below). Across bases the rule is looser, and the page says
so: a patch shares a few chance runs of 8 to 10 bytes with the **other** base's `bento1.bin`, and none of 16 bytes or
more (Several bases). Per release it holds a **patch**: the bytes this project authored plus instructions to
copy everything else out of the user's own stock files. The result is checked against the release's
published SHA-256 before anything can be downloaded, so the page can only hand out the image whose hash
the patch names. That it is the image `make_kit.py` builds and the author tested is held by the steps
around it: the exporter takes only a release whose hash is the published one in
`tools/release_hashes.json`, and only a device-tested one unless told otherwise (test builds, below); the page
builds a patch not marked `device_tested` only as an opted-in test build; and the deploy step checks every
patch's hash against `release_hashes.json`.

## Several bases: stock 1.7.1 (current) and stock 1.6.8 (legacy)

The site serves two release lines. **5.x on stock 1.7.1 is the standard build** (`recommended_base`); **v4.47 on
stock 1.6.8** stays as the previous line. `tools/release_hashes.json` says which (`"recommended_base": "1.7.1"`,
`"bases": {"1.7.1": {"status": "current"}, "1.6.8": {"status": "legacy"}}`), and every release names its `base`.

- **The user's `bento1.bin` picks the base.** `bento2.bin` is one file on 1.6.1, 1.6.8 and 1.7.1 (`81009063...`), so
  only `bento1.bin` tells them apart. The page lists only that base's releases; before a `bento1.bin` is in, it shows
  the recommended base's list, disabled. Dropping a `bento1.bin` of the other base starts the list, the opt-in and the
  result over.
- **A default per base.** `index.json` (`format_version` 2) has `bases[]`: each base's status, stock pair and
  `default`, its newest device-tested release, or `null` while it has only a test build (then nothing is
  preselected: the list starts on "Choose a release..."). The **recommended** base must have a default before the
  site can be deployed (the deploy guard refuses otherwise): the page tells every visitor to update to that stock
  version, and must never do that for a test build. A legacy base may have `null`.
- **The page leads with the recommended base**: step 0 is "update your Bento to stock 1.7.1 from 1010music", and the
  headline ("The standard build: BE5.05 on stock 1.7.1, tested on hardware" or "... a TEST BUILD") is filled from
  `index.json`, so marking a release device-tested never needs an HTML change. A stock 1.6.8 `bento1.bin` shows the
  legacy note: this is the previous line, 5.x needs stock 1.7.1 and how to get it, what 5.x leaves out, and the
  BE4.46 reset-loop note.
- **Refusals name the base.** Stock 1.6.1 and unknown files: "needs the unmodified stock 1.7.1 (recommended) or 1.6.8
  (legacy v4.47)". A modded image of either line: "bento_enhanced v5.05 bento1.bin (already modded: use your stock
  1.7.1 file)", or "... v4.47 ... stock 1.6.8 file".
- **The kit's README has one paragraph per base:** on 1.7.1 the projects note (1.7.1 saves projects in a newer format
  that 1.6.8 may not open) and the way back to v4.47; on 1.6.8 "PREVIOUS LINE" and where the standard build is.
- **A patch must match its base everywhere**: `release_hashes.json`, `index.json` and the patch name the same base,
  and the patch's `stock_sha256` is that base's pair (the page, the deploy guard and the tests check it). A patch on
  the other base's stock is refused (its stock hash).
- **Patches stay `format_version` 1**, so `v4.47.json` keeps its exact bytes (re-exported and compared byte for
  byte). The index is `format_version` 2 because its shape changed. Mixed copies after a deploy (a browser or
  GitHub Pages cache holds each file about 10 minutes) all fail closed, nothing can be made: an old `patcher.js` with
  the new index stops with "Could not load the release list (unknown index format)" (its advice to serve the folder
  is wrong there: reloading fixes it); an old `index.html` with the new `patcher.js` stops with "This page is out of
  date in your browser's cache: reload it". `index.html` loads `patcher.js?v=2` and `style.css?v=2`, so a new page
  never pairs with an old script; bump the query when either file changes in a way the other depends on.
- **Zero stock bytes across bases: a looser rule, disclosed.** Each patch is built and checked against its own
  base's stock, as before (no run of 8 or more bytes). A site that serves two bases also checks each payload against
  the **other** base's stock (`--other-stock`, `no_other_base_run`). A run shared with that file cannot be a COPY
  (a user of this base does not have it), so it stays in the published payload. Measured (2026-12-08): v4.47 shares
  15 runs of 8 to 10 bytes with stock 1.7.1's `bento1.bin` (Thumb idioms such as `clz; lsrs; b`, `vcvt` pairs,
  `pop; push`, and words of our own log text: " inserts", " dropped"); 5.05 shares one 8-byte run with stock 1.6.8's.
  They are reported by the exporter; a shared run of 16 bytes or more (`CROSS_MAX`) is refused. This differs from the
  three 8-byte idioms every release shares with stock `bento2.bin`: those are D ops, copied from the user's own file,
  and never published. v4.47's bytes cannot change (its patch predates the second base), so the page states the
  cross-base rule as it is: no run of 8+ bytes from the stock file a release is made from, and a few chance matches
  of 8 to 10 bytes, none of 16 or more, with the other version's file.

## Test builds (published before the hardware test)

A release can go on the site **before** it is device-tested, so that it can be tested from the site, as an
explicitly labelled **test build**. Nothing about it pretends to be tested:

- `device_tested` stays `false` in `release_hashes.json`, in its patch and in `index.json` (never faked
  `true`); its `index.json` entry also has `"test_build": true`. Anything else that is not `true` is refused.
- The exporter writes it into `web/patches` only with `--publish-untested` (without it, the old refusal
  stands; `--allow-untested` still writes outside `web/` only, the patch alone, for a look). Its kit is named
  `bento_enhanced-v<ver>-UNTESTED` (the zip's folder and file name), and each base's `default` in `index.json` is
  its newest **device-tested** release (or `null`): a test build is never a default, and the exporter refuses to
  write an index in which no base has a tested release to default to.
- The page lists test builds in their own group of the release list ("BE5.05 - TEST BUILD, not yet tested on
  hardware", as v4.47 and 5.05 were listed before their hardware tests), with a note that they exist; picking one shows a warning and a checkbox ("I understand this
  build is not yet tested on hardware...") that must be ticked before "Make the TEST BUILD kit" is enabled
  (`buildKit(..., {allowUntested: true})`; without it `patchImage` refuses). The opt-in is cleared whenever
  the choice changes. Even an `index.json` naming a test build as a `default` does not select it.
- The kit's `README.txt` opens with a TEST BUILD / not yet tested on hardware banner (with the reset-loop
  recovery) and never says "tested"; `DEVICE_CHECKLIST.txt`'s preface says the checklist has not been run.
- The deploy guard accepts it only when `release_hashes.json`, `index.json` and the patch all say `false`,
  `index.json` marks it `test_build`, it is no base's default, and its kit name ends `-UNTESTED`.

Tested releases are unaffected: same patch, same kit, same README. When the test build passes its checklist,
set `device_tested: true` in `release_hashes.json` and re-export it without the flag: it becomes an ordinary
release (and its base's default, if newest), its kit loses `-UNTESTED`.

The legacy note (shown for a stock 1.6.8 `bento1.bin`, `web/index.html` `#legacy-note`) also carries the BE4.46 note:
use BE4.47, not BE4.46 (BE4.47 removes the cause of BE4.46's reset loop), and how to recover a Bento looping on
BE4.46, in both steps (power off with USB unplugged; if it still loops, stock once from `03_RESTORE_STOCK`), then
install BE4.47. Edit or drop it by hand. (The site lists v4.47 only on 1.6.8; v4.46 is not listed.)

v4.47 went this way: published as a test build, device-tested (2026-11-18), then re-exported without the flag. 5.05
went nearly the same way: committed as a test build of stock 1.7.1 (that base's default `null`), and, after it passed
its device checklist (`docs/checklist-v5.05.txt`) on the author's Bento (2026-12-08), marked `device_tested: true` in
`release_hashes.json` and re-exported without the flag, which made it 1.7.1's default. The difference: 1.7.1 is the
recommended base, so the test-build state was **not deployable** (the deploy guard refuses a recommended base without
a tested default) and was never on the site. A future test build of the recommended base works the same way. If a
test build's check fails, drop the commit that marks it tested and deploy nothing from that state: a build known to
fail is not a test build. To ship the rest without it, remove 5.05 from
`index.json` and `release_hashes.json` "releases" (keep its hash in `known_sha256` for the "already modded"
message), make 1.6.8 the recommended (current) base again and reword step 0 of `web/index.html` (its projects
note is about 1.7.1), then run every check again.

| file | what |
|---|---|
| `web/index.html`, `web/style.css` | the page (no external scripts, fonts or CDNs; CSP allows only the site itself) |
| `web/patcher.js` | all the logic, plain JS, no build step; the same file runs under node for the tests |
| `web/patches/index.json` | format 2: the bases (status, stock pair, `default` = that base's newest device-tested release or `null`), `recommended_base`, the releases offered (newest first, each with its `base`; device-tested, plus any `test_build`), known hashes for messages |
| `web/patches/v<ver>.json` | one release's patch |
| `tools/export_patch.py` | makes a patch from stock + the release image, self-verifies it |
| `tools/test_web_patch.py` | the tests (below) |

## What the page does

1. The user drops (or picks) `bento1.bin` and `bento2.bin`, or the 1010music download's zip
   (stored or deflated entries, in any folder; deflate uses the browser's `DecompressionStream`).
2. Each file is identified by its SHA-256 (WebCrypto), never its name. Anything but an exact stock
   1.7.1 or 1.6.8 file is refused, with a reason when the hash is known (stock 1.6.1, an already-modded
   image of either line) and what to do. `bento1.bin` sets the base (Several bases). Files over 4 MB (64 MB for a
   zip) are refused before they are read.
3. The user picks a release of that base (default: the base's newest device-tested; test builds only with the
   opt-in, see Test builds). All patches are fetched when the page loads, so
   from then on it works offline, as long as the page is not reloaded (there is no service worker).
4. The page checks the stock hashes again, the patch payload's SHA-256, applies the ops, and checks
   the result's SHA-256 against the release's. Any mismatch stops it: nothing is offered. A patch not
   marked `device_tested` is refused, except a test build (`device_tested: false`) the user opted in to.
5. It offers one download, a zip kit (written by `patcher.js` itself, stored, with CRC-32) laid out like
   make_kit's. There is deliberately no "just bento1.bin" download: next to the stock `bento1.bin` in
   Downloads it would land as `bento1 (1).bin`, and the kit's folders keep the two apart.

```
bento_enhanced-v<ver>/
  01_TEST_FIRMWARE/bento1.bin   the patched image          (== make_kit's, byte for byte)
  01_TEST_FIRMWARE/bento2.bin   the user's stock bento2.bin
  03_RESTORE_STOCK/bento1.bin   the user's stock pair
  03_RESTORE_STOCK/bento2.bin
  DEVICE_CHECKLIST.txt          docs/checklist-v<ver>.txt, carried in the patch, under a preface
  README.txt                    install steps, the way back, disclaimers (web kit only)
  SHA256SUMS.txt                make_kit's format and order
```

The deliberate differences: **no `manifest.json`**. The build manifest's `writes` list has the
`original_hex` of every patch site, which is stock bytes, so it is never published. The web kit has
`README.txt` instead. And **DEVICE_CHECKLIST.txt has a preface** (`patcher.js checklistText`): the checklist
was written for the developer kit, so it names make_kit's folders, Windows paths, `manifest.json` and
`docs\...` files, and has "measured in the emulator" notes from before the hardware test. The preface says so
and points at the useful part ("What changed").

## Index format (`format_version` 2)

```json
{
  "format": "bento_enhanced-webpatch", "format_version": 2, "recommended_base": "1.7.1",
  "bases": [
    {"base": "1.7.1", "status": "current", "stock_sha256": {"bento1.bin": "565ae126...", "bento2.bin": "81009063..."}, "default": "5.05"},
    {"base": "1.6.8", "status": "legacy", "stock_sha256": {"bento1.bin": "cb8f830e...", "bento2.bin": "81009063..."}, "default": "4.47"}
  ],
  "known_sha256": {"<sha256>": "stock 1.6.1 bento1.bin", "...": "bento_enhanced v4.47 bento1.bin (already modded: use your stock 1.6.8 file)"},
  "releases": [
    {"version": "5.05", "label": "BE5.05 (bento_enhanced v5.05 on stock 1.7.1)", "file": "v5.05.json", "base": "1.7.1",
     "output_sha256": "9c75f51b...", "device_tested": true},
    {"version": "4.47", "label": "BE4.47 (bento_enhanced v4.47 on stock 1.6.8)", "file": "v4.47.json", "base": "1.6.8",
     "output_sha256": "538cf218...", "device_tested": true}
  ]
}
```

(Before 5.05's device check its entry has `"device_tested": false, "test_build": true` and 1.7.1's `default` is
`null`.) The exporter rewrites the whole index on every export, from `release_hashes.json` and the releases listed.

## Patch format (`format_version` 1)

```json
{
  "format": "bento_enhanced-webpatch", "format_version": 1,
  "version": "4.46", "label": "BE4.46 (bento_enhanced v4.46 on stock 1.6.8)", "base": "1.6.8",
  "stock_sha256": {"bento1.bin": "cb8f830e...", "bento2.bin": "81009063..."},
  "stock_size": {"bento1.bin": 1535540, "bento2.bin": 85696},
  "output_sha256": "d09bcff5...", "output_size": 1611956,
  "image_commit": "031edf1", "device_tested": true,
  "min_copy": 8,
  "ops": [["W", 1206, 4], ["C", dst, src, len], ["D", dst, src, len], ["F", dst, len, 0], ...],
  "payload_sha256": "...", "payload_b64": "...",
  "kit": {"name": "bento_enhanced-v4.46", "checklist": "..."},
  "stats": {...}
}
```

The output starts as stock `bento1.bin` truncated or zero-extended to `output_size`, then the ops run
in order:

- `["W", dst, len]`: the next `len` bytes of the payload (ours) at `dst`;
- `["C", dst, src, len]`: `len` bytes from the **original** stock `bento1.bin` at `src` (not from the
  output being built, so the order of COPYs never matters);
- `["D", dst, src, len]`: `len` bytes from stock `bento2.bin` at `src` (a run of ours that happens to occur
  in bento2: three 8-byte compiler idioms per release so far);
- `["F", dst, len, byte]`: `len` copies of `byte`.

An op out of bounds rejects the whole patch. The payload is one base64 string with its own SHA-256 (a
damaged download is caught before applying). The reference implementation is
`tools/export_patch.py apply_patch`; `web/patcher.js applyPatch` is the same thing and the tests hold
them to the same output.

## The zero-stock-bytes rule

The policy: **the published patch contains no stock content** from either 1010music file of its base (across
bases: Several bases). `export_patch.py`
builds the patch so that it holds, and re-checks every rule before it writes anything (`check_policy`);
`test_web_patch.py` checks the committed patches again, with mutants that each rule must catch:

1. **No 8-byte stock run** (`no_stock_run`). No run of N = 8 or more bytes that occurs anywhere in stock
   `bento1.bin` or `bento2.bin` is left in the payload. Such a run, at any offset, becomes a COPY (C from
   bento1, D from bento2). The check scans two ways, so the shape of the ops cannot hide a run: every WRITE
   span, with WRITEs joined by output offset whatever their order in the op list, and the raw payload stream
   as one sequence (WRITEs scattered over distant offsets lie side by side there).
2. **No relocated stock instruction** (`no_relocated`). No WRITE holds a run of 4 to 7 bytes equal to stock
   bytes in, or straddling the edge of, a range the release changed. When the mod hooks a function it moves
   the instructions it overwrites into a trampoline; those are stock instructions, not coincidences, however
   short. They become COPYs from their original site (about 130 to 160 per release, under 700 bytes).
3. **No near-copy** (`no_near_copy`). In no 64-byte window of a WRITE span or of the payload stream may
   4-byte matches against one stock region (stock offset minus our offset within a 32-byte band) cover half
   the window, counted on both sides (so a repeated pattern of ours matching one short stock spot again and
   again does not count). This catches a stock run with sparse edits (one byte changed every 7, say), which
   rule 1 cannot see. The exporter COPYs the matches such a window flags until none is flagged: 8 four-byte
   COPYs per release so far, from a stock parameter table (8-byte entries) that the release repacks as
   4-byte entries in the same order.
4. **Op shape** (`structure`). Every op inside the output and its source inside its stock file, no two ops
   writing the same output byte, and every FILL at least N bytes long: otherwise a later op or a 1-byte
   FILL could put stock bytes back between WRITEs.
5. **Constant runs** (8 or more of one byte value, mostly 0xFF / zero padding) are FILL ops.

What is left in WRITEs is ours, except short coincidental runs: 4 to 7 bytes that also happen to occur
somewhere in stock. Compiled Thumb code shares short sequences with any other Thumb code (a
`push {r4, lr}`, a `bx lr`, a small constant, a pointer to a stock function), and a 4-byte window matches
somewhere in 1.5 MB of firmware easily. The longer ones that sit next to patch sites are prologue and
epilogue idioms, and the printable ones are short functional labels (`Poly`, `Loop`, `1/16T`). Also left:
single bytes (and a few runs of 2 or 3) equal to stock at their own offset, where the exporter bridges a
gap of up to 3 unchanged bytes between two changed ones rather than start a new WRITE. They are reported,
not removed:

| v | WRITE bytes | COPY ops (bytes), bento1 | of them < 8 bytes | bento2 (D) | FILL bytes | runs of 4 / 5 / 6 / 7 bytes also in stock | bytes in them |
|---|---|---|---|---|---|---|---|
| 4.44 | 101,980 | 388 (4,603) | 131 (559) | 3 (24) | 13,866 | 6,692 / 1,960 / 517 / 169 | 30,988 (30.4%) |
| 4.46 | 104,857 | 443 (5,134) | 160 (677) | 3 (24) | 13,840 | 6,888 / 2,014 / 538 / 175 | 31,927 (30.4%) |
| 4.47 | 100,994 | 403 (4,933) | 130 (557) | 3 (24) | 17,692 | 6,614 / 1,975 / 532 / 172 | 30,895 (30.6%) |

(Runs are maximal: a 6-byte run is not counted again as two 5-byte ones.)

**Why N = 8.** `export_patch.py --survey` exports with N = 4 to 16 (v4.46, every rule; COPY = bento1's;
JSON size without the checklist text):

| N | WRITE ops | WRITE bytes | COPY ops | COPY bytes | patch JSON |
|---|---|---|---|---|---|
| 4 | 6245 | 75,069 | 7013 | 33,312 | 357 KB |
| 6 | 1474 | 100,560 | 1064 | 9,041 | 181 KB |
| 8 | 826 | 104,857 | 443 | 5,134 | 161 KB |
| 12 | 746 | 106,145 | 326 | 3,920 | 159 KB |
| 16 | 732 | 106,247 | 385 | 3,818 | 160 KB |

Below 8 the COPY count climbs steeply (each step down roughly doubles it), which looks like the
coincidence tail: short sequences any two pieces of Thumb code share. From 8 up the curve is nearly
flat. One baseline supports reading the short runs as coincidence: the payload shares three 8-byte runs
with stock `bento2.bin` (85 KB of separate 1010music code from the same toolchain), all compiler idioms
such as `pop.w {..., pc}; push.w`, so same-toolchain code does produce chance matches even at 8 bytes,
and N = 8 already COPYs some coincidences. 8 bytes is two ARM words, or two to four Thumb instructions.
A stricter N = 4 is possible (2.2x the size, ~13,000 ops) and would mostly remove coincidences; the
deploy guard in `pages.yml` refuses a patch with N below 8.

## Adding a release

1. Add the release to `tools/release_hashes.json` as usual (image_commit, `device_tested: true` once
   it passed its checklist on hardware). The exporter refuses an untested release; `--allow-untested`
   exports one only to an `--out` outside `web/`, for a look; `--publish-untested` puts it on the site as a
   test build (Test builds, above).
2. Build the kit from the release's image commit with `make_kit.py`; it must print MATCH.
3. Export, from the repo at the commit that will carry the patch (the checklist text comes from its
   `docs/checklist-v<ver>.txt`):

   ```
   python tools/export_patch.py <stock of its base> <the kit folder bento_enhanced-v<ver>> --other-stock <the other base's stock>
   ```

   The stock must be the release's own base (its `base` in `release_hashes.json`): stock 1.7.1 for 5.x, 1.6.8 for
   v4.4x. `--other-stock` adds the cross-base check (Several bases).

   It writes `web/patches/v<ver>.json` and updates `web/patches/index.json` (newest first, a `default` per base =
   its newest device-tested, recomputed on every export). It prints the stats for the table above.
   To drop an old release from the site, delete its entry from `index.json` and its `v<ver>.json`.
4. Test, with every kit you have:

   ```
   python tools/test_web_patch.py <stock 1.7.1> <stock 1.6.8> --kit <kit v5.05> --kit <kit v4.47>
   ```

5. Commit `web/patches/` (only `.json`: never a `.bin`, a kit or a zip; `.gitignore` ignores `*.zip`,
   kit folders and `manifest.json`). Merge to `main`, then deploy by hand (Deploying).

A new stock base (say 1.7.2) is a new entry in `release_hashes.json` `bases` and `stock`, and new patches: each patch
names the exact stock pair it applies to, and the page refuses everything else. Moving the standard line is
`recommended_base` and the `status` fields.

## Tests

`tools/test_web_patch.py <stock 1.7.1> <stock 1.6.8> [--kit DIR ...]`, in the build venv (WSL: `~/bento/venv`),
about a minute with both kits. Every base's stock is required (a listed release without its base's stock fails).
Per base, on top of the checks below: the index lists every base with its stock pair, status and default (its
newest device-tested release or null); each release's base agrees in all three files and its patch names that
stock pair; each patch on the other base's stock does not give the release, and the exporter refuses that stock;
the cross-base check is clean and a 16-byte run of the other base's stock in a WRITE is caught; under node, per
base, `identify` gives each stock `bento1.bin` its base and `bento2.bin` none, a modded image of either line gets
"use your stock X", an unknown file names both bases (recommended first), `splitReleases(index, base)` gives that
base's default and lists, the list before a `bento1.bin` is the recommended base's, a patch is accepted only
against its own entry (base and stock pair included), a patch on the other base's stock is refused, and the README
carries its base's paragraph:

- `web/` holds only `.html` / `.js` / `.css` / `.json` files, none of them a firmware file by hash, and every
  release offered is device-tested in `release_hashes.json`, the patch and `index.json`, or a test build
  (`false` in all three, `test_build`, kit `...-UNTESTED`, not the default), with the published hash; the
  default is the newest device-tested release; the index is newest first, no release twice; `web/patches`
  holds exactly `index.json` and the patches it lists (a stray patch file would skip every check), and there
  is no `.json` elsewhere in `web/`;
- a test build: re-exporting with `--publish-untested` gives the committed patch and index byte for byte;
  without the flag the export is refused and nothing is written; with it into a folder with no tested release
  (it would be the default) likewise; under node it is refused without the opt-in and gives the published
  hash with it, its zip is named `...-UNTESTED`, its README opens with the warning and its checklist preface
  says it has not been run (and a test-build patch whose kit name lacks `-UNTESTED` still gets it);
  `splitReleases` keeps the tested default even if `index.json` names a test build, and does not offer an
  untested entry without `test_build` at all; the page accepts a fetched patch only if its version, hash and
  `device_tested` equal its index entry's (`patchMatchesRelease`);
  a tested release builds the same zip with or without the opt-in, and its README has no warning;
- (a) every committed patch applied to stock gives its published SHA-256 and, with `--kit`, make_kit's
  image; re-exporting from the kit gives the committed patch byte for byte; `--allow-untested` into `web/` is
  refused;
- (b) every rule of `check_policy` holds for every committed patch, and mutants are caught: a long COPY forced
  back to a WRITE (which still gives the right image, so a hash check alone would not notice), the same split
  over two WRITEs, as 4-byte WRITEs out of order, as WRITEs at distant offsets (only the payload stream holds
  it whole), a sparse copy (7-byte WRITEs between 1-byte FILLs, and between 1-byte COPYs: no 8-byte run, same
  image), an op overwriting another, a relocated 4-byte instruction as a WRITE, a bento2 run as a WRITE;
- (c) `web/patcher.js` under node (`node`, WSL's interop `node.exe`, or `pip install nodejs-bin`;
  skipped with a message if none): its image equals make_kit's, its zip opens with every CRC right, the
  firmware files and their SHA256SUMS lines equal make_kit's kit, a deflated 1010music-style zip works as
  input, and so do a stored zip with `BENTO1.BIN` and a `__MACOSX/._` file and a zip whose comment holds
  the end-record signature; a truncated zip is reported as damaged; refusal notes read right;
- (d) refusals: one bit flipped in `bento1.bin` or `bento2.bin`, the files swapped, a damaged payload,
  a changed payload byte (with a matching payload hash: caught by the output hash), an op out of bounds,
  a release not marked device-tested (without the opt-in, or with an opt-in that is not `true`), and
  `device_tested` missing or `null` even with the opt-in;
- (e) the deploy guard: the Python in `pages.yml`, taken from the workflow as it is, passes on this tree and
  refuses broken copies of it: a test build as a default (its own base's or the other's), a default not listed or of
the other base, no default at all, a release's base changed in any one of the three files, a patch naming the other
base's stock, a base missing or its stock hash changed, an unknown or changed recommended base, a base's status
changed, index format 1, a test build claimed tested in
  any one of the three files, `device_tested` the string `"false"`, `test_build` missing, kit name without
  `-UNTESTED`, a stray `v9.99.json`, a delisted release whose patch file stays, stock `bento1.bin` renamed
  `.json`.

The node run covers `patcher.js`'s logic, not the page wiring (the file picker and drag and drop, the
secure-context check, the busy state while building, and the test-build checkbox and button): no automated
test covers that part. `buildKit` itself refuses a test build without the opt-in, so a broken checkbox can
only fail closed, but check the wiring by hand before a deploy (Deploying). It was checked for v4.47 in
headless Edge: both stock files picked at once are both read (they were not before: the live `FileList` was
cleared after the first file), the button stays disabled until the box is ticked, the build is refused
without the tick even with the button forced on, and with it the zip is `...-UNTESTED` with the published hash.

## Deploying

`.github/workflows/pages.yml` uploads `web/` as the Pages site. It runs **only by hand**
(Actions > Pages (web patcher) > Run workflow, on `main`), and does nothing until:

1. Settings > Pages > Source: **GitHub Actions**;
2. Settings > Secrets and variables > Actions > Variables: `PAGES_ENABLED` = `true`.

**Before every deploy, run `tools/test_web_patch.py` locally against stock** on the commit being deployed.
That is the only check of the zero-stock-bytes rules: CI has no stock firmware, so it cannot check them,
and it does not trust the patch's own `min_copy` as proof. What the deploy guard does check, from the
repository alone: `web/` holds only `.html` / `.js` / `.css` / `.json` files, none over 1 MB and none whose
SHA-256 is a firmware file's (stock, known or released); `index.json` is format 2, lists exactly
`release_hashes.json`'s bases with their stock hashes and status, and its recommended base; every release's base is
the same in all three files and its patch names that base's stock pair; each base's default is null or a listed,
device-tested release of that base (the DEVICE-TESTED GATE), and the recommended base has one; every release offered is `device_tested`
in `release_hashes.json`, `index.json` and its patch (its kit name without `-UNTESTED`), or a test build that all
three agree is `false`, marked `test_build`, not the default, kit `...-UNTESTED`; its `output_sha256` is the published one; N >= 8; only
known op kinds; `web/patches` holds exactly `index.json` and the patches it lists, and no `.json` lies
elsewhere in `web/`. `tools/test_web_patch.py` (e) runs this guard against broken copies.

**And click through the page by hand** (`cd web && python3 -m http.server`, <http://localhost:8000/>): for each base, pick
`bento1.bin` and `bento2.bin` together and make the default kit (or, for a base with only a test build, check the
list starts on "Choose a release..."); drop a modded `bento1.bin` and check it is refused; if a test build is listed, pick it, check that
the button stays disabled until the box is ticked, that changing release or Start over clears the tick, and
that its zip is `...-UNTESTED-kit.zip` with the warning at the top of `README.txt`.

There is deliberately no deploy on push or on a release: a push to `main` would publish whatever
`web/patches` holds before anyone ran the local check, and a release runs on a tag, which the
`github-pages` environment refuses by default (and whose `web/` may be older).

## Limits

- The page needs a secure context (https, or `http://localhost`) for WebCrypto; elsewhere (plain http on a
  LAN address) it says so and stays disabled. `fetch` does not work from `file://`. To try it locally: `cd web && python3 -m http.server`, then
  <http://localhost:8000/>.
- Opening the 1010music zip needs `DecompressionStream` with `deflate-raw` (Chrome / Edge 103+, Firefox
  113+, Safari 16.4+). Older browsers say so: extract the zip and pick the two files.
- The page depends on users being able to download stock 1.7.1 (and, for the previous line, 1.6.8) from
  1010music. If 1010music stops offering one, that line is out of reach for new users; other versions are refused
  ("needs the unmodified stock 1.7.1 (recommended) or 1.6.8") until a release supports them.
- The whole image is built in memory (about 1.6 MB plus the 3.3 MB zip): fine on phones.
