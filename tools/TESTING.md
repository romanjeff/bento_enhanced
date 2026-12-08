# Testing bento_enhanced

The emulated suites (`mods/m1/test_*.py`, `p3_golden.py`) run a built image in Unicorn. They take the stock
`bento1.bin` and a build folder (`build.py --out`, or `make_kit.py --keep-build`). `tools/run_suites.py` runs them,
in parallel by default; `tools/lab-build-wsl/test_m1.sh` calls it.

## Running

```
python tools/run_suites.py BUILD                       # full set, parallel (one worker per CPU)
python tools/run_suites.py BUILD --serial              # full set, one suite after another (the old way)
python tools/run_suites.py BUILD --changed main..HEAD  # only the suites the changed files can affect (+ uncommitted)
python tools/run_suites.py BUILD --suites test_step,test_s3_m7
python tools/run_suites.py BUILD --web                 # also tools/test_web_patch.py (STOCK's folder)
python tools/suite_map.py --changed main..HEAD         # what --changed would run, and why
bash tools/lab-build-wsl/test_m1.sh [BUILD] [options]  # WSL: the newest ~/bento/out/m1-*/ by default
```

`--stock` defaults to `~/bento/stock-<base>/bento1.bin` for the manifest's `base_label`, and is checked against the
manifest's `base_sha256`. A build that leaves a group out (manifest `omitted`) skips the suites that need it
(`make_kit.SUITES`): `test_drums` and `test_drum_ui` run only on a `BE_ENABLE=drums` build, so a full check of a
change that touches the drums is two runs (default build and drums build).

Output: one line per finished job, a per-suite table (`tests ok skipped failures errors jobs span work`), every
failing test with its traceback, the image's sha256, and `BUILD/test-results-<time>/results.json` (every test id with
its outcome and time, every job, the image and stock hashes; `logs/` holds each job's full output). Exit 1 on any
failure, error, crashed job, or a test that was listed but has no record.

How it parallelises: a suite shorter than one chunk (the estimated total / (4 x workers)) runs whole, exactly as
`python <suite> STOCK BUILD` does. A longer one is listed and split into chunks of whole test classes (a class
longer than a chunk is split by its methods, each piece running `setUpClass` again), each chunk in its own process
with its own `TMPDIR`. Chunks start longest first, by the per-test times in `tools/suite_times.json` (refresh with
`--save-times tools/suite_times.json` after a serial run when the suites change a lot; stale times only cost balance,
never coverage: every listed test is run and accounted for).

Measured (i7-1165G7: 4 cores / 8 threads, WSL, 2026-11-19, v4.47): default build 646 s serial -> 265 s with -j 8
(-j 6 260 s, -j 4 290 s); drums build 784 s -> 300 s. The suites are CPU-bound and every test runs about 3.2x slower
with 8 at once (hyperthreads, all-core clock), so the gain is ~2.5x, not 8x. The same holds the other way: a serial
run on a loaded machine (other agents' runs) takes ~3x as long (the 2,046 s figure of the earlier baseline). Run one
full set at a time; peak memory with 8 workers was under 2 GB.

`--compare A.json B.json` checks two results files have the same test ids with the same outcomes (how the parallel
runner was checked against the serial one).

## 1.7.1 builds (P0) and the 1.6.x identity pin

A 1.7.1 build (`build.py --base ~/bento/stock-1.7.1/bento1.bin`) holds core, the black box (trace stats-only: no
per-event records, test_diag TraceStatsOnly) and, since P1, poly_cap + poly_at: its manifest leaves every other group
out, so `run_suites` runs test_diag, test_slice, test_layout, test_clean_start and test_polyat, since P2 also test_conditions, test_retrig (StockFrame: build.py m7_engine_witness against the stock image and one mutant per witness check, each with the message it must fail with; stock's own caller setup into the accept and emit hooks) and test_mod; since P3 (5.03, step) also test_step, test_holdstep, test_step_xml and test_keys. Their stock view offsets come from expected_values.py (the independent record), not from the table; test_step StepWitness runs build.py's step witness (step_witness.py) on the stock image and refuses one mutant per check, and its grep gate (since the P3 review the witness also bounds our action ids by every M4 immediate in 0x1000..0x10FF, reads PAGE_SEQ_DRUM from BUTTON_EVENT's one-shot path, and runs stock's REG_BUILD in emulation for claim()'s eleven keys and the LFO keys); the Rig records the slot / title / bar-text / selection addresses, so test_step also checks how the C uses the moved geometry; test_layout AllocAtomic covers the step code's allocations (with a negative control); test_keys checks claim()'s keys against 1.6.8's (no new stock use, `~/bento/stock-1.6.8` next to the 1.7.1 image). test_notemod_real and test_s3_m7 still skip there (nmod is left out). Since P4 (5.04, analog) also test_analog, test_synth_ui, test_native_props and test_inst_xml (drums only: skips): their 1.7.1 view / event / template values are typed per base in the suites; test_analog SynthWitness runs synth_witness.py on the stock image and refuses one mutant per field family, PackedWindow checks the split DSP (window A, the cold block, check_dsp_elf's refusals); the BE4.40 / BE4.44 identity replays (P3Identity, X2Identity) and the older-build project tests run only on their own base (1.6.8), and instead CrossBase (test_analog: X2Identity's eight cases rendered on a 1.6.8 build in a child process, BE_XBASE168 default `~/bento/out/m1-be446`, compared byte for byte with the same instruction counts; test_native_props: a project the 1.6.8 v4.46 build saves, BE_REF446, opens on 1.7.1 with every Analog value) needs `~/bento/stock-1.6.8/bento1.bin` (BE_STOCK168). test_keys SynthKeys runs on 1.7.1 with the parity test for our eight keys (one decoded non-key immediate allowed). test_polyat TrackRegisters reads each poly cap site's track register from
stock's code (1.7.1 moved three of them) and checks the stubs and build.py's witness against it; PolyHook takes the External handler's (track, event, context) from stock's type-3 call the same way (build.py poly_site_witness). Which bases are stats-only is typed in test_diag (STATS_ONLY), not read from build.py, so a build that loses the flag fails (StatsOnlySwitch, TraceStatsOnly) instead of skipping. `--stock` finds `~/bento/stock-1.7.1/bento1.bin` by the manifest's
`base_label`; on Windows pass it. The web patcher serves both bases (release-5.05: 1.7.1 current, 1.6.8 legacy):
test_web_patch takes every base's stock, and run_suites passes the `stock-<base>` folders next to STOCK's folder
(`~/bento/stock-1.7.1`, `~/bento/stock-1.6.8`). `make_kit.py` builds on either base (its bento1.bin decides).

- `test_layout.py` (static, ~2 s, any build): where the build writes flash (inside the image, below the base's ceiling,
  not the disk-mode image, stock's zero gap only in our windows, stock's bytes only at addresses the table names; on
  1.7.1 the twelve stack-move literals exactly), every site branch lands in our code and is executable for the M7 (MPU),
  and build.py's P0 guards refuse planted changes (flash guard, append window, boot check, stack move, the C's stack
  bounds). On 1.7.1 also the RAM entries stock never holds as a literal (LOAD_RING, PANEL_*, AUDIO_DMA_EVENTS: the
  table's CHECKS cannot tell a wrong one) derived from stock's code at typed witnesses, poly AT's reach to the
  trampolines, and every base's ceiling below 0x081DFE98.
- test_slice `StackHeapShift`: the image's own reset handler, heap (malloc until it fails, free's bounds, a half-moved
  heap as the negative control), audio-loop canary, main's sentinel and stock's boot check (and a failing SP literal)
  in the emulator, against the moved bounds; the clean-start stub's stores (`strd`, whole 8-byte words, on 1.7.1).
- `python tools/test_build_identity.py [--stock-dir ~/bento]`: builds the working tree for each image in
  `tools/build_identity.json` (1.6.8 default = release 4.47, 1.7.1 default = release 5.05, 1.6.8 drums, 1.6.1, and the `BE_DISABLE=poly_cap` bisect
  images of both) in a temporary folder and compares the
  sha256 (~40 s, all at once). Run it after any change to build.py, the bases or the shared C; a byte-identical image
  needs no firmware suite run on that image (below). Re-pin a hash only deliberately, with the commit and the reason.

## Affected suites (`--changed`)

`tools/suite_map.py` maps changed paths to suites. It only decides the **expensive** suites (20 s or more serially:
test_analog, test_s3_m7, test_note0, test_retrig, test_native_props, test_notemod_real, test_slice, test_step,
test_synth_ui, p3_golden, and the drums' two); the **cheap** ones (about a minute together) run whenever any firmware
suite runs. Unknown paths run everything. `--changed RANGE` takes the files changed in `RANGE` **plus every
uncommitted change** (staged, unstaged, untracked), since the image under test is built from the working tree;
`--committed-only` leaves those out. Renames count both paths (`git diff --no-renames`). When the change needs the
drums build and this build leaves the drums out, the runner prints a NOTE to run it on a `BE_ENABLE=drums` build.

| Changed | Runs | Why |
|---|---|---|
| `docs/`, `*.md`, `LICENSE`, `tools/addrmap/`, `tools/ghidra-1.6.1/`, `tools/wt_dc.py`, `tools/suite_times.json`, `tools/suite_map.py` | nothing | no input to an image or a suite |
| `web/`, `tools/export_patch.py`, `tools/test_web_patch.py`, `.github/workflows/pages.yml` | test_web_patch only | the web patcher's inputs |
| `tools/release_hashes.json` | test_web_patch + test_native_props | the patcher's hashes; test_native_props' release-image guards read it |
| `mods/m1/build.py`, `bases/`, `diag_shared.h`, `synth_shared.h`, `m4_diag.c`, `m7_diag.c`, `m4.ld`, `m7.ld`, `requirements*.txt`, `tools/make_kit.py`, `tools/run_suites.py`, `tools/lab-build-wsl/` | everything (both builds) | shared by every image or every suite |
| `m7_*.c` (not `m7_diag.c`) | M7: s3_m7, note0, retrig, notemod_real, slice | one shared m7.elf: any change moves the others |
| `m4_step.*`, `m4_holdstep.*`, `m4_controls.*`, `m7_controls_input.s` | step, notemod_real, s3_m7, note0, retrig, synth_ui, native_props | the step UI writes the settings the M7 player reads; synth_ui / native_props boot the whole M4 image (`.data` copy, registry build) |
| `m4_synth.*` | native_props, synth_ui, drum_ui, drums (+ drums build) | the synth UI ELF; test_analog reads no M4 symbol |
| `mods/m1/dsp/` | analog, p3_golden, native_props, synth_ui, drums, drum_ui (+ drums build) | dsp.elf holds analog and drums |
| `tools/carriers/` | test_drums (drums build) | its Carriers class runs gen_carriers.py |
| `mods/m1/logs/` | test_native_props (+ test_clean_start, cheap) | the card files they replay |
| a Python module in `mods/m1/` or `tools/display_emulator/` | every suite importing it, directly or not | the real import graph (e.g. `test_diag.py` also runs test_clean_start and test_slice; `p3_golden.py` also test_analog) |
| anything else | everything | conservative |

The map is a shortcut for iterations, not the gate: it cannot see a change in one ELF that moves another's code
through a shared layout rule it does not know about. Another check that needs no map: if a change leaves an image's
`bento1.bin` sha256 unchanged, no firmware suite can see it on that image except through the suite's own code
(e.g. a drums-only change leaves the default build's hash unchanged). `python tools/test_suite_map.py` tests the map.

## Workflow rule

1. **Implementer**: one full run on the final image, default build (and a drums build when the change touches the
   drums or anything shared). Log the summary line, the per-suite table and the image sha256 (the runner prints all
   three; `results.json` has them) in the hand-off.
2. **Reviewers**: check the logged sha256 is the image under review (rebuild: the build is reproducible) and that the
   log says ALL PASSED for it; then run targeted checks (`--suites`, `--changed`) for what they question, not the full
   set again.
3. **A fix**: rebuild, rerun the affected suites (`--changed <last tested commit>..HEAD`), then one final full run on
   the final image before any kit is made. That final run's log and hash go with the kit.

## Backlog (review of d15716c, LOW findings not fixed)

- **`*.md` matches at any depth** (e.g. `mods/m1/dsp/daisysp/README.md`): fine while no suite hashes or reads a `.md`.
- **Equivalence was runner vs runner**: serial and parallel both ran through `run_suites`' worker, not the legacy raw
  `python suite STOCK BUILD` loop (`TEST_M1_LEGACY=1`). Per-suite counts match the old baseline and the whole-suite
  path is a `runpy` `__main__` run, so the risk is small; one legacy-vs-runner `--compare` would close it.
- **Leftover temp dirs**: test_drums' kick_ref and carriers `mkdtemp` folders stay in `RESULTS/tmp/` (the runner
  removes only empty tmp dirs).
- **Crash bookkeeping**: a whole-suite crash shows that suite as 1 test / 1 error (its per-test records are lost).
  It is still loud and exits 1.
- **CRLF**: `test_m1.sh` is CRLF in the Windows checkout, so running it from `/mnt/c` needs an LF clone (or `tr`).
  Predates this branch; a `.gitattributes` `*.sh text eol=lf` would fix it.
- **Results folder name** has 1-second resolution: two runs of one build started in the same second share a folder
  (use `--results DIR` to separate them).
- **`make_kit.py --test`** still runs suites one at a time; it could call the runner. The `NEEDS` table in
  `test_m1.sh` is used only by the legacy loop.

Fixed from that review: `release_hashes.json` now selects test_native_props (MEDIUM); `--changed` includes
uncommitted changes (MEDIUM); renames list both paths (LOW-MEDIUM); the step/hold rule also selects test_synth_ui and
test_native_props, and the drums-build NOTE (LOWs, one line each).
