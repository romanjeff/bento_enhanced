#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Changed files -> the test suites that can see the change (tools/TESTING.md, "Affected suites").

    python tools/suite_map.py --changed main..HEAD      # or: python tools/suite_map.py FILE ...
    python tools/run_suites.py BUILD --changed main..HEAD

The map decides which of the EXPENSIVE firmware suites run; every other firmware suite (CHEAP: seconds each, about a
minute together) runs whenever any firmware suite runs at all, so the map only has to be right about the expensive
ones. It is conservative: a path no rule names, and every shared input (build.py, bases/, the shared headers, the
core sources, linker scripts, the suite list, the runner), selects every suite. Python helpers are mapped by their
real import graph (a suite runs when it imports the changed module, directly or through another module).

Result: {"firmware": None (every suite) or [suite files], "web": bool (tools/test_web_patch.py), "drums": bool
(also test a BE_ENABLE=drums build), "why": [(path, rule)]}.
"""
import fnmatch, re, subprocess, sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
M1 = REPO / "mods" / "m1"
EMU = REPO / "tools" / "display_emulator"
ALL = None

# Suites that take 20 s or more serially (tools/suite_times.json); the rest run on any firmware change.
EXPENSIVE = ("test_analog.py", "test_s3_m7.py", "test_note0.py", "test_retrig.py", "test_native_props.py",
             "test_notemod_real.py", "test_slice.py", "test_step.py", "test_synth_ui.py", "p3_golden.py",
             "test_drums.py", "test_drum_ui.py")
SYNTH = ("test_analog.py", "p3_golden.py", "test_native_props.py", "test_synth_ui.py", "test_drums.py",
         "test_drum_ui.py")
M7 = ("test_s3_m7.py", "test_note0.py", "test_retrig.py", "test_notemod_real.py", "test_slice.py")
# STEP also takes the two suites that boot the whole default M4 image (reset .data copy, registry build: m4_step's
# keys sit beside the synth's np_keys in it), so a cross-ELF effect of a step / hold change is seen (review, low).
STEP = ("test_step.py", "test_notemod_real.py", "test_s3_m7.py", "test_note0.py", "test_retrig.py",
        "test_synth_ui.py", "test_native_props.py")
SYNTH_UI = ("test_native_props.py", "test_synth_ui.py", "test_drum_ui.py", "test_drums.py")

# (glob, expensive suites | ALL | "none" | "web", drums build too, why). First match wins; globs are repo-relative.
RULES = [
    # no firmware input at all
    ("docs/*", "none", False, "documentation"),
    ("*.md", "none", False, "documentation"),
    ("LICENSE", "none", False, "licence text"),
    ("tools/suite_times.json", "none", False, "scheduling estimates only (run_suites.py)"),
    ("tools/suite_map.py", "none", False, "this map (its own tests: tools/test_suite_map.py)"),
    ("tools/test_suite_map.py", "none", False, "this map's tests"),
    ("tools/addrmap/*", "none", False, "address-map research tools (bases/ holds their output)"),
    ("tools/ghidra-1.6.1/*", "none", False, "Ghidra scripts (research)"),
    ("tools/wt_dc.py", "none", False, "stand-alone wavetable DC tool"),
    ("tools/test_build_identity.py", "none", False, "P0: builds the pinned images itself (not a firmware suite)"),
    ("tools/build_identity.json", "none", False, "P0: the pinned image hashes (tools/test_build_identity.py)"),
    # the web patcher: its own suite, no firmware suite
    ("web/*", "web", False, "web patcher (tools/test_web_patch.py)"),
    ("tools/export_patch.py", "web", False, "web patch exporter"),
    ("tools/test_web_patch.py", "web", False, "the web patcher's suite"),
    # read by the web patcher AND by test_native_props (its guards that the default build at a release is that
    # release's image, and that every release has a DEFAULT_GROUPS entry): both
    ("tools/release_hashes.json", ("web", "test_native_props.py"), False,
     "release hashes (web patcher; test_native_props' release-image guards; make_kit's verdict)"),
    (".github/workflows/pages.yml", "web", False, "web deploy guard (test_web_patch (e))"),
    # every suite: shared inputs
    ("mods/m1/build.py", ALL, True, "the build: every image changes"),
    ("mods/m1/bases/*", ALL, True, "base tables: every address"),
    ("mods/m1/diag_shared.h", ALL, True, "shared header (every C source)"),
    ("mods/m1/synth_shared.h", ALL, True, "shared header (m4_diag, m7_polyat, dsp, m4_synth)"),
    ("mods/m1/m4_diag.c", ALL, True, "core M4 code (every image)"),
    ("mods/m1/m7_diag.c", ALL, True, "core M7 code (every image)"),
    ("mods/m1/m4.ld", ALL, True, "core M4 layout"),
    ("mods/m1/m7.ld", ALL, True, "M7 layout"),
    ("requirements*.txt", ALL, True, "toolchain / test dependencies"),
    ("tools/make_kit.py", ALL, True, "the suite list (SUITES) and the kit build"),
    ("tools/run_suites.py", ALL, True, "the test runner"),
    ("tools/lab-build-wsl/*", ALL, True, "build / test scripts"),
    # one ELF each
    ("mods/m1/m7_*.c", M7, False, "M7 feature code (one shared m7.elf; core M7 is m7_diag.c)"),
    ("mods/m1/m7_controls_input.s", STEP, False, "hold input stub (M7)"),
    ("mods/m1/m4_controls.*", STEP, False, "hold buttons (m4_controls.elf)"),
    ("mods/m1/m4_holdstep.*", STEP, False, "hold-step (m4_holdstep.elf)"),
    ("mods/m1/m4_step.*", STEP, False, "step UI / Mod settings (m4_step.elf)"),
    ("mods/m1/m4_synth.*", SYNTH_UI, True, "synth UI (m4_synth.elf; analog and drums)"),
    ("mods/m1/dsp/*", SYNTH, True, "M7 DSP (dsp.elf: analog and drums)"),
    ("tools/carriers/*", ("test_drums.py",), True, "drum carrier WAVs (test_drums Carriers)"),
    ("mods/m1/logs/*", ("test_native_props.py",), False, "card logs / projects the suites replay"),
]


def _local_modules():
    """module name -> file, for the modules the suites can import (mods/m1, bases, the display emulator)."""
    mods = {p.stem: p for p in sorted(EMU.glob("*.py"))}
    mods.update({p.stem: p for p in sorted(M1.glob("*.py"))})
    mods["bases"] = M1 / "bases" / "__init__.py"
    return mods


def import_closure():
    """suite file -> set of repo-relative files it imports (itself included), transitively."""
    mods = _local_modules()
    direct = {}
    for name, p in mods.items():
        text = p.read_text(encoding="utf-8", errors="replace")
        found = set(re.findall(r"^\s*(?:from|import)\s+([A-Za-z_]\w*)", text, re.M))
        found |= {m for line in re.findall(r"^\s*import\s+([\w ,]+)", text, re.M) for m in re.split(r"[ ,]+", line)}
        direct[name] = {m for m in found if m in mods and m != name}
    rel = {n: p.relative_to(REPO).as_posix() for n, p in mods.items()}
    out = {}
    for name, p in mods.items():
        if not (name.startswith("test_") or name == "p3_golden") or p.parent != M1:
            continue
        seen, todo = {name}, [name]
        while todo:
            for m in direct[todo.pop()]:
                if m not in seen:
                    seen.add(m); todo.append(m)
        files = {rel[m] for m in seen}
        if "bases" in seen:
            files.add("mods/m1/bases/*")
        out[p.name] = files
    return out


def _match(path, glob):
    return fnmatch.fnmatchcase(path, glob) or (glob.endswith("/*") and path.startswith(glob[:-1]))


def suites_for(paths):
    firmware, web, drums, why = set(), False, False, []
    closure = None
    for path in paths:
        path = path.replace("\\", "/")
        sel = None
        if path.endswith(".py") and (path.startswith("mods/m1/") or path.startswith("tools/display_emulator/")) \
                and path != "mods/m1/build.py" and not path.startswith("mods/m1/bases/"):
            closure = closure or import_closure()
            users = sorted(s for s, files in closure.items() if path in files)
            if users:
                sel = (users, any(u in ("test_drums.py", "test_drum_ui.py") for u in users),
                       "Python, imported by " + ", ".join(users))
        if sel is None:
            for glob, suites, dr, reason in RULES:
                if _match(path, glob):
                    sel = (suites, dr, reason)
                    break
            else:
                sel = (ALL, True, "no rule for this path: every suite (conservative)")
        suites, dr, reason = sel
        why.append((path, reason))
        drums |= dr
        if suites is ALL:
            firmware = ALL
        elif suites == "web":
            web = True
        elif suites != "none":
            web |= "web" in suites                                   # a tuple may name the web suite too
            if firmware is not ALL:
                firmware |= set(suites) - {"web"}
    if firmware is not ALL and firmware:
        sys.path.insert(0, str(REPO / "tools"))
        from make_kit import SUITES
        firmware |= {t for t, _ in SUITES if t not in EXPENSIVE}     # the cheap suites: whenever any suite runs
        firmware = [t for t, _ in SUITES if t in firmware]           # SUITES order
    elif firmware is not ALL:
        firmware = []
    if firmware is ALL:
        web = True                                                   # a full run includes the web patcher's suite
    return {"firmware": firmware, "web": web, "drums": drums or firmware is ALL, "why": why}


def _git(*args):
    r = subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"ERROR: git {' '.join(args)}: {r.stderr.strip()}")
    return [l for l in r.stdout.splitlines() if l.strip()]


def changed_files(git_range, worktree=True):
    """Files changed in GIT_RANGE, plus (worktree=True, the default) every uncommitted change: staged, unstaged and
    untracked (not ignored), since the image under test is built from the working tree, not from the last commit.
    --no-renames: a rename lists both its old and its new path (the old one may have left the build)."""
    files = _git("diff", "--no-renames", "--name-only", git_range)
    if worktree:
        dirty = _git("diff", "--no-renames", "--name-only", "HEAD") + _git("ls-files", "--others", "--exclude-standard")
        files += [p for p in dirty if p not in files]
    return files


def describe(sel, files):
    lines = [f"changed: {len(files)} file(s)"]
    for p, why in sel["why"]:
        lines.append(f"  {p}: {why}")
    fw = sel["firmware"]
    lines.append("firmware suites: " + ("ALL" if fw is None else (", ".join(fw) if fw else "none")))
    lines.append("drums build: " + ("yes (also run them on a BE_ENABLE=drums build)" if sel["drums"] else "not needed"))
    lines.append("web patcher suite (tools/test_web_patch.py): " + ("yes" if sel["web"] else "no"))
    return "\n".join(lines)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("files", nargs="*")
    ap.add_argument("--changed", metavar="GIT_RANGE")
    ap.add_argument("--committed-only", action="store_true",
                    help="with --changed: leave out uncommitted (staged, unstaged, untracked) changes")
    a = ap.parse_args()
    files = changed_files(a.changed, worktree=not a.committed_only) if a.changed else a.files
    print(describe(suites_for(files), files))
