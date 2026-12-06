# Stock 1.7.1: port plan and plugin strategy (2026-12-05)

1010music's 1.7.1 adds **USB audio hosting** and an official **plugin SDK** (ABI 1.0: audio FX as Live FX on the X/Y pads or
one insert per track). This plan covers the port of bento_enhanced from stock 1.6.8 to stock 1.7.1, and which features
move to plugins. Evidence (all reports, scripts, prototypes): `bento_mods\evidence\171\` (wf1..wf7, ghidra171-scripts).
Firmware images are never committed. Labels: M = measured, I = inferred.

## Decisions (Jeff, 2026-12-05)
- **Prefer official mechanisms.** Anything the SDK can do ships as a plugin; firmware patches only for what it can't
  (sequencer, MIDI, UI). Plugins are distributed directly as files, not through the firmware patcher.
- **Native Track FX (be447: TFX-2..4, BE4.48/4.49) is not released on any line.** Comp/clip becomes the **BE Strip** plugin.
  be447 stays as an archive branch; its DSP, D17 (bad input -> silence), D19/D20 units/defaults carry over.
- **Ship order:** an early 1.7.1 build with live External poly AT + poly cap, then conditions/retrigs, then strike velocity
  and the M4 UI. Port baseline: **main 91e73e0** (default image byte-identical to v4.47; the v4.47 tag's drums build fails
  the libm check, fixed on main by 0808101).
- **Flash ceiling 0x19FE98** (image end 0x081DFE98, bento-playground's proven size, same HW revision). Never write at or
  above 0x081E0000 or below 0x08040000.
- **Drum Synth stays a native track.** Plugins target effects and melodic voices.
- **Licenses decided per plugin.**

## What 1.7.1 changes for us (M unless noted)
| Area | Change | Consequence |
|---|---|---|
| M4 append area 0x081B7000.. | stock M4 now ends 0x081C59B4 (+60,288 B) | re-base from 0x081C5A00: default ends 0x081D8264 (31.8 KB spare), drums 0x081D9C34 (25.2 KB) |
| M7 DSP window 0x080D0000..0x080DA000 | stock M7 data ends 0x080D82D4 | 31,744 B left in bank 1 (0x080D8400..0x080E0000) for hot DSP; cold code to bank 2 |
| AXI slice 0x2404D000..0x24050000 | M7 stack moved to 0x2404AA88..0x2404EA88 | move heap end + SP down 0xF48 (12 literals, all 6 SP + all 6 heap-end together); slice 0x2404DB80..0x24050000 |
| ITCM 0x100..0x10000 | plugin code space, zeroed at boot | we never used ITCM: no collision; retire the ITCM sprint idea |
| Registry | 498 -> 538 entries, no renumbering; plugin keys 0x1F2..0x219 (0x214/0x215 empty) | cap our key claim below 0x1F2 |
| MIDI dispatch | events 0x5B..0x63 identical; 0x5F/0x60 slots free | AT handlers hook as before |
| M7 hook sites (poly AT, live AT, cond, retrig) | relocation only | **except POLYCAP: 3 of 5 sites keep their bytes but the track register moved** (SEQ_ON r5, PAD_OFF r5, ALL_OFF r9): per-site re-measure |
| Step header / views | +0x1C in two places | per-field offset table entries, S5-style re-measure for strike velocity |
| Project XML | version 2 -> 3; be_step_v1 writer/reader unchanged | device check: does our step data survive a 1.7.1 save |
| MIDI Out Port = USB | now the computer port | AT follows notes (accepted) |
| Disk-mode tail 0x080F9000..0x08100000 | statically unreferenced, but Playground reports a boot loop from a disk-mode write | **don't use** (2 of 2 adversarial checks: unsafe); fallback layout above |

Playground (hunting-ghosts/bento-playground, now on 1.6.8): their 1.6.8 addresses agree with our table everywhere they
overlap (30/30); their build cuts the M7 heap by 36 KB and runs (evidence for our 3.9 KB shift); no 1.7.x work.

## Plugin host facts that matter (M, Ghidra on 1.7.1)
- process() runs on the M7 per track, after the instrument and before level/pan/sends; DWT-timed against
  frames x 500 cycles; 4 consecutive over-budget blocks turn the plugin off. The 1 KB state lives in SDRAM.
- The per-track note list is filled only from the note-route functions our cond/retrig patches feed: **gated and
  retriggered notes reach plugins**. Retrig note-offs to plugins are an optional ~30-line add.
- host_api is a const struct reached through one literal (0x080A8824); no signature checks. A BE host extension
  (read poly AT, emit notes for arps via a pre-pass on the track-node vtable slot 0x080B4CD4, zero latency) is feasible,
  but deferred until after the port. Rules: bounds-check every plugin argument (a fault in our flash code is not
  quarantined by stock), and make discovery collision-proof against 1010's future ABI 1.x growth.
- Multisample voice -> insert path: no DC blocker; the voice filter is bipolar (above 0 is a high-pass); mono sample
  without pan = mono bus; velocity linear; smpl loops and unity notes honoured, loop end inclusive.

## Architecture lessons adopted (RAM, flash, CPU)
1. Build check: hash stock's boot check and refuse a build whose SP or pool margins would fail it (watchdog boot loop).
2. Test: after the heap/SP move, stock's stack canary, sentinels and DMA bound all point at the new layout.
3. clean_start zeroes 8-byte aligned (AXI ECC is 64-bit; 1.7.1 counts ECC errors).
4. Global flash-write guard in build.py: refuse < 0x08040000, 0x080E0000..0x08100000, >= 0x081E0000.
5. Per-engine instructions/sample ceilings in the emulated tests (plugins may take up to half the block now).
6. Use stock's load meters (PASS_TIMER, Plugins tab) instead of adding our own; no new runtime diagnostics.
7. PROVEN_MAX per base (1.6.8 0x18D334, 1.7.1 0x19FE98).
8. CPU: remove the per-sample VDIV in the FM path; 32 B alignment of kernels; copy hot state to locals per block.

## Port sprints (firmware)
- **P0 tooling:** stock_171 table from gen_table.py (draft exists in evidence), build.py `--base 1.7.1`, the layout and
  guards above, tests (startup emulation, heap move, boot check). Exit: suites green on 1.7.1, 1.6.8 build unchanged.
- **P1 memory + live AT (first device build):** slice/heap move, bank-1 hot DSP + bank-2 cold, poly cap with the
  re-measured registers, live External poly AT, AT handlers. Black box left out. Device: boots, AT out on SPACED_171T.
- **P2 conditions + retrigs** (+ step defaults/inspect M7 side). Device: conditions/retrigs, plugins see the hits.
- **P3 strike velocity + M4 UI** (per-field view offsets, key cap, hold shortcuts, step UI, AT Rec/Out UI, synth pages).
  Device: full regression on SPACED.
- **P4 synth engine + drums on 1.7.1**, then the black box (lean, last; stock now has ECC counters and plugin crash
  attribution).

## Plugins
Prototypes (SDK work copy `bento_mods\plugin SDK\work\`, all pass `mpsdk test`/`build`, each independently reviewed;
CPU is emulated instr/sample against a 500-cycle budget, pending device CPI):
| Plugin | Status | CPU | Open |
|---|---|---|---|
| CV Probe | device test tool | tiny | tests on stock 1.7.1 (cvprobe/DEVICE_TEST.md) |
| LFO Comb | prototype, reviewed | ~160 | device CPU |
| CV VA (CV-machine proof of concept) | prototype, reviewed | Mono ~143, Para worst ~348 | Para may need a Voices choice; DC vs AC from probe test 1 |
| FoldGate (CV machine phase 2) | prototype, reviewed | ~119-130 | Tri4 aliasing; always-on high-note fold cap |
| Filtered SRR | prototype, reviewed | ~153 | zipper on instant jumps (-38 dBFS) |
| Filtered wavefolder | two designs + judge | hybrid ~345 (est.) | judge: 2x island around the folder only, ADAA drive, Sine only; name (no Elektron naming) |
| BE Strip (comp/clip) | designed | ~60-120 (est.) | defaults, transient shaper in v1, no GR meter |

Roadmap: BE Strip and the wavefolder; the CV machine in two phases (1: track as CV into plugin oscillators, CV VA;
2: AC multisamples as the oscillator: FoldGate, PM Op, TrackOsc, PhaseDst, shifter); later the BE host extension
(arp/MIDI FX). Stimulus samples: `plugin SDK\work\stimulus\gen_stimulus.py`.

**Delivery (proposal):** sources in this repo under `plugins/` (self-contained, can be split out later); permanent ids
`io.github.romanjeff.<name>` (the prototypes' `com.bentoenhanced.*` ids must change before any release, since ids are
permanent); card folders `be_<name>`; per-plugin GitHub releases (zip with Plugins/<folder>/plugin.elf + LICENSE +
README, sha256), untested builds as prereleases marked TEST BUILD; CI with a pinned Arm GNU 13.2 toolchain (byte-
reproducible per toolchain, M); a Plugins page next to the web patcher; a catalog file reused by `My Plugins`.

## Device tests now (stock 1.7.1, card prepared 2026-12-05; backup in sd_backups\2026-12-05_pre-171)
Checklist on the card: `/BE_TESTS_171.txt`. CV Probe tests 1, 4, 7, 10, 13, 15 (track filter at centre/0);
CPU photos for ladder, plate, AutoShift, LFO Comb; External track insert; SPACED_171T save; general listen.

## Open decisions for Jeff
1. Delivery: same repo vs separate plugins repo; id namespace; folder prefix; toolchain pin; release gate.
2. BE Strip: defaults (Comp On / Clip Off?), transient shaper in v1, Mix / detector HP, insert-only v1.
3. Wavefolder: approve the hybrid, drop Triangle, Pre LP knob, drive range, name.
4. CV VA Para voice count; FoldGate fold cap switch; SRR zipper fix (+25 instr).
5. Whether the post-FX meter patch is still needed (device check: does stock's meter show the insert's output?).
