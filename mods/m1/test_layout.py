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
5. build.py's guards (flash_guard, check_append_window, check_boot_check, m7_stack_move, check_stack_moved,
   check_c_stack_bounds): the real image passes, a planted change is refused (negative controls).
6. P0 test review: the zero-literal RAM entries derived from stock's code (1.7.1), poly AT's reach, every ceiling.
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

    def test_every_ceiling_is_below_the_device_proven_end(self):
        """P0 test review: no base's ceiling passes bento-playground's image end 0x081DFE98 (same hardware revision, the
        largest image proven on the device): raising one past it needs this line changed too, with a reason."""
        for m in B.BASE_SETTINGS:
            with self.subTest(base=m):
                self.assertLessEqual(BASE + B.proven_max(m), 0x081DFE98)  # addr-ok: bento-playground's image end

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


@unittest.skipUnless(S.module == "stock_171", "the witnesses are 1.7.1's (the 1.6.x values are device-proven)")
class ZeroLiteralRam(unittest.TestCase):
    """P0 test review: RAM entries stock never holds as a literal word (fingerprint count 0: LOAD_RING, the four PANEL_*,
    AUDIO_DMA_EVENTS) cannot be told from a wrong address by the table's CHECKS, and test_diag's panel tests write and read
    them through the same table. Here each is derived from stock's code: the object a literal loads (or a factory returns)
    plus the offsets its instructions use, at the witnesses the entries' review recorded (typed here, 1.7.1; the 1.6.x
    values are proven on the device). A wrong address in the table fails here (mutants B1-B4)."""
    # stock 1.7.1 code, the review's witnesses (each measured: PAD_RECEIVER's calls, the ring factory, the audio loop)
    W171 = dict(obj_ldr=0x08091F80, recv=0x08090DA0, frame_add=0x08090DA4, copy_call=0x08090DAE,   # addr-ok: 1.7.1 witnesses
                type_add=0x08090DBE, valid_call=0x08090DE0, booted_call=0x08090DEA,                # addr-ok: 1.7.1 witnesses
                button_call=0x08090FA4, ring_new=0x08085CA0, ring_new_call=0x080AD384,             # addr-ok: 1.7.1 witnesses
                ring_store=0x080AD388, ring_read=0x08090444, ring_call=0x08090468,                 # addr-ok: 1.7.1 witnesses
                ring_add=0x08085A20, dma_ldr=0x080AD4F6, dma_loop=0x08091E40, dma_read=0x08091E68,  # addr-ok: 1.7.1 witnesses
                spill=0x08090EBA, reload=0x08090F64)                                               # addr-ok: 1.7.1 witnesses

    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
    md.detail = True

    def ins(self, a):
        return next(self.md.disasm(CH10[a - BASE:a - BASE + 4], a))

    def run_from(self, a, n=40):
        """Straight-line code from a up to its first return (bx lr / pop {.., pc})."""
        out = []
        for i in self.md.disasm(CH10[a - BASE:a - BASE + 4 * n], a):
            out.append(i)
            if i.mnemonic == "bx" or (i.mnemonic.startswith("pop") and "pc" in i.op_str):
                break
        return out

    def lit(self, a, rd="r0"):
        i = self.ins(a)
        self.assertTrue(i.mnemonic.startswith("ldr") and i.reg_name(i.operands[0].reg) == rd
                        and i.reg_name(i.operands[1].mem.base) == "pc", f"{a:#x}: {i.mnemonic} {i.op_str}")
        return struct.unpack_from("<I", CH10, ((a + 4) & ~3) + i.operands[1].mem.disp - BASE)[0]

    def bl(self, a):
        i = self.ins(a)
        self.assertEqual(i.mnemonic, "bl", f"{a:#x}")
        return i.operands[0].imm

    def untouched(self, lo, hi, reg):
        """No instruction in [lo, hi) writes reg (a straight-line scan; a return, which leaves the path, is not counted)."""
        for i in self.md.disasm(CH10[lo - BASE:hi - BASE], lo):
            if "pc" in [i.reg_name(r) for r in i.regs_access()[1]] and i.mnemonic.startswith("pop"):
                continue
            self.assertNotIn(reg, [i.reg_name(r) for r in i.regs_access()[1]], f"{i.address:#x}: {i.mnemonic} {i.op_str}")

    def via_r5(self, call):
        """'mov r0, r5; bl f' at call: f, called with the panel frame (r5)."""
        i = self.ins(call)
        self.assertEqual((i.mnemonic, i.op_str), ("mov", "r0, r5"), f"{call:#x}")
        return self.bl(call + 2)

    def load(self, f, mnem):
        """The disp of f's load `mnem rX, [r0, #disp]` (r0: its argument, not written before it)."""
        for i in self.run_from(f):
            if i.mnemonic in (mnem, mnem + ".w") and i.reg_name(i.operands[1].mem.base) == "r0":
                return i.operands[1].mem.disp
            self.assertNotIn("r0", [i.reg_name(r) for r in i.regs_access()[1]], f"{i.address:#x}: r0 written first")
        self.fail(f"no {mnem} [r0, #..] in {f:#x}")

    def test_panel_frame_entries(self):
        W = self.W171
        obj = self.lit(W["obj_ldr"])
        self.assertEqual(self.bl(W["obj_ldr"] + 2), W["recv"], "the pad receiver is called with the object")
        a = self.ins(W["frame_add"])
        self.assertEqual((a.mnemonic, a.op_str.split(",")[:2]), ("add.w", ["r5", " r0"]))
        frame = obj + a.operands[2].imm
        # r5 holds the frame up to its spill to [sp, #0xc]; the button loop reloads it from there (r5 is reused between)
        self.untouched(W["frame_add"] + 4, W["spill"], "r5")
        self.assertEqual([(self.ins(W[k]).mnemonic, self.ins(W[k]).op_str) for k in ("spill", "reload")],
                         [("str", "r5, [sp, #0xc]"), ("ldr", "r5, [sp, #0xc]")])
        self.untouched(W["reload"] + 2, W["button_call"], "r5")
        self.assertEqual(S.PANEL_BOOTED, frame + self.load(self.via_r5(W["booted_call"]), "ldrh"), "PANEL_BOOTED")
        self.assertEqual(S.PANEL_BUTTONS, frame + self.load(self.via_r5(W["button_call"]), "ldrh"), "PANEL_BUTTONS")
        self.assertEqual(S.PANEL_TYPE, frame + self.load(self.via_r5(W["valid_call"]), "ldrb"), "PANEL_TYPE")
        # the receiver's own type test reads the same byte: ldrb.w r2, [r8, #d] with r8 = obj (r4) + imm
        t, r = self.ins(W["type_add"]), self.ins(W["type_add"] + 4)
        self.assertEqual((t.mnemonic, t.op_str.split(",")[:2], r.mnemonic), ("add.w", ["r8", " r4"], "ldrb.w"))
        self.assertEqual(S.PANEL_TYPE, obj + t.operands[2].imm + r.operands[1].mem.disp, "PANEL_TYPE (receiver)")
        # PANEL_CRC: the last word of the packet the copy writes: memcpy(frame + k, packet + k, n)
        copy = self.run_from(self.via_r5(W["copy_call"]))
        n = next(i.operands[1].imm for i in copy if i.mnemonic == "movs" and i.op_str.startswith("r2, #"))
        k = {i.reg_name(i.operands[0].reg): i.operands[-1].imm for i in copy if i.mnemonic == "adds" and len(i.operands) == 2}
        self.assertEqual(k.get("r0"), k.get("r1"), "the copy keeps the packet's offsets")
        self.assertEqual(S.PANEL_CRC, frame + k["r0"] + n - 4, "PANEL_CRC")

    def test_load_ring(self):
        W = self.W171
        new = self.run_from(W["ring_new"])
        self.assertEqual((new[-2].mnemonic, new[-1].op_str), ("ldr", "{r3, pc}"), "the factory returns a literal")
        obj = self.lit(new[-2].address)
        self.assertEqual(self.bl(W["ring_new_call"]), W["ring_new"])
        glob = self.lit(W["ring_store"], "r3")     # PRODUCER_GLOBAL (a draft entry on 1.7.1: not read from the table)
        st = [i for i in self.md.disasm(CH10[W["ring_store"] - BASE:W["ring_store"] - BASE + 12], W["ring_store"])
              if i.mnemonic == "str" and i.op_str == "r0, [r3]"]
        self.assertTrue(st, "str r0, [r3] after the factory call")
        self.untouched(W["ring_new_call"] + 4, st[0].address, "r0")
        self.assertEqual(self.lit(W["ring_read"], "r8"), glob, "the render scope reads the same global")
        self.assertEqual(self.bl(W["ring_call"]), W["ring_add"])
        add = self.run_from(W["ring_add"], 4)
        self.assertEqual([(i.mnemonic, i.op_str.split(",")[0]) for i in add[:4]],
                         [("mov", "r3"), ("movw", "r0"), ("push", "{lr}"), ("adds", "r0")])
        self.assertEqual(add[3].op_str, "r0, r3, r0")
        self.assertEqual(S.LOAD_RING, obj + add[1].operands[1].imm, "LOAD_RING = the ring object + its offset")

    def test_audio_dma_events(self):
        W = self.W171
        obj = self.lit(W["dma_ldr"])
        self.assertEqual(self.bl(W["dma_ldr"] + 2), W["dma_loop"])
        self.untouched(W["dma_loop"], W["dma_read"], "r0")
        i = self.ins(W["dma_read"])
        self.assertEqual((i.mnemonic, i.reg_name(i.operands[1].mem.base)), ("ldr", "r0"))
        self.assertEqual(S.AUDIO_DMA_EVENTS, obj + i.operands[1].mem.disp, "AUDIO_DMA_EVENTS")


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


class PolyAtReach(unittest.TestCase):
    def test_poly_site_reaches_the_m7_trampolines(self):
        """P0 test review (plan D2): poly_at's site is a conditional branch (bcond_w, +-1 MB) into the M7 trampolines, so
        the slots must stay within its reach (bank 1 on 1.7.1), checked directly here rather than only through check_layout."""
        s = S.syms.get("POLY_SITE")
        if s is None or s.status == "absent" or not isinstance(s.value, int):
            self.skipTest("no POLY_SITE on this base")
        site = s.value         # 1.7.1: still a draft (P1 reviews it); the reach has ~550 KB of margin, so it serves here
        for dst in (LAYOUT["M7_TRAMP"], LAYOUT["M7_TRAMP"] + 0x3FE):
            enc = B.bcond_w("ne", site, dst)
            ins = next(md.disasm(enc, site))
            self.assertEqual((ins.mnemonic, int(ins.op_str.lstrip("#"), 16)), ("bne.w", dst), hex(dst))


@unittest.skipUnless("-DBE_ALLOC_ATOMIC" in B.BASE_SETTINGS[S.module]["m4_flags"], "the base's black box allocates unmasked")
class AllocAtomic(unittest.TestCase):
    @staticmethod
    def calls(img, lo, hi):
        """[(address, masked)] for every bl / blx to UI_BUMP_ALLOC in [lo, hi) of img (linear decode)."""
        target = S.UI_BUMP_ALLOC
        masked, calls, regs = False, [], {}      # regs: register -> value built by movw/movt or loaded from a literal
        for ins in md.disasm(bytes(img[lo - BASE:hi - BASE]), lo):
            ops = [o.strip() for o in ins.op_str.split(",")]
            if ins.mnemonic == "cpsid" and ins.op_str == "i":
                masked = True
            elif ins.mnemonic == "msr" and ins.op_str.startswith("primask"):
                masked = False
            elif ins.mnemonic in ("movw", "mov.w", "movs", "mov") and len(ops) == 2 and ops[1].startswith("#"):
                regs[ops[0]] = int(ops[1][1:], 0) & 0xFFFF
            elif ins.mnemonic == "movt" and ops[0] in regs:
                regs[ops[0]] = (regs[ops[0]] & 0xFFFF) | (int(ops[1][1:], 0) << 16)
            elif ins.mnemonic.startswith("ldr") and len(ops) == 3 and ops[1] == "[pc" and ops[2].endswith("]"):
                a = ((ins.address + 4) & ~3) + int(ops[2][1:-1], 0)
                regs[ops[0]] = struct.unpack_from("<I", DIAG, a - BASE)[0]
            elif ins.mnemonic == "bl" and int(ins.op_str.lstrip("#"), 16) == target:
                calls.append((ins.address, masked))
            elif ins.mnemonic == "blx" and (regs.get(ins.op_str, 0) & ~1) == target:
                calls.append((ins.address, masked))
        return calls

    def test_black_box_allocations_run_with_interrupts_masked(self):
        """P0 review (1.7.1): stock's bump allocator is an unlocked load/store of its cursor, and 1.7.1's plugin manager also
        allocates from it around boot. Every call our M4 code makes to it is inside cpsid i .. msr primask."""
        calls = self.calls(DIAG, LAYOUT["M4_CODE"], LAYOUT["M4_LIMIT"])
        self.assertEqual(len(calls), 2, calls)
        self.assertTrue(all(m for _, m in calls), [hex(a) for a, m in calls if not m])

    @unittest.skipIf("step" in OMITTED, "step is not in this image")
    def test_step_allocations_run_with_interrupts_masked(self):
        """P3 review (1.7.1): the step code allocates PadState, ModCfg and the curve pool from the UI task's first header
        ticks, while the plugin manager may still be allocating. Every call to UI_BUMP_ALLOC in the step code is inside
        cpsid i .. msr primask (m4_step.c bump_take). Negative control: the same image with its cpsid i turned into nops
        is reported unmasked."""
        lo, hi = LAYOUT["STEP_CODE"], LAYOUT["STEP_LIMIT"]
        calls = self.calls(DIAG, lo, hi)
        self.assertGreaterEqual(len(calls), 1, "the step code allocates (PadState, ModCfg, curves)")
        self.assertTrue(all(m for _, m in calls), [hex(a) for a, m in calls if not m])
        img = bytearray(DIAG)
        for ins in md.disasm(bytes(img[lo - BASE:hi - BASE]), lo):
            if ins.mnemonic == "cpsid" and ins.op_str == "i":
                img[ins.address - BASE:ins.address - BASE + 2] = b"\x00\xbf"   # nop
        self.assertFalse(any(m for _, m in self.calls(img, lo, hi)), "control: unmasked calls are seen as unmasked")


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
        # P0 test review: the C's own bounds (be_m7_bounds in each ELF): the real image passes, any other pair is refused
        elfs = [(n, (D.OUT / n).read_bytes()) for n in ("m7.elf", "m4.elf")]
        B.check_c_stack_bounds(DIAG, S, elfs)
        for n, e in elfs:
            a = B.elf_object(e, "be_m7_bounds")[0]
            for bad in ((S.M7_HEAP_END, M7_SP), (M7_HEAP_TOP, S.M7_STACK_TOP), (M7_HEAP_TOP, M7_SP + 0x80)):
                img = bytearray(DIAG); img[a - BASE:a - BASE + 8] = struct.pack("<II", *bad)
                with self.assertRaises(SystemExit, msg=f"{n} {bad}") as ctx:
                    B.check_c_stack_bounds(bytes(img), S, elfs)
                self.assertIn(n, str(ctx.exception))
        for a in (SP_LITS[0], HEAP_LITS[-1]):             # one literal left at stock: refused
            img = bytearray(DIAG); img[a - BASE:a - BASE + 4] = CH10[a - BASE:a - BASE + 4]
            with self.assertRaises(SystemExit):
                B.check_stack_moved(bytes(img), S)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0], "-v"])
