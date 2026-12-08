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
- ~~**Drum Synth stays a native track.** Plugins target effects and melodic voices.~~ Superseded 2026-12-06: drums are
  plugin-first too (a kit plugin; see ROADMAP).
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
  (As built: the black box stays in, its trace stats-only on 1.7.1; no DSP placed yet. See "P1 as built".)
- **P2 conditions + retrigs** (+ step defaults/inspect M7 side). Device: conditions/retrigs, plugins see the hits.
  (As built: the engines and the clamps, entry (step) left out pending Jeff's decision. See "P2 as built".)
- **P3 strike velocity + M4 UI** (per-field view offsets, key cap, hold shortcuts, step UI, AT Rec/Out UI, synth pages).
  Device: full regression on SPACED.
  (As built: step merged into P2's line as 5.03, the hold shortcuts and synth pages still out. See "P3 as built".)
- **P4 synth engine + drums on 1.7.1**, then the black box (lean, last; stock now has ECC counters and plugin crash
  attribution). (As built: the analog group as 5.04, drums still left out. See "P4 as built".)

## P0 as built (2026-12-05: core + black box + trace on 1.7.1; 1.6.x byte-identical)
Decisions (Claude for Jeff; they override the review designs in evidence/171/p0):
- **D1 stack/heap shift 0xF40** (not 0xF48): SP `0x2404EA88 -> 0x2404DB48`, heap end / stack bottom
  `0x2404AA88 -> 0x24049B48` (heap 0x290A0, 0 mod 16 as stock; the bottom keeps stock's 32 B line phase, so main's four
  0xDEADBEEF all land: test_slice). RAMCHK axi `0x2404DB48..0x2404DB80` (56 B), slice `0x2404DB80..0x24050000`.
  `build.py m7_stack_move`: all twelve literals or none (each old value exactly 6 times aligned and raw, at the table's
  addresses; the reading code's shas; no other stock word into the freed heap tail or our RAM); `check_stack_moved`
  after the build (neither old value left anywhere as a literal word). That scan cannot see our C's code (the compiler
  builds a bound with movw/movt; P0 test review, mutants E1/E3), so each ELF keeps its compiled bounds as `be_m7_bounds`
  (diag_shared.h `M7_BOUNDS_WITNESS`, moved bases only) and `check_c_stack_bounds` refuses any pair but the moved one.
- **D2 placement**: trampolines `0x080D8400` and the clean-start stub `0x080D8800` stay in bank 1 (the stub runs before
  stock's MPU setup; poly AT's T3 branch reaches 1 MB); window A `0x080D8900..0x080E0000` for the hot DSP later; the M7 C
  code and the input hook start the bank-2 run at APPEND_FROM `0x081C5A00`, then the M4 blocks, DSP cold to the ceiling
  `0x081DFE98` (`proven_max` 0x19FE98 on 1.7.1 only). Flash guard on every write (`flash_guard`).
- **D3** the stub zeroes `0x2404DB48..0x24050000` with `strd` (`clean_strd`); 1.6.x keeps its `str` stub.
- **D4** groups: core + bbox + trace (trace default-on as on 1.6.8; stall, irq30 off); version 5.00; m7_flags NOTES_ABOVE_127 + PLAY_COUNT_WRAP (inert); m4_flags `-mstrict-align` + `-DBE_REGION_UNTAKEN` + `-DBE_ALLOC_ATOMIC`.
- **D5** `m4_diag.c` static asserts: RAMCHK top/axi non-empty (a drums build on 1.7.1 fails to compile until it makes
  room; checked: the assert fires with the 1.7.1 header).
- **D6** new names (facts.py NEW, status "new" in stock_171 only, with fingerprints): M7_SP_LITS, OUR_M7_STACK_TOP / _HEAP_END,
  BOOT_CHECK*, STACK_CANARY* (entry 0x08091E40), STACK_SENTINEL*, HEAP_FREE* (entry 0x080AB60C), HEAP_MALLOC*,
  APPEND_WINDOW_WORDS / _DECODES, OUR_RAM_DECODES, the literal readers. Tests decide by BASE_SETTINGS, not S.has().

Also: on 1.7.1 the M4 does not read the Region (P0 printed the last run's SDRAM as curve stats). The switch is per base
(`BE_REGION_UNTAKEN`, BASE_SETTINGS m4_flags), not `BE_NO_POLY_CAP`: keyed on that, 254214a changed 1.6.1's
`BE_DISABLE=poly_cap` bisect image (identity review; the 1.6.1 and 1.6.8 poly_cap bisects are now pinned at 5ef2f1d).
Image: 0x18F900 B (66,968 B under the ceiling), M7 code 3,000 B, black box 19,236 B (both + 8 B for be_m7_bounds), 27
writes (23 + the four trace sites), trampolines 152 B at 0x080D8400. Tests: test_layout (new), test_slice StackHeapShift
(new), the core suites base-aware, `tools/test_build_identity.py` (1.6.8 default / drums / poly_cap bisect, 1.6.1
default / poly_cap bisect).

trace (reviewed 2026-12-05, each value re-measured by a skeptic; facts.py REVIEWED): H_INPUT_SITE `0x0805B420`
(push.w {r4-r9,lr}), H_SEND_SITE `0x080678A8` (inside msg_send 0x080678A0), H_RING_SITE `0x08085C60`, H_CONSUME_SITE
`0x08067840`; each function is 1.6.8's apart from branch targets (H_INPUT: also engine field offsets, key bound
0x1F2 -> 0x21A and new 0x214/0x215 cases, none read by h_input); no branch targets site + 2 / + 4. Built image checked
(scratch vtrace.py): each site's b.w decodes to its trampoline in bank 1 and re-encodes to the same bytes, the
trampoline calls its h_* in bank 2, replays the stock 4 bytes and resumes at site + 4. With m7_stack_move build.py
passes `-DBE_M7_STACK_MOVED` (also to the reference scan), and diag_shared.h refuses to compile unless the flag and
OUR_M7_STACK_TOP / OUR_M7_HEAP_END come together, either way round, and selects the bounds by the flag (so diag_sp / the
heap walk cannot fall back to stock's bounds silently; checked: the #error fires without the flag on 1.7.1).

Open after P0:
- trace notes for later groups: H_SEND's 147 callers are 144 bl + 3 b.w tail calls (h_send logs the outer caller
  through those, as on 1.6.8); the audio loop gained an ungated bl 0x08091820 at 0x08091EF2 before MSG_PUMP (its
  sub-callees not followed: I; matters for stall); the pad receiver posts a new 0xAB event (not traced); the pad
  receiver's engine pointer is at +0x8d0 (1.6.8 +0x8c8), hub object 0x2401C940. ENGINE_CTOR / test_analog OD7 need
  H_INPUT's new key table 0x952B and bound 0x21A (outside P0).
- Device: the first 1.7.1 boot (bank-1 stub, moved stack) with a recovery image ready; MR3 before any release (the
  heap is 3,904 B smaller; v3.15's SPACED failure followed a 2.4 KB cut).
- Done 2026-12-06: the 19 core / bbox entries the generator had accepted (FS_*, UI_BUMP_*, XHEAP_*, M4_POOL_*,
  M4_TICK_MS, UWTICK, M7_HEAP_FREELIST, DTCM_USED, AXI_USED, SHARED_POOL_LEFT, LINK_REBOOTS, M4_WD_COUNTERS) are
  facts.py REVIEWED, each value re-measured by a skeptic (no value changed). Open from that review (I): our 256 KB
  allocation in init() (defaultTask) can race stock's unlocked bump allocator from pcmStreamer, which on 1.7.1 also
  allocates the plugin manager's buffers around boot. Fixed on 1.7.1 (BE_ALLOC_ATOMIC in stock_171 m4_flags): init's
  two calls run inside cpsid i .. msr primask (the allocator never blocks; the preflight rules out its overflow fault),
  test_layout AllocAtomic checks both calls are masked (negative control: the unmasked build fails it). Residual (I): a
  stock caller preempted inside its own two-instruction load/store window by our task is not covered;
  dump_after_save (pcmStreamer) and poll() (defaultTask) share M4H->r[2] and the log buffer without a lock (RAM copy
  only); the f_write / f_close users behind function tables and the SD write driver were not compared with 1.6.8.
  Device check on the first boot: 'ram bump free=' and stock's 'CM4 heap remaining' against 1.6.8.
- Test review (2026-12-06): the zero-literal RAM entries (LOAD_RING, PANEL_*, AUDIO_DMA_EVENTS) are derived from
  stock's code in test_layout ZeroLiteralRam (1.7.1 witnesses); poly AT's reach to the trampolines is test_layout
  PolyAtReach (POLY_SITE still a draft); every base's ceiling <= 0x081DFE98 is asserted.
- P1: poly AT's bcond_w from POLY_SITE reaches bank 1 only (the trampolines are there; test_layout PolyAtReach checks it
  with the draft POLY_SITE, P1 reviews the site); check_dsp_assumptions needs a
  per-base alignment for window A (0x080D8900 is not 4 KB aligned). (P1 done: POLY_SITE reviewed; the DSP alignment
  stays open for P4, see "P1 as built".)

## P1 as built (2026-12-06: poly_cap + poly_at, trace stats-only; version 5.01; 1.6.x byte-identical)
Scope (Jeff's priority, live External poly AT first): groups `poly_cap` and `poly_at` on stock_171; everything else
(inta_live / inta_curve, retrig, conditions, step, hold, the synths) stays left out. No DSP code is placed, so
check_dsp_assumptions' per-base alignment for window A is not needed yet (P4).

Table (facts_168_171 REVIEWED, P1 block; stock_171.py regenerated by gen_table.py, CHECKS included): every entry the two
groups need, each measured by a first reviewer and re-measured by a skeptic (no value disagreement; the skeptic's evidence
text is used where it corrected the first's: POLY_SITE's prologue order and an unread literal-pool word, the M4 MIDI
builders compared per function rather than as one block). Values unchanged from the draft except: PAD_NOTE_OFF
`0x08062120` (was unmatched), MIDI_JT_FIRST `0x5B`, ROUTER_SEL_TRACK `0x308`, ROUTER_PAD_KEYS `0x30C` (also in
expected_values STOCK_171), BEHAVIOUR stock_171 PAD_NOTE_MAX 163 (only that: NOTE_OFF_TIMING and LOOP_CALLS_COUNT_MODE_320
are P2's, left out so test_s3_m7 cannot run on 1.6.8's values). The test-only M4 task names (M4_MIDI_TASK, _ARG,
M4MIDI_RING_PTR, M4MIDI_FLUSH) and NOTE_ROUTE / NM_NOTE_OFF / TICK_TO_OFFSET / COND_LOOP_CALL_1 / BUS_POST /
PRODUCER_GLOBAL (compiled into the shared M7 sources, unreached in P1) are reviewed too.

Decisions and findings:
- **Poly cap track registers (M, the review's main finding).** 1.7.1's compiler moved the track register at three of
  the five `bl msg_send` sites: SEQ_ON r5 (r4 = track + 0x8000), PAD_OFF r5 (r4 = the constant 0), ALL_OFF sb/r9 (r6 =
  track + 0x8000); PAD_ON and SEQ_OFF stay r4. Built with 1.6.x's registers it compiled and passed every suite, and on the
  device would have split the voice lists (pad Offs under track 0: owed Offs swallowed from the wrong list, stuck notes
  after stop). Fix: `BASE_SETTINGS["stock_171"]["note_regs"]` (NOTE_SITES keeps 1.6.x's registers, so their bytes stay)
  and `note_site_witness`: before patching, stock's own `ldrb rX, [REG, #0x31]` / `#0x32` (the event's port and channel)
  in the 16 instructions before each site must all use the stub's register, or the build stops. Re-measured by the
  implementer on all three bases (1.6.1 / 1.6.8 r4 x4 + r6; 1.7.1 r5 r4 r4 r5 r9).
- **m4_note_on** for stock_171 = stock_168's dict (the Note On case's registers are unchanged; check_native_note_on
  passes). The M4 0x5F / 0x60 handlers land at M4_POLY `0x081D5700`.
- **Trace stats-only (BE_TRACE_STATS_ONLY, m7_flags and m4_flags of stock_171 only).** The P0 device run's glitch came
  from per-event records (5.00 glitched during live pad play, BE_DISABLE=trace 5.00nt did not at 90%+ CPU; m7
  dropped=11367). On 1.7.1 the hooks no longer call put() (TRACE_PUT), and put() itself (diag_put: the poly cap's K_VOICE
  steal / retrigger / swallow records) only brings the M7 side up: no record of any kind, which is stricter than "the
  three hooks" (the skeptic's point: K_VOICE went through put() directly). Kept: h_consume's heartbeat, D0 publish
  (LOAD / AUDIO / M7MEM), the ring stats (h_ring: posts, max_fill, overflows), diag_sp's stack minimums, the poly
  counters (diag_stat: sent, budget drops, stolen, retrig, swallowed). With no record to bring the M7 side up, h_consume
  calls m4_ready() (masked) until it is up; the first queue read after the M4 is up counts. The M4's alarm tail prints
  "(no per-event trace on this firmware: M7 statistics only, above)" instead of an empty record list. 1.6.x: no flag, same
  bytes (identity below).
- **BE_REGION_UNTAKEN stays** (its comment updated): with neither synth built (BE_OMIT_SYNTH), the poly cap takes and
  zeroes the Region at the first note (v3.70's lazy take, as 1.6.1), there is no take word, and no curve / internal /
  note-0 stat is produced; reading it would print the last run's SDRAM. Revisit when a group that writes those stats
  is ported (gate the read on a take word then).

Build `~/bento/out/m1-p1-20261206-220957`: BE5.01, sha256 `729c781a3baf61fe14c4eb25941002ee537f79f1ca7c1baf37b9a5dca45972f4`,
image 0x195800 B (42,648 B under the ceiling 0x19FE98), M7 code 10,840 B (slot 17,408), trampolines 236 B, M4 code
19,108 B, 39 writes, reversal to stock verified. Suites (one full run): test_diag, test_slice, test_layout,
test_clean_start, test_polyat: 217 tests, 181 ok, 36 skipped, 0 failures. `tools/test_build_identity.py`: all five
1.6.x images identical (1.6.8 default 538cf218..., drums, 1.6.1 default, both poly_cap bisects); the changed suites also
pass on a 1.6.8 build (200 tests, 20 skipped).

Tests added: test_polyat TrackRegisters (stock-derived register per site; each stub's `mov r2, REG`; the build's
witness refuses r4 / r5 / r6 / r9 where stock does not use them; a Note On through SEQ_ON / PAD_ON and an Off through
each Off site key the real track's voice list) and its NOTE_SITES now come from stock's code, not a typed r4/r6 list
(checked with a mutant: 1.6.x registers in the 1.7.1 stubs fail 3 + 9 tests); test_diag TraceStatsOnly (no record from
h_input / h_send / h_ring / diag_put, the record slots untouched, ring stats / min_sp / heartbeat count, the first queue
read brings the M7 side up, nothing before the M4 is up, queue and ring bytes as stock) plus the alarm text in
M4EndToEnd; record-only tests skip on a stats-only base with that reason; test_clean_start LazyTake (the Region stays
stock's SDRAM until the first note, which takes and zeroes it); test_slice's CacheModel, flag and group lists follow.

Open after P1:
- Device (first P1 run): boots; live pad AT out on an External track (SPACED_171T), 0xA0 on DIN / USB; the cap at 6
  voices (steal + swallowed Off), no stuck notes after stop; the screen no longer glitches during live pad play with
  trace on (stats only); `m7 dropped=0`, heartbeat moving, poly counters in the save line.
- Not compared instruction by instruction (I): the engine+0x7C8 batch -> bus flush -> forwarder chain between msg_send
  and the M4 task (its ends are measured). The M4 MIDI builders' own callees were not compared.
- New in 1.7.1 (M): pad Note On / Off and the sequencer / all-off paths feed the plugin host (bl 0x080A4220, a
  per-track note list at router + 0x1AC4). The cap's synthetic Note Offs (steal, retrigger) go only through msg_send, so
  a plugin on an External track would see a stolen note as still held (I, not traced; External tracks rarely carry
  plugins).
- If the M7 ext pool has less than the Region's reservation left at the first note (1.7.1's plugin manager allocates
  from it around boot), the take fails and the cap and poly AT pass notes through for that boot (as designed; no
  diagnostic of it).
- NOTE0_SITES' registers are stale on 1.7.1 the same way (SEQ_ON track r5 / pad r6 / note sl; SEQ_OFF r4 / r7 /
  [sp,#0x48] / sb; PAD_ON r4 / sb / r8 / r5; PAD_OFF r5 / sb / r8 / r6; ALL_OFF sb / r5 / fp / sl, skeptic M): fix and
  witness them before note0 is enabled. test_s3_m7 on 1.7.1 also needs the plugin feed (0x080A4220) executed or stubbed.

### P1 review (2026-12-06: safety + test review, fixes; image unchanged, sha 729c781a...)
Both reviews were reproduced (M) and the real test gaps fixed; no firmware byte changed (the rebuilt 1.7.1 image is the
same 729c781a..., the five 1.6.x identity images unchanged).
- **Fixed, stats-only asserted from typed values (test review, medium).** test_diag read BE_TRACE_STATS_ONLY from
  build.py's own settings, so a build that lost it on both cores (mutant C1) skipped TraceStatsOnly and passed the
  record tests. Now STATS_ONLY is typed per base in test_diag (1.7.1 only), StatsOnlySwitch checks each core's flag list
  against it, and test_slice pins m7_flags too (test renamed test_compiler_flags_per_base). C1 now fails 9 tests.
- **Fixed, surviving mutant C5 (hooks calling put() again).** TraceStatsOnly.test_the_hooks_do_not_reach_put counts
  reads of the M4 header's magic word (put() starts with m4_ready()): h_input and h_send read it never, h_ring once per
  post (its ring stats), an overwrite included. C5 now fails it.
- **Fixed, POLY_SITE's arguments read from stock (test review, low).** build.py `poly_site_witness` decodes stock's own
  type-3 call after POLY_SITE (all three bases: mov r2, r8; add r1, sp, #0x20; mov r0, r6; bl PAD_NOTE_OFF, M) and the
  trampoline is built from those operands (same bytes); the build refuses another shape, a callee other than
  PAD_NOTE_OFF, or a track / context outside r4-r11. PAD_NOTE_OFF joins the poly_at group. test_polyat PolyHook feeds
  the handler stock's registers / offset (stock_poly_args, decoded independently), checks the trampoline's h_poly
  arguments, and that the witness refuses changed track / context / callee. Mutants: trampoline r7 as track, or event
  offset 0x24, each fail 2 tests.
- **Fixed, resume target asserted (test review, low).** PolyHook.run_branch asserts the emulator stopped at
  POLY_RESUME, so a wrong resume target is a failure with the address rather than an emulator error.
- **No change, mutant figures (test review, low).** The "3 fail + 9 error" in P1's summary was a direct unittest count;
  run_suites reports that mutant as 2 failures + 3 errors. Quote run_suites results.json from now on.
- **Open, Region take race (safety, low, I).** The lazy first-note take (region_reserve, masked) can interleave with
  stock's unmasked ext-pool bump (0x080A5D00: ldr left; subs; str left) if a note path ever preempts it between its
  load and store; the stale write-back makes the pool end read 0xC6000000 again and a later region() re-takes and
  zeroes the Region (owed / voice state lost: a possible extra or stuck note). Same design as 1.6.1; 1.7.1's plugin
  manager is a new allocator caller. Later: take the Region from h_consume once the M4 is up (as 1.6.8's
  m1_region_poll), or show no preempting context calls 0x080A5C00.
- **Open, per-event work left in the stats-only trace (safety, low, S).** h_input still runs strike() / cap(), h_ring
  m4_ready() + clean(RINGSTAT), h_send diag_sp. The P0 evidence ties the glitch to records being on, not proven to the
  M4 formatting. The device run checks it; if it still glitches, bisect with BE_DISABLE=trace on P1.
- **Open, owed Off counted even when msg_send drops it (safety, low, unchanged from 1.6.x).** h_note increments
  owed[note] for each synthetic Off whether or not msg_send queued it (drops silently at [q+0x600] > 0x3F); a later real
  Off for that note is then swallowed (stuck external note). Changing it changes 1.6.x bytes (shared m7_polyat.c), so
  not now. Device: a dense-chord stress (pads + sequencer at the cap, then stop) in the stuck-note check. Later: count
  owed only when [q+0x600] grew.
- Pre-existing, not P1's: on the 1.6.1 default identity build, test_diag (7: M4EndToEnd crash history / progress /
  stall / overflow / RTC header, ReadinessDiagnostics x2) and test_slice StackHeapShift fail identically with HEAD
  5dfa8ff's tests (1.6.1 is not a release base; 1.6.8 and 1.7.1 pass).

## P2 as built (2026-12-07: cond_engine + retrig + cond_ui; version 5.02; step left out; 1.6.x byte-identical)
Scope (Jeff: "focus on getting the sequencer conditions in place"): the M7 condition engine (`cond_engine`: probability
gate + loop counter), the retrigger engine (`retrig`: accept stub + emit trampoline) and the M4 probability-editor clamps
(`cond_ui`) are built on stock_171. **`step` is not**, and step is the only way users enter conditions and retrigs (drum
encoders 5-8, piano-roll encoder 7, the +0x14 note word, be_step_v1 save / load; S: README v3.3, build.py). It stays out
because three of its items are unresolved: (1) Jeff's choice between porting the whole group (a), a 1.7.1-only split of
m4_step.c (b) or entry in P3 (c); (2) the convention for ~45 view-offset literals in m4_step.c / m4_holdstep.c (named
per-field S_ entries vs one delta; the README says "view offsets stay literal", which 1.7.1 breaks: drum view +0x40,
piano +0xB0, slot stride 0x468 -> 0x470, UI event ids +2, M); (3) be_step_v1 surviving a 1.7.1 (XML v3) save is
device-only. The review measured all of step's sites (batches B-D, both reviewers); the work left is listed under "Open".

What users can do on 5.02 (M from stock's reader 0x08132C60, I for the device): a condition stored in the note's
probability byte (`cond` attribute of `<seqevent>` in project.xml, 100..173; stock's editor never writes 100..173, its
"Always" is 0) plays through the gate's legacy path. Stock 1.7.1's reader stores the attribute with strb and no clamp
(0x08132CEE..F4). The probability editor shows such a byte as "Always" (cond_ui); editing it there replaces the
condition. Retrigs have no route at all on 5.02 (their settings live only in the step word, which only step loads).
Projects made on BE4.x keep their conditions / retrigs in be_step_v1, which 5.02 does not read, and a save on 5.02
drops that attribute (stock's writer only; S).

Table (facts_168_171 REVIEWED, P2 block; stock_171.py regenerated): COND_GATE_SITE, COND_SKIP (now with orig
`d9f8c006`), COND_LOOP_SITE, RETRIG_ACCEPT_SITE, RETRIG_EMIT_SITE, PROB_SHOW_PIANO_SITE / _DRUM_SITE, PROB_PIANO_REF_*,
PROB_PIANO_EDIT_* with 1.7.1 note text (the old notes cited 1.6.8 / 1.6.1 addresses; COND_LOOP_SITE's named 0x08061E80 as
the wrap callee, which on 1.7.1 is the sequencer Note Off: the wrap calls 0x08063C00). Each value measured by a reviewer
and re-measured by a skeptic (no value disagreement). Corrections the reviews found, recorded although no P2 group reads
them: XML_GET_U32 `0x0810B416` (the draft's 0x0810B432 parses '%u'; be_step_v1 words are written '%d', negative),
M4_DATA_INIT `0x081C5868` (4 B low in the draft; 1.7.1's block starts with 0xFFFFFFFF) and M4_DATA_INIT_LEN `0x14C`, and
the test-only T2_LIST_SITE_1 / _2 / T2_SET_DRUM_SITE. expected_values BEHAVIOUR stock_171: NOTE_OFF_TIMING "offset"
(0x080626C0 / 0x080626CA), LOOP_CALLS_COUNT_MODE_320 2 (wrap 0x08062840 -> CALL_1).

Decisions and findings:
- **Stock-derived witnesses (build.py `m7_engine_witness`, the P1 lesson).** All of P2's M7 assumptions turned out
  unchanged on 1.7.1 (the processor, player and loop function are masked-identical to 1.6.8, immediates included), so the
  risk was procedural: the sites built on 1.6.8 note text. Every build with cond_engine / retrig now reads them from the
  base image (all three bases pass; they share the shapes): the processor's entry (push {r4-r11,lr}; add.w sb, r0,
  #0x8000; sub sp, #0x5c; mov r8, r0; mov r6, r1: frame 0x80, router [sp, #0x80]); no other write to r6 / r8 before the
  accept call; sb only clobbered by the record compaction and restored (mov sb, r2) on every way into the gate block; the
  tick64 stores; COND_SKIP's next-record block (the record at sp+0x28); the gate sequence (ldrh fp; ldrb r3, [sp,
  #0x29]; cmp.w fp; add.w r3, #-1; it eq; moveq fp, #0x64; cmp r3, #0x62; bls.w ROLL) and the roll's fail branch ==
  COND_SKIP; exactly two loop-boundary bl, each with mov r0, r5; the player's mov r5, r0 / +0x0C / clip swap then count
  -1 into +0x14; with BE_PLAY_COUNT_WRAP, CALL_1's count (+0x14) / flag (+0x30) test and the 0xFF wrap back into CALL_1,
  and the wrap callee never storing to +0x14 (scanned to its next push or 0x300 B); the counters inside the clean-start
  ranges where BOOT_GEN() is 1 (1.7.1, 1.6.8: no RAMCHK_D2A); the 13-instruction argument setup before RETRIG_ACCEPT_SITE
  (TICK_TO_OFFSET, NOTE_ROUTE as targets), NOTE_ROUTE's only caller, the processor's single caller passing the router at
  [sp]; note_route's MIDI-out byte +0x86D1 (cbz skipping exactly to the +0x86D2 test), port +0x31 / channel +0x32,
  msg_send(router + 0x7C8).
- **BE_MSENT_DRUM_MAP (stock_171 m7_flags; m7_retrig.c).** With note0 left out, MSENT was the stored note: stock 1.7.1's
  note_route maps a stored note 0 to the pad's drum note on MIDI (pad <= 7 +0x2C, <= 15 +0x1C, else 0x34; M, also 1.6.1 /
  1.6.8), so a retrigged note-0 drum step went out as e.g. 47 and its hits as note 0 (own On / Off pairs). MSENT now mirrors
  the map on 1.7.1; the witness reads the map from note_route. 1.6.x: no flag, same bytes (1.6.1 keeps the old behaviour).
- **nmod / inta_curve / mx / note0 stay out**: nm_on is a pass-through (the accept test below runs through it with the
  note and pad unchanged), curve_start plays no internal curve, mod_block returns at once. curve_start's External player
  stays live but needs a 0xB7 word with curve data, which only step's sidecar loader provides (inert while step is out, I).

Build `~/bento/out/m1-p2-20261207-001701`: BE5.02, sha256 `ce35b0d70ecf4e334453d208ff168e24a4986b7802a7f91e3e9d1ff391e615c5`,
image 0x195800 B (42,648 B under the ceiling 0x19FE98, unchanged: COND_UI and the M7 code were already placed), M7 code
10,992 B, trampolines 472 B (of 0x400), M4 code 19,108 B, 48 writes (P1 39 + gate, loop, accept, emit, 5 cond_ui),
reversal to stock verified. Suites (one full run, run_suites results.json): 8 suites, 310 tests, 0 failures (test_diag,
test_polyat, test_conditions, test_retrig, test_mod, test_slice, test_layout, test_clean_start). `tools/test_build_identity.py`:
all five 1.6.x images identical. test_retrig StockFrame / RetrigMidi and test_conditions also pass on 1.6.8 and 1.6.1 builds.

Tests added: test_retrig StockFrame (the witness passes on the build's base and refuses 12 mutants of the stock image:
track r5 instead of r8, pad [sp, #0x2c], router [sp, #0x84], gate cmp #0x63 / another byte, a write to r8 in the
processor, MIDI-out byte 0x6d3, internal byte 0x6d4, queue +0x7CC, a loop call passing r4, flag +0x31, count +0x18; stock's
own argument setup before RETRIG_ACCEPT_SITE, from a processor-shaped frame, reaches note_route with (track, note, vel,
timing, pad, router) and queues the burst: 3 hits at 160 / 320 / 480 with the ramp); test_retrig RetrigMidi
note0 hits (pads 3 / 12 / 20 -> 47 / 40 / 52 on 1.7.1, 0 on 1.6.1); test_conditions Hooks count-on wrap (CALL_1 + flag
+ count >= 0 is not a pass; restart, flag off or another caller is). test_retrig CurveInternal skips when inta_curve is
left out; test_slice's typed group / flag lists follow.

Open after P2:
- **step (Jeff decides: a / b / c and the offset convention).** (Done in P3: whole group, named per-firmware entries.) Measured and ready (P2 review batches B-D, M): drum view
  container 0x1141C / flag 0x11420 / sequence 0x11424 / first 0x11434 / count 0x11438 / pad 0x11440 / offset 0x11444 /
  held list 0x11460 / defaults 0x11500..08; piano +0xB0 (0x11CDB0, PIANO_SEL 0x122DD8, mode 0x125E5C, slot ctx / keys /
  values 0x11BD50 / 0x11BD70 / 0x11BD80); slot stride 0x470 (text +0x2C8, title +0x3C8 unchanged); EV_ENCODER 0xD1, tabs
  0x4B..0x4D; MODEL_WORK 0x45EC, MODEL_DIRTY 0x4010; claim ceiling 0x1F2 (S_CLAIM_TOP, folding to REG_KEYS on 1.6.x);
  header structs as 1.6.8. With today's literals a step build passes every site check and corrupts the drum view on the
  first encoder edit (holdstep's tick stamps over 0x11420..0x1149C), so it must not be enabled before that refactor.
  DOC_READ gained two /Plugins/*.xml callers (doc_begin's "last document" assumption; decision), and STEP_DEFAULTS_READ's
  only check passes although its fields moved (needs the field witnesses).
- test_s3_m7 (stock's whole player with our hooks) does not run on 1.7.1: it needs nmod (omitted), the plugin note feed
  0x080A4220 executed or stubbed (router + 0x1AC4 / + 0x22CC), and its test-only names (TRACK_CTOR, SAMPLE_TO_TICK, ...)
  reviewed. Until then the build-time witnesses and StockFrame are the stock-derived checks.
- Retrig hits have no plugin / instrument note-off (S wf2): gate-type inserts on drum tracks can hang (rplug, ~30 lines,
  not in scope; record whether Jeff's "it's OK for now" covers it). Moot while retrigs cannot be entered.
- Region (P1 open): no Region that boot = no bursts, silently. LATE_SAMPLES 2400 assumes 48 kHz (I, drop tolerance only).
- Device: hand-edit a copy of a project (`cond="100"` = 1:2 on a step, `"170"` = 1ST, ...), check the steps gate per
  pass, survive a 1.7.1 save, and show "Always" in the probability editor; plugins on the track see only the played steps.

### P2 review (2026-12-07: safety + test review, fixes; still 5.02, sha db1084f6...)
Every finding was reproduced in a scratch copy before a change (repo untouched until then). Results:
- **Witness bug found by the new mutants (M):** the wrap-callee scan ("never stores to +0x14") stopped at the callee's own
  prologue: 1.7.1's 0x08063C00 opens with `add.w r3, r0, #0x8000` before its push, so the scan read one instruction. It now
  scans past the first push to the next one (or 0x300 B); all three bases still pass, and a store to [r4, #0x14] inside
  the callee is refused. Same class as P1's lesson: a guard that had never been seen to fire did not work.
- **Counter slots never freed (safety, real on 1.7.1):** TRACK_CTOR's one caller (0x0805A4A2) constructs each track in a
  fresh 0x8798 B allocation (M), so new sequence addresses after a project load are plausible (I: not run on the device).
  With 16 slots taken, every condition played as Always until reboot. `BE_COND_RECLAIM` (stock_171 m7_flags only,
  m7_conditions.c): each slot carries a use stamp and a full table gives its least recently used slot to the new sequence.
  1.6.x keep the old code (byte-identical; 1.6.8 has the same latent issue).
- **Emit router ([sp, #32]) (test, real gap; device impact overstated):** the harness left ROUTER at the caller's [sp] and
  [sp + 4]. retrig_emit's router reaches only mod_block (inert without mx); retrig MIDI hits use the router saved at accept
  (m7_retrig.c, M), so a wrong slot would not have sent MIDI to arbitrary memory on 5.02. Fixed in the tests anyway: Rig.emit
  poisons [sp + 4] / [sp + 8] and asserts retrig_emit's 5th argument; StockFrame runs stock's own six-instruction setup
  before the processor's single bl into the trampoline (router at SEQ_PLAYER's [sp, #0x14], every other word poisoned).
- **Witness negative tests:** StockFrame now has one image mutant (or table / clean-range override) per check, and asserts
  the message each must fail with. Neutralising each of the 31 fail() calls in turn: 30 are caught; the remaining one
  (`expect`'s "only N instructions") is unreachable behind "the processor does not reach the gate" (all its sites lie in
  the processor body, whose decode stops first), an equivalent mutant.
- **Tests for the other survivors:** the piano-roll show clamp (U1), the gate's step word at sp+0x3C with neighbours
  poisoned (G3), owner change (C3), count 0 on the wrap filter (C7) and as a running pass (C8), a full counter table
  (C12: Always on 1.6.x, LRU reclaim on 1.7.1), drum-map pads 7 / 8 / 15 / 16 (R5 / R6 / R7b), LATE_SAMPLES at 2400 / 2401
  (R8; the 48 kHz rate stays I). BEHAVIOUR NOTE_OFF_TIMING / LOOP_CALLS_COUNT_MODE_320 are now derived from each base's
  stock code by test_conditions StockBehaviour (B1), not only by test_s3_m7. All the review's code mutants rebuilt and
  re-run: killed.
- **Not fixable off the device (open, in the 5.02 CHECKLIST):** other 1.7.1 readers of a 100..173 probability byte (draw,
  copy / paste, plugin feed); stock never writing the note's +0x14 word on live record / paste / plugin notes (a stray
  0xB5..0xB7 top byte would gate or retrig); the cost of the emit hook's per-block work (compare 5.01's stall / trace stats).

Build `~/bento/out/m1-p2r-20261207`: BE5.02, sha256 `db1084f644c2d481cfdfdeb15bcfe9c42636e90ba05cd7dfd291b38c283f0601`, image
0x195800 B (42,648 B under the ceiling), M7 code 11,032 B (+40), 48 writes, reversal verified. Suites (one full run):
8 suites, 319 tests, 62 skipped, 0 failures. test_conditions / test_retrig also pass on the 1.6.8 and 1.6.1 default
builds. `tools/test_build_identity.py`: all five 1.6.x images identical. Kit: `flashento_enhanced-v5.02`.

## P3 as built (2026-12-07: step + cond_ui; version 5.03; 1.6.x byte-identical)
Jeff's decision (2026-12-07): port the whole step group now (P2 + P3 merged): drum encoders 5-8 (Condition / Retrig /
Division / Ramp), piano encoder 7 (Condition), hold-to-inspect, be_step_v1 save / load with the legacy migration, strike
velocity, pad defaults / locks, AT Rec / AT Out, the curves sidecar and the Note Mod button; every stock offset / stride /
event id / key the step code names becomes a per-firmware table entry with a build-time witness read from stock's code.

Values: four review batches (1: drum view, encoder bar, event ids, drum hook sites; 2: piano roll, AT Rec / Out, Note Mod
button, track lookups; 3: data path, registry claim, model, persistence; 4: header button, strike, insert / update hooks,
sidecar, document reader), each measured by a first reviewer and re-measured by a skeptic (no value disagreement; where
one corrected the other's witness positions or wording, the corrected one is used). All M on stock 1.7.1 unless marked.

Table (facts_168_171 REVIEWED, P3 block; stock_171.py regenerated; expected_values for all three bases):
- New names on every base (1.6.1 / 1.6.8 carry the BE4.47 literals, so their images do not change): `DRUM_V_CONTAINER`
  0x1141C, `DRUM_V_TAB` 0x11420, `DRUM_V_SEQ` 0x11424, `DRUM_V_FIRST` 0x11434, `DRUM_V_PAD` 0x11440,
  `DRUM_V_STEP_OFFSET` 0x11444, `DRUM_V_HELD` 0x11460, `DRUM_V_DEF_VEL / _PROB / _OFFSET` 0x11500 / 04 / 08, `DRUM_BAR`
  0xEBF0, `BAR_SLOT0` 0x38, `SLOT_STRIDE` 0x470 (1.6.x 0x468), `SLOT_TEXT_OVR` 0x2C8, `SLOT_TITLE_OFF` 0x3C8, `PIANO_BAR`
  0x55F0, `PIANO_V_NOTE_CTX` 0x11CDB0, `PIANO_SEL` 0x122DD8, `PIANO_V_SEQMODE` 0x125E5C, `PIANO_SLOT_CTX / _KEYS / _VALS`
  0x11BD50 / 70 / 80, `CLAIM_TOP` 0x1F2 (1.6.1 0x1F3, 1.6.8 0x1F2: = REG_KEYS there), `KEY_MIDI_PORT` 0x0F,
  `KEY_MIDI_CH` 0x10. The 1.7.1 drum fields are all +0x40, but `DRUM_V_HELD`'s encoding changed (adds #8 -> #0x18):
  the old literal wrote tick stamps over the tab byte, the sequence handle, first / count / pad / offset (crash class).
- 1.7.1 values for the existing names step reads: `EV_ENCODER` 0xD1 (0xCF still exists with another meaning),
  `EV_TAB_EVENT / _SEQUENCE / _AUTOMATION` 0x4B..0x4D, `MODEL_DIRTY` 0x4010, `MODEL_WORK` 0x45EC, `MODEL_PAGE` 0x12C,
  `PAGE_SEQ / _DRUM` 0x17 / 0x27, `TYPE_ONESHOT` 0xE, header structs as 1.6.8 (0x1DC / 0x8C / 6 x 0x30 / ids +0x2C /
  applied 0x34 / armed 0x1194), `REG_KEYS` 538, `KEY_DRUM_STEP_PARAM` 0x182 (a first draft took 0x184, DRUM_KEYS word 0,
  which is 'Pad': test_keys' emulated registry caught it), and REVIEWED entries with 1.7.1 evidence for the 22 that were
  "moved" without a flag (STEP_SAVE_SITE, NOTE_GET / PUT / INSERT / UPDATE, XML_*, PUBLISH, SEQ_COPY, PROJECT_TOUCH,
  REGISTRY, DRUM_KEYS, UI_TICK_MS, the vtables, HEADER_ROOT(_VTABLE), GET_PROPERTY, RESOLVE_OBJECT, SCALE_CONTEXT,
  CONTEXT_GET, SLOT_TITLE) and the test-side entries (STEP_SET, BAR_SET, STEP_RELEASE / TOUCH / TOUCH_RELEASE,
  T2_HOLD_SITE_1 / 2, XML_DOC_INIT, NOTE_SEQ_READER). `HEADER_TEMPLATES` 0x081A9B20 is reviewed through its loader
  (HEADER_TPL_LOAD's literal), which the draft's REVIEW asked for.

Witnesses (`mods/m1/step_witness.py`, called by build.py whenever step is built, on every base): `derive()` decodes each
value from stock's code and sums split immediates, searching inside each function where 1.6.1 / 1.6.8 / 1.7.1 differ
(1.7.1's &v[SEQ] is add.w + adds, 2 B shorter; 1.6.1's header builder uses r8; 1.6.8's BUTTON_EVENT has a jump table in
line): drum fields from SNAPSHOT / DRUM_SET_TAB / DRUM_ENCODER / STEP_PRESS / HOLD_TAP_* / STEP_EDIT_* /
STEP_DEFAULTS_READ (the false green: the add.w byte check passed while its fields moved) and the three drum PUBLISH
callers; slot geometry from BAR_TEXT's clear-slot helper and SLOT_SET's refresh; event ids from DRUM_EVENT's tbb / encoder
case and PIANO_EVENT's ranges; piano fields from PIANO_HEADER (a small register evaluator: view + k through add.w / addw /
adds / literal + add); header structs from HEADER_GEN / HEADER_TICK / HEADER_ROOT_INIT / HEADER_BUILD / HEADER_TPL_LOAD;
MODEL_DIRTY, MODEL_WORK (all add-form SEQ_COPY callers agree), REG_KEYS / REGISTRY, the selected-track / scale / root keys,
the paired MIDI-out read, UI_TICK_MS (three literals), DRUM_KEYS (its literal, boot words: slots 5-8 empty, 1-4 stock's
Step keys, the only image word). Stock must leave our slots free: drum slots 5-8 at boot, the note-edit flash table's
slot 7, both Sequence key tables' slots 5 / 6 (AT Rec / Out; the only image word each). Copied constants: the offset clamp
+-470 and the 960-tick step (STEP_EDIT_OFFSET), the 512-note container cap (NOTE_PUT's append helper, our loops visit
511), DOC_READ's FIL memset 0x58 (our u32 file[22]) and FA_READ, the UI bump arena inside 0xC0000000..0xC8000000.
`check()` refuses a table that disagrees, `CLAIM_TOP` above REG_KEYS, an ACT_* id at or below stock's highest header
action (1.7.1: 0x1047 code / 0x1036 templates), a MIDI key pair stock never reads together, and a DOC_READ caller count
other than the base's (BASE_SETTINGS `doc_read_callers`: 4 / 4 / 6). A grep gate refuses a stock view literal
(0x11xxx, 0x468 / 0x470, 0xEBF0, 0x55F0, 0x2C8, 0x3C8, the bare MIDI keys) left in m4_step.c / m4_holdstep.c.

Decisions and findings:
- **Registry claim (open question 1).** With `CLAIM_TOP` 0x1F2 claim() takes the same eleven keys as on 1.6.8
  (0x1E3 .. 0x1C1, test_keys). "Stock never uses them" is false on both bases (some are live property ids, e.g. the M7
  range 0x1B8..0x1D1): what holds is parity (M): per key the same movw / mov.w / cmp.w count in both cores and the same
  key-range tests on 1.6.8 and 1.7.1 (test_keys `test_claimed_keys_have_no_new_use_on_171`), and the registry store helper
  is called only by REG_BUILD. Without the cap claim() would take 0x215 / 0x214, which 1.7.1's M7 dispatches (tested).
- **DOC_READ (open question 4).** Plugin XML reads come after PROJECT_READ (bl graph, M), so curves / AT / MODS are not
  lost; but they bumped doc_seq and left LOADSTATE on /Plugins/index.xml. `BE_DOC_SKIP_PLUGINS` (stock_171 m4_flags):
  doc_begin ignores any path with a /plugins/ directory (test_step SidecarLoad; 1.6.x unchanged).
- **Note Mod button.** The M7 nmod group stays left out on 1.7.1, so m4_step.c hides the button and its bars when nmod is
  disabled (`BE_NO_NMOD`; test_step NoteModHidden). Porting nmod (NM_ALL_OFF + NM_OFF_SITE_1 / 2 witnesses) brings it back.
- **AT Rec curves** record and play on External tracks (retrig's curve player); internal instruments need inta_curve
  (left out).
- **FatFS (open question 5)** is reduced to I: every plugin file reader / writer is bl-rooted only in the pcmStreamer
  dispatcher, the task that runs project load / save and our sidecar I/O (M, batch 4); indirect paths not ruled out.

Build `~/bento/out/m1-p3-final`: BE5.03, sha256 `b1dfa577fc1f37f69d15d3bf4e9a6c7aadbf8f161c513a5e480d81364122e2b0`, image 0x195800 B (42,648 B under the ceiling: step's
slots were already in the layout), M7 code 11,032 B, M4 code 19,108 B, 71 writes (P2 48 + 23 step), reversal to stock
verified. Suites (one full run, run_suites): 12 suites, 466 tests, 94 skipped, 0 failures (test-results-20261207-034806; the first full run's 3 test_slice failures were its typed 1.7.1 group / flag lists, updated). `tools/test_build_identity.py`: all five 1.6.x images
identical. The changed suites (test_step, test_holdstep, test_step_xml, test_keys, test_notemod_real) also pass on the
1.6.8 and 1.6.1 default builds.

### P3 review (2026-12-07: safety + test review, fixes; still 5.03, new sha below)
Each finding was reproduced before a change; image fixes are 1.7.1-only (m4_flags), so the five 1.6.x images stay identical.
- **Step allocations unmasked (safety, medium, real on 1.7.1):** pads(), mod_cfg() and curves() called stock's unlocked bump
  allocator from the UI task's first header ticks while 1.7.1's plugin manager (pcmStreamer) may still allocate; a
  preemption between the cursor read and the store hands both sides the same block and the got == cur check passes.
  `BE_ALLOC_ATOMIC` now also covers m4_step.c: `bump_take()` masks interrupts across the headroom check and every call
  (the four curve blocks under one mask). The allocator is 19 instructions, never blocks or clears (M), so the mask is
  short. test_layout AllocAtomic: every bl / blx to UI_BUMP_ALLOC in the step code is inside cpsid i .. msr primask,
  with a negative control (cpsid turned into nop: reported unmasked).
- **Plugin-file filter too broad (low, real):** `/plugins/` anywhere in the path also skipped a project saved in a folder
  named Plugins (it kept the previous project's LOADSTATE and mapped its sidecar indexes onto the old curves). Stock's
  plugin paths are absolute root literals (M), so doc_is_plugin_file matches only `/Plugins/` at the root after an
  optional `<n>:` drive prefix. test_step SidecarLoad: `\Projects\Plugins\project.xml` is counted and loads its own
  sidecar; `0:/Plugins/loaded.xml` is skipped.
- **Drum slots never backed off (low; the P3 report overstated it):** step_header_before wrote DRUM_KEYS[4..7]
  unconditionally. `BE_DRUM_SLOT_BACKOFF` (1.7.1): the four slots are bound only while each is empty or one of our
  claimed keys, and step_header_after draws only when all four are ours (test_step DrumEncoders, both orders).
- **Witnesses that only the suites backed (test review):** (1) our action ids are now bounded by every M4 code
  immediate in 0x1000..0x10FF too (1.6.1 0x109A, 1.6.8 0x104A, 1.7.1 0x104C, M; 0x104C was above DRUM_EVENT's 0x1047
  bound); (2) PAGE_SEQ_DRUM is read from the page BUTTON_EVENT's one-shot path sets (cmp r3, #drum; ...; movs r1, #drum;
  bl SET_PAGE, the same SET_PAGE as the melodic path's movs r1, #PAGE_SEQ) and must differ from PAGE_SEQ; (3) step_witness
  runs stock's REG_BUILD in unicorn (~0.1 s) and refuses unless claim()'s eleven keys are the reviewed set (1.6.1 v3.72's,
  1.6.8's; 1.7.1 = 1.6.8's: a CLAIM_TOP of REG_KEYS would take 0x215 / 0x214) and (4) the KEY_LFO_* the compiled Note Mod
  rows name carry stock's LFO titles / types / counts. CLAIM_TOP 0x1F3 stays an equivalent mutant (0x1F2 is stock's).
- **Tests for the other survivors:** the Rig now records the address of every SLOT_SET / SLOT_TITLE / BAR_TEXT /
  PIANO_SELECTED / NOTE_GET / NOTE_PUT, so test_step checks the drum / piano / AT slot geometry, the title offset, the
  text-override clear, the selection list and the slot context words; the Sequence-tab test (tab byte 1: nothing bound,
  keys to stock); FIRST != STEP_OFFSET for strike velocity; the strike windows at 500 / 501 ms and 3000 / 3001 ms; a
  saved condition wins over a legacy probability byte. test_holdstep: the 150 ms boundary at 149 / 150 / 151 on the pad
  path and 149 / 150 / 200 on the touch path, both HOLD_TAP sites decode as cmp.w r3, #150, release in the same tick as an
  encoder 5-8 edit, and held stamps 16-31 (bank 16..31) for both protections.
- **Mutation re-run:** the test review's survivors and this round's fixes as mutants in a scratch copy (~/bento/p3rmut, 34 mutants): all killed (slot / bar / title / text-override / selection / context geometry, the tab test, FIRST vs STEP_OFFSET, HOLD_TAP 120 / 149 / 151 / 180 / 200 and the unpatched touch site, the protect margins 101 / 149 and 16 stamps in both files, the migration precedence, the strike windows 400 / 501 / 1000 / 2999, the unmasked allocation, the three back-off mutants, the old plugin filter and a missing drive prefix). One back-off mutant did not compile and was re-planted (killed). The witness mutants (ACT ids 0x1048 / 0x104C, PAGE_SEQ_DRUM 0x17 and a stock page change, CLAIM_TOP 0x21A / one below the set, KEY_LFO_*) are refused at build (test_step StepWitness test_review_witnesses).

Build `~/bento/out/m1-p3r`: BE5.03, sha256 `bb3089802f5df90c6b083e932d079520f14cee3f8a12ec46f3a738e76147b5a9`, image 0x195800 B (42,648 B under the ceiling), 71 writes, reversal
verified. Suites: one full run_suites pass: 12 suites, 484 tests, 94 skipped, 0 failures (test-results-20261207-050053). `tools/test_build_identity.py`: all five 1.6.x images identical; the step suites, test_layout and
test_notemod_real pass on the 1.6.8 and 1.6.1 default builds. Kit: `flash\bento_enhanced-v5.03`.

Open after P3:
- Device (checklist): the step UI on SPACED_171T (encoders 5-8, piano 7, hold-to-inspect at 150 ms, defaults / locks,
  strike velocity, AT Rec / Out on the Sequence view); be_step_v1 and cond surviving a 1.7.1 (XML v3) save, and a 1.6.8
  project loaded on 5.03 (P2 A4, device-only); the sidecar with inserts loaded (FatFS concurrency, I).
- UI bump arena headroom on 1.7.1 (PadState, the 1 MB curve pool, ModCfg) is not measured (48 allocator callers, ~30
  with computed sizes; the plugin manager allocates at boot): the arena is SDRAM 0xC6000000..0xC8000000 (M, witnessed);
  a miss silently disables strike / curves / AT settings. Device: compare 'ram bump free=' with 1.6.8.
- Runtime writers of DRUM_KEYS / the Sequence key tables through computed pointers are not excluded (I); the C (since
  the P3 review also the drum slots, `BE_DRUM_SLOT_BACKOFF`) keeps
  its back-off (a slot stock fills is left alone).
- Constants still I on 1.7.1: the LFO list counts / ranges and the scale count are M (emulated registry) but read as
  literals in m4_step.c (no S_ names: unchanged on all bases); the M7 strike velocity formula (trace group) was measured
  unchanged (batch 4) but has no build witness; a 0 velocity read as 100 is our rule.
- Pre-existing, not changed (1.6.x bytes): our 511-note loops vs stock's 512; note_set's +-470 clamp vs stock's step-0
  floor (a negative pad default on a step-0 note); piano_event compares ev[2] as u32 where stock reads u16; mode 2 of the
  piano view is treated as Sequence by at_header (slots 5 / 6 are free there too, M).
- test-only names still unreviewed on 1.7.1 (their tests skip with the reason): REC_MSG_5 / 6, BUS_TAKE
  (test_step_xml RecordedNotes), DRUM_MENU_*; test_s3_m7 and test_notemod_real need nmod.
- `BE_REGION_UNTAKEN` stays (diagnostics only): with step's sidecar, External curve playback can now write curve stats
  into the Region, which the M4 still does not print (P1: gate the read on a take word when that is wanted).
- Carry-over from P2: retrig hits send no plugin / instrument note-off; the Region take race; strike() per event in the
  stats-only trace (glitch check on the device once strike velocity is used).

## P4 as built (2026-12-07: analog, the Wavetable synth engine; version 5.04; 1.6.x byte-identical)
Jeff (2026-12-07): port the whole BE4.21-4.46 Wavetable-track engine (`analog`): Analog / VA oscillators, the native
properties (Type, Shape, Sync, Glide, Sub FM, FM 1>2, FM Atk / Dec), chunked and mixed sync, Shape modulation, FM on Wavetable
oscillators (the WT FM reader, mips), FM Env 1 / 2 in the WT Mod Matrix, Sub FM / FM 1>2 as destinations, the piano-roll
destination list, the pane identity / titles / hints. drums stays `omit_off`; mx, hold, nmod, inta_*, note0 stay out.

Values: seven review batches (B1 M7 engine / kernel / DSP window / synth area; B2 routing; B3 template / keys / objects / XML;
B4 panes and identity; B5 synth view and encoder slots; B6 Mod Matrix and piano roll; B7 the drum-only entries), each measured
by a first reviewer and re-measured by a skeptic (no value disagreement; where the skeptic corrected a witness position or
wording, its text is used). All M on stock 1.7.1 unless marked.

Table (facts_168_171 REVIEWED, P4 block; stock_171.py regenerated; expected_values for all three bases):
- New names on every base (1.6.8 carries the BE4.46 literals, 1.6.1 has them `absent`, so neither image changes): analog.cpp's
  stock fields `OSC_*` (detune, octaves, pitch / position / level parameters, smoother, moving, rate divider, position and rate
  written, reset flag, the kernel's fraction / index / length), `PARAM_ORDER / COUNT / CACHE`, the sub oscillator's `SUB_*`,
  `VOICE_OSC1_PTR`, `MSG_KEY / VALUE`; m4_synth.c's `OBJ_HANDLE`, `STEP_INDEX`, `TYPE_WT_OSC`, `NODE_CHILD_CAP`,
  `EV_ROW_REFRESH`; `SUB_VT_SLOT / SUB_RENDER` (witness anchors); the test-side ids `EV_SYN_BUILD`, `EV_ROW_SHOW`,
  `EV_PANE_TAP`, `EV_SEL_OSC`, `EV_WT_BROWSE`, `EV_MX_ROUTE`.
- 1.7.1 values that differ from 1.6.8: the synth view +0x40 (`SYNTH_VIEW_KEYS` 0x11CEC, `_SHOWN` 0x2474, `_SHOWN_ROW` 0x11DC8,
  `_HANDLES` 0x247C, `VIEW_WT_PANE` 0x3590, `VIEW_PANE_TITLE` 0x2A00), `SYNTH_SLOT_STRIDE` 0x470, the Mod Matrix view's row
  block +0x58 (`MXV_TYPE` 0x8ACA4, `MXV_SRC_N` 0x8ACA6, `MXV_SRC_LIST` 0x8AD20), UI ids +2 (`EV_ROW_REFRESH` 0xC5, `EV_SYN_BUILD`
  0xAA, `EV_ROW_SHOW` 0xC6, double tap 0x7D / 0xAA / 0x41, `EV_MX_ROUTE` 0xD3), `WT_ROUTE_SHA` (6 literal words to two moved
  getters), `PR_DEST_LIST_SHA` / `PR_DEST_ENUM_SHA`, and the template bounds (below). Every engine offset, the kernel, the
  helpers, the keys, `TYPE_WAVETABLE` 0x12, the object / node layout and the frame slots are 1.6.8's.
- B7's drum-only entries are recorded too (the INST view +0xC0: its three bar widgets grew 0x40 each), for the drums port.
- Test-side entries measured by the implementer (masked compares vs 1.6.8, first 40-60 instructions): `SYNTH_VIEW_CTOR /
  EVENT / EV_SLOT`, `DEST_NAME`, `MODEL_CHILD_EDIT`, `MX_SET_ROUTE`, `PANE_TEXT_2 / 4`, `GFX_CACHE_LDR`, `MENU_COUNT`,
  `PATCH_READ`, `PROJECT_WRITE / READ`, `PROP_PUSH`, `LOAD_PUSH_ALL`, `CELL_TYPE_OF`, `ENGINE_CTOR`, `KEY_MX_FIRST`.

Witnesses (`mods/m1/synth_witness.py`, called by build.py whenever analog is built, on 1.6.8 and 1.7.1; ~0.3 s): derive()
reads each value from stock's code by an ordered run of instruction shapes inside each function (a moved instruction is found,
a changed one refuses), and check() refuses a table or C literal that disagrees. WT_OSC_RENDER's field run and its helper
calls in order (the ABI analog.cpp copies), the kernel area (WT_NOTE_START, the reset's stores all above the Analog area),
WT_OSC_PROPERTY's switch (none of our keys in its handled range) and its 0xC6 case, PARAM_VALUE / PARAM_CONNECT, the root
ctor's voice layout and the voice base ctor's sub (with the sub class's vtable), the named allocator's 32 B rounding (the FM
Env slack), the root vtable's voice count, handle store and sized delete (analog.cpp's `X2_*` literals), SUB_RENDER, SCRATCH_SIZE,
the FM Env voice register before each tbh; the template's bound form and count at its three sites; PAGE_KEYS_COPY (and the
page's rows 0 / 1 free slots), the panes from SYNTH_VIEW_TICK, the hint sites, the pane title's frame slot (no sp change up to
its CONTEXT_GET), the double tap's posts and handle slot, the value-text sites, the encoder slot bind and turn, the widget
tree, the pane class's flags / redraw bytes, SYNTH_VIEW_NOTIFY's cases by shape, SYNTH_ROW_SHOW and the row bind's bar
helper, MX_SRC_VALID / MX_SRC_NAME / MX_BUILD's Wavetable case and switch, PR_LANE_TOGGLE's posts, NODE_CLONE's append, the
object ctor's handle store, and stock's REG_BUILD in emulation (our eight keys empty, KEY_FILENAME a string key). The
wrappers' frame slots (T1 `[sp, #0x32C]`, B1' `[sp, #0x20]`) and the FM Env stub's voice registers now come from the
witness instead of build.py literals (same bytes on 1.6.8).

Decisions and findings:
- **Template bound form (M, the review's main finding).** 1.7.1's template users hold the count in `movw lr, #0x321` (default
  lookup, array builder) and the last index in `mov.w r8, #0x320`; the drafts pointed at the 2-byte `cmp r3, lr` (a 4-byte
  patch would have destroyed the `beq` after it). The `PROP_TEMPLATE_CMP_A / _B / _LAST` names now mean "the instruction that
  holds the count" (BASE_SETTINGS `prop_template_form` "movw"; 1.6.x "cmp"), patched to `movw lr, #0x329` / `movw r8, #0x328`,
  with no pad entry. The last index must be patched although our keys go into the type-6 run: the template's last run is now
  type 0x31 (the insert plugin, 35 entries), and a stale 0x320 would cut every insert-plugin object by 8 properties
  (test_native_props checks the run stays whole).
- **Row refresh id (M).** m4_synth.c posted a literal 0xC3 to SYNTH_VIEW_NOTIFY; on 1.7.1 0xC3 is a return (the refresh is
  0xC2 / 0xC5): titles and rows would have gone stale after a Type flip. Now `S_EV_ROW_REFRESH` (stock's own post in
  MODEL_CHILD_EDIT is 0xC5).
- **DSP split.** Window A (0x080D8900..0x080E0000, 30,464 B; 0x100 aligned, so check_dsp_assumptions has a per-base rule:
  from the clean-start slot's end to the M7 image's end, zero in the base, the guard below on base bytes) holds the DSP
  trampolines and every per-sample / per-block function; `build.DSP_COLD_FUNCS` (an_prop, an_note, x2_connect / clear and
  their helpers, wt_prop / wt_feed / wt_init / wt_settle, seed, glide_coef, reshape_low, wt_frame_dc, area_ok) link to
  DSP_COLD in bank 2 (`dsp/dsp_split.ld`; 1.6.x keeps dsp.ld, so its link is unchanged). check_dsp_elf refuses a
  `DSP_HOT_FUNCS` function in bank 2, an unlisted one there, or less than 1 KB of slack in window A. (Review: "cold" is event rate or a conditional per-block path; see "P4 review".) No DSP code runs before
  MPU_SETUP (every entry is a vtable slot). an_reshape stays hot; no 32 B kernel alignment (slack kept).
- **plan() over-approximation (B7).** needs() now preprocesses each source with the omit_off groups' defines (as the build
  compiles them): analog on 1.7.1 needs no drum entry. No image byte changes; a 1.6.x manifest's `uses` loses 27 drum names.
- **BE_REGION_UNTAKEN** stays in 1.7.1's m4_flags but is inert with a synth built (m4_diag.c gates the Region read on this
  boot's take word first); tests follow (test_diag REGION_UNTAKEN only with both synths left out). With analog the M7 now takes
  the Region and the 32 KB synth area at the first audio block once the M4 is up (m1_region_poll): B1 measured the plugin
  manager's boot arenas (1,130,432 B) and 2,273,536 B left on the device (P0), so the full take keeps about 1.12 MB over
  [5.05: the area is 4 KB on 1.7.1, the take 20 KB, about 1.15 MB over: see "Synth area per base" below]
  stock's 1 MB check (I until the device line).
- M7 code 11,408 B (+376), M4 code 19,884 B (+776, slot 22,528: 2,644 B left), trampolines unchanged (472 B).

Build `~/bento/out/m1-p4`: BE5.04, sha256 `191eaad5dbc191f595767fa2ecfe070bf3c684300e1baa03bf0046da4adf7e6c`, image 0x19CE14 B
(ends 0x081DCE14, 12,420 B under the ceiling 0x081DFE98), 124 writes, reversal verified. DSP hot 28,692 B at 0x080D8A40
(window A 1,452 B left), cold 4,372 B at 0x081DBD00; synth UI 17,178 B at 0x081D5900 (m4_synth.c, the 0x329-entry template,
the 26-entry destination table; the SYNTH slot 0x6400 keeps 8,422 B; review: 17,284 B used, 8,316 B left). Suites (one full run_suites): 18 suites, 929 tests,
120 skipped, 0 failures (test-results-20261207-130118). `tools/test_build_identity.py`: all five 1.6.x images identical. The
changed suites also pass on the 1.6.8 default build (8 suites, 543 tests).

Tests: test_analog SynthWitness (this base passes with the table's values; one mutant per field family refused with its own
message: M7 fields, the kernel area, the property switch, PARAM_CACHE, the voice layout, SUB_*, BUF_CAPACITY, ROOT_HANDLE, the
C literals X2_ROOT_BYTES / the voice count / the pool rounding, the template bound, the panes, MXV_TYPE, the route id, the
browse handle slot, WIDGET_HIDDEN, SYNTH_VIEW_KEYS, NODE_CHILD_CAP, the notify table; the wrappers' frame slot and the FM Env
register follow a mutant), PackedWindow (the window / cold block / slack, check_dsp_assumptions' and check_dsp_elf's
refusals, the trampolines' bl into bank 2), CrossBase (X2Identity's eight cases rendered on the 1.6.8 v4.46 build in a child
process: every output sample and the FM stats identical, the same instruction counts); test_native_props CrossBase (a project
the 1.6.8 v4.46 build saves opens through 1.7.1's reader with every Analog value, pushes them to the M7, and survives a 1.7.1
save); test_keys SynthKeys on 1.7.1 (registry, immediates with the one decoded non-key `cmp.w r2, #0x1c0` at 0x08108C74, the
key-range parity with 1.6.8); the per-base values typed in test_synth_ui / test_native_props / test_analog OD7 (1.7.1 engine
0x164E0, flag table +0x952B x 0x21A). The 1.6.8 reference-build replays (P3Identity, X2Identity, the BE4.40..4.42 project
tests) skip on 1.7.1 (another base's image).

CPU (instructions per voice-block, 128 frames, oscillators at 2N = 256, M from test_analog on 1.7.1; identical to 1.6.8,
CrossBase; cycles I = instructions x device CPI 1.6 typical / 1.9 peak; the plugin budget is 500 cycles / sample = 64,000 a
block, one 128-frame block is 1,277,952 cycles):
| Voice | instr / block | instr / sample | cycles / sample | of a plugin budget | of the block |
|---|---|---|---|---|---|
| stock Wavetable voice (no FM) | 14,166 | 111 | 177 .. 210 | 0.35 .. 0.42 | 1.8 .. 2.1 % |
| Analog full FM (both oscillators) | 28,964 | 226 | 362 .. 430 | 0.72 .. 0.86 | 3.6 .. 4.3 % |
| Wavetable full FM, Position every block | 34,439 | 269 | 430 .. 511 | 0.86 .. 1.02 | 4.3 .. 5.1 % |
| heaviest steady (FM Env on two depths + OSC2 Sub FM, 12 slots) | 37,566 | 293 | 470 .. 558 | 0.94 .. 1.12 | 4.7 .. 5.6 % |
| an envelope's first block (worst) | 44,777 | 350 | 560 .. 665 | 1.12 .. 1.33 | 5.6 .. 6.7 % |
Combined (I): a 4-voice Analog FM chord at the heaviest steady cost is about 19..22 % of the block; each track with an insert
plugin at its full budget adds 5 %; a 10-voice Wavetable track at that cost is 47..56 %. Stock times each plugin's process()
alone, so our synth never trips a plugin's 4-block cutoff, but the sum can miss the audio deadline: the device checklist puts
stock's PASS_TIMER / Plugins tab next to our ANALOG avg / peak line. Review: see "P4 review" for the chord-onset rows, the CPI caveat and the bank-2 wording (this line said "event rate; I < 0.1 %", which was inexact).

Open after P4 (device):
- Flash 5.04: an Analog patch on a Wavetable track (Type, Shape, Sync, Glide, Sub FM, FM 1>2, FM Atk / Dec on the encoders; the
  pane titles OSC1 / OSC2, the Shape dial, no WAV browser from a double tap on an Analog pane, the 1.7.1 hint on a Wavetable
  one); FM Env 1 / 2 in the Mod Matrix and Sub FM / FM 1>2 as destinations, piano-roll lanes on them; save (XML v3), reload, and
  load a BE4.46 (1.6.8) project. Black box: `ANALOG` keys=1, `M7MEM ext left` about 2,224,384 B after the take (5.05: about 2,253,056 B), SYNTH_TAKE
  FULL, FMSTATS fm_skipped 0 (it rises if 1.7.1's render scope ever runs the oscillators at another 2N), the ANALOG avg / peak
  next to stock's PASS_TIMER with an insert plugin on the same track and a second one.
- Review additions: a 10-note chord strike on a heavy Analog / WT-FM track with inserts (the onset rows), M7MEM
  `ext left` before / after plugin inserts on several tracks (no plugin that 5.03 accepted refused), 1.7.1's CPI from the
  ANALOG avg / peak against the emulated count. Kit: flash/bento_enhanced-v5.04/CHECKLIST.txt.
- Not measured: 1.7.1's CLUT colours behind C_DIM 0xF3 (cosmetic), that 0x41 opens the WAV browser (B1' suppresses it by
  call, not id), INST_REPLACE on 1.7.1 (a test-only instrument replace check skips), the cross-base identity with the
  BE4.40 / BE4.44 reference sets (CrossBase covers X2Identity's cases against v4.46).
- C literals still typed (each pinned by a sha or a witness, unchanged on both bases): the X3 wrapper's frame (PR_DEST_LIST_SHA),
  the palette ids, the registry descriptor layout (test_keys), the drum object's type byte +4 (drums only).

### P4 review (2026-12-07: safety, tests (mutation) and CPU reviews; fixed in the commit after 99e8365; image unchanged)
The image is byte-identical to the reviewed 5.04 (sha256 `191eaad5...`, M): every fix is a check, a test, a reported figure
or wording. The five 1.6.x identity images are unchanged (M).
- **Lost witness (tests, medium; real).** Mutant D (one `put()` deleted, SYNTH_SHOWN_ROW back at 1.6.8's 0x11D88) built and
  passed. synth_witness.py now splits READS into ANCHORS / MEASURED / OUR_KEYS, and check() refuses unless derive() measured
  exactly MEASURED (79 names on 1.6.8 and 1.7.1, M). SynthWitness asserts the exact set and refuses a dropped name
  (SYNTH_SHOWN_ROW, ROOT_HANDLE, BUF_CAPACITY, ENGINE_PTR).
- **Values only a reviewer's record guarded (tests, medium / low; real).** Now derived from stock's code on 1.6.8 and 1.7.1
  (M; each mutant refused by name in SynthWitness.test_the_review_witnesses):
  - ENGINE_PTR: every `ldr r0, =X; ldr r0, [r0]; bl` in MODEL_CHILD_EDIT, one of them SET_PROPERTY (0x3000FC50 / 0x3000F65C).
  - GFX_FRAME: WT_PANE_PAINT's call after its one GFX_FILL, with `add.w r0, r8, #4` as ours (0x0816FFF6 / 0x08168D0A).
  - M4_TICK_MS: the M4 SysTick vector's HAL_IncTick store (0x3002042C / 0x3001FE2C).
  - LOAD_RING_IDX / _VALUES / _START: the ring's block update, reached from `movw r0, #(LOAD_RING & 0xFFFF)` (0x408 / 0x8 /
    0x414). That also checks LOAD_RING's low half 0x51BC; its high half stays I.
  test_synth_ui's rig now records SET_PROPERTY's r0: the Type-flip resend must pass the engine stock's own edit loads (the
  slot read from MODEL_CHILD_EDIT's code, holding a marked object).
- **Witness-only offsets (tests, low; real).** New tests catch each W mutant with the witness off (M: scratch mutant builds in
  ~/bento/p4-fix; ENGINE_PTR at 1.6.8's value, SYNTH_SHOWN_ROW at 1.6.8's, ROOT_HANDLE + 4 and BUF_CAPACITY + 4 each fail
  their test; the real build passes):
  - test_synth_ui ValueTexts.test_row_1_shows_osc2s_text: row 1 shows OSC2's text through stock's bind.
  - test_analog Oscillator.test_the_root_handle_stocks_own_setter_writes: the handle is written by the root vtable's slot 10,
    not at the table's offset.
  - test_analog Oscillator.test_a_scratch_buffer_stock_finds_too_small_is_not_written: the layout is checked against stock's
    SCRATCH_SIZE. M: the BUF_CAPACITY + 4 mutant kept the output silent but wrote all n samples into a buffer of capacity
    n / 2 (a memory overrun on the device), so the test checks that the buffer's data stays untouched.
  STEP_INDEX and NODE_CHILD_CAP stay witness-only (UI loop bounds); the exact-set rule means their witness cannot be lost.
- **DSP split checks (tests, low; real).** check_dsp_elf refuses a function in neither DSP_HOT_FUNCS nor DSP_COLD_FUNCS, and a
  DSP_COLD_FUNCS name that did not land in the cold block. The nine helpers the compiler keeps out of line are now listed
  hot, and `memcpy` is listed as `__aeabi_memcpy`. dsp_cold_sections also matches a name that is not KEPT by `.text.<name>`:
  an extern "C" name listed cold used to match nothing, silently. PackedWindow tests both refusals and the section list.
- **Registry emulation (tests, low; real).** step_witness.registry() turns a UcError into a named refusal. The NODE_CHILD_N
  hang (seen only with the witness off) gets no instruction budget: the witness refuses that value first, and can no
  longer be lost.
- **Synth slot figure (safety, low; real).** synth_code_bytes counted the code, the template and the table, but not the
  marker and alignment. The slot holds 17,284 B (M, now `end - SYNTH_CODE`), leaving 8,316 B before DSP_COLD (not 17,178 /
  8,422). build.py always refused on the real end, so nothing could overflow.
- **Downgrade to stock 1.7.1 (safety, low; already measured).** test_native_props
  Project.test_stock_168_opens_it_as_a_plain_wavetable already runs the base's own reader (STOCK, so stock 1.7.1's on this
  build) on this build's save. The project opens with stock's keys only, Position is kept, and stock's save has no bento_*
  (M, passing in the 5.04 run). The review missed it because the name says 1.6.8. The new Downgrade test also checks that
  stock's push sends none of our keys.
- **Pool after plugin inserts (safety, low).** Device only. It is on the checklist: M7MEM "ext left" before and after
  inserts, and a plugin that 5.03 accepted must not be refused.
- **Bank-2 wording (safety + CPU, low; real, no code change).** Cold means event rate or a conditional per-block path:
  - wt_frame_dc: every block while Position moves with a Wavetable OSC1 feeding B (700..703 instructions a block in W4 D4).
  - seed: in mixed sync while WT1 feeds B.
  - glide_coef: while gliding.
  - reshape_low: with Shape in the LOW range.
  Their instructions are inside every measured count (the Rig counts all of them; CPU review, M). Bank 2 has bank 1's
  port, wait states and caching (wf2/mem-replan.md, M), so the only extra cost is M4 fetch contention on bank 2 (I, small).
  Moving all four hot (1,996 B) does not fit the 1,452 B spare. wt_frame_dc alone (892 B) would fit, if the device peak
  shows contention.
- **Onset rows (CPU, medium; real).** Every voice of a chord starts in the same block, and an envelope's first block is the
  worst case (44,777 instructions, M). Figures are I, at CPI 1.6..1.9, for the oscillators and our hooks only; stock's
  filter / VCA / mixer, other tracks and the plugins come on top.

  | Voices | steady, heaviest (37,566 / voice) | first block of a chord (44,777 / voice) |
  |---|---|---|
  | 1 | 4.7 .. 5.6 % | 5.6 .. 6.7 % |
  | 4 | 19 .. 22 % | 22 .. 27 % |
  | 10 | 47 .. 56 % | 56 .. 67 % |

  Device check: strike a 10-note chord on a heavy Analog / WT-FM track, with one insert on that track and one on a second
  track, and read the ANALOG peak and the Plugins page. A held chord alone does not show the onset.
- **CPI caveat (CPU, low; real).** Every cycle figure above uses 1.6.8's device CPI (1.6 typical / 1.9 peak). On 1.7.1 the
  plugins share the M7's caches every block, the hot DSP (28,692 B) is already larger than the 16 KB I-cache, and four
  kernels moved within their 32 B line (fm_slow, low_step, run_flat, wt_rd*; same address mod 8). Read these figures as I
  (1.6.8 CPI). Comparing the device's ANALOG avg / peak with the emulated count for the same patch, with and without
  inserts, gives 1.7.1's CPI.

### Synth area per base (5.05, 2026-12-07; Jeff: "we don't need the Track FX space now that we have plugin support")
The synth area below the Region was 32 KB on every base: analog +0x0000..+0x1000 (M7 / M4 headers, stats, run state, X2
store, glide lines, FM buffers A / B; drum stats at +0x80 inside it), drums +0x1000..+0x4600 (knob lines, cells, run
state), spare, and a Track FX reservation +0x6000..+0x8000 that no released build ever used. On 1.7.1 the drums are left
out (omit_off) and Track FX are plugins (BE Strip), so 5.05 gives 1.7.1 analog's 4 KB alone.
- **Sizes (M, the build and its manifest `synth_area`).** 1.6.1 / 1.6.8: area 32 KB at 0xC5FF4000, one reservation 48 KB
  (unchanged, all five identity images byte-identical, M). 1.7.1: area 4 KB at 0xC5FFB000 (4 KB aligned, so every 32 B line
  is the area's own), one reservation 16 KB Region + 4 KB = 20 KB (was 48 KB): 28 KB back to stock's pool.
- **Pool left (I until the device line).** 2,273,536 B (P0's device figure) - 20,480 B = about 2,253,056 B after the take
  (was 2,224,384 B), about 1.15 MB over stock's 1 MB check (was 1.12 MB). The device's M7MEM `ext left` is the check.
- **Mechanism (S).** build.py BASE_SETTINGS `synth_bytes` (1.7.1: 0x1000; absent on 1.6.x) becomes `-DBE_SYNTH_BYTES=0x1000u`
  on every M7 / M4 / DSP compile (synth_flags; none on 1.6.x, so their command lines are unchanged). synth_shared.h's
  SYNTH_BYTES / SYNTH_TOTAL / SYNTH_AREA follow it, and so does everything that walks the area: region_reserve's take and
  the pool-end marks, synth_take's zeroing and clean / invalidate loops, synth_stamp, the DSP's area_ok, m4_synth.c ready's
  header total, the black box (it reads only the headers and stats, all below +0x200), check_region_assumptions and the
  boot check's 1 MB margin.
- **Guards (M: each one exercised by test_analog AreaWatch).** synth_shared.h stops the compile when analog's layout
  (SA_ANALOG_END, FM buffer B's end, +0x1000) does not fit SYNTH_BYTES, when the size is not whole 4 KB pages, and when a
  drum source (neither BE_OMIT_DRUMS nor BE_NO_DRUMS) is compiled with an area below SA_DRUMS_END (+0x4600); drums.cpp and
  m4_synth.c assert their own extents against SYNTH_BYTES; analog.cpp asserts the FM buffers'. build.py refuses
  `BE_ENABLE=drums` on 1.7.1 before plan() with "drums need the synth area up to +0x4600, but stock_171's is 0x1000 B ...:
  set it back to 0x8000" (drum_area_check; M).
- **Measured first (M, on the 5.04 image, before the change).** No literal in our code points at or above +0x1000: every
  movw / movt pair or literal-pool word into the area is +0x0000..+0x0C00 (FM buffer B's base the highest), the M7's
  zeroing loop bound and the Region aside. An access watch (reads, writes, cache line operations) over SDRAM from the probe
  scratch to the pool end, across X2Identity's eight cases, routed Sub FM / FM 1>2 on both oscillator types and 20 roots
  gliding (more than the 16 glide lines), saw offsets +0x0 .. +0x1000 exactly (114,092 accesses) on the 5.04 image.
- **Performance (M).** DSP: every function is byte-identical apart from the area's address (movw immediates and literal-pool
  words; same sizes, same instructions). X2Identity's eight renders and two 12-block heavy voices (Analog full FM with both
  envelopes, Wavetable full FM) give the same output bytes and the same per-block instruction counts on 5.04 and 5.05. M7:
  region() is the one structural change. On 1.6.x the two pool-end marks (0xC5FF4000, 0xC5FFC000) differ in one bit and the
  compiler tested both with one `bic` + `cmp`; on 1.7.1 (0xC5FFB000, 0xC5FFC000) it is `cmp; it ne; cmpne`. Its fast path
  is the same length (40 instructions counting the `it`; 5.04: 40) and pushes two registers fewer (review: the first
  count, 39, left the `it` out). region_reserve (once a boot) grew 24 B; the take itself is
  31,359 instructions (5.04: 56,444: 4 KB zeroed instead of 32 KB). M7 code 11,424 B (+16).
- **Tests.** test_analog AreaWatch: the area per base (typed 4 KB / 32 KB, the manifest's record, 4 KB alignment, above the
  probe scratch), the build.py refusal and the header's #errors (zig preprocessor), the render watch above (on 5.05: nothing
  outside [SA, SA + 0x1000)). test_polyat RegionReservation.test_the_take_writes_only_the_region_and_this_bases_area: a write
  watch over the boot take sees no write or cache line operation in SDRAM outside the area and the Region; the 28 KB below
  the area keep their bytes; every line of the area is cleaned. The typed sizes in test_analog, test_polyat, test_diag,
  test_clean_start, test_synth_ui and test_inst_xml are per base (test_drums / test_drum_ui stay 1.6.8's: no drums on 1.7.1).
  test_polyat's "Region only" case now starts from TOTAL - 0x800 (the 1.6.x 0x6000 is a full take on 1.7.1).

Build `~/bento/out/m1-p5`: BE5.05, sha256 `9c75f51bfbca4315628403605e0a1255c1f94ef3f1dbfd11efdb13319ec8d694`, image 0x19CE14 B (ends 0x081DCE14, 12,420 B under the ceiling, unchanged),
124 writes, reversal verified; DSP hot 28,692 B (window A 1,452 B left), cold 4,372 B, synth UI 17,284 B (all unchanged).
Suites (one full run_suites): 18 suites, 939 tests, 120 skipped, 0 failures
(test-results-20261207-213212). The changed suites also pass on the 1.6.8 default build (test_analog AreaWatch, test_polyat,
test_diag, test_synth_ui, test_clean_start, test_inst_xml). `tools/test_build_identity.py`: all five 1.6.x images identical (M).
Device (open): flash 5.05 after 5.04's checklist; M7MEM `ext left` about 2,253,056 B after the take, SYNTH_TAKE FULL, the
Analog patch plays as on 5.04. The 5.04 kit (flash/bento_enhanced-v5.04) is untouched.

**5.05 review (2026-12-07; image unchanged, 9c75f51b).** Safety: no device-safety defect. On 1.7.1 the analog layout now
ends exactly at the Region (FM buffer B's end, +0x1000 = M1_REGION_ADDR), so FM buffer B's writers (bounded to
AN_FM_FRAMES) are now what protects the Region; test_analog SubFm's long-block case now also watches that nothing is written
at or past +0x1000 (M). region()'s count corrected above (40 counting the `it`). test_analog's "area not ours" case restored
the old 48 KB total; it is per base now. Tests (17 mutants on a scratch copy): every requested mutant was caught; the
survivors were the Region-only header clear at the old 0xC000 threshold (now killed: test_polyat
keeps_a_megabyte_else_the_region_alone also tries left = TOTAL and, on 1.7.1, 0xC000 - 4; M) and build()'s own
drum_area_check calls removed (now killed: test_analog AreaWatch.test_a_drum_build_on_this_base_is_refused_by_build runs
build.build with BE_ENABLE=drums on 1.7.1 and expects the area message, nothing written; M). synth_stamp at the old area is
equivalent on 1.7.1 (BOOT_GEN() is 1: it always returns early; I). test_synth_area_comes_with_the_region now also checks the
take's cache-line set (a second test of that extent). test_drums / test_drum_ui keep 1.6.8's 32 KB (drums build only there).
plan-synths-168.md and plan-v4.47-clean-start.md point here for 1.7.1's size. Suites on `~/bento/out/m1-p5r`: 18 suites,
940 tests, 120 skipped, 0 failures (test-results-20261207-225212); test_analog + test_polyat also pass on the 1.6.8 default
build (538cf218, identical); `tools/test_build_identity.py` all identical (M). Kit: `flash/bento_enhanced-v5.05`.

## Release (2026-12-08: 5.05 as the standard build; branch release-5.05)
Jeff: "I want 5.05 on 1.7.1 to be the standard build." Branch `release-5.05` (main + `git merge --no-ff port-171`)
makes 5.05 on stock 1.7.1 the recommended build and keeps v4.47 on stock 1.6.8 as the legacy line (v4.47's image and
`web/patches/v4.47.json` byte-identical, M). Multi-base tooling: `tools/release_hashes.json` `recommended_base` /
`bases`, make_kit picks the base from `bento1.bin`, the exporter takes each release's own base and checks the other
base's stock too, index.json format 2 with a default per base, the page leads with "update to stock 1.7.1, then
patch". Docs: `docs/release-notes-v5.05.md`, `docs/checklist-v5.05.txt`, `docs/web-patcher.md` "Several bases".
5.05 was a labelled test build until the commit "Mark 5.05 device-tested (Jeff's device boot)" (that state is not
deployable: the deploy guard requires the recommended base, 1.7.1, to have a device-tested default).
Device (2026-12-08): 5.05 passed docs/checklist-v5.05.txt on Jeff's Bento; 1.7.1's default is 5.05.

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
