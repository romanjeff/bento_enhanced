# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for tools/suite_map.py (pure Python, no build needed):  python tools/test_suite_map.py"""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import suite_map as M
from make_kit import SUITES

ALL_SUITES = {t for t, _ in SUITES}
CHEAP = ALL_SUITES - set(M.EXPENSIVE)


def fw(*paths):
    return M.suites_for(list(paths))


class Map(unittest.TestCase):
    def test_docs_only_runs_nothing(self):
        r = fw("docs/plan-p4-drums.md", "README.md", "mods/m1/README.md", "docs/checklist-v4.47.txt")
        self.assertEqual((r["firmware"], r["web"]), ([], False))

    def test_web_only_runs_the_web_suite(self):
        r = fw("web/patcher.js", "tools/export_patch.py")
        self.assertEqual((r["firmware"], r["web"]), ([], True))

    def test_shared_inputs_run_everything(self):
        for p in ("mods/m1/build.py", "mods/m1/bases/stock_168.py", "mods/m1/diag_shared.h", "mods/m1/synth_shared.h",
                  "mods/m1/m4_diag.c", "tools/make_kit.py", "tools/run_suites.py", "requirements-test.txt"):
            self.assertIsNone(fw(p)["firmware"], p)

    def test_unknown_paths_run_everything(self):
        for p in ("mods/m1/new_thing.c", "tools/something_new.py", "Makefile", ".github/workflows/other.yml"):
            self.assertIsNone(fw(p)["firmware"], p)

    def test_dsp_runs_the_synth_suites_and_the_cheap_ones(self):
        r = fw("mods/m1/dsp/analog_kernel.cpp")
        self.assertTrue({"test_analog.py", "p3_golden.py", "test_drums.py"} <= set(r["firmware"]))
        self.assertTrue(CHEAP <= set(r["firmware"]))
        self.assertTrue(r["drums"])
        self.assertNotIn("test_s3_m7.py", r["firmware"])

    def test_m4_ui_does_not_run_the_analog_suite(self):
        r = fw("mods/m1/m4_synth.c")
        self.assertIn("test_synth_ui.py", r["firmware"])
        self.assertNotIn("test_analog.py", r["firmware"])
        r = fw("mods/m1/m4_step.c")
        self.assertIn("test_step.py", r["firmware"])
        self.assertNotIn("test_analog.py", r["firmware"])

    def test_python_helpers_follow_the_import_graph(self):
        r = fw("mods/m1/p3_golden.py")
        self.assertTrue({"p3_golden.py", "test_analog.py"} <= set(r["firmware"]))
        r = fw("mods/m1/test_diag.py")                     # test_clean_start and test_slice import it
        self.assertTrue({"test_diag.py", "test_clean_start.py", "test_slice.py"} <= set(r["firmware"]))
        r = fw("mods/m1/test_notemod_route.py")            # test_s3_m7 imports it, test_note0 imports that
        self.assertTrue({"test_s3_m7.py", "test_note0.py"} <= set(r["firmware"]))
        r = fw("tools/display_emulator/render.py")
        self.assertIn("test_synth_ui.py", r["firmware"])

    def test_suite_lists_name_real_suites(self):
        for t in M.EXPENSIVE + M.SYNTH + M.M7 + M.STEP + M.SYNTH_UI:
            self.assertIn(t, ALL_SUITES)

    def test_release_hashes_run_the_web_suite_and_native_props(self):
        r = fw("tools/release_hashes.json")                # test_native_props' release-image guards read it
        self.assertTrue(r["web"])
        self.assertIn("test_native_props.py", r["firmware"])
        self.assertTrue(CHEAP <= set(r["firmware"]))

    def test_step_ui_also_runs_the_whole_m4_image_suites(self):
        r = fw("mods/m1/m4_step.c")
        self.assertTrue({"test_synth_ui.py", "test_native_props.py"} <= set(r["firmware"]))

    def test_mixed_change_is_the_union(self):
        r = fw("docs/x.md", "web/index.html", "mods/m1/m4_step.c")
        self.assertTrue(r["web"])
        self.assertIn("test_step.py", r["firmware"])


class ChangedFiles(unittest.TestCase):
    """changed_files on a scratch repo: renames list both paths; uncommitted changes count unless committed-only."""
    def setUp(self):
        import subprocess, tempfile
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.git = lambda *a: subprocess.run(["git", "-C", str(d), "-c", "user.email=t@t", "-c", "user.name=t",
                                              "-c", "core.autocrlf=false", *a], check=True, capture_output=True)
        self.git("init", "-q")
        (d / "mods/m1").mkdir(parents=True); (d / "docs").mkdir()
        for name in ("m7_stall.c", "m4_step.c", "m4_synth.c"):
            (d / "mods/m1" / name).write_text("int a;\nint b;\nint c;\n" + name + "\n")
        self.git("add", "-A"); self.git("commit", "-qm", "base"); self.git("tag", "base")
        self.git("mv", "mods/m1/m7_stall.c", "docs/m7_stall.c"); self.git("commit", "-qm", "move")
        (d / "mods/m1/m4_step.c").write_text("changed, unstaged\n")
        (d / "mods/m1/m4_synth.c").write_text("changed, staged\n"); self.git("add", "mods/m1/m4_synth.c")
        (d / "mods/m1/new.c").write_text("untracked\n")
        self.old, M.REPO = M.REPO, d

    def tearDown(self):
        M.REPO = self.old
        self.tmp.cleanup()

    def test_rename_lists_the_old_path(self):
        files = M.changed_files("base..HEAD", worktree=False)
        self.assertEqual(sorted(files), ["docs/m7_stall.c", "mods/m1/m7_stall.c"])
        self.assertIn("test_s3_m7.py", M.suites_for(files)["firmware"])

    def test_uncommitted_changes_count(self):
        files = set(M.changed_files("base..HEAD"))
        self.assertEqual(files, {"docs/m7_stall.c", "mods/m1/m7_stall.c", "mods/m1/m4_step.c",
                                 "mods/m1/m4_synth.c", "mods/m1/new.c"})

    def test_clean_range_with_dirty_tree_is_not_empty(self):
        files = M.changed_files("HEAD..HEAD")                # nothing committed since: the dirty tree still counts
        self.assertIsNone(M.suites_for(files)["firmware"])   # mods/m1/new.c: no rule -> everything


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0], "-v"])
