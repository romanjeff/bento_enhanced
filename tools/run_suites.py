#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the emulated test suites (mods/m1) against one build, in parallel.

    python tools/run_suites.py BUILD_DIR [--stock STOCK_BIN] [-j N] [--serial] [--suites a,b] [--changed GIT_RANGE]
    python tools/run_suites.py --compare A.json B.json

BUILD_DIR is a build.py output (bento1.bin + manifest.json). STOCK_BIN defaults to ~/bento/stock-<base>/bento1.bin for
the manifest's base_label (as tools/lab-build-wsl/test_m1.sh); it must match the manifest's base_sha256.

Which suites: make_kit.SUITES, minus those needing a group the build leaves out (manifest "omitted"; e.g. test_drums
on a default 1.6.8 build), filtered by --suites or by --changed (tools/suite_map.py; unknown paths mean every suite).

Parallel mode (default, -j = CPU count): a suite expected to take less than one chunk runs whole, exactly as
`python <suite> STOCK BUILD` does (as __main__, its own unittest.main). A longer suite is listed, then split into
chunks of whole test classes (a class longer than a chunk is split by its methods, in their order; each chunk runs the
class's setUpClass again), every chunk in its own process with its own TMPDIR. Chunks are started longest first
(estimates from tools/suite_times.json, the per-test times of an earlier run; --save-times rewrites it).
--serial runs each suite whole, one after the other, in SUITES order: today's test_m1.sh, with the same records.

Output: one line per finished job, then a per-suite table (tests / ok / skipped / failures / errors / time), the
failing tests with their tracebacks, and RESULTS_DIR/results.json (every test id with its outcome and time; job logs
in RESULTS_DIR/logs/). Exit 1 if anything failed, errored, crashed or did not run (a listed test with no record).
--compare checks two results.json files have the same test ids with the same outcomes (exit 1 if not).

Stdlib only. Python 3.10+.
"""
import argparse, hashlib, json, os, re, subprocess, sys, threading, time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
M1 = REPO / "mods" / "m1"
TIMES = Path(__file__).resolve().parent / "suite_times.json"
WEB = "test_web_patch.py"                # tools/test_web_patch.py STOCK_DIR (the web patcher; --web, or --changed)
SCRIPTS = {WEB: REPO / "tools" / WEB}     # suites that are not in mods/m1
NON_UNITTEST = {"p3_golden.py", WEB}      # scripts with their own selftest (exit code), recorded as one test more
OUTCOMES = ("ok", "skip", "fail", "error", "xfail", "xpass", "missing")
BAD = {"fail", "error", "xpass", "missing"}


# ---------------------------------------------------------------- worker (one process per job)
def worker(a):
    """Runs one job and writes its records (JSON) to a.result. Only the stdlib is imported before the suite."""
    import importlib, runpy, traceback, unittest
    path = SCRIPTS.get(a.suite, M1 / a.suite)
    os.chdir(path.parent)
    sys.path[0] = str(path.parent)        # as `python mods/m1/<suite>.py`: the suite's own folder first
    stem = Path(a.suite).stem
    recs, order = {}, []

    def norm(tid):
        return stem + tid[8:] if tid.startswith("__main__.") else tid

    def put(tid, outcome, dt=None, msg=None):
        tid = norm(tid)
        r = recs.get(tid)
        if r is None:
            r = recs[tid] = {"outcome": outcome, "time": dt, "msg": msg}
            order.append(tid)
        else:                             # a failed subtest makes its test fail (first bad outcome kept)
            if r["outcome"] in ("ok", "skip"):
                r["outcome"] = outcome
            if msg:
                r["msg"] = (r["msg"] + "\n" if r["msg"] else "") + msg
            if dt is not None:
                r["time"] = dt

    def holder_id(test):                  # setUpClass / setUpModule errors: unittest's _ErrorHolder
        d = test.description if hasattr(test, "description") else str(test)
        return re.sub(r"\(__main__\.", f"({stem}.", d)

    class Result(unittest.TextTestResult):
        def startTest(self, test):
            self._t0 = time.perf_counter()
            super().startTest(test)

        def _dt(self):
            return round(time.perf_counter() - getattr(self, "_t0", time.perf_counter()), 3)

        def _err(self, test, err):
            return self._exc_info_to_string(err, test)

        def addSuccess(self, test):
            super().addSuccess(test); put(test.id(), "ok", self._dt())

        def addFailure(self, test, err):
            super().addFailure(test, err); put(test.id(), "fail", self._dt(), self._err(test, err))

        def addError(self, test, err):
            super().addError(test, err)
            if isinstance(test, unittest.TestCase):
                put(test.id(), "error", self._dt(), self._err(test, err))
            else:
                put(holder_id(test), "error", None, "".join(traceback.format_exception(*err)))

        def addSkip(self, test, reason):
            super().addSkip(test, reason)
            if isinstance(test, unittest.TestCase):
                put(test.id(), "skip", self._dt(), reason)
            else:                         # a class or module skipped in setUpClass / setUpModule
                put(holder_id(test), "skip", None, reason)

        def addExpectedFailure(self, test, err):
            super().addExpectedFailure(test, err); put(test.id(), "xfail", self._dt())

        def addUnexpectedSuccess(self, test):
            super().addUnexpectedSuccess(test); put(test.id(), "xpass", self._dt())

        def addSubTest(self, test, subtest, err):
            super().addSubTest(test, subtest, err)
            if err is not None:
                bad = "fail" if issubclass(err[0], test.failureException) else "error"
                put(test.id(), bad, None, f"{subtest}: " + self._err(test, err))

    t0 = time.perf_counter()
    code = 0
    sys.argv = [str(path)] + web_stocks(a.stock) if a.suite == WEB else [str(path), a.stock, a.out]
    try:
        if a.ids is None:                 # whole suite, as __main__: exactly `python <suite> STOCK BUILD`
            unittest.runner.TextTestRunner.resultclass = Result
            _prog = unittest.TestProgram

            class Verbose(_prog):         # -v for the suites whose unittest.main() has no verbosity (logs only)
                def __init__(self, *args, **kw):
                    kw.setdefault("verbosity", 2)
                    super().__init__(*args, **kw)
            unittest.main = Verbose
            try:
                runpy.run_path(str(path), run_name="__main__")
            except SystemExit as e:
                code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
            if a.suite in NON_UNITTEST:
                put(f"{stem}.selftest", "ok" if code == 0 else "fail", round(time.perf_counter() - t0, 3),
                    None if code == 0 else f"exit code {code}")
        else:                             # a chunk: import the suite and run the named tests, in the order given
            names = json.loads(Path(a.ids).read_text())
            mod = importlib.import_module(stem)
            loader = unittest.TestLoader()
            suite = unittest.TestSuite(loader.loadTestsFromName(n, mod) for n in names)
            r = unittest.TextTestRunner(stream=sys.stderr, verbosity=2, resultclass=Result).run(suite)
            code = 0 if r.wasSuccessful() else 1
    except BaseException:                 # an import error, a crash in the harness: the job errors
        put(f"{stem}.<job>", "error", None, traceback.format_exc())
        code = 1
    sys.stdout.flush(); sys.stderr.flush()
    Path(a.result).write_text(json.dumps({"suite": a.suite, "exit": code, "wall": round(time.perf_counter() - t0, 3),
                                          "tests": {t: recs[t] for t in order}}, indent=1))
    os._exit(0)                           # records written; skip interpreter teardown (unicorn atexit noise)


def lister(a):
    """Prints the suite's test names (Class.method) as JSON, in unittest's order."""
    import importlib, unittest
    os.chdir(M1)
    sys.path[0] = str(M1)
    sys.argv = [str(M1 / a.suite), a.stock, a.out]
    stem = Path(a.suite).stem
    mod = importlib.import_module(stem)

    def flat(s):
        for x in s:
            yield from (flat(x) if isinstance(x, unittest.TestSuite) else (x,))
    ids = [t.id() for t in flat(unittest.defaultTestLoader.loadTestsFromModule(mod))]
    ok = all(i.startswith(stem + ".") for i in ids)        # e.g. a load error (_FailedTest): run the suite whole
    print(json.dumps([i[len(stem) + 1:] for i in ids] if ok else None))
    sys.stdout.flush()
    os._exit(0)


# ---------------------------------------------------------------- planning
def selected_suites(man, only, web=False):
    sys.path.insert(0, str(REPO / "tools"))
    from make_kit import SUITES
    omitted = set(man.get("omitted", []))
    run, skipped = [], {}
    for t, needs in SUITES:
        if only is not None and t not in only:
            continue
        miss = [g for g in needs.split() if g in omitted]
        if miss:
            skipped[t] = f"this build leaves out {' '.join(miss)} (omitted: {' '.join(sorted(omitted))})"
        else:
            run.append(t)
    if web:
        run.append(WEB)
    return run, skipped


def web_stocks(stock):
    """test_web_patch needs every base's stock (tools/release_hashes.json "bases"): the folders stock-<base> next to
    the folder of the STOCK given (~/bento/stock-1.7.1 and ~/bento/stock-1.6.8)."""
    bases = json.loads((REPO / "tools" / "release_hashes.json").read_text())["bases"]
    return [str(Path(stock).parent.parent / f"stock-{b}") for b in bases]


def load_times(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}


def plan_jobs(suites, listing, times, workers):
    """[(est seconds, suite, names or None)], longest first. names None: the suite runs whole (as __main__)."""
    def est_test(suite, name):
        st = times.get(suite, {})
        tt = st.get("tests", {})
        if name in tt:
            return tt[name]
        return (sum(tt.values()) / len(tt)) if tt else 5.0
    est_suite = {}
    for s in suites:
        st = times.get(s, {})
        if listing.get(s):
            est_suite[s] = sum(est_test(s, n) for n in listing[s]) + st.get("overhead", 1.0)
        else:
            est_suite[s] = st.get("whole", 600.0)          # unknown: assume long, so it is split
    total = sum(est_suite.values())
    chunk = max(total / (workers * 4), 5.0)
    jobs = []
    for s in suites:
        names = listing.get(s)
        if not names or est_suite[s] <= chunk:
            jobs.append((est_suite[s], s, None))
            continue
        classes = []                                     # [(class, [names])] in listing order
        for n in names:
            c = n.split(".")[0]
            if classes and classes[-1][0] == c:
                classes[-1][1].append(n)
            else:
                classes.append((c, [n]))
        cur, cur_t = [], 0.0
        for c, ns in classes:
            ct = sum(est_test(s, n) for n in ns)
            if ct > chunk:                                # split this class by its methods, contiguous pieces
                if cur:
                    jobs.append((cur_t, s, cur)); cur, cur_t = [], 0.0
                k = min(len(ns), int(ct // chunk) + 1)
                target, piece, pt = ct / k, [], 0.0
                for n in ns:
                    piece.append(n); pt += est_test(s, n)
                    if pt >= target:
                        jobs.append((pt, s, piece)); piece, pt = [], 0.0
                if piece:
                    jobs.append((pt, s, piece))
            else:
                if cur and cur_t + ct > chunk:
                    jobs.append((cur_t, s, cur)); cur, cur_t = [], 0.0
                cur.append(c); cur_t += ct              # a whole class: by its name
        if cur:
            jobs.append((cur_t, s, cur))
    jobs.sort(key=lambda j: -j[0])
    return jobs, chunk


# ---------------------------------------------------------------- parent
def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def run_job(i, job, a, rdir, lock, done, njobs, t_start):
    est, suite, names = job
    jid = f"{Path(suite).stem}#{i}"
    tmp = rdir / "tmp" / jid.replace("#", "_")
    tmp.mkdir(parents=True, exist_ok=True)
    res = rdir / "jobs" / (jid.replace("#", "_") + ".json")
    log = rdir / "logs" / (jid.replace("#", "_") + ".log")
    cmd = [sys.executable, str(Path(__file__).resolve()), "--worker", "--suite", suite, "--stock", a.stock, "--out", a.build,
           "--result", str(res)]
    if names is not None:
        ids = rdir / "jobs" / (jid.replace("#", "_") + ".ids.json")
        ids.write_text(json.dumps(names))
        cmd += ["--ids", str(ids)]
    env = dict(os.environ, TMPDIR=str(tmp), TMP=str(tmp), TEMP=str(tmp), PYTHONUNBUFFERED="1")
    t0 = time.time()
    with open(log, "w") as f:
        try:
            p = subprocess.run(cmd, cwd=str(M1), env=env, stdout=f, stderr=subprocess.STDOUT, timeout=a.job_timeout)
            rc = p.returncode
        except subprocess.TimeoutExpired:
            rc = "timeout"
    t1 = time.time()
    try:
        out = json.loads(res.read_text())
    except (OSError, ValueError):
        out = {"suite": suite, "exit": rc, "tests": {f"{Path(suite).stem}.<job {jid}>": {
            "outcome": "error", "time": None, "msg": f"worker died (exit {rc}); see {log}"}}}
    out.update(job=jid, names=names, start=round(t0 - t_start, 3), end=round(t1 - t_start, 3), est=round(est, 1),
               log=str(log))
    try:
        if not any(tmp.iterdir()):
            tmp.rmdir()
    except OSError:
        pass
    with lock:
        done[0] += 1
        bad = sum(r["outcome"] in BAD for r in out["tests"].values())
        print(f"[{done[0]:3d}/{njobs}] {t1 - t0:7.1f}s (est {est:6.1f}) {jid:24s} {len(out['tests']):4d} tests"
              + (f"  {bad} BAD" if bad else ""), flush=True)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("build", nargs="?", help="build.py output folder (bento1.bin, manifest.json)")
    ap.add_argument("--stock", help="stock bento1.bin (default ~/bento/stock-<manifest base>/bento1.bin)")
    ap.add_argument("-j", "--jobs", type=int, default=os.cpu_count() or 1, help="workers (default: CPU count)")
    ap.add_argument("--serial", action="store_true", help="each suite whole, one after another (test_m1.sh's way)")
    ap.add_argument("--suites", help="comma-separated suite files (test_analog.py,...) to run, of those the build has")
    ap.add_argument("--changed", metavar="GIT_RANGE", help="run the suites tools/suite_map.py maps the changed files to "
                    "(committed in GIT_RANGE plus uncommitted changes)")
    ap.add_argument("--committed-only", action="store_true",
                    help="with --changed: leave out uncommitted (staged, unstaged, untracked) changes")
    ap.add_argument("--web", action="store_true", help="also run tools/test_web_patch.py (with every base's stock-<base> folder next to STOCK's)")
    ap.add_argument("--results", help="results folder (default BUILD/test-results-<time>)")
    ap.add_argument("--times", default=str(TIMES), help="per-test time estimates (default tools/suite_times.json)")
    ap.add_argument("--save-times", metavar="FILE", help="write this run's times as estimates (e.g. tools/suite_times.json)")
    ap.add_argument("--job-timeout", type=float, default=3600, help="seconds before a job is killed (default 3600)")
    ap.add_argument("--compare", nargs=2, metavar=("A", "B"), help="compare two results.json files and exit")
    ap.add_argument("--plan", action="store_true", help="print the jobs and exit")
    # internal: worker / lister modes
    ap.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--list", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--suite", help=argparse.SUPPRESS)
    ap.add_argument("--out", help=argparse.SUPPRESS)
    ap.add_argument("--ids", help=argparse.SUPPRESS)
    ap.add_argument("--result", help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.worker:
        return worker(a)
    if a.list:
        return lister(a)
    if a.compare:
        sys.exit(compare(*a.compare))
    if not a.build:
        ap.error("BUILD_DIR is required")

    build = Path(a.build).expanduser().resolve()
    man = json.loads((build / "manifest.json").read_text())
    if a.stock is None:
        base = re.sub(r"^stock-", "", man.get("base_label", "stock-1.6.1"))
        a.stock = str(Path.home() / "bento" / f"stock-{base}" / "bento1.bin")
    a.stock = str(Path(a.stock).expanduser().resolve())
    a.build = str(build)
    if man.get("base_sha256") and sha(a.stock) != man["base_sha256"]:
        sys.exit(f"ERROR: {a.stock} is not this build's base (manifest base_sha256 {man['base_sha256'][:12]}...)")
    img_sha = sha(build / "bento1.bin")
    if img_sha != man.get("sha256", img_sha):
        sys.exit("ERROR: bento1.bin does not match its manifest's sha256")

    only, why = None, None
    if a.suites:
        only = set(s if s.endswith(".py") else s + ".py" for s in a.suites.split(","))
    if a.changed:
        sys.path.insert(0, str(REPO / "tools"))
        import suite_map
        files = suite_map.changed_files(a.changed, worktree=not a.committed_only)
        sel = suite_map.suites_for(files)
        print(suite_map.describe(sel, files))
        if sel["drums"] and "drums" in man.get("omitted", []):
            print("NOTE: this change also needs a run on a BE_ENABLE=drums build (this build leaves the drums out, "
                  "so test_drums / test_drum_ui are not run here).", flush=True)
        if sel["firmware"] is not None:
            only = set(sel["firmware"]) if only is None else only & set(sel["firmware"])
        web_bases = json.loads((Path(__file__).resolve().parent / "release_hashes.json").read_text())["bases"]
        if sel["web"] and not a.web and man.get("base_label") not in {f"stock-{b}" for b in web_bases}:
            print(f"NOTE: the web patcher serves stock {', '.join(web_bases)}; test_web_patch is not run on "
                  f"{man.get('base_label')}.", flush=True)
        else:
            a.web = a.web or sel["web"]
        if sel["firmware"] == [] and not a.web:
            print("no suite is affected by these files.")
            sys.exit(0)
    suites, not_run = selected_suites(man, only, a.web)

    stamp = time.strftime("%Y%m%d-%H%M%S")
    rdir = Path(a.results).expanduser().resolve() if a.results else build / f"test-results-{stamp}"
    for d in ("jobs", "logs", "tmp"):
        (rdir / d).mkdir(parents=True, exist_ok=True)
    workers = 1 if a.serial else max(1, a.jobs)
    print(f"build  {build}\n       {man.get('label')}  bento1.bin sha256 {img_sha}\nstock  {a.stock}\n"
          f"mode   {'serial' if a.serial else 'parallel'}, {workers} worker(s); results {rdir}", flush=True)
    for t, reason in not_run.items():
        print(f"== {t}: not run, {reason}")

    t_start = time.time()
    times = load_times(a.times)
    if a.serial:
        jobs = [(times.get(s, {}).get("whole", 0.0), s, None) for s in suites]   # SUITES order
        chunk = None
    else:
        listing = {}
        big = [s for s in suites if s not in NON_UNITTEST]

        def lst(s):
            p = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--list", "--suite", s, "--stock", a.stock,
                                "--out", a.build], cwd=str(M1), capture_output=True, text=True)
            try:
                return s, json.loads(p.stdout.strip().splitlines()[-1])
            except (ValueError, IndexError):
                return s, None                            # it will run whole, and report its own error
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(workers) as ex:
            listing = dict(ex.map(lst, big))
        jobs, chunk = plan_jobs(suites, listing, times, workers)
    if a.plan or not a.serial:
        print(f"{len(jobs)} jobs" + (f", chunk {chunk:.0f}s estimated" if chunk else ""))
    if a.plan:
        for est, s, names in jobs:
            print(f"  {est:7.1f}s {s:22s} {'whole' if names is None else ', '.join(names)[:150]}")
        return

    lock, done = threading.Lock(), [0]
    if a.serial:
        outs = [run_job(i, j, a, rdir, lock, done, len(jobs), t_start) for i, j in enumerate(jobs)]
    else:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(workers) as ex:     # submitted longest first; the pool takes them in that order
            outs = list(ex.map(lambda ij: run_job(ij[0], ij[1], a, rdir, lock, done, len(jobs), t_start), enumerate(jobs)))
    wall = time.time() - t_start

    # ---- aggregate
    tests, per = {}, {}
    for o in outs:
        s = o["suite"]
        d = per.setdefault(s, {"tests": 0, **{k: 0 for k in OUTCOMES}, "work_s": 0.0, "start": o["start"], "end": o["end"],
                               "jobs": 0, "exit_codes": []})
        d["jobs"] += 1
        d["work_s"] += o["end"] - o["start"]
        d["start"], d["end"] = min(d["start"], o["start"]), max(d["end"], o["end"])
        d["exit_codes"].append(o.get("exit"))
        for tid, r in o["tests"].items():
            tests[tid] = dict(r, suite=s, job=o["job"])
        if o.get("names") is not None:                    # a chunk: every test named must have a record
            stem = Path(s).stem
            for n in o["names"]:
                pref = f"{stem}.{n}"
                if not any(t == pref or t.startswith(pref + ".") or f"({pref})" in t for t in o["tests"]):
                    tests[pref] = {"outcome": "missing", "time": None, "msg": f"no record from job {o['job']}",
                                   "suite": s, "job": o["job"]}
        elif o.get("exit") not in (0, None) and not any(r["outcome"] in BAD for r in o["tests"].values()):
            tid = f"{Path(s).stem}.<exit>"                # a whole suite that exited nonzero with no failing record
            tests[tid] = {"outcome": "error", "time": None, "msg": f"exit code {o.get('exit')}; see {o['log']}",
                          "suite": s, "job": o["job"]}
    for tid, r in tests.items():
        d = per[r["suite"]]
        d["tests"] += 1
        d[r["outcome"]] += 1
    summary = {}
    print(f"\n{'suite':24s} {'tests':>6s} {'ok':>6s} {'skipped':>8s} {'failures':>9s} {'errors':>7s} {'jobs':>5s} "
          f"{'span s':>8s} {'work s':>8s}")
    for s in suites:
        d = per.get(s)
        if d is None:
            continue
        span = d["end"] - d["start"]
        nbad = d["fail"] + d["xpass"]
        nerr = d["error"] + d["missing"]
        summary[s] = {"tests": d["tests"], "ok": d["ok"] + d["xfail"], "skipped": d["skip"], "failures": nbad,
                      "errors": nerr, "jobs": d["jobs"], "span_s": round(span, 1), "work_s": round(d["work_s"], 1),
                      "status": "FAILED" if nbad or nerr else "OK"}
        print(f"{s:24s} {d['tests']:6d} {d['ok'] + d['xfail']:6d} {d['skip']:8d} {nbad:9d} {nerr:7d} {d['jobs']:5d} "
              f"{span:8.1f} {d['work_s']:8.1f}" + ("   FAILED" if nbad or nerr else ""))
    for t, reason in not_run.items():
        print(f"{t:24s} not run: {reason}")
    bad = {t: r for t, r in tests.items() if r["outcome"] in BAD}
    tot = {k: sum(v[k] for v in summary.values()) for k in ("tests", "ok", "skipped", "failures", "errors")}
    work = sum(v["work_s"] for v in summary.values())
    print(f"{'TOTAL':24s} {tot['tests']:6d} {tot['ok']:6d} {tot['skipped']:8d} {tot['failures']:9d} {tot['errors']:7d} "
          f"{len(outs):5d} {wall:8.1f} {work:8.1f}")
    res = {"build": a.build, "label": man.get("label"), "image_sha256": img_sha, "stock": a.stock,
           "stock_sha256": man.get("base_sha256"), "mode": "serial" if a.serial else "parallel", "workers": workers,
           "cpu_count": os.cpu_count(), "started": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t_start)),
           "wall_s": round(wall, 1), "work_s": round(work, 1), "suites": summary, "not_run": not_run,
           "totals": tot, "tests": {t: tests[t] for t in sorted(tests)},
           "jobs": [{k: o[k] for k in ("job", "suite", "est", "start", "end", "exit", "log", "names")} for o in outs]}
    (rdir / "results.json").write_text(json.dumps(res, indent=1))
    if a.save_times:
        save_times(a.save_times, outs, tests)
    try:
        (rdir / "tmp").rmdir()
    except OSError:
        pass
    if bad:
        print(f"\nFAILED: {len(bad)} test(s)")
        for t, r in bad.items():
            print(f"\n---- {r['outcome'].upper()}: {t}  [{r['job']}]\n{(r.get('msg') or '').rstrip()}")
        print(f"\nFAILED: {len(bad)} test(s): " + " ".join(sorted(bad)))
    print(f"\nresults: {rdir / 'results.json'}\nimage sha256 {img_sha}\n"
          + (f"FAILED ({tot['failures']} failures, {tot['errors']} errors)" if bad else
             f"ALL PASSED: {tot['tests']} tests ({tot['skipped']} skipped) in {len(summary)} suites, {wall:.0f} s"))
    sys.exit(1 if bad else 0)


def save_times(path, outs, tests):
    t = {}
    for o in outs:
        d = t.setdefault(o["suite"], {"tests": {}})
        if o.get("names") is None:
            d["whole"] = round(o["end"] - o["start"], 2)
        else:
            run = sum((r.get("time") or 0) for r in o["tests"].values())
            d["overhead"] = round(max(d.get("overhead", 0.0), (o["end"] - o["start"]) - run), 2)
    for tid, r in tests.items():
        stem = Path(r["suite"]).stem
        if r.get("time") is not None and tid.startswith(stem + ".") and "(" not in tid:
            t[r["suite"]]["tests"][tid[len(stem) + 1:]] = round(r["time"], 3)
    old = load_times(path)
    old.update(t)
    Path(path).write_text(json.dumps(old, indent=1, sort_keys=True) + "\n")
    print(f"times written: {path}")


def compare(pa, pb):
    A, B = (json.loads(Path(p).read_text()) for p in (pa, pb))
    ta, tb = ({k: v["outcome"] for k, v in X["tests"].items()} for X in (A, B))
    only_a, only_b = sorted(set(ta) - set(tb)), sorted(set(tb) - set(ta))
    diff = sorted(k for k in set(ta) & set(tb) if ta[k] != tb[k])
    for X, p in ((A, pa), (B, pb)):
        print(f"{p}: {X.get('mode')} x{X.get('workers')}, {len(X['tests'])} tests, wall {X.get('wall_s')} s, "
              f"image {X.get('image_sha256', '')[:16]}")
    if A.get("image_sha256") != B.get("image_sha256"):
        print("NOTE: different images")
    for k in only_a:
        print(f"  only in A: {k} ({ta[k]})")
    for k in only_b:
        print(f"  only in B: {k} ({tb[k]})")
    for k in diff:
        print(f"  differs:   {k}: {ta[k]} vs {tb[k]}")
    from collections import Counter
    print(f"outcomes A {dict(Counter(ta.values()))}, B {dict(Counter(tb.values()))}")
    same = not (only_a or only_b or diff)
    print("IDENTICAL test ids and outcomes" if same else
          f"DIFFERENT: {len(only_a)} only in A, {len(only_b)} only in B, {len(diff)} with other outcomes")
    return 0 if same else 1


if __name__ == "__main__":
    main()
