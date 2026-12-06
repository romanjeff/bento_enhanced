# SPDX-License-Identifier: GPL-3.0-or-later
"""P0 (1.7.1 port, docs/plan-171-port.md): where a build writes flash, on any base (static: the manifest, the image, the
table; ~1 s).

    python test_layout.py <stock bento1.bin> <build dir>

1. Writes: every write lies in [0x08040000, 0x081E0000), outside the disk-mode image [0x080E0000, 0x08100000), the image
   within the base's ceiling (typed here: 1.6.x 0x18D334, 1.7.1 bento-playground's 0x19FE98).
2. What each write replaces: past stock's end (an extension, or our code over our own 0xFF pad), stock's zero gap only
   inside our declared windows, stock's non-zero bytes only at an address the table names (a site, a literal; the MIDI
   task's jump-table slots). On a base that moves the M7 stack: exactly the twelve literals, to the moved values.
3. Branches: every 4-byte branch written over a stock site lands in our code, and an M7 site's target is executable for
   the M7 (an XN=0 region covers it, or none does and the MPU's default map is on: 1.7.1's M7 code in flash bank 2).
4. The packed layout (1.7.1): build.py's layout checks pass, the bank-1 slots and DSP window A follow each other.
5. build.py's guards (flash_guard, check_append_window, check_boot_check, m7_stack_move, check_stack_moved): the real
   image passes, a planted change is refused (negative controls).
"""
import struct, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_diag as D            # parses argv: <stock image> <build dir>
import test_slice as TS          # stock_mpu (the M7 MPU setup run in the emulator)
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB, CS_MODE_MCLASS
S, B, BASE, CH10, DIAG, MAN = D.S, D.B, D.BASE, D.CH10, D.DIAG, D.MAN
MOVED, M7_SP, M7_HEAP_TOP, SP_LITS, HEAP_LITS, LAYOUT, OMITTED = (D.MOVED, D.M7_SP, D.M7_HEAP_TOP, D.SP_LITS, D.HEAP_LITS,
                                                                   D.LAYOUT, D.OMITTED)
CEILING = {"stock_161": 0x18D334, "stock_168": 0x18D334, "stock_171": 0x19FE98}[S.module]   # typed here
FORBIDDEN_FROM, M7_IMAGE_END, AUX_END = 0x081E0000, 0x080E0000, 0x08100000  # addr-ok: M7 MPU R12; the disk-mode image
STOCK_END = BASE + S.size
SYNTH = not {"analog", "drums"} <= OMITTED
PACKED = "layout" in B.BASE_SETTINGS[S.module]
WINDOWS = list(LAYOUT["BANK1_SLOTS"]) + ([(S.M7_DSP, S.M7_DSP_LIMIT)] if SYNTH else [])   # our places in stock's M7 zero gap
WRITES = MAN["writes"]
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)


def named_addresses():
    """Every address the table names in flash (int code / data entries and the members of tuple data entries)."""
    out = set()
    for n, s in S.syms.items():
        if s.kind in ("code", "data") and S.is_reviewed(n) and s.status != "absent":
            out |= {s.value} if isinstance(s.value, int) else set(s.value) if isinstance(s.value, tuple) else set()
    return out


class Writes(unittest.TestCase):
    def test_every_write_is_in_the_main_image_and_below_the_ceiling(self):
        for w in WRITES:
            a, end = w["address"], w["address"] + w["size"]
            with self.subTest(at=hex(a), what=w["purpose"][:50]):
                self.assertTrue(BASE <= a and end <= FORBIDDEN_FROM)
                self.assertFalse(a < AUX_END and end > M7_IMAGE_END, "the disk-mode image")
                self.assertLessEqual(end, BASE + CEILING)
        self.assertLessEqual(len(DIAG), CEILING)
        self.assertEqual(len(DIAG) % 4, 0)
        self.assertEqual(B.proven_max(S.module), CEILING)

    def test_what_each_write_replaces(self):
        named = named_addresses()
        jt = set(range(S.MIDI_JT, S.MIDI_JT + 4 * 9, 4)) if "poly_at" not in OMITTED else set()
        ext = []                                          # extensions so far (our 0xFF pad)
        for w in WRITES:
            a, n, orig = w["address"], w["size"], bytes.fromhex(w["original_hex"])
            if not n:                                     # an empty block (P0 core: no trampolines)
                continue
            with self.subTest(at=hex(a), what=w["purpose"][:50]):
                if not orig:
                    self.assertEqual(a, max([STOCK_END] + [x + m for x, m in ext]), "an extension continues the image")
                    ext.append((a, n))
                elif a >= STOCK_END:
                    self.assertEqual(orig, b"\xff" * n, "past stock's end: over our own erased pad")
                    self.assertTrue(any(x <= a and a + n <= x + m for x, m in ext))
                elif not any(orig):
                    self.assertTrue(any(lo <= a and a + n <= hi for lo, hi in WINDOWS), "stock's zero gap outside our windows")
                else:
                    self.assertTrue(a in named or a in jt, "stock's bytes at an address the table does not name")

    @unittest.skipUnless(MOVED, "the base's build does not move the M7 stack")
    def test_the_stack_move_is_exactly_the_twelve_literals(self):
        old = {struct.pack("<I", S.M7_STACK_TOP).hex(): M7_SP, struct.pack("<I", S.M7_HEAP_END).hex(): M7_HEAP_TOP}
        lits = {w["address"]: w for w in WRITES if w["size"] == 4 and w["original_hex"] in old}
        self.assertEqual(sorted(lits), sorted(SP_LITS + HEAP_LITS))
        for a, w in lits.items():
            self.assertEqual(struct.unpack("<I", bytes.fromhex(w["replacement_hex"]))[0], old[w["original_hex"]], hex(a))
        for v in (S.M7_STACK_TOP, S.M7_HEAP_END):
            self.assertEqual(DIAG.count(struct.pack("<I", v)), 0, hex(v))

    def test_emulator_map_invariants(self):
        """test_diag's emulator maps PROBE_SCRATCH (64 KB) and the ext pool's end separately: they must not overlap."""
        self.assertLessEqual(S.PROBE_SCRATCH + 0x10000, S.EXT_POOL_END)
        self.assertEqual(S.REGION, S.EXT_POOL_END - 0x4000)


class Branches(unittest.TestCase):
    def test_site_branches_land_in_our_code_and_are_executable(self):
        ours = [(w["address"], w["address"] + w["size"]) for w in WRITES if w["size"] > 8]
        regions, ctrl = TS.stock_mpu(CH10)
        n = 0
        for w in WRITES:
            a, orig, new = w["address"], bytes.fromhex(w["original_hex"]), bytes.fromhex(w["replacement_hex"])
            if w["size"] != 4 or not any(orig) or a >= STOCK_END:
                continue
            ins = next(md.disasm(new, a), None)
            if ins is None or ins.size != 4 or ins.mnemonic not in ("bl", "b.w") or not ins.op_str.startswith("#"):
                continue
            t, n = int(ins.op_str[1:], 16), n + 1
            with self.subTest(site=hex(a), target=hex(t)):
                self.assertTrue(any(lo <= t < hi for lo, hi in ours), "lands in our code")
                if a < AUX_END:                           # an M7 site
                    self.assertLess(t, FORBIDDEN_FROM)
                    cover = [r for k, r in sorted(regions.items()) if r[2] & 1 and r[0] <= t < r[0] + r[1]]
                    if cover:
                        self.assertFalse(cover[-1][2] >> 28 & 1, "the highest region over it is execute-never")
                    else:
                        self.assertTrue(ctrl & 4, "no region and no default map (PRIVDEFENA): the M7 cannot run it")
                else:
                    self.assertTrue(AUX_END <= t < FORBIDDEN_FROM, "an M4 site's target in the M4 half")
        self.assertGreater(n, 0)


@unittest.skipUnless(PACKED, "the base keeps the 1.6.x layout")
class PackedLayout(unittest.TestCase):
    def test_build_layout_checks_pass(self):
        B.check_layout(S, LAYOUT)
        B.check_append_window(CH10, S)

    def test_slots_and_window_a_in_order(self):
        L = LAYOUT
        self.assertEqual((L["M7_TRAMP"], L["CTRL_STARTUP"]), (S.M7_TRAMP, S.CTRL_STARTUP))
        self.assertEqual(L["M7_TRAMP_LIMIT"], S.CTRL_STARTUP)
        self.assertEqual(L["CTRL_STARTUP_LIMIT"], S.M7_DSP, "DSP window A starts above the clean-start stub's slot")
        self.assertEqual(S.M7_DSP_LIMIT, M7_IMAGE_END)
        self.assertEqual(S.M7_CODE, S.APPEND_FROM, "the M7 C code starts the append run")
        self.assertLessEqual(L["DSP_COLD_LIMIT"], BASE + CEILING)
        self.assertFalse(any(CH10[lo - BASE:hi - BASE].strip(b"\0") for lo, hi in L["BANK1_SLOTS"] + ((S.M7_DSP, S.M7_DSP_LIMIT),)))

    def test_a_word_into_the_append_window_is_refused(self):
        for img, want in ((self.planted(D.BaseFirmwareChecks.PLANT, struct.pack("<I", S.APPEND_FROM + 0x40)), "changed"),
                          (self.planted(D.BaseFirmwareChecks.PLANT + 2, D.movt(3, S.APPEND_FROM >> 16)), "movt")):
            with self.assertRaises(SystemExit) as ctx:
                B.check_append_window(img, S)
            self.assertIn(want, str(ctx.exception))

    @staticmethod
    def planted(a, data):
        img = bytearray(CH10)
        img[a - BASE:a - BASE + len(data)] = data
        return bytes(img)


class Guards(unittest.TestCase):
    """build.py's flash guard (every write of every build) and the P0 base checks, on this base's real image."""
    @classmethod
    def setUpClass(cls):
        B.use_base(B.Tracked(S))
        B.GUARD_WINDOWS = tuple(WINDOWS[:2]) if not SYNTH else tuple(WINDOWS)   # as build() sets them

    def refused(self, addr, size, expect, want=""):
        with self.assertRaises(SystemExit) as ctx:
            B.flash_guard(addr, size, expect, "test")
        self.assertIn(want, str(ctx.exception))

    def test_flash_guard_refuses(self):
        ceiling = BASE + CEILING
        self.refused(BASE - 4, 4, None, "outside")
        self.refused(M7_IMAGE_END, 4, bytes(4), "disk-mode")
        self.refused(M7_IMAGE_END - 4, 8, bytes(8), "disk-mode")
        self.refused(0x080F9000, 4, bytes(4), "disk-mode")  # addr-ok: the disk-mode image's tail
        self.refused(ceiling - 2, 4, None, "outside")
        self.refused(FORBIDDEN_FROM, 4, None, "outside")
        self.refused(S.CTRL_STARTUP_SITE, 4, None, "names no original bytes")
        gap = next(a for a in range(M7_IMAGE_END - 4, BASE, -4) if not any(CH10[a - BASE:a - BASE + 4])
                   and not any(lo <= a < hi for lo, hi in B.GUARD_WINDOWS))
        self.refused(gap, 4, bytes(4), "zero bytes")      # a stock zero word outside our windows
        if PACKED and not SYNTH:
            self.refused(S.M7_DSP, 4, bytes(4), "zero bytes")   # window A only with a synth group built

    def test_flash_guard_allows(self):
        B.flash_guard(S.CTRL_STARTUP_SITE, 4, S.orig("CTRL_STARTUP_SITE"), "a stock site naming its bytes")
        B.flash_guard(LAYOUT["CTRL_STARTUP"], 0x40, bytes(0x40), "our bank-1 slot")
        B.flash_guard(S.APPEND_FROM, 0x100, b"\xff" * 0x100, "the append area")
        B.flash_guard(BASE + CEILING - 4 & ~3, 4, None, "the last word below the ceiling")

    @unittest.skipUnless(MOVED, "the base's build does not move the M7 stack")
    def test_boot_check_and_stack_move_refusals(self):
        B.check_boot_check(CH10, S)
        img = bytearray(CH10); img[S.BOOT_CHECK + 0x10 - BASE] ^= 1
        with self.assertRaises(SystemExit) as ctx:
            B.check_boot_check(bytes(img), S)
        self.assertIn("bytes changed", str(ctx.exception))
        done = []
        B.m7_stack_move(CH10, lambda a, new, exp, why: done.append(a))
        self.assertEqual(sorted(done), sorted(SP_LITS + HEAP_LITS), "the twelve, all of them")
        for v in (S.M7_STACK_TOP, S.M7_HEAP_END):         # a seventh copy of an old value: refused, nothing patched
            img = PackedLayout.planted(D.BaseFirmwareChecks.PLANT, struct.pack("<I", v))
            done = []
            with self.assertRaises(SystemExit) as ctx:
                B.m7_stack_move(img, lambda a, new, exp, why: done.append(a))
            self.assertIn("not exactly the table's six", str(ctx.exception))
            self.assertEqual(done, [])
        B.check_stack_moved(DIAG, S)
        for a in (SP_LITS[0], HEAP_LITS[-1]):             # one literal left at stock: refused
            img = bytearray(DIAG); img[a - BASE:a - BASE + 4] = CH10[a - BASE:a - BASE + 4]
            with self.assertRaises(SystemExit):
                B.check_stack_moved(bytes(img), S)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0], "-v"])
