#!/usr/bin/env bash
# The emulated suites against one build: tools/run_suites.py, every suite this build has, in parallel (one worker per
# CPU), with a per-suite table, results.json and a nonzero exit on any failure. See tools/TESTING.md.
#   test_m1.sh [BUILD_DIR] [run_suites.py options: --serial, -j N, --suites a,b, --changed main..HEAD, --web]
# BUILD_DIR: default the newest ~/bento/out/m1-*/ build (by its manifest.json's time). The stock image is the build's
# own base (manifest base_label), as before. TEST_M1_LEGACY=1: the old loop below (one suite after another, last 15
# lines of each; no summary, exit 0 whatever failed).
if [ -n "$1" ] && [ "${1#-}" = "$1" ]; then O=${1%/}; shift
else O=$(ls -t ~/bento/out/m1-*/manifest.json 2>/dev/null | head -1); O=${O%/manifest.json}; fi
[ -f "$O/manifest.json" ] || { echo "test_m1.sh: no build folder (manifest.json) at '$O'" >&2; exit 2; }
HERE=$(dirname "$(readlink -f "$0")")
REPO=${BE_REPO:-$(cd "$HERE/../.." 2>/dev/null && pwd)}   # this checkout (BE_REPO=...: another one, e.g. piped through tr)
if [ -z "$TEST_M1_LEGACY" ]; then
  [ -f "$REPO/tools/run_suites.py" ] || { echo "test_m1.sh: no $REPO/tools/run_suites.py (run the script from its checkout, or set BE_REPO)" >&2; exit 2; }
  exec ~/bento/venv/bin/python "$REPO/tools/run_suites.py" "$O" "$@"
fi
B=~/bento/stock-$(sed -n 's/.*"base_label": "stock-\([0-9.]*\)".*/\1/p' "$O/manifest.json" | head -1)   # the build's base
[ -f "$B/bento1.bin" ] || B=~/bento/stock-1.6.1
# S2/S3: a build that leaves feature groups out of the image (manifest "omitted": groups not ported to its
# base yet) runs only the suites whose groups it contains. Each suite: the groups it needs in the image.
OMIT=$(python3 -c "import json,sys; print(' '.join(json.load(open(sys.argv[1])).get('omitted', [])))" "$O/manifest.json")
declare -A NEEDS=([test_diag.py]="" [test_slice.py]="" [test_polyat.py]="poly_cap" [test_conditions.py]="cond_engine"
  [test_holdstep.py]="step" [test_controls.py]="hold" [test_retrig.py]="retrig" [test_step.py]="step" [test_mod.py]="retrig"
  [test_notemod.py]="nmod retrig" [test_notemod_route.py]="nmod retrig" [test_notemod_real.py]="step nmod"
  [test_s3_m7.py]="poly_cap retrig cond_engine nmod" [test_step_xml.py]="step" [test_keys.py]="step"
  [test_native_props.py]="analog" [test_analog.py]="analog" [test_inst_xml.py]="analog" [test_synth_ui.py]="analog" [test_handles.py]="analog"   # S6a, BE4.22: 1.6.8 only
  [test_note0.py]="poly_cap retrig cond_engine nmod"   # BE4.22: also runs where note0 is left out (expects stock there)
  [test_drums.py]="drums" [test_drum_ui.py]="drums")   # S6c, S6c-2: 1.6.8 only
NEEDS[p3_golden.py]="analog"   # BE4.46 merge review: P3's golden model's own selftest (it takes no arguments)
NEEDS[test_clean_start.py]=""   # BE4.47: clean start (docs/plan-v4.47-clean-start.md)
NEEDS[test_layout.py]=""   # P0 (docs/plan-171-port.md): flash writes, the P0 guards
# S4+S5: the mx group (Mod Matrix page, External INST rows) is left out on 1.6.8: test_step and test_mod skip their mx
# classes themselves (manifest "omitted"), so no suite needs mx as a whole.
cd "$REPO/mods/m1"   # (BE4.46 merge review: this checkout's tests, a worktree's too)
for t in test_diag.py test_polyat.py test_conditions.py test_holdstep.py test_controls.py test_retrig.py test_step.py test_mod.py test_notemod.py test_notemod_route.py test_notemod_real.py test_slice.py test_layout.py test_s3_m7.py test_step_xml.py test_keys.py test_native_props.py test_analog.py test_inst_xml.py test_synth_ui.py test_handles.py test_note0.py test_drums.py test_drum_ui.py p3_golden.py test_clean_start.py; do
  echo "== $t"
  miss=$(for g in ${NEEDS[$t]}; do case " $OMIT " in *" $g "*) echo -n "$g ";; esac; done)
  if [ -n "$miss" ]; then echo "not run: this build leaves out ${miss% } (omitted: $OMIT)"; continue; fi
  ~/bento/venv/bin/python $t "$B/bento1.bin" "$O" 2>&1 | tail -15
done
