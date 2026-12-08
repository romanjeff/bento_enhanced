# bento_enhanced firmware mods (stock Bento 1.7.1, and 1.6.8 for the previous line)

**Standard build: v5.05** (shows as `BE5.05` on the boot screen), built on **stock Bento 1.7.1**
([release notes](../../docs/release-notes-v5.05.md), what it leaves out compared with v4.47 included; port plan and
measurements: [`docs/plan-171-port.md`](../../docs/plan-171-port.md)). **Previous line: v4.47** (`BE4.47`) on
**stock Bento 1.6.8** ([release notes](../../docs/release-notes-v4.47.md)). One build.py builds both: the base comes
from the stock image. To build and install it yourself, see [`BUILDING.md`](../../BUILDING.md). The feature sections
below were written for 1.6.8 (and 1.6.1 before it); `docs/plan-171-port.md` says, per group, what is on 1.7.1. From BE4.00 to v4.47 the base was 1.6.8 ([`docs/plan-168-port.md`](../../docs/plan-168-port.md));
the v3.x builds (the last published release [v3.40](https://github.com/romanjeff/bento_enhanced/releases/tag/v3.40),
`BE3.40`) were on stock 1.6.1, and the sections below that name 1.6.1 are that history. Since
v2.3 nothing here depends on
[bento-community-lab](https://github.com/t4kbsv99sn-source/bento-community-lab)'s
images. Several features are ports of Lab's work (GPL-3.0-or-later) and are credited
in their sections below.

## Features

Verified on hardware unless marked otherwise.

| Feature | Where | Since |
|---|---|---|
| **Aftertouch sequencing**: record per-note pad pressure in the piano roll, play it back | piano roll, any melodic track | v3.24 (External), v3.40 (internal) |
| **AT Rec** (Off/On) and **AT Out** (Off/Poly/Channel) per track, saved with the project | piano roll Sequence view, encoders 5/6 | v3.33–v3.36 |
| **Live poly aftertouch** out of External tracks (`0xA0`), or channel pressure (`0xD0`) | External tracks | v1 (poly), v3.36 (follows AT Out) |
| **Polyphony cap of 6** per External track, oldest note stolen | External tracks | M1b |
| **Trigger conditions**: `A:B`, `!A:B`, `1ST`, `!1ST`, `PRE`, `!PRE` | step encoders (drum 5, piano roll 7) | v2.4 / v3.3 |
| **Per-step retriggers** (rolls): hits, division, velocity ramp | drum step encoders 6–8 | v3.3 |
| **MIDI retriggers** with their own note-offs (*not yet verified on hardware*) | External tracks | v3.39 |
| **Pad defaults and per-step locks** for velocity / probability / offset | drum step sequencer | v3.4 |
| **Strike velocity**: a tapped-in step takes the hit's velocity | drum step sequencer, "Strike Vel" button | v3.6 |
| **Inspect a step**: hold a step (150 ms) and edit it without deleting it | drum step sequencer | v2.5 / v3.12 |
| **Hold shortcuts** (TRACKS / LAUNCH / MIXER / INST + pads) | everywhere | v2.6 |
| **Black box**: crash and stall records on the SD card | `BENTO_DIAG.log`, `BENTO_CRASHES.log` | v2.1+ |

**Stock compatibility.** Projects that use these features are not supported on stock firmware: they
usually open, but may not play correctly. On stock 1.6.1
this was checked on hardware for the v3.x builds; on stock 1.6.8 a dev suite (test_native_props, needs the
author's reference builds) loads them in stock's own reader, and each release's device checklist has the hardware check. Stock plays mod-only
features its own way (Analog oscillators as plain Wavetable, Wavetable FM ignored), plays recorded-aftertouch notes as plain notes and ignores
`curves.bnt`; it ignores trigger conditions and retriggers, and keeps velocities.

## Using aftertouch sequencing

1. On a melodic track, record in the piano roll as usual and play the pads with
   pressure. Each note keeps its own pressure curve (16 points per step).
2. In the piano roll's **Sequence** view, encoder 5 is **AT Rec** (On: capture pressure
   while recording) and encoder 6 is **AT Out**:
   - **Poly**: each note sends its own pressure (External: `0xA0`; internal instruments:
     stock's per-voice pressure, as when you play the pads);
   - **Channel**: one value per track, the highest pressure among its sounding notes
     (External: `0xD0`, and `0` once the last note ends; internal: every voice gets that
     value);
   - **Off**: no pressure out (it is still recorded if AT Rec is On).
   Live pad pressure follows AT Out too. Defaults: AT Rec On, AT Out Poly. Changing
   either marks the project modified.
3. **Save** the project. Curves go into `curves.bnt` next to `project.xml`, together with
   each track's AT Rec / AT Out.

Internal instruments need a patch that routes pressure to something audible. External
pressure is rate-limited: changed values only, at most every 8 ms per note (more on a
busy port), and at most 400 messages/s per MIDI port shared by all notes and tracks.
At most 64 curve notes play at once across the whole project; more are skipped and
counted in the log (`skipped`).

## Installing

Use the normal bootloader procedure. **This never touches the bootloader**, so
reinstalling stock always works.

1. Build and package: `python tools/make_kit.py <stock 1.7.1 (or 1.6.8) zip or folder> <out dir>` writes
   `<out dir>/bento_enhanced-v<ver>/` with `01_TEST_FIRMWARE/` (this build) and
   `03_RESTORE_STOCK/` (your stock pair). Step by step: [`BUILDING.md`](../../BUILDING.md).
2. Copy `bento1.bin` and `bento2.bin` to the SD card root.
3. Hold power to start the bootloader, then press **REC** to install.
4. To go back, install the stock pair the same way.

The kit contains your stock firmware, so keep it private. No 1010music firmware is in
this repository.

## Build and test

Python 3.12 with the pinned packages: [`requirements.txt`](../../requirements.txt) for the build
(zig cc via `ziglang`, keystone, capstone), [`requirements-test.txt`](../../requirements-test.txt)
for the suites (adds Unicorn 2.1.3, numpy, pillow). No compiler or shell beyond that: the build
runs on Linux, WSL and (checked once, build only) native Windows. The friendly route is
[`BUILDING.md`](../../BUILDING.md); underneath it, [`tools/make_kit.py`](../../tools/make_kit.py)
checks the stock pair, runs build.py, packages the kit, compares the image with
[`tools/release_hashes.json`](../../tools/release_hashes.json) and, with `--test`, runs the suites.

```
python tools/make_kit.py <stock 1.7.1 or 1.6.8 zip / folder / bento1.bin> <out dir> [--test] [--force] [--keep-build] [--set BE_DISABLE=...]
python build.py --base <stock bento1.bin> --out <new dir>          # mods/m1: the build alone
python test_<suite>.py <stock bento1.bin> <out dir>                # one suite
```

`make_kit.py --set` passes the knobs below (`BE_DISABLE`, `BE_ENABLE`, `BE_LABEL`, `BE_TAG`,
`BE_WT_MIP`); it ignores `BE_*` variables already in the environment. The shell scripts in
[`tools/lab-build-wsl/`](../../tools/lab-build-wsl/) are the author's dev setup (hard-coded paths),
not needed for any of this. When a release changes the image, add its default build's `bento1.bin`
SHA-256 to `tools/release_hashes.json`.

The suites are the `SUITES` list in `tools/make_kit.py` (the same as `test_m1.sh`'s, with the
feature groups each needs: a build that leaves a group out skips its suites). They run the patched image's real code under Unicorn, including stock functions,
with hardware, FatFS and a few stock functions stubbed.

**Base tables (S1 of the 1.6.8 port).** Every stock address, RAM address, struct offset,
registry key, event / page / button id and stock-dependent constant the mod uses has a name in a
per-base table, [`bases/stock_161.py`](bases/stock_161.py) (hand-maintained) and
[`bases/stock_168.py`](bases/stock_168.py) (drafted by
[`tools/addrmap/gen_table.py`](../../tools/addrmap/gen_table.py); entries marked `REVIEW`).
`build.py --base` picks the table by the image's SHA-256 and refuses an unknown image or a table
with any `REVIEW` entry; tests and the display emulator get an error on a `REVIEW` entry unless
they load the draft (`allow_draft=True`). The names reach build.py as `S.NAME`, the C and asm
through the generated `stock_syms.h` (`S_NAME`, written into the build dir and force-included
with `-include`; our shared lines are `SLICE(offset)` into `S_D2_SLICE`), and the tests and display
emulator through `bases.from_build(out_dir)` (manifest `base`). Model, router and header-bar
fields, the keys and the stock event ids are named. Since P3 (1.7.1) so are the step code's view
fields and slot geometry (`S_DRUM_V_*`, `S_PIANO_*`, `S_SLOT_STRIDE`, ...: 1.7.1 moved the drum view
+0x40, the piano view +0xB0 and the slot stride 0x468 -> 0x470): `step_witness.py` reads each back
from the base image's code at every build and refuses a table that disagrees, and a grep gate
refuses a stock view literal in `m4_step.c` / `m4_holdstep.c`. Tests keep their own literal event ids and stock action ids as
inputs (they are the tests' independent expectations); struct offsets they write into come from
the table.

Three checks keep a table honest, all run by every build:
- **image checks**: `CHECKS` at the end of each table holds a fingerprint of the 16 image bytes at
  every code / data address and the literal count of every RAM address
  ([`tools/addrmap/fingerprints.py`](../../tools/addrmap/fingerprints.py) writes it; rerun it
  after deliberately changing an address). An address edited without looking at the image again
  is refused.
- **independent record**: [`expected_values.py`](expected_values.py) repeats every offset, key and
  event id (and the registry size) per base, typed separately; the table must agree with it.
- **literal check**: [`bases/literal_check.py`](bases/literal_check.py) refuses a bare stock-flash or
  RAM address literal in the sources, tests or emulator (comments may cite 1.6.1 addresses;
  test-harness scratch memory carries an `addr-ok` comment). It finds addresses only: offsets,
  keys and event ids are kept out of the sources by review, and checked by the record above.

**Per base, per feature (S2).** A draft table no longer refuses every build: `build.py plan()`
works out, per patch group, which entries it uses (`GROUP_NAMES` for what build.py itself reads,
and every `S_` name each source it needs uses, found by preprocessing the source with every entry
defined as a marker), and the base's `BASE_SETTINGS` say which groups a sprint has ported to it
(1.6.1: all; 1.6.8: `trace`, `stall`, `irq30`, `bbox`, the black box; 1.7.1 P0: `trace`, `bbox`). An enabled group that isn't
ported or uses a `REVIEW` entry refuses the build and the message lists them, with the
`BE_DISABLE` that builds the rest; a disabled one is left out of the image altogether (manifest
`omitted`: not compiled, its trampolines and blocks not written, the image ends earlier). So a
draft value never reaches the image: the generated header leaves `REVIEW` entries out, build.py
can't read them (`Tracked` records every entry it reads per group and refuses one `GROUP_NAMES`
doesn't list), and only reviewed entries are compared with `expected_values.py`. An entry
reviewed as `absent` (1.6.1's D2 RAMCHK blocks on 1.6.8) is not in the header: `#ifdef
S_RAMCHK_D2A` picks the 1.6.1 layout. `BASE_SETTINGS` also gives the base's version line (1.6.1
stays 3.72, 1.6.8 starts at 4.00: BE4.00) and its M4 flags (1.6.8: `-mstrict-align`, see the
slice below). On 1.6.1 nothing changes: every group is ported and reviewed, the build is
byte-identical to v3.72 and so are the `BE_DISABLE` bisect builds.

**The M7 features on 1.6.8 (S3).** `poly`, `cond` and `inta` are split into the part S3 ported and
the part a later sprint does: `poly_cap` + `poly_at` (S5: h_poly's External handler hook and the M4
MIDI 0x5F/0x60 handlers), `cond_engine` + `cond_ui` (S4: the M4 probability clamps), `inta_curve`
(curve playback on internal instruments, `-DBE_NO_INTA_CURVE` when off) + `inta_live` (S5:
LIVE_SITE). The old names stay as aliases (`ALIASES`: `BE_DISABLE=poly` turns off both halves and
still passes `-DBE_NO_POLY`), so earlier bisects build what they built. Ported to 1.6.8 now:
the black box plus `poly_cap`, `retrig`, `cond_engine`, `nmod`, `inta_curve` (version 4.01, BE4.01):
`BENTO_BASE=1.6.8 BE_DISABLE=step,hold,cond_ui,poly_at,inta_live`. Per-base M7 flags
(`BASE_SETTINGS m7_flags`): 1.6.8 builds with `-DBE_NOTES_ABOVE_127`, since its note clamp allows
0..163 and its M4 drops MIDI notes above 127; the poly cap, retrigger MIDI hits, curves and Note Mod
then pass such a note on untouched instead of treating it as note & 0x7F. On the device the S3 parts
other than the poly cap stay inactive until S4/S5: the per-step word, the curve pool and the Note
Mod settings are written by m4_step.c. [`test_s3_m7.py`](test_s3_m7.py) runs the whole stock
sequence player per block, at each base's own addresses, with our hooks in it (the 1.6.8 note-off
timing, conditions, retriggers, loop boundaries, poly cap, notes above 127), and stock's pad Note On /
Off (the live pad path of the poly cap). On 1.6.8 it is the only suite that proves the condition and
retrigger sites and the stack frame offsets their trampolines read: test_conditions and
test_retrig build their own frames and call our hooks, so they check our logic on either base but
stay green with a wrong 1.6.8 site or frame offset. test_notemod_route is the proof for Note Mod's
routing (sampler, bus_post) on 1.6.8. test_notemod_real (the M4 view objects) needs `step` and
runs again from S4. Which suites run on a build: `SUITES` in `tools/make_kit.py` (and `tools/run_suites.py`,
[`tools/TESTING.md`](../../tools/TESTING.md): parallel runs, affected suites, the workflow rule).

**Parity on 1.6.8 (S4+S5, v4.10).** Everything is ported except `mx`: the Mod Matrix page and the External
INST rows (EXT_BUILD / EXT_EVENT / MX_* hooks), which Jeff deferred. `mx` was split out of `step` (PATCH_GROUPS:
its patch descriptions match first; GROUP_NAMES; the code in m4_step.c and DEST_TYPE / DEST_NUM sit under
`#ifndef BE_OMIT_MX`, passed only when the group is left out of the image, never for a bisect, so 1.6.1 and every
old `BE_DISABLE` build keep their bytes; `BE_DISABLE=step` also disables `mx`). 1.6.8 leaves `mx` out by default
(`BASE_SETTINGS default_off`); `BE_ENABLE=mx` is refused with its 19 unreviewed entries. Without `mx` the F1
External modulation engine (m7_mod.c) sends nothing: no screen could change those routings; they still load and
save. A plain 1.6.8 build is the parity kit: `BENTO_BASE=1.6.8 build_m1.sh`. What 1.6.8 changed in our hooks:
the header generator's prologue (HEADER_GEN replay by its bytes), the description and root (+0x18: actions at
+0x8C, armed flag +0x1194, buttons +0x564), the UI consumer (1.6.8 keeps a pointer to the event record in r6; the
wrapper is chosen by the site's bytes), the M4 MIDI task (other registers, a guard for notes above 127:
`note_on_case`, BASE_SETTINGS `m4_note_on`), the mixer's pad-mode event (0x10D) and two model fields, the pad
router's pressure note (now the pad's Note On note, up to 163: h_poly and live AT follow BE_NOTES_ABOVE_127), and
the 256-step loop boundary of the count-on mode, track +0x30 (`-DBE_PLAY_COUNT_WRAP`: cond_loop ignores it, so A:B
keeps the 1.6.1 phase; S3 took the mode for Play Count, the review round found it is not: most likely open-length
recording, docs/plan-168-port.md).
Suites that run 1.6.8's own code in these paths: test_notemod_real (UI page set, drum / piano views, and
`HeaderThroughStock`: template loader, header tick, generator, HEADER_BUILD, the button widgets), test_step_xml
(stock's note writer, XML library and reader around our save / load sites), test_keys (stock's registry
builder: every key we name carries the same parameter on each base; claim()'s keys are free), test_controls
(`StockConsumer` / `StockButtons` / `StockMixer`), test_polyat (`M4MidiTask`: stock's MIDI-out task), test_s3_m7
(the player, incl. the Play Count wrap), test_holdstep.

**Analog oscillators on 1.6.8 (S6a, v4.21; v4.20 before its review).** Group `analog` (1.6.8 only: 1.6.1 lists its groups and leaves it out,
`-DBE_OMIT_SYNTH`, so v3.72 keeps its bytes). An "Analog" entry in the instrument menu makes a Wavetable track whose
WT1 / WT2 play a band-limited saw -> square -> 8 % pulse (Position), with Glide and hard Sync on the free 4th slots;
saved as `bento_analog*` on the track's params element. The DSP is a hard-float ELF (`dsp/`, a readable rewrite of
bento-playground's analog.h, GPL-3.0-or-later) in M7_DSP .. M7_DSP_LIMIT (stock's zero gap), reached through two
Wavetable vtable words; `compile_dsp` / `check_dsp_elf` refuse soft float, doubles, 64-bit division, RAM data,
constructors, unwind data and undefined symbols, `check_dsp_assumptions` the window. The M4 side is `m4_synth.c`
after BE4.10's image end (menu, page keys, value reads through CONTEXT_GET, encoder edits at the synth view, pane
texts, a CPU indicator in WT1's label from the synth view's tick, XML save / load). Which tracks are Analog lives in
the M4's own table in our slice (AN4, `AN4_SLICE`, taken from the canary's end), so a project load works before the
M7 is up; the M7 reads a published copy in the synth area (`synth_shared.h`): 32 KB below the Region (4 KB on 1.7.1
since 5.05), taken in the same reservation (48 KB; 20 KB on 1.7.1; m7_polyat.c; the Region alone when the pool keeps less than 1 MB) from the first audio block
after the M4's config line (h_consume), with a handshake (the M4 writes nothing there before the M7 header is stamped
for its boot). Any stock instrument action on an Analog track ends it. BE4.22 follows stock's object lifecycle
instead of BE4.21's sweep and swap watch: the M4's one object constructor drops every entry from an earlier boot before
the handle counter reaches it (H1: nothing new inherits Analog), a copy (load commit, save snapshot, preset, paste)
gets its source's Analog state under its new handle (H2: BE4.21 lost it across a load and a save), and a destroyed
object's entry goes (H3); test_handles runs stock's object store for all three.
The black box prints an `ANALOG` line at every save (CPU cycles per block, LOAD while Analog plays, keys, tracks,
why the area is not taken). No voice cap (Jeff). Suites: test_analog (stock's oscillator and voice code, golden kernel model, cost), test_inst_xml (stock's
instrument writer / reader), test_synth_ui, test_keys (the allow-list), test_handles (stock's object store: create,
copy, clone by handle, remove; the writer / reader on real nodes). Details: docs/plan-synths-168.md, "S6a" and
"Instrument handles (BE4.22)".

**Literal MIDI note 0 on 1.6.8 (BE4.22).** Group `note0` (1.6.8 only; `-DBE_OMIT_NOTE0` on 1.6.1): stock's five
out-of-line note-0 blocks (sequencer On / Off, pad On / Off, all-off) start with a b.w to `m7_note0.c`, which keeps
stock's drum note (pad 0..7 -> +0x2C, 8..15 -> +0x1C) only for a pad whose key is set and still routed (an internal
drum track with a MIDI Out channel) and otherwise sends note 0 itself (External tracks). The On sites remember their
decision per track slot and pad, so an Off (and a ratchet hit) is always the note its On sent, also across an
instrument change. Ratchet hits, Note Mod and curve playback use the same rule. Suite: test_note0 (stock's code down
to the M4 MIDI task's bytes, and the plan's sweep through stock's pad router: every note 0..127). Details:
docs/plan-ext-low-notes.md.

**Drum synths on One-Shot pads, the Kick (S6c, BE4.30; not yet verified on hardware).** Group `drums` (1.6.8 only;
`-DBE_OMIT_DRUMS` on 1.6.1). A pad whose sample is our carrier WAV (`tools/carriers/gen_carriers.py`, shipped in the
kit's "Drum Synths BE" folder) plays DaisySP's SyntheticBassDrum (vendored unmodified in `dsp/daisysp`, MIT) instead.
One site, D1: stock's per-voice one-shot render entry (`DRUM_RENDER`) branches to `dsp/drums.cpp` `dr_render`, which
recognises a voice's start by its start serial, tests the voice's open sample for the carrier once per start, renders
the Kick into the voice's scratch buffer and calls stock's post chain, so the pad's filter, envelope, level, sends and
routes act as on a sample. One cell per native voice (stock's one-shot pool has 32), no cap. Black box: the DRUMS line.
Suite: test_drums (stock's pool and root constructors, VOICE_START, the render entry and post chain; the Kick against a
host build of the vendored DaisySP, `dsp/host/kick_ref.cpp`). Details: docs/plan-synths-168.md, "S6c: the Kick, M7 part".

**The drum page (S6c-2, BE4.31; not yet verified on hardware).** On a One-Shot pad whose file is "BE Kick.wav", stock's
instrument page shows the Kick's knobs (Tune, Kick Dec, Tone, Accent, Sweep, Sweep Dec, Dirt) and Poly Mode in its
Config row (`m4_synth.c` D5 `dr_refresh`, D6 `dr_page_event`, the tick `dr_view_tick`: "Kick CPU nn% drums n%" in the
page's title label; the tick also puts the row back when stock's cell set (notification 0xA8) or a file change (0xC5)
rewrote it without a refresh, `dr_heal`). The values live in the M4's table DK4 (slice + 0x2000, `diag_shared.h DK4_SLICE`, 1152 B taken
from RAMCHK top), keyed by the pad's handle, published to the synth area's knob lines for the M7, saved as
`bento_drum_engine` / `bento_drum_k1..k7` on the pad's params element (X1 / X2), carried by stock's copies (H2 walks a
cloned track's pads, H4 `CHILD_DUP` a copied pad) and dropped with them (H1 / H3). Seven registry keys 0x1AE..0x1B4
(the reviewed allow-list). X1-X3 and H1-H3 are shared with Analog: a bisect leaves them stock only when both groups
are off. Suite: test_drum_ui (stock's page constructor, its notifications (cell set, file select), D5 / D6 / tick, XML
writer / reader and object copies). Details: docs/plan-synths-168.md, "S6c-2".

**Our slice on 1.6.8 (S2).** 1.6.8 owns D2 0x3003C000..0x30040000 (SAI DMA buffers, M7 MPU R14),
so on 1.6.8 `S_D2_SLICE` is AXI 0x2404D000..0x24050000 (the name stays): RAMCHK `axi`
0x2404CDC0..0x2404D000 is a guard band above the M7 stack, the slice uses +0..+0x2000, RAMCHK `top`
is the rest (as 1.6.1's `d2b`), and there is no D2 block. The M7 sees it through MPU R1, write-back
like 1.6.1's default map, so the same clean / invalidate rules hold (one writer per line, the M7
cleans what the M4 reads and invalidates what it reads from the M4). The M4's MPU maps AXI as
Device, where an unaligned access faults: all M4 code is built `-mstrict-align` on 1.6.8 (zig cc
0.15.1 ignores `-mno-unaligned-access`), and every emulated suite faults an unaligned M4 access
wherever the M4 sees Device memory (`ALIGN_RANGES` in test_diag.py: the slice on 1.6.8, RAMCHK `axi`
on both). `check_slice_assumptions` refuses a base where our RAM is below the M7 stack top,
overlaps the M4's stack (`M4_STACK_BOTTOM` up to its vector SP), or is pointed at by any image
word except the instruction encodings the table lists (`OUR_RAM_WORDS`) or by a `movt`.
[`test_slice.py`](test_slice.py) runs stock's own reset handlers and both cores' MPU setups in the
emulator, the cache model (`M7Cache`: M7 lines reach the M4, and the M7 rereads the M4's lines it
cached before the M4 booted; with cleans or invalidates ignored they don't) and the refusals. The
fields of stock objects the black box reads (ring indexes, link and audio counters) are `offset`
entries too, so a new base has to measure them.

The builder checks:
- the base image's hash and the original bytes at every patch site (the table's `orig`, plus
  each wrapper's replayed prologue against those bytes, and for the two probability helpers
  that re-implement a stretch of stock code, a SHA-256 of that stretch);
- that undoing every write reproduces stock exactly;
- the image size limit (≤ `0x18D334`, the largest the bootloader has accepted);
- that nothing reaches `0x081E0000`.

Tool gotchas it guards against:
- keystone mis-encodes Thumb-2 conditional branches to absolute targets, so they are
  hand-encoded and checked against the original instruction;
- zig cc strips symbols without `-g`;
- lld emits an ELF-header segment below the link origin, which is never written.

**Build switches** (for bisecting on hardware):
- `BE_DISABLE=<group,...>` leaves a group's stock sites unpatched and passes `-DBE_NO_<GROUP>`
  to the compiler. Groups: `step`, `hold`, `cond_engine` / `cond_ui` (alias `cond`), `retrig`,
  `poly_cap` / `poly_at` (alias `poly`), `inta_curve` / `inta_live` (alias `inta`, internal
  aftertouch), `nmod`, `rmidi` (MIDI retriggers), `trace`, `bbox`, `stall`, `irq30`; `diag`
  covers the four diagnostic groups. With `trace` off (`diag7` too) `d0_publish` doesn't run, so
  `region()` cleans the stats the M4 prints instead, at most once per 13 ms; what the last call
  before an idle stretch wrote shows up after the next call.
  Any other name (a typo) refuses the build with the list of known names (S4+S5 review: it used to build
  the default image silently).
- `stall`, `irq30` and `modtest` are off by default; use `BE_ENABLE=` to turn them on.
  `modtest` (v3.41+, External modulation test): LFO 1 → Mod Wheel (Pos Tri, 1/4), Env 1 →
  CC 74, LFO 2 → Pitch Bend (Sine, 1 bar, 15 %) on every External track.
- `BE_LABEL=` sets the boot-screen label (6 characters at most) and `BE_TAG=` the
  version suffix.

## Memory and code placement (v3.41)

- **M7 code**: `0x080DA000–0x080DE000`, inside stock's all-zero gap after the M7 image's
  data. The gap runs to `0x080E0000`, and nothing in the image references it.
- **M4 code** is appended after stock's end: `0x081B5000` black box (16 KB), hold-step
  `0x081B9000`, controls `0x081B9400`, step/curves UI `0x081BA400` (20 KB since v3.41), MIDI-out
  handlers `0x081BF400` (`0x5F` poly, `0x60` channel). The image is `0x17F500` bytes (v3.41).
- **Never touch `0x081E0000`+.** The M7's MPU maps it as a 128 KB read-only data
  region (most likely persistent storage), and the bootloader refused an image reaching it.
- **M7 heap end lowered** from `0x24048DA0` to `0x24048400` (three literals), reserving
  `0x24048400–0x24048DA0` below the M7 stack for our state lines.
- **Reset-surviving shared state** in D2 SRAM `0x3003C000+` (M4 MPU region 2): config,
  capture, curve state, load state, AT settings and the destination table. Every
  structure has a magic word, and its pointers are validated before use (see
  [the boot loop](#the-v325v331-boot-loop)).
- **SDRAM**: the M7 state region (9.2 KB, fixed since v3.70 at `0xC5FFC000`, the top 16 KB of stock's
  M7 ext pool, which the M7 reserves and caches write-back). Bump-allocated once per boot: the External
  modulation settings (v3.41, published at `0x3003DFC0`) and the curve pool
  (1 MB, 16384 handles, plus the save list and a 4 KB sidecar buffer).

### On 1.6.8 (since BE4.30)

`build.py layout()` holds the table (manifest `layout`); 1.6.1 keeps its v3.72 layout byte for byte.

| Block | Range | Size | Use |
|---|---|---|---|
| M7 DSP window | `0x080D0000..0x080DA000` | 40 KB (36 KB before BE4.44) | trampolines (first 0x100 B: Analog's two, the drums' D1), then the hard-float DSP ELF (Analog + Kick, 12.9 KB in BE4.30) |
| M7 code | `0x080DA000..0x080DF000` | | trampolines, then `m7.elf` (soft float) |
| CTRL (hold shortcuts, M7) | `0x080DF000`, `0x080DF800` | 296 B, 88 B | the pad input hook and the startup stub; at `0x080D9000` / `0x080D9800` before BE4.44 (W0, docs/plan-wt-fm.md 5: moved one page past the M7 slice so the DSP window grows by 4 KB; `build.py check_ctrl_placement`) |
| COND_UI | `0x081B7000..0x081B7200` | 512 B | probability clamp helpers (84 B used). 4 KB before BE4.30 |
| M4_CODE | `0x081B7200..0x081BE000` | 28,160 B | the black box (`m4_diag.c`, 24,424 B in BE4.30); 24 KB before BE4.30, when it had 152 B left |
| HOLD, CTRL, STEP, M4_POLY | `0x081BE000..0x081C5500` | | unchanged by BE4.30 (M4_LIMIT and every block after it keep their address) |
| SYNTH_UI | `0x081C5500..` | sized at link time | entry table and wrappers (158 B of 0x100), then `m4_synth.c` (11,824 B in BE4.31, 6,761 B in BE4.30: the drum page added 5,063 B); the image may grow to `0x18D334` (`0x081CD334`): 20,156 B left in BE4.31 (image end `0x081C8478`) |

The synth area (32 KB of SDRAM below the Region, `0xC5FF4000`, on 1.6.x; 4 KB, `0xC5FFB000`, on 1.7.1 since 5.05) is described in `synth_shared.h` and in
`docs/plan-synths-168.md` section 4.

### On 1.7.1 (P0, 5.00: core + black box + trace; P3, 5.03: + step; P4, 5.04: + analog)

`build.py layout_packed()` (BASE_SETTINGS `layout`); the reasons are in `docs/plan-171-port.md` (P0). Stock 1.7.1 ends at
`0x081C59B4`; its M7 zero gap starts at `0x080D82D4`. The image may grow to `0x19FE98` (image end `0x081DFE98`,
bento-playground's proven size on the same hardware revision); `0x081E0000`+ stays forbidden.

| Block | Range | Size | Use |
|---|---|---|---|
| M7 trampolines | `0x080D8400..0x080D8800` | 1 KB | bank 1 (reachable by poly AT's `bne.w`, +-1 MB); P0: the four trace trampolines (152 B) |
| CTRL_STARTUP | `0x080D8800..0x080D8900` | 256 B | the clean-start stub (60 B, `strd`); bank 1, because it runs before stock's MPU setup |
| DSP window A | `0x080D8900..0x080E0000` | 30,464 B | P4: the DSP trampolines (0x140) and the hot DSP (28,692 B; 1,452 B left; 0x100 aligned, ends at the M7 image's end) |
| M7 code | `0x081C5A00..0x081C9E00` | 17 KB | `m7.elf`, first block of the append run in flash bank 2 (2,990 B in P0) |
| CTRL_INPUT | `0x081C9E00..0x081CA000` | 512 B | the hold shortcuts' input hook (later) |
| COND_UI, M4_CODE | `0x081CA000`, `0x081CA100..0x081CF900` | 256 B, 22 KB | probability helpers (later); the black box (19,228 B in P0) |
| HOLD, CTRL, STEP, M4_POLY, SYNTH_UI, SYNTH | `0x081CF900..0x081DBD00` | | fixed slots for P2..P4 |
| DSP cold | `0x081DBD00..0x081DFE98` | 16,792 B | P4: the cold DSP (4,372 B: `build.DSP_COLD_FUNCS`: event-rate code and conditional per-block paths, e.g. `wt_frame_dc` while Position moves, `glide_coef` while gliding; their instructions are in the measured counts); the image ends `0x081DCE14` (12,420 B under the ceiling) |

RAM: stock 1.7.1's M7 stack moved up into 1.6.8's slice, so the build moves it down 0xF40 (all twelve literals, all or
none: `m7_stack_move`): heap `0x24020AA8..0x24049B48` (3,904 B less than stock), stack `0x24049B48..0x2404DB48` (16 KB),
RAMCHK axi `0x2404DB48..0x2404DB80`, the slice `0x2404DB80..0x24050000` (0x2480 B; RAMCHK top from `+0x2000`). The
clean-start stub zeroes `0x2404DB48..0x24050000` with `strd`. Stock's boot check (limit `0x24050000`) passes the moved
stack top; build.py hashes it (`check_boot_check`).

Step on 1.7.1 (P3, 5.03): drum encoders 5-8 (Condition, Retrig, Division, Ramp), piano encoder 7 (Condition),
hold-to-inspect, `be_step_v1` save / load with the legacy migration, strike velocity, pad defaults / locks, AT Rec / AT Out
(piano Sequence view, encoders 5 / 6) and the curves sidecar, with every stock view field from the 1.7.1 table (drum view
+0x40, piano view +0xB0, slot stride 0x470, UI event ids +2: `EV_ENCODER` 0xD1, tabs 0x4B..0x4D). Not on 1.7.1: the Note
Mod button (the M7 `nmod` group is left out, so the button and its bar are hidden: `BE_NO_NMOD`), the External INST rows
and Mod Matrix (`mx`), curves on internal instruments (`inta_curve`). Stock 1.7.1's document reader also reads
`/Plugins/*.xml`; those reads (only the card root's `/Plugins/`, after an optional drive prefix: a project in a folder
named Plugins is still a project) leave the project's load state alone (`BE_DOC_SKIP_PLUGINS`). P3 review: the step
code's allocations (strike state, Note Mod / modulation settings, the curve pool) run with interrupts masked like the
black box's (`BE_ALLOC_ATOMIC`, m4_step.c `bump_take`), and drum slots 5-8 are bound only while each is empty or holds
one of our keys (`BE_DRUM_SLOT_BACKOFF`; the piano slots already backed off).

Analog on 1.7.1 (P4, 5.04): the whole BE4.21-4.46 Wavetable synth engine (Analog / VA oscillators, native properties Type /
Shape / Sync / Glide / Sub FM / FM 1>2 / FM Atk / FM Dec, chunked and mixed sync, Shape modulation, FM on Wavetable
oscillators, FM Env 1 / 2 as Mod Matrix sources, Sub FM / FM 1>2 as destinations, the piano-roll destination list, the
pane identity / titles / hints). Every stock offset, frame slot, event id and template bound the analog code names is a
table entry (analog.cpp's oscillator / sub / parameter fields too: `S_OSC_*`, `S_SUB_*`, `S_PARAM_*`, the BE4.46 literals on
1.6.8) and `synth_witness.py` reads each back from stock's code at every analog build (both bases). 1.7.1 differences the
build handles: the property template has 0x321 entries and its users hold the count in `movw lr` / `mov.w r8` (patched to
0x329 / 0x328, no pad entry: the last run is the insert plugin's, which a stale last index would cut by 8), the synth view's
fields +0x40, UI ids +2 (`S_EV_ROW_REFRESH` 0xC5: m4_synth.c's 0xC3 is a no-op on 1.7.1), the Mod Matrix view +0x58. The DSP is
split (`dsp/dsp_split.ld`): window A holds the per-sample / per-block code, the cold block in bank 2 the event-rate code
(`check_dsp_elf` refuses a per-sample function there). drums stays left out.

## Not yet

- Settings UI for the polyphony cap and for pressure/velocity response curves.
- Aftertouch on drum (one-shot) tracks: recording is piano-roll only.
- Re-recording within one project only grows the curve pool. It is cleared on the
  next project load (v3.38).

---

## Poly aftertouch out of External tracks (M1)

Holding pads on an External track sends per-note **Polyphonic Key Pressure**
(`0xA0 note value`) on the track's MIDI port and channel, alongside the normal notes.
It has been verified on a MIDI monitor and on a poly-AT synth, with each held note's
aftertouch driving its own LFO rate.

### How it works

Stock firmware already does most of the work and then throws the result away:

1. Each pad's pressure reaches the audio core (M7) unmerged. The pad router
   (`FUN_08085540`) turns every pressure change into an internal **`0x0E` event
   `{target, note, value}`**. `value` uses the **same curve as velocity**
   (`min(raw, 0xD000) × 127 / 0xD000`), and `note` comes from the track's keyboard
   mapping.
2. The event is delivered to the External track's own handler (`FUN_08062020`),
   which has no case for `0x0E` and **drops it**.

The mod adds that missing case:

| Where | Change |
|---|---|
| M7 `0x08062466` | The handler's "neither note-on nor note-off" branch now goes through a trampoline. Every event type other than `0x0E` continues exactly as stock. |
| M7 `h_poly` (`m7_polyat.c`) | If the track's MIDI out is on (`track+0x86D1`): post `{0x5F, 0, port=track+0x31, ch=track+0x32, note, value}` to the MIDI-out queue stock's own note-on producer uses (`msg_send(engine+0x7C8, …)`) |
| M4 `0x081BD400` | Handler for event type `0x5F`: a copy of stock's Note On case with status `0x90` → `0xA0`. The builder checks the copy against the native bytes. |
| M4 `0x081052A4` | Jump-table slot `0x5F` (unused in stock) → that handler |

**M1b: polyphony cap (per track, hard-wired 6 until the settings UI).** All
External MIDI notes are posted through five `bl msg_send` sites; each now goes
through an 8-byte stub that adds the track object (`r4`, or `r6` at the stop/all-off
site) and calls `h_note`:

| Site | Role |
|---|---|
| `0x0805F92C` | sequencer Note On (`note_route`) |
| `0x0805FF50` | pad Note On |
| `0x0805FE44` | sequencer Note Off |
| `0x08060088` | pad Note Off |
| `0x08061966` | Note Off on stop / all-off |

- A Note On past 6 sounding notes sends a Note Off for the **oldest** first. That
  note's later native Note Off is **swallowed**, so it can't cut a newer note on the
  same number.
- A Note On for a note that's **already sounding retriggers the same voice**
  (Note Off, then Note On) and owes one native Note Off.
- Everything else passes through unchanged. Before the state region exists (very
  early boot), all notes pass through.
- Pressure is only sent for sounding notes, so stolen notes go quiet.
- State (voice lists for 16 tracks × 8 voices, 72 pressure entries, per-port
  budgets) lives in a region the M7 reserves at the top of its ext pool and owns (v3.70). It is
  zeroed on a new M4 boot generation and on a new M7 boot, so nothing stale survives a reset. If the
  pool is not the shape we know, the state stays off and notes pass through. The M4 reads only the
  stats, at most one publish old. Its "previous boot" line can show them as 0: both cores restart,
  and the M7 can zero the region before the M4 prints. Which comes first is unmeasured.

**Output control.** DIN MIDI carries ~1,000 messages/s, and the M7 → M4 MIDI ring
has only 16 slots with no overflow check. So pressure is sent:
- per note: **changed values only, at most every 10 ms (100 Hz)**. A held-back
  value goes out with the next pressure event for the track;
- per DIN port: at most **400 messages/s**, in bursts of up to 4 (v1 had one global budget).

Measured on hardware: minimum gap 10.6 ms, no repeated values
(`logs/M1_run1_polyat.log`).

---

## Aftertouch sequencing (M2, v3.22–v3.40)

### Capture (M7) and recording (M4)

- **Capture**: the M7 pad input hook (`h_input`) samples each pad's pressure every
  **8 ms** into that pad's capture slot (two per pad, alternating per press), using the
  same curve as velocity. A press longer than 1024 samples (~8 s) halves the resolution
  as often as needed, so any hold fits.
- **Binding**: melodic recording (`FUN_081373EE`) inserts a note at note-on with length 0,
  through stock's insert (`0x0812E070`, caller `0x081377CE`). That note's pitch is bound
  to the oldest held, unbound capture slot (FIFO). The record carries no pad number, so
  press order is the link.
- **Attach**: at note-off stock sets the length (`0x0812E0CE`, caller `0x081378F8`). The
  capture is resampled linearly to **16 points per step** (sample k at the note's
  start + 15k playback ticks), stored in the curve pool, and its handle goes into the
  note's word. With AT Rec Off for the track, nothing is attached.
- **Note word** (`+20`, tag `0xB7`): condition [23:17], curve handle [16:3] (14 bits),
  locks [2:0]. A note without a curve keeps the `0xB6` step word or 0.

### Save and load: `curves.bnt`

Stock's `project.xml` stays stock-readable. The curves live in a sidecar next to it:

```
"BNTC"  u16 version = 1  u16 count
count x { u16 samples, u16 bytes, encoded bytes }
  0x00-0x7F  a literal value
  0x80-0xBF  repeat the previous value ((b & 0x3F) + 1) times
  0xC0-0xFF  two deltas: ((b >> 3) & 7) - 4, then (b & 7) - 4
optional "TRKS"  u16 n  rec_off[n]  out_mode[n]     (out_mode 0 Poly, 1 Off, 2 Channel)
```

- A curve note's XML word (`be_step_v1`) carries its **1-based sidecar index**, not the
  pool handle.
- **Save**: hooked after stock's own `project.xml` write (`0x0813044C`). The sidecar is
  written right then, from an SDRAM buffer: the SD card's DMA can't reach D2 SRAM or the
  M4 stack (v3.27 crashed on exactly that). Our code never touches the card at any other
  time. FatFS isn't reentrant, and the card access of builds up to v3.20 caused crashes.
- **Load**: the document reader hook (`0x08130A18`) remembers the path. At the first note
  of a `project.xml` load the pool starts over (v3.38), the sidecar is decoded, index i
  maps to handle base + i − 1, and `TRKS` restores AT Rec / AT Out. Nothing touches the
  track model during a load (v3.30 did and looped on autoload). The AT destination table
  is published from the next UI tick instead.

### Playback

- **Start**: the retrigger accept hook (after stock's `note_route`) starts a player for a
  curve note: 64 players, shared across all tracks. **Emit**: once per track per audio
  block, each player catches up to the samples now due, using stock's tick → sample
  conversion (`0x080A2200`), so tempo changes are followed. Only the latest value per
  block is kept.
- **AT Out lookup**: the M4 publishes per track its MIDI port, channel parameter and AT
  Out mode (`0x3003DF80`).
  - External tracks match on port and channel. The M4's channel is **1-based** (M7
    byte + 1), and 0 marks a non-External track (v3.33 matched exactly first and hit
    the wrong track).
  - Internal tracks use their track index, `track+0x86D4`, confirmed on hardware against
    the pad router's index.
- **External, Poly**: an oldest-first send pass across all players. A note is eligible
  once its value changed and its share of the port has elapsed: max(8 ms, notes on the
  port × 2.5 ms). Each port has a token bucket of 400/s. The M7 posts event `0x5F`;
  the M4 handler (jump-table slot `0x5F`, a copy of stock's Note On case) sends `0xA0`.
- **External, Channel**: one aggregate per port/channel, the highest current value of
  its sounding notes, live and recorded together. It sends `0` once none sound. Event
  `0x60` → M4 handler (slot `0x60`) → `0xD0` with one data byte.
- **Internal instruments**: stock's voice engine (`FUN_080945E0`, case `0x0E`) already
  sets each matching voice's pressure to value / 127 for the pad router's live events.
  Playback posts the same event `{0x0E, 0, key, note, value}` through the engine bus
  (`0x0809ECA0`), at most every 4 ms per note. The instrument key follows `note_route`'s
  rule: the per-pad table `track+0x86DC[pad]` unless `0xFFFFFF00`, otherwise
  `track+0x10` (v3.37–v3.39 used `+0x10` alone and posted to key 0). Channel mode
  posts the aggregate to every sounding note.
- **Live pressure and AT Out**:
  - External tracks: the External handler hook (`h_poly`) applies the mode.
  - Internal tracks: a hook at the pad router's post (`0x08085B6C`) applies it.
  - Drum tracks (per-pad keys) and External targets pass through that hook untouched.
  - Live internal Channel entries expire 300 ms after their last update.

### Settings UI

- **Encoders**: AT Rec and AT Out are registry lists in parameter keys claimed per boot
  (6 keys from the top, magic `STP2`). They are bound to slots 5/6 of the piano roll's
  Sequence view header (view flag `+0x125DAC`).
- **Save button**: a change sets the app's modified byte (`+0x36C4`) and calls stock's
  post-edit refresh (`0x0813130C`), as stock's own edits do, so Save lights up.

## MIDI retriggers (v3.39, not yet verified on hardware)

Until v3.39, retrigger hits went to the internal sound only (MIDI out was masked while
a hit was posted). Each hit on a MIDI-out track now also goes straight to the MIDI
queue. It deliberately bypasses the polyphony cap's same-note rule, which would owe a
native Note Off per hit that never comes, leaving the last note hanging.
- Original note still sounding: Note Off + Note On, re-articulating the voice. Stock's
  own Note Off still ends the last one.
- Original already released (short gate): Note On, then our own Note Off half a division
  later.
- An open hit is closed at once if the burst is cut off by a new note on the pad or
  dropped as late (transport stopped).

`BE_DISABLE=rmidi` restores internal-only hits.

## The v3.25–v3.31 boot loop

After running stock firmware once, every build with the black box looped at boot, even
builds that had run for hours. Re-flashing, disabling autoload and unplugging USB didn't
help, while stock booted. Bisect builds settled it: all groups off (B0) and step only (B1)
booted, and every build with the black box looped.

**Cause.** At boot, `init()` printed the previous boot's counters *before* re-initialising
its config line. Since v3.25, `counters()` followed `CFG->region`, a pointer in
reset-surviving D2 RAM, checking only that it was non-zero. After a cold start D2 holds
its power-up pattern, so the M4 faulted there, and every warm reset kept the same
garbage. **Fix (v3.32)**: the pointer is used only if the line's magic is ours and it is
an aligned SDRAM address. The sidecar writer also requires this boot's generation. The
rule now applied everywhere: **no pointer from reset-surviving RAM is followed without
a magic word and a range check.** A test boots with junk in that RAM.

---

# History of earlier features

Sections in the order they were added; later sections can supersede details in earlier ones.

## Trigger conditions (since v2.4; NOT, 1ST, PRE since v2.9)

A port of [bento-community-lab](https://github.com/t4kbsv99sn-source/bento-community-lab)'s
T2 trigger conditions (GPL-3.0-or-later), on stock 1.6.1, for **every sequencer track
type**, extended. Turn a note's **probability** clockwise past "Always":

`1ST, !1ST, PRE, !PRE, 1:2, !1:2, 2:2, !2:2, 1:3, !1:3, … 8:8, !8:8` (74 conditions)

- `A:B` plays on pass A of every B passes of the clip (counted from launch/restart);
  `!A:B` on every other pass.
- `1ST` plays only on the first pass after launch/restart; `!1ST` on every later pass.
- `PRE` plays if the most recent `A:B`/`!A:B`/`1ST`/`!1ST` decision on the same
  sequence passed (false until there is one); `!PRE` the opposite. PRE steps don't
  change that state; plain % probability doesn't count (stock rolls it after us).

Stored in the native probability byte, with **stable values** so projects saved by
earlier versions keep their meaning: `A:B` 100–134 (as Lab), `!A:B` 135–169, `1ST`
170, `!1ST` 171, `PRE` 172, `!PRE` 173. The list order is a separate display mapping
(two 74-byte lookup tables). Stock firmware shows these notes as plain probability.

- M7: `m7_conditions.c` (`cond_decide` at the probability gate `0x08060B64`,
  `cond_loop` at the loop boundary `0x08061740`); counters `16 × 32 B` at `0x24048A60`
  (`r[0]` = PRE state), re-initialised each boot.
- M4: probability list 100 → 174 entries, labels at `0x081B4400`, lookup tables at
  `0x081B4300`/`0x081B4380`, Lab's five piano-roll/drum editor conversions rewritten to
  use them (`0x081B4000`).
- Planned: Condition and Probability as **separate encoders** (both editors), together
  with the retrigger groundwork (per-note storage + XML).
- `test_conditions.py`: every condition over two cycles, NOT = inverse, 1ST across a
  restart, PRE semantics and reset, labels, drum and piano-roll conversions for every
  value including stepping through the list one click at a time.

## Inspect a step (since v2.5; reworked in v2.7; 400 ms hold since v3.11)

Stock already selects a held step (pad or touch): while you hold it, the encoders show
and edit that step. But releasing a step held for under a second toggles it, so a quick
hold-and-edit also deleted it. **Now any encoder edit while holding keeps the step on
release**, and since v3.12 a hold of **150 ms** (stock: 1000; v3.11: 400) counts as a hold, not a tap
(`cmp.w r3, #0x3E8` → `#400` at `0x0815D284` pad release and `0x0815D484` touch release). After release, the encoders show the defaults for new steps again, as on
stock (v2.5 kept the last step selected after release, as Lab does; Jeff preferred
stock's behaviour). One-shot (drum) step sequencer only; the piano roll selects notes
by touch natively.

- M4 only: `m4_holdstep.c` `step_edit`, from Lab's T2 holdstep (GPL-3.0-or-later), at
  the three step-editor encoder handlers (velocity `0x0815C7C4`, condition
  `0x0815C8AC`, timing `0x0815C990`). No RAM state; selection code untouched.
- `test_holdstep.py`: stock's own press/release/touch/edit code runs. On plain stock
  exactly the 7 edit-protection tests fail.

## Crash history (since v2.7)

`BENTO_CRASHES.log` on the card gets one line per boot (at its first log write) and one
per crash record that appears mid-session: `boot|live gen ms count cause pc core lr
frame_pc`. It is only ever appended, so every reset stays attributable even when the
session log (current + previous boot only) has moved on.

## Hold shortcuts (since v2.6)

Port of Lab's K16 hold controls (GPL-3.0-or-later) as in CH10, **without PROJ as Shift**:

| Hold | Pads | Release |
|---|---|---|
| TRACKS | top row: track 1–8 instrument page; bottom row: its sequencer (playing clip if any) | stays on the destination |
| LAUNCH | bottom row: start the track's selected clip; top row: stop it | back to your screen if used (pad or encoder); a plain tap stays, as on stock |
| MIXER | shows Solo/Mute; top row: solo, bottom row: mute; encoders work | as LAUNCH |
| INST (drum sequencer only) | pick a sound | back to the sequencer with that sound selected; no pick = stay in INST |

While a hold button is down, pads don't play notes. PROJ is not a modifier: PROJ + pad
plays as on stock.

- M7: `m7_controls_input.s` (pad receiver hook) and a startup stub (startup site `0x080404B6`, both bases). 1.6.1:
  at `0x080D9000` / `0x080D9800`, pad receiver site `0x0808D1FE`. 1.6.8 since BE4.44: at `0x080DF000` / `0x080DF800`
  (the page above our M7 slice), pad receiver site `0x0808DCDE`. The startup stub initialises only its own state line `0x24048CA0`. Lab's
  startup also zeroed lock RAM that is heap in our layout, and its UI startup zeroed
  `0x24048000–0x24048800` (our black-box slice): both dropped.
- M4: `m4_controls.c` (consumer `0x0813F98C`, INST selection observer `0x0813BD10`,
  mixer render vtable `0x0819DD20`); state `0x24048CC0–0x24048D48`, reset per boot.
- `test_controls.py`: Lab's input and UI tests (stock's real pad receiver and UI queue
  run) plus ours for PROJ, encoder-as-use and boot reset. `lab_receiver_fixture.py` is
  Lab's fixture, unchanged. With Lab's PROJ mask the PROJ tests fail (checked).

## Audio DMA stall monitor (since v2.8)

Investigating idle restarts (stock crash cause 5, M7 watchdog). The M7 main audio loop
(`FUN_0808DF00`) refreshes the window watchdog (`WWDG1`, ~0.28 s) **only while the
audio DMA advances**, and checks DMA2 streams 5 and 7 itself. A watchdog record there
therefore means "audio DMA stopped", but stock records nothing about why. The M4 now
samples DMA2 S5/S7 every UI-loop pass; if a stream seen running stops (NDTR unchanged
≥ 30 ms, or disabled) it snapshots `LISR/HISR`, both streams' `CR NDTR PAR M0AR M1AR
FCR` and the SAI `SR/CR1` behind `PAR` (only for SAI data registers) into M4-only RAM
`0x24048400` that survives the reset, logs `!!! AUDIO DMA STALL`, adds a `stall` line to
`BENTO_CRASHES.log`, and prints the snapshot again at the next boot. The `#` status
line shows whether each stream has been seen running.

Layout change: the M4 poly-AT handler moved to its own block `0x081B8000`; the logger
slot is now `0x081B5000–0x081B6C00`; inspect-a-step wrappers `0x081B6C00`, code `0x081B6D00`.

## Version label (since v3.0)

Builds show **`BE<version>`** (Bento Enhanced) where stock shows `1.6.1`: on the boot
screen and in the `<version>-cont-<n>` info string. One `VERSION` constant in
`build.py` drives the label, the binary marker and the manifest; kits are packaged as
`flash/bento_enhanced-v<version>/`. The boot screen copies only the first 6 bytes of
stock's 8-byte version slot (`0x0818BAD4`, used by `FUN_08162950` and
`FUN_08131024`), so the label is at most 6 characters (`BE3.10` fits). v3.0 = v2.9 +
the label.

## Black box v3.1: who stalled, when, and in which firmware

- **M7 audio stall record** (`m7_stall.c`): the main audio loop's watchdog refresh
  (`bl 0x080A0460` at `0x0808DF54`, progress) and message pump (`bl 0x080816C0` at
  `0x0808DFB4`, waiting) are hooked. After 100 ms without audio progress (the watchdog
  fires at ~280 ms) the M7 records, once per boot, PRIMASK/BASEPRI/FAULTMASK, ICSR,
  MSP, the NVIC enable/pending/active words for IRQ 32–95 (DMA2 S5 = IRQ 68, S7 = 70)
  and the DMA2 flags and S5/S7 state, at `0x240484A0` (tracking line `0x24048480`
  kept separate so a cached copy can't resurrect a cleared record). Printed at the next
  boot. This separates "DMA stopped" from "DMA running but its interrupt not serviced".
- **Header:** firmware label (read from the patched version string), boot generation,
  RTC wall clock, and the previous boot's last UI-loop pass (ms and RTC). A reset long
  after the last pass happened while the UI loop wasn't running (e.g. SD Reader Mode).
- **`BENTO_CRASHES.log`** lines now carry `fw=` and `rtc=`.
- **Layout:** one table in `build.py` (logger 10 KB, hold-step, controls, poly handler);
  linker-script ORIGIN/LENGTH and the tests' addresses come from it (manifest `layout`).

## Retrigger scheduler (R2 prototype, v3.2)

`m7_retrig.c`. Stock posts each accepted note once through `note_route`
(`0x0805F8E0`) with a sample offset into the current block; its event queues are per
block, so extra hits can't be posted ahead of time. Instead:
- **accept:** a stub replaces `bl note_route` at `0x08060B9A`: stock's call runs
  unchanged, then the note's 64-bit tick (caller `sp+0x20`) queues a burst of N hits at
  `tick + k × division` (playback ticks, 960 per quarter). A new note on the same track +
  pad cancels a pending burst.
- **emit:** at the entry of the timed-note processor (`0x08060820`, once per track per
  block) each due hit goes through `note_route` with its offset from stock's own tick →
  sample conversion (`0x080A2200`), so tempo is followed; > 50 ms late = dropped.
- Velocity of hit k of N: `vel × (1 + ramp% × k / N)`, clamped 1–127.
- Burst table (16 × 32 B) lives in the M1 region (validated per boot, zeroed with it).
- *Superseded: settings come from each note since v3.3, and MIDI hits are sent since
  v3.39 ([MIDI retriggers](#midi-retriggers-v339-not-yet-verified-on-hardware)).*
- **Prototype scope (v3.2):** fixed settings on **pad 16** of every track (3 hits, 1/16T,
  −60 %) until per-note storage and the encoders exist; internal sound only (MIDI-out
  is masked while a hit is posted; MIDI ratchets need their own note-offs).
- `test_retrig.py` drives the real patched sites (accept stub with a stock-shaped caller
  frame, processor-entry trampoline): block placement and ramp, cut-off by the next hit
  on the pad, other pads/tracks untouched, late drop, MIDI masked and restored.

## Per-step Condition and Retrigger encoders (v3.3)

**Drum step sequencer:** encoders 5–8 = **Condition, Retrig, Division, Ramp** for the
held/selected step(s). **Piano roll:** encoder 7 = **Condition** for the selected
note(s). **Probability is plain percentages again**; a step plays only if its
condition passes *and* its probability roll passes.

- **Storage:** the note record's `+20` word (notes only; stock uses `+20` for
  automation/XY/scene items): tag `0xB5`, condition (7 bits), retrigger hits (4),
  division index + 1 (4, 0 = 1/16), ramp (signed 8 bits, %). All defaults → word 0, a
  stock-identical note. Saved as XML attribute `be_step_v1` (save hook `STEP_SAVE_SITE`,
  load hook `STEP_LOAD_SITE`, where stock has just parsed `cond` and is about to insert the
  record). **Migration:** conditions saved by v2.4–v3.2 in the probability byte
  (100–173) move into the word on load and probability becomes Always.
- **Encoders:** empty parameter-registry keys (`S_REGISTRY`, `S_REG_KEYS` x 32 B) are
  claimed per boot from `S_CLAIM_TOP - 1` down (1.6.x: the registry's top; 1.7.1: `0x1F2`, below
  stock's new plugin keys, so the same eleven keys as on 1.6.8) and registered as lists (labels
  generated from `build.py` into `step_tables.h`). Drum: keys go into stock's step-view slot table
  (`S_DRUM_KEYS`) entries 5–8 before stock's header builder (`DRUM_HEADER`); values and titles are
  set after it; encoder events (`DRUM_ENCODER`) edit the matching held/selected steps (stock's
  matcher), publish and redraw. Piano: slot 7 (empty in stock's flash key table, checked at every
  build) is bound after stock's header (`PIANO_HEADER`); events (`PIANO_EVENT`) edit the selection
  list and commit through stock's `PIANO_COMMIT`. Addresses: the base tables (1.6.1 history in
  the sections below); view fields and slot geometry: `S_DRUM_V_*`, `S_PIANO_*`, `S_SLOT_*`.
- **Playback:** the condition gate reads the word (`cond_decide(seq, prob, word)`): a
  condition there gates, then stock rolls the probability. The retrigger scheduler takes
  hits/division/ramp from the word (pad-16 prototype removed). Legacy byte conditions
  still play if any remain.
- `test_step.py` (13): XML round trip, foreign/automation words ignored, migration,
  key claiming and labels, header slots, drum edits (selected steps, this pad only,
  clamping, clear-to-stock, nothing selected), stock keys pass through, piano slot 7 and
  edit/commit, other piano events pass through. `test_conditions` / `test_retrig` /
  `test_holdstep` updated (word conditions vs byte conditions agree for every value).

## Defaults and locks for velocity / probability / offset (v3.4)

Drum step sequencer. **With no step held**, turning Velocity/Probability/Offset sets
the **pad default (per clip)** and every step on that pad that isn't locked follows it.
**Editing a held step locks** that parameter for the step; **setting it back to the
default unlocks** it. Steps whose value differs from the default without a lock (e.g.
recorded live) are locked when the default changes, never overwritten. Switching pad or
clip loads that pad's default (the most common value among its unlocked steps).

- Lock bits live in the per-step word, **format v2** (tag `0xB6`: ramp as a 6-bit index
  in 5 % steps, 3 lock bits); v1 words (v3.3) are still read and rewrite as v2 on edit.
- The pad default is recomputed from the notes (most common unlocked value) before
  every edit and on every header refresh: stock resets its own "new step" fields to
  100 / Always / 0 (`0x0815C060`, `0x0815CDB2`), so they can't hold the default (v3.4
  trusted them, and steps got locked instead of moved: fixed in v3.5).
- Notes without lock data (older projects) load unlocked; a value that differs from the
  pad default is locked, not overwritten, the first time the default changes.
- Notes keep their concrete values: stock firmware plays them exactly the same.
- Stock's three edit functions are wrapped (hold-step release protection, `param_pre`,
  stock's edit, `param_post`). `test_step.py` drives stock's real edit functions.

## Strike velocity (v3.6; header button since v3.9)

Drum step sequencer (step and sequence views): **a step you tap in takes the velocity
of the hit** (locked if it differs from the pad default). Touchscreen taps get the
default. **On/off: the "Strike Vel" button in the bottom bar between Sequence and Undo**,
outlined while on (default on; kept across warm reboots, not power-off).

- M7: `h_input` keeps a **strike per pad** (since v3.12) in an M7-written line
  `0x24048D60`: a press counter and the **peak** of stock's velocity formula
  (`min(raw, 0xD000) × 127 / 0xD000`) over the press (`0xAC`) and its first 8 pressure
  samples (`0xAE`), so a quick hit isn't read at first contact. Pads hit together each
  keep their own strike. Peak countdowns live in the stall recorder's spare M7 bytes.
- M4: the drum step pad-press handler (`0x0815D1EC`) takes a fresh strike as pending;
  stock's toggle (`0x0815D114`) is wrapped and, when it creates a step, gives the new
  note that velocity (each pad its own; the UI's per-pad state is bump-allocated once per
  boot). A strike is used once and only within 3 s.
- Notes created by **any** view go through stock's insert (`0x0812E070`), hooked so the
  drum **Sequence** page (drawn by the piano-roll view object, with its own step entry)
  gets strike velocity too: a strike < 500 ms old, not already used, on a drum track,
  locked (v3.11). Bulk inserts (Double Seq, Paste) are never touched.
- Button: after stock generates the header description (`0x08134800`, six 48-byte
  action records at `+0x74`), our record goes into the rightmost free normal slot (left of
  Undo) with `+0x21` lit while on; the header root's layout flag (`0x30034D48+0x117C`) is
  re-armed when our record differs from the applied header, because stock only applies a
  slot's visibility at page change. Its action id `0x10F0` is caught at the drum view's
  event handler (`0x0815D600`) in Step view, and at the piano-roll view object's handler
  (`0x0815A598`) in Sequence view (stock draws the drum Sequence tab with the piano view).
  Shown on page `0x27` whenever the selected track is a one-shot (drum) instrument (type
  `0x0E`), never for pitched tracks (v3.9 used a view flag that the Sequence tab cleared).
  The black box status line shows `strike btn calls/drum/slot/ins/off`. Method and helpers from Lab's
  `header_actions.c` (their Select button).
- v3.6/v3.7 used a hamburger-menu item instead; it couldn't show its state reliably and
  was removed in v3.8.

## Diagnostics history (v2.1–v2.2)

**v2.2 (black box).** Device logs from v2.1 showed crashes outside our code: two
M7 faults on floating-point instructions in stock code (`vmul.f32` in DSP, `vpop`
in the M7 message loop, the latter leaving the audio engine parked while the UI kept
running) and one M4 fault in the USART1 interrupt. MIDI ring overflow was ruled out
(peak 4/16). v2.2 adds:
- **live crash capture:** the UI thread watches the stock crash counter and an M7
  heartbeat; a new crash or a stopped audio core immediately writes the crash record,
  counters and the last trace records;
- **stack-depth probe:** every hook records the lowest M7 stack pointer (the M7 stack
  bottom at `0x24048DA0` sits directly above Lab's state and our slice);
- **post-mortem:** the previous boot's last trace records and counters (they survive
  reset in RAM) go into the next boot's header;
- the previous-log copy moved to the first real write (on the device it ran before
  the SD card was mounted); 256 KB buffer; leaner logging.

**v2.1 (crash evidence).** After one unexplained instant reboot during M1b
testing (not reproducible), the logger was extended:
- every boot's log header carries **stock's crash record** from the RTC backup
  registers (written by the M7 fault handlers and kept across reset): crash count,
  cause, **faulting PC**, core, timestamp, stack pointers, plus all 32 raw registers;
- the previous boot's log is copied to `\BENTO_DIAG_prev.log` before anything
  is written, so a crashed session survives the reboot;
- writes append only new text (stock FatFS honours `FA_OPEN_APPEND`) instead of
  rewriting up to 64 KB on the UI thread;
- every post to the 16-slot M7→M4 MIDI ring measures its fill. The summary line
  reports `max_fill` and `overflows`, and any overwrite is always logged. Leading
  hypothesis for the reboot: ring overflow during note bursts;
- the voice and pressure updates run with interrupts masked (re-entrancy guard).


`m7_diag.c` / `m4_diag.c` log the pad → MIDI path. The M7 writes records to a
RAM ring; the M4's UI thread writes `\BENTO_DIAG.log` to the SD card after the
pads have been idle for 1.5 s. The logs in `logs/` are the device runs that
located the path (`diag_run1_v2.log`, `diag_run2_v3.log`) and the first
poly-AT session. The 64 KB buffer fills quickly when every pressure message is
logged; M1b will sample instead.
