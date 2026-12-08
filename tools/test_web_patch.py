# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for the web patcher: tools/export_patch.py, web/patches/*.json and web/patcher.js.

    python tools/test_web_patch.py STOCK [STOCK ...] [--kit KIT_DIR ...]

STOCK: the official firmware of every base the site lists (tools/release_hashes.json "bases": stock 1.7.1 and stock
1.6.8; folder, .bin or zip, as make_kit.py takes it). Each is recognised by its bento1.bin's hash; a listed release
whose base's stock is not given fails. Every patch is checked on its own base's stock, and against the others.
--kit: a kit folder made by tools/make_kit.py (bento_enhanced-v<ver>/) from the release's image_commit; with it
the exporter is re-run and must give the committed patch byte for byte, and the browser's kit is compared with
make_kit's file for file. Without kits the committed patches are still checked against the published hashes.

  (inventory) web/ holds no firmware; each base's default (index.json bases[]) is its newest device-tested release
      or null, never a test build; every release names its base, the same in release_hashes.json, index.json and the
      patch, and the patch's stock pair is that base's; at least one base has a default (the deploy guard also
      requires the recommended base to have one: (e));
  (a) round trip: every committed patch applied to its base's stock gives its release's published sha256
      (and the make_kit image, with --kit); the exporter reproduces the committed patch (with --kit, a test build
      with --publish-untested) and the index; every offered release is device-tested in tools/release_hashes.json,
      or a test build (device_tested false in release_hashes.json, index.json and the patch, test_build, kit
      ...-UNTESTED) that is no default; the exporter refuses a test build without --publish-untested, and a stock of
      another base;
  (b) zero stock bytes: every check of export_patch.check_policy is clean for every committed patch, and mutants
      that put stock bytes back are caught: a COPY forced to WRITE (whole, split in two, split in 4-byte pieces
      out of order, scattered over distant offsets), sparse edits (7-byte WRITEs between 1-byte FILLs or COPYs),
      a relocated instruction, a bento2.bin run, overlapping ops; against the OTHER bases' stock, no run of
      CROSS_MAX bytes (shorter chance matches are reported), and a 16-byte run of another base's stock is caught;
  (c) web/patcher.js under node, once per base: the image and the kit zip, compared with make_kit's (with --kit)
      and with the stock files; identify gives each stock file's base, refuses modded images of either line with
      the right "use your stock X" note, and unknown files; splitReleases per base; the 1010music zip as input, and
      damaged zips; a patch of one base on another base's stock is refused. Skipped (with a message) without node;
  (d) refusals: one byte flipped in bento1.bin or bento2.bin, a damaged payload, a patched payload byte, an
      untested release; a test build without the opt-in (built with it), device_tested neither true nor false
      even with the opt-in;
  (e) the deploy guard (the Python in .github/workflows/pages.yml, run as is): passes on this tree and refuses
      broken copies (a test build as a default, claimed tested anywhere, test_build or -UNTESTED missing, a stray
      or delisted patch file, a firmware file renamed .json, a release's base changed in any one of the three files,
      a base missing or its stock hash changed, an unknown recommended base, a default of the wrong base, no default,
      the recommended base without a tested default, a tested release whose kit is still ...-UNTESTED). A tree whose
      recommended base has no tested default (a test build of it waiting for its hardware test) must be refused as
      "not deployable"; the other cases then run on a copy that recommends a base with a tested default, so each
      still fails for its own reason.
Exit 0 when everything run passed. Nothing is written outside a temporary folder.
"""
import argparse, base64, copy, hashlib, io, json, os, shutil, subprocess, sys, tempfile, zipfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
WEB = REPO / "web"
sys.path.insert(0, str(TOOLS))
import export_patch as ep          # noqa: E402
from make_kit import read_stock    # noqa: E402


FAILS = []


def check(cond, what):
    print(("  ok    " if cond else "  FAIL  ") + what)
    if not cond:
        FAILS.append(what)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def load_patches():
    idx = json.loads((WEB / "patches" / "index.json").read_text(encoding="utf-8"))
    pats = {r["version"]: json.loads((WEB / "patches" / r["file"]).read_text(encoding="utf-8")) for r in idx["releases"]}
    return idx, pats


def with_write(patch, i_op, data, split=False):
    """A copy of patch with op i_op replaced by WRITE(s) of `data` at its dst (payload spliced in place)."""
    p = copy.deepcopy(patch)
    pay = base64.b64decode(p["payload_b64"])
    pos = sum(op[2] for op in p["ops"][:i_op] if op[0] == "W")
    dst = p["ops"][i_op][1]
    new = [["W", dst, len(data)]] if not split else [["W", dst, len(data) // 2], ["W", dst + len(data) // 2, len(data) - len(data) // 2]]
    p["ops"][i_op:i_op + 1] = new
    pay = pay[:pos] + data + pay[pos:]
    p["payload_b64"], p["payload_sha256"] = base64.b64encode(pay).decode(), sha(pay)
    return p


def with_ops(patch, i_op, new_ops, data=b""):
    """A copy of patch with op i_op replaced by new_ops, whose WRITEs take `data` (in op order) from the payload
    position where op i_op was."""
    p = copy.deepcopy(patch)
    pay = base64.b64decode(p["payload_b64"])
    pos = sum(op[2] for op in p["ops"][:i_op] if op[0] == "W")
    p["ops"][i_op:i_op + 1] = new_ops
    pay = pay[:pos] + data + pay[pos:]
    p["payload_b64"], p["payload_sha256"] = base64.b64encode(pay).decode(), sha(pay)
    return p


def guard_script():
    """The deploy guard's Python, taken from .github/workflows/pages.yml as it is."""
    y = (REPO / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8").splitlines()
    i = next(n for n, l in enumerate(y) if l.strip() == "python3 - <<'PY'")
    j = next(n for n in range(i + 1, len(y)) if y[n].strip() == "PY")
    body = y[i + 1:j]
    ind = min(len(l) - len(l.lstrip()) for l in body if l.strip())
    return "\n".join(l[ind:] for l in body) + "\n"


def guard_cases(idx, stock1):
    """name -> function(tree) that breaks a copy of web/ + tools/release_hashes.json; None = must pass."""
    rj = lambda p: json.loads(p.read_text(encoding="utf-8"))   # noqa: E731
    wj = lambda p, o: p.write_text(json.dumps(o), encoding="utf-8")   # noqa: E731
    tb = next((r for r in idx["releases"] if r.get("device_tested") is False), None)
    tested = {}                                          # each base's newest device-tested release
    for r in idx["releases"]:
        if r.get("device_tested") is True:
            tested.setdefault(r["base"], r)
    def ix(f):
        def g(t):
            i = rj(t / "web/patches/index.json"); f(i); wj(t / "web/patches/index.json", i)
        return g
    def pt(v, f):
        def g(t):
            q = t / "web/patches" / f"v{v}.json"; o = rj(q); f(o); wj(q, o)
        return g
    def db(f):
        def g(t):
            h = rj(t / "tools/release_hashes.json"); f(h); wj(t / "tools/release_hashes.json", h)
        return g
    def stray(t):
        o = rj(t / "web/patches" / idx["releases"][-1]["file"]); o["version"] = "9.99"; wj(t / "web/patches/v9.99.json", o)
    bases = [b["base"] for b in idx["bases"]]
    other = lambda b: next(x for x in bases if x != b)   # noqa: E731
    base_of = lambda i, b: next(x for x in i["bases"] if x["base"] == b)   # noqa: E731
    rel_of = lambda i, v: next(r for r in i["releases"] if r["version"] == v)   # noqa: E731
    c = {}
    for r in tested.values():
        c.update(tested_cases(r["version"], r["base"], idx, ix, pt, db, stray, stock1, other, base_of, rel_of))
    if tb:
        c.update(test_build_cases(tb["version"], tb["base"], ix, pt, db, other, base_of, rel_of))
    return c


def tested_cases(v, b, idx, ix, pt, db, stray, stock1, other, base_of, rel_of):
    """The guard cases around one device-tested release v of base b (bound here, not late in the lambdas)."""
    return {"this tree": None, "a stray unlisted patch v9.99.json": stray,
        "stock bento1.bin renamed web/fw.json": lambda t: (t / "web/fw.json").write_bytes(stock1),
        f"stock {b}'s default names an unlisted release": ix(lambda i: base_of(i, b).__setitem__("default", "0.0")),
        f"tested v{v} as stock {other(b)}'s default (a release of another base)":
            ix(lambda i: base_of(i, other(b)).__setitem__("default", v)),
        "no base has a default": ix(lambda i: [x.__setitem__("default", None) for x in i["bases"]]),
        "the recommended base has no default": ix(lambda i: base_of(i, i["recommended_base"]).__setitem__("default", None)),
        f"tested v{v}'s kit name still ends -UNTESTED": pt(v, lambda o: o["kit"].__setitem__("name", o["kit"]["name"] + "-UNTESTED")),
        f"v{v}'s base changed in index.json only": ix(lambda i: rel_of(i, v).__setitem__("base", other(b))),
        f"v{v}'s base changed in its patch only": pt(v, lambda o: o.__setitem__("base", other(b))),
        f"v{v}'s base changed in release_hashes.json only": db(lambda h: h["releases"][v].__setitem__("base", other(b))),
        f"v{v}'s patch names stock {other(b)}'s pair": pt(v, lambda o: o.__setitem__("stock_sha256", rj_stock(other(b)))),
        f"stock {b} missing from index.json bases": ix(lambda i: i.__setitem__("bases", [x for x in i["bases"] if x["base"] != b])),
        f"stock {b}'s bento1 hash changed in index.json": ix(lambda i: base_of(i, b)["stock_sha256"].__setitem__("bento1.bin", "0" * 64)),
        "recommended_base unknown": ix(lambda i: i.__setitem__("recommended_base", "9.9.9")),
        "recommended_base differs from release_hashes.json": ix(lambda i: i.__setitem__("recommended_base", other(idx["recommended_base"]))),
        "index format_version 1": ix(lambda i: i.__setitem__("format_version", 1)),
        f"base {b}'s status flipped": ix(lambda i: base_of(i, b).__setitem__("status", "current" if base_of(idx, b)["status"] == "legacy" else "legacy")),
        }


def test_build_cases(v, b, ix, pt, db, other, base_of, rel_of):
    """The guard cases around one test build v of base b."""
    return {
        f"test build v{v} as its base's default": ix(lambda i: base_of(i, b).__setitem__("default", v)),
        f"test build v{v} as stock {other(b)}'s default": ix(lambda i: base_of(i, other(b)).__setitem__("default", v)),
        f"v{v} claimed tested in release_hashes.json only": db(lambda h: h["releases"][v].__setitem__("device_tested", True)),
        f"v{v} claimed tested in index.json only": ix(lambda i: rel_of(i, v).__setitem__("device_tested", True)),
        f"v{v} claimed tested in the patch only": pt(v, lambda o: o.__setitem__("device_tested", True)),
        f"v{v} patch device_tested is the string 'false'": pt(v, lambda o: o.__setitem__("device_tested", "false")),
        f"v{v} test_build missing": ix(lambda i: rel_of(i, v).pop("test_build")),
        f"v{v} kit name without -UNTESTED": pt(v, lambda o: o["kit"].__setitem__("name", f"bento_enhanced-v{v}")),
        f"v{v} delisted, its patch file left in web/patches": ix(lambda i: i.__setitem__(
            "releases", [r for r in i["releases"] if r["version"] != v])),
        }


def rj_stock(base):
    return json.loads((TOOLS / "release_hashes.json").read_text(encoding="utf-8"))["stock"][base]


def find_node():
    """[node command], path converter: node in PATH, node.exe through WSL interop, or the nodejs-bin package."""
    n = shutil.which("node")
    if n:
        return [n], str
    n = shutil.which("node.exe")
    if n:
        def win(p):
            return subprocess.run(["wslpath", "-w", str(p)], capture_output=True, text=True, check=True).stdout.strip()
        return [n], (win if shutil.which("wslpath") else str)
    try:
        import nodejs  # noqa: F401  (pip install nodejs-bin)
        return [sys.executable, "-m", "nodejs"], str
    except ImportError:
        return None, None


RUNNER = r"""
const fs = require("fs");
const BEP = require(process.argv[2]);
const cfg = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
const rd = (p) => new Uint8Array(fs.readFileSync(p));
const eq = (a, b) => a.length === b.length && a.every((x, i) => x === b[i]);
(async () => {
  const s1 = rd(cfg.stock1), s2 = rd(cfg.stock2), res = { versions: {}, refusals: {}, cross: {} };
  const index = JSON.parse(fs.readFileSync(cfg.index, "utf8"));
  const when = new Date(2026, 0, 1, 12, 0, 0);
  const kitOpts = { baseStatus: cfg.baseStatus, recommendedBase: index.recommended_base };
  for (const [ver, file] of Object.entries(cfg.patches)) {
    const patch = JSON.parse(fs.readFileSync(file, "utf8"));
    let noOptIn = null;                                  // a test build must be refused without the opt-in
    try { await BEP.buildKit(s1, s2, patch, when, kitOpts); } catch (e) { noOptIn = String(e.message); }
    const k = await BEP.buildKit(s1, s2, patch, when, Object.assign({ allowUntested: BEP.isTestBuild(patch) }, kitOpts));
    fs.writeFileSync(cfg.out + "/bento1-" + ver + ".bin", k.image);
    fs.writeFileSync(cfg.out + "/" + k.zipName, k.zip);
    res.versions[ver] = { imageSha: k.imageSha, zipName: k.zipName, testBuild: BEP.isTestBuild(patch), noOptIn };
    if (!BEP.isTestBuild(patch)) {                       // the opt-in changes nothing for a tested release
      const k2 = await BEP.buildKit(s1, s2, patch, when, Object.assign({ allowUntested: true }, kitOpts));
      res.versions[ver].optInSame = eq(k2.zip, k.zip);
    }
    // the same patch on another base's stock bento1.bin: refused (it is that base's file, not this one's)
    for (const [ob, f] of Object.entries(cfg.otherStock1)) {
      try { await BEP.buildKit(rd(f), s2, patch, when, { allowUntested: true }); res.cross[ver + " on " + ob] = null; }
      catch (e) { res.cross[ver + " on " + ob] = String(e.message); }
    }
  }
  const sp = BEP.splitReleases(index, cfg.base);
  res.split = { base: sp.base, status: sp.status, tested: sp.tested.map((r) => r.version),
                testBuilds: sp.testBuilds.map((r) => r.version), default: sp.default };
  const spNone = BEP.splitReleases(index);
  res.split.noBase = spNone.base;
  const forged = JSON.parse(JSON.stringify(index));     // an index naming a test build as default: the page ignores it
  const tb = forged.releases.find((r) => r.device_tested === false && r.base === cfg.base);
  if (tb) { forged.bases.find((b) => b.base === cfg.base).default = tb.version; res.split.forgedDefault = BEP.splitReleases(forged, cfg.base).default; }
  if (tb) {                                             // an untested entry without test_build: not offered at all
    const nt = JSON.parse(JSON.stringify(index));
    delete nt.releases.find((r) => r.version === tb.version).test_build;
    const s2p = BEP.splitReleases(nt, cfg.base);
    res.split.noTestBuildFlag = s2p.testBuilds.concat(s2p.tested).some((r) => r.version === tb.version);
  }
  res.match = {};                                       // the page's check of a fetched patch against its index entry
  for (const [ver, file] of Object.entries(cfg.patches)) {
    const patch = JSON.parse(fs.readFileSync(file, "utf8")), rel = index.releases.find((r) => r.version === ver);
    const flipped = Object.assign({}, rel, { device_tested: !rel.device_tested });
    const other = Object.assign({}, rel, { output_sha256: "0".repeat(64) });
    const moved = Object.assign({}, rel, { base: cfg.otherBase });       // a forged entry under the other base
    const pOther = Object.assign({}, patch, { stock_sha256: cfg.otherStockSha });
    res.match[ver] = { same: BEP.patchMatchesRelease(rel, patch, index), flipped: BEP.patchMatchesRelease(flipped, patch, index),
                       otherSha: BEP.patchMatchesRelease(other, patch, index), moved: BEP.patchMatchesRelease(moved, patch, index),
                       otherStock: BEP.patchMatchesRelease(rel, pOther, index) };
    if (BEP.isTestBuild(patch)) {                       // a test build whose patch forgot -UNTESTED: the kit still says it
      const p = JSON.parse(JSON.stringify(patch));
      p.kit.name = p.kit.name.replace("-UNTESTED", "");
      res.versions[ver].forcedName = (await BEP.buildKit(s1, s2, p, when, { allowUntested: true })).zipName;
    }
  }
  const z = await BEP.filesFromZip(rd(cfg.stockZip));
  res.zipInput = { bento1: !!z["bento1.bin"] && eq(z["bento1.bin"], s1), bento2: !!z["bento2.bin"] && eq(z["bento2.bin"], s2) };
  const i1 = await BEP.identify(s1, index), i2 = await BEP.identify(s2, index);
  res.identify = { b1: i1.role, b1base: i1.base, b2: i2.role, b2base: i2.base, b2note: i2.note, modded: {} };
  for (const [ob, f] of Object.entries(cfg.otherStock1)) {
    const o = await BEP.identify(rd(f), index);
    res.identify.other = { role: o.role, base: o.base, want: ob };
  }
  for (const [ver, f] of Object.entries(cfg.moddedImages)) res.identify.modded[ver] = (await BEP.identify(rd(f), index)).note;
  res.identify.otherNote = (await BEP.identify(new Uint8Array([1, 2, 3]), index)).note;
  res.zipEdge = {};
  for (const [name, f] of Object.entries(cfg.edgeZips)) {
    try { const z = await BEP.filesFromZip(rd(f)); res.zipEdge[name] = { ok: Object.keys(z).sort(), b1: !!z["bento1.bin"] && eq(z["bento1.bin"], s1) }; }
    catch (e) { res.zipEdge[name] = { error: String(e.message) }; }
  }
  const patch = JSON.parse(fs.readFileSync(cfg.patches[cfg.ref], "utf8"));
  const ok = BEP.isTestBuild(patch) ? { allowUntested: true } : undefined;   // so a test build reaches the stock checks
  const tested = JSON.parse(JSON.stringify(patch)); tested.device_tested = true;   // (for the untested tries below)
  const tries = {
    bento1_flipped: async () => { const b = s1.slice(); b[cfg.flipAt] ^= 1;
      res.identify.flipped = (await BEP.identify(b, index)).role; return BEP.buildKit(b, s2, patch, undefined, ok); },
    bento2_flipped: async () => { const b = s2.slice(); b[100] ^= 0x80; return BEP.buildKit(s1, b, patch, undefined, ok); },
    swapped: async () => BEP.buildKit(s2, s1, patch, undefined, ok),
    payload_damaged: async () => { const p = JSON.parse(JSON.stringify(patch));
      p.payload_b64 = (p.payload_b64[0] === "A" ? "B" : "A") + p.payload_b64.slice(1); return BEP.buildKit(s1, s2, p, undefined, ok); },
    payload_byte_changed: async () => { const p = JSON.parse(fs.readFileSync(cfg.tampered, "utf8")); return BEP.buildKit(s1, s2, p, undefined, ok); },
    op_out_of_bounds: async () => { const p = JSON.parse(JSON.stringify(patch)); p.ops.push(["F", p.output_size - 2, 4, 0]);
      return BEP.buildKit(s1, s2, p, undefined, ok); },
    untested: async () => { const p = JSON.parse(JSON.stringify(tested)); p.device_tested = false; return BEP.buildKit(s1, s2, p); },
    untested_optin_not_true: async () => { const p = JSON.parse(JSON.stringify(tested)); p.device_tested = false;
      return BEP.buildKit(s1, s2, p, undefined, { allowUntested: "yes" }); },
    device_tested_missing_optin: async () => { const p = JSON.parse(JSON.stringify(tested)); delete p.device_tested;
      return BEP.buildKit(s1, s2, p, undefined, { allowUntested: true }); },
    device_tested_null_optin: async () => { const p = JSON.parse(JSON.stringify(tested)); p.device_tested = null;
      return BEP.buildKit(s1, s2, p, undefined, { allowUntested: true }); },
  };
  for (const [name, f] of Object.entries(tries)) {
    try { await f(); res.refusals[name] = null; } catch (e) { res.refusals[name] = String(e.message); }
  }
  fs.writeFileSync(cfg.out + "/result.json", JSON.stringify(res, null, 1));
})().catch((e) => { console.error(e); process.exit(1); });
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("stock", nargs="+", help="stock firmware of each base (stock 1.7.1 and stock 1.6.8)")
    ap.add_argument("--kit", action="append", default=[], help="a make_kit kit folder (bento_enhanced-v<ver>)")
    a = ap.parse_args()
    db = json.loads((TOOLS / "release_hashes.json").read_text(encoding="utf-8"))
    stocks, spath = {}, {}                          # base -> {"bento1.bin", "bento2.bin"}, base -> the path given
    for sp_ in a.stock:
        st, where = read_stock(sp_)
        b = next((b for b in db["bases"] if db["stock"][b]["bento1.bin"] == sha(st["bento1.bin"])), None)
        assert b is not None and sha(st["bento2.bin"]) == db["stock"][b]["bento2.bin"], f"{where}: not the stock pair of a base"
        stocks[b], spath[b] = st, sp_
    idx, pats = load_patches()
    kits = {}
    for k in a.kit:
        m = json.loads((Path(k) / "manifest.json").read_text(encoding="utf-8"))
        kits[m["version"]] = Path(k)
    vk = ep.vkey
    bases = {b["base"]: b for b in idx["bases"]}

    print("== web/ holds no firmware, and offers device-tested releases, plus labelled test builds (never a default)")
    print(f"        stock given: {sorted(stocks)}; bases listed: {sorted(bases)} (recommended {idx.get('recommended_base')})")
    check(set(stocks) == set(db["bases"]), f"a stock for every base of tools/release_hashes.json {sorted(db['bases'])} "
          f"(given {sorted(stocks)})")
    other = [str(p) for p in WEB.rglob("*") if p.is_file() and p.suffix.lower() not in (".html", ".js", ".css", ".json")]
    check(not other, f"web/ holds only .html / .js / .css / .json files {other or ''}")
    fw = {r["bento1.bin"] for r in db["releases"].values()} | set(idx["known_sha256"])
    for st in db["stock"].values():
        fw |= set(st.values())
    for st in stocks.values():
        fw |= {sha(x) for x in st.values()}
    check(not [p for p in WEB.rglob("*") if p.is_file() and sha(p.read_bytes()) in fw], "no file in web/ is a firmware file (by sha256)")
    check(idx["format_version"] == ep.INDEX_FORMAT_VERSION and all(p["format_version"] == ep.PATCH_FORMAT_VERSION for p in pats.values()),
          f"index.json is format_version {ep.INDEX_FORMAT_VERSION}, every patch {ep.PATCH_FORMAT_VERSION}")
    check(set(bases) == set(db["bases"]) and idx["recommended_base"] == db["recommended_base"]
          and all(bases[b]["stock_sha256"] == db["stock"][b] and bases[b]["status"] == db["bases"][b]["status"] for b in bases),
          "index.json lists every base of release_hashes.json with its stock pair and status, and its recommended base")
    newest_tested = {}
    for b in bases:
        tested_b = [r["version"] for r in idx["releases"] if r["base"] == b
                    and db["releases"].get(r["version"], {}).get("device_tested") is True]
        newest_tested[b] = max(tested_b, key=vk) if tested_b else None
        check(bases[b]["default"] == newest_tested[b], f"stock {b}: default is its newest device-tested release "
              f"(v{bases[b]['default']}, newest tested v{newest_tested[b]})")
    check(any(bases[b]["default"] for b in bases), "at least one base has a device-tested default")
    check([r["version"] for r in idx["releases"]] == sorted(pats, key=vk, reverse=True), "index lists the releases newest first")
    check(len(pats) == len(idx["releases"]), "no release listed twice")
    on_disk = sorted(p.name for p in (WEB / "patches").iterdir())
    listed = sorted(["index.json"] + [r["file"] for r in idx["releases"]])
    check(on_disk == listed, f"web/patches holds exactly index.json and the patches it lists (no unchecked strays: {on_disk})")
    strays = [str(p) for p in WEB.rglob("*.json") if p.parent != WEB / "patches"]
    check(not strays, f"no .json outside web/patches {strays or ''}")
    for v, p in pats.items():
        rel = db["releases"].get(v, {})
        r = next(r for r in idx["releases"] if r["version"] == v)
        check(r["base"] == p["base"] == rel.get("base") and p["stock_sha256"] == db["stock"][r["base"]],
              f"v{v}: base stock {r['base']} in release_hashes.json, index.json and the patch; the patch names that stock pair")
        same_sha = p["output_sha256"] == rel.get("bento1.bin") == r["output_sha256"]
        if rel.get("device_tested") is True:
            check(p["device_tested"] is True and r["device_tested"] is True and "test_build" not in r and same_sha
                  and p["kit"]["name"] == f"bento_enhanced-v{v}",
                  f"v{v}: device-tested in release_hashes.json, the patch and index.json; sha256 is the published one")
        else:
            check(rel.get("device_tested") is False and p["device_tested"] is False and r["device_tested"] is False
                  and r.get("test_build") is True and same_sha,
                  f"v{v}: TEST BUILD: device_tested false in release_hashes.json, the patch and index.json alike, "
                  f"test_build in index.json; sha256 is the published one {rel.get('bento1.bin', '')[:12]}")
            check(all(e["default"] != v for e in bases.values()) and p["kit"]["name"] == f"bento_enhanced-v{v}-UNTESTED",
                  f"v{v}: test build is no base's default, kit named {p['kit']['name']}")
    if any(p["base"] not in stocks for p in pats.values()):
        print("\n" + "; ".join(FAILS))
        sys.exit("a listed release's base has no stock given: give every base's stock")

    print("== (a) round trip")
    for v, p in pats.items():
        rel, b = db["releases"][v], p["base"]
        s1, s2 = stocks[b]["bento1.bin"], stocks[b]["bento2.bin"]
        out = ep.apply_patch(s1, p, s2)
        check(sha(out) == rel["bento1.bin"] == p["output_sha256"], f"v{v}: patch on stock {b} gives the published sha256 {rel['bento1.bin'][:12]}")
        for ob, ost in stocks.items():
            if ob != b:
                try:
                    wrong = sha(ep.apply_patch(ost["bento1.bin"], p, ost["bento2.bin"])) != p["output_sha256"]
                except ValueError:
                    wrong = True
                check(wrong, f"v{v}: the same patch on stock {ob} does not give the release")
        if v in kits:
            check(out == (kits[v] / "01_TEST_FIRMWARE" / "bento1.bin").read_bytes(), f"v{v}: patch output == make_kit's 01_TEST_FIRMWARE/bento1.bin")
            exp = lambda *args, st=spath[b], kv=kits[v]: subprocess.run(   # noqa: E731
                [sys.executable, str(TOOLS / "export_patch.py"), st, str(kv), *args], capture_output=True, text=True)
            lf = lambda f: f.read_bytes().replace(b"\r\n", b"\n")   # noqa: E731  (a checkout with core.autocrlf)
            test_build = rel["device_tested"] is not True
            others = [x for o in spath if o != b for x in ("--other-stock", spath[o])]
            with tempfile.TemporaryDirectory() as td:
                shutil.copy(WEB / "patches" / "index.json", Path(td) / "index.json")   # the rest of the site as it is
                r = exp("--out", td, *others, *(["--publish-untested"] if test_build else []))
                same = r.returncode == 0 and lf(Path(td) / f"v{v}.json") == lf(WEB / "patches" / f"v{v}.json")
                check(same, f"v{v}: export_patch.py{' --publish-untested' if test_build else ''} --other-stock from the make_kit "
                      f"image reproduces the committed patch byte for byte"
                      + ("" if r.returncode == 0 else f" (exit {r.returncode}: {r.stderr.strip()[-300:]})"))
                if r.returncode == 0:
                    check(lf(Path(td) / "index.json") == lf(WEB / "patches" / "index.json"),
                          f"v{v}: ... and the committed index.json byte for byte (defaults "
                          f"{[(x['base'], x['default']) for x in idx['bases']]})")
                    print("        " + "\n        ".join(l.strip() for l in r.stdout.splitlines() if "another base" in l))
            r = exp("--allow-untested")
            check(r.returncode != 0 and "outside web/" in r.stderr, f"v{v}: export --allow-untested into web/ is refused")
            for ob in spath:
                if ob != b:
                    with tempfile.TemporaryDirectory() as td:
                        r = subprocess.run([sys.executable, str(TOOLS / "export_patch.py"), spath[ob], str(kits[v]), "--out", td,
                                            "--publish-untested"], capture_output=True, text=True)
                        check(r.returncode != 0 and f"not the official stock {b}" in r.stderr and not any(Path(td).iterdir()),
                              f"v{v}: export with stock {ob} (another base) is refused, nothing written")
            if test_build:
                with tempfile.TemporaryDirectory() as td:
                    r = exp("--out", td)
                    check(r.returncode != 0 and "not device_tested" in r.stderr and not any(Path(td).iterdir()),
                          f"v{v}: export of the test build without --publish-untested is refused, nothing written")
                    r = exp("--out", td, "--publish-untested")
                    check(r.returncode != 0 and "at least one device-tested" in r.stderr and not any(Path(td).iterdir()),
                          f"v{v}: --publish-untested into a folder with no device-tested release (no default anywhere) "
                          f"is refused, nothing written")
        else:
            print(f"  skip  v{v}: no --kit for it, exporter determinism and make_kit comparison not run")

    print("== (b) zero stock bytes")
    for v, p in pats.items():
        b = p["base"]
        stock = stocks[b]
        s1, s2 = stock["bento1.bin"], stock["bento2.bin"]
        n = p["min_copy"]
        out = ep.apply_patch(s1, p, s2)
        pol = ep.check_policy(stock, p, out, {ob: st for ob, st in stocks.items() if ob != b})
        for rule, bad in pol.items():
            check(bad == [], f"v{v}: {rule}: clean" + (f" ({len(bad)} violations, e.g. {bad[:2]})" if bad else ""))
        hist, cov = ep.short_runs(s1, p)
        print(f"        v{v}: short runs 4..{n - 1} bytes also in stock (reported, allowed): {dict(sorted(hist.items()))}, {cov} bytes")
        for ob, ost in stocks.items():
            if ob == b:
                continue
            cr = [r for r in ep.cross_base_runs(ost["bento1.bin"], p) if not r[0].startswith("payload")]
            print(f"        v{v}: runs of >= {n} bytes also in stock {ob} bento1.bin (another base: chance matches, "
                  f"reported, refused from {ep.CROSS_MAX}): {len(cr)}, lengths {sorted(r[1] for r in cr)}")
            o1 = ost["bento1.bin"]
            xpos = next(x for x in range(0x40000, len(o1) - 16, 0x101) if len(set(o1[x:x + 16])) > 8
                        and o1[x:x + 8] not in s1 and o1[x + 8:x + 16] not in s1 and o1[x:x + 8] not in s2)
            i_w = next(i for i, op in enumerate(p["ops"]) if op[0] == "W" and op[2] >= 16)
            m = copy.deepcopy(p)
            pay = bytearray(base64.b64decode(m["payload_b64"]))
            at = sum(op[2] for op in m["ops"][:i_w] if op[0] == "W")
            pay[at:at + 16] = o1[xpos:xpos + 16]
            m["payload_b64"], m["payload_sha256"] = base64.b64encode(bytes(pay)).decode(), sha(bytes(pay))
            mp = ep.check_policy(stock, m, ep.apply_patch(s1, m, s2), {ob: ost})
            check(mp["no_other_base_run"] and not mp["no_stock_run"],
                  f"v{v} mutant: 16 bytes of stock {ob} bento1.bin (no 8 of them in stock {b}) in a WRITE are caught by no_other_base_run")
        right = lambda m: sha(ep.apply_patch(s1, m, s2)) == p["output_sha256"]   # noqa: E731
        # the longest COPY from bento1: the stock run the mutants put back
        i_c = max((i for i, op in enumerate(p["ops"]) if op[0] == "C"), key=lambda i: p["ops"][i][3])
        _, dst, src, ln = p["ops"][i_c]
        run = s1[src:src + ln]
        check(ln >= 64, f"v{v}: the longest COPY ({ln} bytes) is long enough for every mutant")
        m = with_write(p, i_c, run)
        check(right(m) and ep.check_zero_stock(stock, m), f"v{v} mutant: a COPY of {ln} bytes forced to WRITE (same image) is caught")
        m = with_write(p, i_c, run, split=True)
        check(right(m) and ep.check_zero_stock(stock, m), f"v{v} mutant: the same run split over two adjacent WRITEs is caught")
        q = ln // 8 * 8                                              # an even number of 4-byte pieces
        order = [j ^ 1 for j in range(q // 4)]                      # 4-byte pieces, each pair swapped
        new = [["W", dst + 4 * j, 4] for j in order] + ([["C", dst + q, src + q, ln - q]] if ln > q else [])
        m = with_ops(p, i_c, new, b"".join(run[4 * j:4 * j + 4] for j in order))
        check(right(m) and ep.check_zero_stock(stock, m), f"v{v} mutant: the run as 4-byte WRITEs out of order (same image) is caught")
        new = [["W", 0x100 + 0x20000 * j, 4] for j in range(4)]    # scattered: only the payload holds it whole
        m = with_ops(p, i_c, [p["ops"][i_c]] + new, run[:16])
        check(ep.check_zero_stock(stock, m), f"v{v} mutant: 16 stock bytes as four WRITEs at distant offsets are caught (payload stream)")

        def sparse(x, gap_kind, ln=128):
            """Stock bytes x..x+ln written back in place (an unpatched region: same image) as 7-byte WRITEs, every
            8th byte by a 1-byte FILL or COPY: the payload holds the region minus every 8th byte."""
            new = []
            for j in range(0, ln, 8):
                new.append(["W", x + j, 7])
                new.append(["F", x + j + 7, 1, s1[x + j + 7]] if gap_kind == "F" else ["C", x + j + 7, x + j + 7, 1])
            m = copy.deepcopy(p)
            pay = base64.b64decode(m["payload_b64"]) + b"".join(s1[x + j:x + j + 7] for j in range(0, ln, 8))
            m["ops"] += new
            m["payload_b64"], m["payload_sha256"] = base64.b64encode(pay).decode(), sha(pay)
            return m
        # Stock code where the sparse version has no 8-byte stock run, so rule 1 alone misses it (in a repetitive
        # table the dropped bytes are redundant and rule 1 fires too), in a region the release leaves unchanged.
        x_sp = next((x for x in range(0x20000, 0x80000, 0x2000) if out[x:x + 128] == s1[x:x + 128]
                     and not ep.check_zero_stock(stock, sparse(x, "C"))), None)
        check(x_sp is not None, f"v{v}: an unpatched stock region whose sparse copy rule 1 misses exists (for the next mutants)")
        if x_sp is not None:
            for gap_kind in ("F", "C"):
                m = sparse(x_sp, gap_kind)
                pol = ep.check_policy(stock, m)
                caught = pol["structure"] if gap_kind == "F" else pol["no_near_copy"]
                check(right(m) and not pol["no_stock_run"] and caught,
                      f"v{v} mutant: sparse copy of stock 0x{x_sp:x} (128 bytes), 7-byte WRITEs between 1-byte "
                      f"{'FILLs' if gap_kind == 'F' else 'COPYs'} (same image, no 8-byte run) is caught by "
                      f"{'structure' if gap_kind == 'F' else 'no_near_copy'}")
        m = copy.deepcopy(p)
        m["ops"].append(["C", dst, src, 4])                          # a second op over the same bytes
        check(right(m) and ep.check_structure(m), f"v{v} mutant: an op overwriting an earlier one is caught")
        i_s = next(i for i, op in enumerate(p["ops"]) if op[0] == "C" and op[3] < n)
        _, dst, src, ln = p["ops"][i_s]
        m = with_write(p, i_s, s1[src:src + ln])
        check(right(m) and ep.check_relocated(s1, m, stock2=s2), f"v{v} mutant: a relocated {ln}-byte stock instruction forced to WRITE is caught")
        i_d = next((i for i, op in enumerate(p["ops"]) if op[0] == "D"), None)
        if i_d is not None:
            _, dst, src, ln = p["ops"][i_d]
            m = with_write(p, i_d, s2[src:src + ln])
            check(right(m) and any(x[1] == "bento2.bin" for x in ep.check_zero_stock(stock, m)),
                  f"v{v} mutant: a {ln}-byte bento2.bin run forced to WRITE is caught")
        else:
            print(f"        v{v}: no bento2 COPY (D) op, bento2 mutant not run")

    node, conv = find_node()
    if not node:
        print("== (c) web/patcher.js under node\n  skip  no node (install Node.js, or: python -m pip install nodejs-bin); patcher.js not run")
    for b in (sorted(bases, key=lambda x: x != idx["recommended_base"]) if node else []):
        print(f"== (c) web/patcher.js under node: stock {b} ({bases[b]['status']})")
        mine = {v: p for v, p in pats.items() if p["base"] == b}
        if not mine:
            print(f"  skip  no release of stock {b}")
            continue
        run_node_base(b, mine, pats, idx, db, bases, stocks, kits, newest_tested, node, conv)
    if not node:
        print("== (d) refusals (python reference only: no node)")
    for v, p in pats.items():
        st = stocks[p["base"]]
        bb = bytearray(st["bento1.bin"])
        bb[0x1000] ^= 1
        check(sha(ep.apply_patch(bytes(bb), p, st["bento2.bin"])) != p["output_sha256"],
              f"v{v}: python apply on stock with one bit flipped does not give the release sha256")

    print("== (e) deploy guard (pages.yml)")
    gs = guard_script()
    any_s1 = next(iter(stocks.values()))["bento1.bin"]
    rec = idx["recommended_base"]
    deployable = bool(next(b for b in idx["bases"] if b["base"] == rec)["default"])
    gidx, recommend = idx, None
    if not deployable:
        # This tree: a test build of the recommended base, waiting for its hardware test. The guard must refuse it
        # as a whole; the other cases run on a copy that recommends a base with a tested default.
        alt = next((b["base"] for b in idx["bases"] if b["default"]), None)
        check(alt is not None, "a base other than the recommended one has a tested default to run the guard cases on")
        recommend = alt
        gidx = copy.deepcopy(idx)
        gidx["recommended_base"] = alt

    def tree(td, broken, rec_to):
        t = Path(td)
        shutil.copytree(WEB, t / "web")
        (t / "tools").mkdir()
        shutil.copy(TOOLS / "release_hashes.json", t / "tools")
        if rec_to:
            for f in (t / "web/patches/index.json", t / "tools/release_hashes.json"):
                o = json.loads(f.read_text(encoding="utf-8")); o["recommended_base"] = rec_to
                f.write_text(json.dumps(o), encoding="utf-8")
        if broken:
            broken(t)
        r = subprocess.run([sys.executable, "-"], input=gs, cwd=t, capture_output=True, text=True)
        return r, ((r.stdout + r.stderr).strip().splitlines() or [""])[-1][:200]

    if not deployable:
        with tempfile.TemporaryDirectory() as td:
            r, last = tree(td, None, None)
            check(r.returncode != 0 and "not deployable" in last,
                  f"guard refuses this tree as not deployable: stock {rec} (recommended) has no tested default ({last})")
    for name, broken in guard_cases(gidx, any_s1).items():
        if recommend and name == "this tree":
            name = f"this tree, recommending stock {recommend} instead"
        with tempfile.TemporaryDirectory() as td:
            r, last = tree(td, broken, recommend)
            check((r.returncode == 0) if broken is None else (r.returncode != 0),
                  f"guard {'passes' if broken is None else 'refuses'}: {name} ({last})")

    print(f"\n{len(FAILS)} failed" + (": " + "; ".join(FAILS) if FAILS else ", all passed"))
    sys.exit(1 if FAILS else 0)


def run_node_base(b, mine, pats, idx, db, bases, stocks, kits, newest_tested, node, conv):
    """(c) and (d) for one base: patcher.js under node with that base's stock and its releases."""
    vk = ep.vkey
    s1, s2 = stocks[b]["bento1.bin"], stocks[b]["bento2.bin"]
    ob = next(o for o in stocks if o != b)
    ver = subprocess.run(node + ["--version"], capture_output=True, text=True).stdout.strip()
    print(f"        node {ver}: {' '.join(node)}")
    ref = bases[b]["default"] or sorted(mine, key=vk, reverse=True)[0]
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        (td / "s1.bin").write_bytes(s1)
        (td / "s2.bin").write_bytes(s2)
        (td / "o1.bin").write_bytes(stocks[ob]["bento1.bin"])
        with zipfile.ZipFile(td / "stock.zip", "w", zipfile.ZIP_DEFLATED) as z:   # like the 1010music download
            z.writestr(f"Bento {b}/bento1.bin", s1)
            z.writestr(f"Bento {b}/bento2.bin", s2)
            z.writestr(f"Bento {b}/readme.txt", "x")
        pay = bytearray(base64.b64decode(pats[ref]["payload_b64"]))
        pay[len(pay) // 2] ^= 0xFF                  # a changed payload byte with a matching payload hash
        t = dict(pats[ref], payload_b64=base64.b64encode(bytes(pay)).decode(), payload_sha256=sha(bytes(pay)))
        (td / "tampered.json").write_text(json.dumps(t), encoding="utf-8")
        (td / "out").mkdir()
        modded = {}
        for v, p in pats.items():                    # every release's image, both lines (python reference)
            (td / f"mod-{v}.bin").write_bytes(ep.apply_patch(stocks[p["base"]]["bento1.bin"], p, stocks[p["base"]]["bento2.bin"]))
            modded[v] = conv(td / f"mod-{v}.bin")
        good = (td / "stock.zip").read_bytes()
        cmt = b"PK\x05\x06 is in this comment"
        (td / "comment.zip").write_bytes(good[:-2] + len(cmt).to_bytes(2, "little") + cmt)
        (td / "trunc.zip").write_bytes(good[:len(good) // 2] + good[-22:])
        with zipfile.ZipFile(td / "stored.zip", "w", zipfile.ZIP_STORED) as z:
            z.writestr("x/BENTO1.BIN", s1)
            z.writestr("__MACOSX/x/._bento1.bin", b"\0" * 100)
        cfg = {"stock1": conv(td / "s1.bin"), "stock2": conv(td / "s2.bin"), "stockZip": conv(td / "stock.zip"),
               "index": conv(WEB / "patches" / "index.json"), "out": conv(td / "out"), "flipAt": 0x1000,
               "tampered": conv(td / "tampered.json"), "base": b, "baseStatus": bases[b]["status"], "ref": ref,
               "otherBase": ob, "otherStock1": {ob: conv(td / "o1.bin")}, "otherStockSha": db["stock"][ob],
               "moddedImages": modded,
               "edgeZips": {k: conv(td / f"{k}.zip") for k in ("comment", "trunc", "stored")},
               "patches": {v: conv(WEB / "patches" / f"v{v}.json") for v in mine}}
        (td / "cfg.json").write_text(json.dumps(cfg), encoding="utf-8")
        (td / "runner.js").write_text(RUNNER, encoding="utf-8")
        r = subprocess.run(node + [conv(td / "runner.js"), conv(WEB / "patcher.js"), conv(td / "cfg.json")],
                           capture_output=True, text=True)
        check(r.returncode == 0, "patcher.js ran" + ("" if r.returncode == 0 else f": {r.stderr.strip()[-800:]}"))
        if r.returncode != 0:
            return
        res = json.loads((td / "out" / "result.json").read_text(encoding="utf-8"))
        check(res["zipInput"] == {"bento1": True, "bento2": True}, "the 1010music-style zip (deflated, in a folder) gives the stock pair")
        idn = res["identify"]
        check(idn["b1"] == "bento1.bin" and idn["b1base"] == b and idn["b2"] == "bento2.bin" and idn["b2base"] is None,
              f"files recognised by sha256, not name: bento1.bin is stock {idn['b1base']}, bento2.bin fits any base ({idn['b2note']})")
        check(idn["other"] == {"role": "bento1.bin", "base": ob, "want": ob}, f"stock {ob}'s bento1.bin is recognised as stock {ob} ({idn['other']})")
        for v, note in idn["modded"].items():
            want = f"use your stock {pats[v]['base']} file"
            check("already modded" in note and want in note and "not stock" not in note,
                  f"an already-modded BE{v} image is named once, with what to use instead ({note})")
        on = idn["otherNote"]
        check(idx["recommended_base"] + " (recommended)" in on and all(x in on for x in bases),
              f"an unknown file's refusal names the supported bases, recommended first ({on})")
        ze = res["zipEdge"]
        check(ze["comment"].get("ok") == ["bento1.bin", "bento2.bin"], f"a zip whose comment holds PK\\5\\6 still opens ({ze['comment']})")
        check("damaged" in ze["trunc"].get("error", ""), f"a truncated zip says it is damaged ({ze['trunc']})")
        check(ze["stored"].get("b1") is True and ze["stored"]["ok"] == ["bento1.bin"],
              f"a stored zip with an upper-case BENTO1.BIN and a __MACOSX ._ file gives the right file ({ze['stored']})")
        spl = res["split"]
        want_tb = [r["version"] for r in idx["releases"] if r["base"] == b and r["device_tested"] is False]
        want_t = [r["version"] for r in idx["releases"] if r["base"] == b and r["device_tested"] is True]
        check(spl["default"] == bases[b]["default"] == newest_tested[b] and spl["testBuilds"] == want_tb
              and spl["tested"] == want_t and spl["status"] == bases[b]["status"],
              f"patcher.js splitReleases(stock {b}): default v{spl['default']}, tested {spl['tested']}, test builds {spl['testBuilds']}")
        check(spl["noBase"] == idx["recommended_base"], f"before a bento1.bin the list is the recommended base's ({spl['noBase']})")
        if "forgedDefault" in spl:
            check(spl["forgedDefault"] == newest_tested[b],
                  f"an index naming a test build as stock {b}'s default: the page still selects v{spl['forgedDefault']}")
        if "noTestBuildFlag" in spl:
            check(spl["noTestBuildFlag"] is False, "an index entry with device_tested false but no test_build is not offered at all")
        for v, m in res["match"].items():
            check(m == {"same": True, "flipped": False, "otherSha": False, "moved": False, "otherStock": False},
                  f"v{v}: the page accepts its patch only against its own index entry (device_tested, sha256, base, stock pair) ({m})")
        for k_, e in res["cross"].items():
            check(e is not None and "not the official stock" in e, f"v{k_}: refused ({e})")
        for v, p in mine.items():
            img = (td / "out" / f"bento1-{v}.bin").read_bytes()
            rv = res["versions"][v]
            tbuild = p["device_tested"] is False
            check(sha(img) == db["releases"][v]["bento1.bin"] == rv["imageSha"],
                  f"v{v}: patcher.js image has the published sha256 {db['releases'][v]['bento1.bin'][:12]}"
                  + (" (test build, built with the opt-in)" if tbuild else ""))
            if tbuild:
                check(rv["testBuild"] is True and rv["noOptIn"] is not None and "not marked tested" in rv["noOptIn"],
                      f"v{v}: test build refused without the opt-in ({rv['noOptIn']})")
                check("UNTESTED" in rv["zipName"], f"v{v}: zip name says UNTESTED ({rv['zipName']})")
                check(rv.get("forcedName") == f"bento_enhanced-v{v}-UNTESTED-kit.zip",
                      f"v{v}: a test-build patch whose kit name lacks -UNTESTED still gets it ({rv.get('forcedName')})")
            else:
                check(rv["noOptIn"] is None and rv.get("optInSame") is True,
                      f"v{v}: tested release builds without an opt-in, and the opt-in changes nothing")
            if v in kits:
                check(img == (kits[v] / "01_TEST_FIRMWARE" / "bento1.bin").read_bytes(), f"v{v}: patcher.js image == make_kit's, byte for byte")
            zp = td / "out" / rv["zipName"]
            with zipfile.ZipFile(zp) as z:
                check(z.testzip() is None, f"v{v}: {zp.name} opens, every CRC32 right")
                root = p["kit"]["name"] + "/"
                names = sorted(z.namelist())
                want = sorted(root + f for f in ("01_TEST_FIRMWARE/bento1.bin", "01_TEST_FIRMWARE/bento2.bin",
                              "03_RESTORE_STOCK/bento1.bin", "03_RESTORE_STOCK/bento2.bin", "DEVICE_CHECKLIST.txt",
                              "README.txt", "SHA256SUMS.txt"))
                check(names == want, f"v{v}: zip layout {root}{{01_TEST_FIRMWARE,03_RESTORE_STOCK,...}}")
                rd = lambda f: z.read(root + f)   # noqa: E731
                check(rd("01_TEST_FIRMWARE/bento1.bin") == img and rd("01_TEST_FIRMWARE/bento2.bin") == s2
                      and rd("03_RESTORE_STOCK/bento1.bin") == s1 and rd("03_RESTORE_STOCK/bento2.bin") == s2,
                      f"v{v}: zip firmware files: patched + stock bento2, stock {b} pair to restore")
                cl = rd("DEVICE_CHECKLIST.txt").decode()
                check(cl.endswith(p["kit"]["checklist"]) and cl.startswith("This is the author's device checklist"),
                      f"v{v}: DEVICE_CHECKLIST.txt is the patch's checklist under a preface for kit users")
                pre = cl[:len(cl) - len(p["kit"]["checklist"])]
                check(("NOT been run on hardware" in pre and "passed on hardware" not in pre) if tbuild
                      else ("passed on hardware" in pre and "NOT" not in pre),
                      f"v{v}: the checklist preface says it {'has NOT been run' if tbuild else 'passed'} on hardware")
                lines = rd("SHA256SUMS.txt").decode().splitlines()
                ok = all(sha(rd(l.split("  ./", 1)[1])) == l.split("  ", 1)[0] for l in lines)
                check(ok and len(lines) == len(want) - 1 and lines == sorted(lines, key=lambda l: l.split("  ", 1)[1].encode()),
                      f"v{v}: SHA256SUMS.txt covers every other file, right hashes, make_kit's order")
                readme = rd("README.txt").decode()
                check(all(s in readme for s in ("01_TEST_FIRMWARE", "ROOT of the SD card", "Long-press power", "REC",
                                                "03_RESTORE_STOCK", "not supported on stock firmware", "Keep it private",
                                                "Not affiliated with 1010music", "bootloader", "NO WARRANTY",
                                                "Don't switch the Bento off", f"stock {b}")) and "always works" not in readme,
                      f"v{v}: README has the install steps, the way back and the disclaimers")
                if bases[b]["status"] == "legacy":
                    check("PREVIOUS LINE" in readme and f"stock {idx['recommended_base']}" in readme and "PROJECTS\n" not in readme,
                          f"v{v}: README of the legacy line says it is the previous line and where the standard build is")
                else:
                    check("PROJECTS\n" in readme and "newer format" in readme and "PREVIOUS LINE" not in readme
                          and "v4.47" in readme, f"v{v}: README of the current line has the projects note and the way back to v4.47")
                if tbuild:
                    check(readme.startswith("*****") and "TEST BUILD: NOT YET TESTED ON HARDWARE" in readme[:300]
                          and "the one the author tested" not in readme and "hold power past the bootloader" in readme,
                          f"v{v}: README opens with the TEST BUILD / not yet tested warning, never claims tested")
                else:
                    check(readme.startswith(root[:-1] + ": flashing kit") and "TEST BUILD" not in readme
                          and "NOT" not in readme and "the one the author tested on hardware" in readme,
                          f"v{v}: README of a tested release has no test-build warning")
                if v in kits:
                    kd = kits[v]
                    same = all(rd(f) == (kd / f).read_bytes() for f in ("01_TEST_FIRMWARE/bento1.bin", "01_TEST_FIRMWARE/bento2.bin",
                                                                      "03_RESTORE_STOCK/bento1.bin", "03_RESTORE_STOCK/bento2.bin"))
                    check(same, f"v{v}: zip's four firmware files == make_kit kit's, byte for byte")
                    klines = {l.split("  ", 1)[1]: l for l in (kd / "SHA256SUMS.txt").read_text().splitlines()}
                    fwl = [l for l in lines if ".bin" in l]
                    check(fwl == [klines[l.split("  ", 1)[1]] for l in fwl], f"v{v}: SHA256SUMS.txt firmware lines == make_kit's")
                    kcp = kd / "DEVICE_CHECKLIST.txt"
                    kc = kcp.read_bytes().replace(b"\r\n", b"\n").decode() if kcp.is_file() else None
                    print(f"        v{v}: DEVICE_CHECKLIST.txt " + ("== make_kit's, under the preface" if kc and cl.endswith(kc) else
                          "differs from this make_kit kit's (the patch carries docs/checklist at export time; the kit, the one at image_commit)"))

        print(f"== (d) refusals (stock {b}, v{ref})")
        refs = res["refusals"]
        check(idn.get("flipped") is None, "bento1.bin with one bit flipped is not recognised as stock")
        for name, words in (("bento1_flipped", "not the official stock"), ("bento2_flipped", "not the official stock"),
                            ("swapped", "not the official stock"), ("payload_damaged", "damaged"),
                            ("payload_byte_changed", "not the published"), ("op_out_of_bounds", "bad FILL op"),
                            ("untested", "not marked tested"), ("untested_optin_not_true", "not marked tested"),
                            ("device_tested_missing_optin", "not marked tested"),
                            ("device_tested_null_optin", "not marked tested")):
            check(refs[name] is not None and words in refs[name], f"refused: {name} ({refs[name]})")


if __name__ == "__main__":
    main()
