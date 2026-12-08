# SPDX-License-Identifier: GPL-3.0-or-later
"""P0 (docs/plan-171-port.md): the images the 1.7.1 port must not change, built from this working tree and compared.

    python tools/test_build_identity.py [--stock-dir ~/bento] [--only "1.6.8 default"] [--keep DIR]

tools/build_identity.json lists each build (stock image, BE_* environment, expected sha256). Every build runs with no
other BE_* variable set, in a temporary folder (never in the repo: the images hold 1010music's firmware), all at once
(about 40 s on 4 cores). Exit 1 when a build fails or its sha256 differs. A byte-identical image means no firmware suite
can see the change on that image (tools/TESTING.md), so this is the cheap check for a refactor of build.py.
"""
import argparse, hashlib, json, os, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
M1 = HERE.parent / "mods" / "m1"
PINS = HERE / "build_identity.json"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stock-dir", default=str(Path.home() / "bento"), help="holds stock-<version>/bento1.bin")
    ap.add_argument("--only", action="append", help="build only these (by name); repeatable")
    ap.add_argument("--keep", help="build into this folder (kept) instead of a temporary one")
    a = ap.parse_args()
    builds = [b for b in json.loads(PINS.read_text())["builds"] if not a.only or b["name"] in a.only]
    if not builds:
        sys.exit("no build selected")
    base_env = {k: v for k, v in os.environ.items() if not k.startswith("BE_")}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(a.keep) if a.keep else Path(tmp)
        root.mkdir(parents=True, exist_ok=True)
        procs = []
        for k, b in enumerate(builds):
            stock = Path(a.stock_dir) / b["stock"] / "bento1.bin"
            if not stock.exists():
                sys.exit(f"{b['name']}: no stock image {stock}")
            out = root / f"build{k}"
            log = open(root / f"build{k}.log", "w")
            p = subprocess.Popen([sys.executable, "build.py", "--base", str(stock), "--out", str(out)], cwd=str(M1),
                                 env={**base_env, **b["env"]}, stdout=log, stderr=subprocess.STDOUT)
            procs.append((b, out, p, root / f"build{k}.log"))
        bad = 0
        for b, out, p, log in procs:
            p.wait()
            img = out / "bento1.bin"
            if p.returncode or not img.exists():
                print(f"FAIL  {b['name']}: build failed (exit {p.returncode})\n" + log.read_text()[-2000:])
                bad += 1
                continue
            sha = hashlib.sha256(img.read_bytes()).hexdigest()
            ok = sha == b["sha256"]
            bad += not ok
            print(f"{'ok   ' if ok else 'FAIL '} {b['name']}: {sha}" + ("" if ok else f" (pinned {b['sha256']}, {b['pinned_at']})"))
    print("ALL IDENTICAL" if not bad else f"{bad} build(s) differ or failed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
