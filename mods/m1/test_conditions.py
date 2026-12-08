# SPDX-License-Identifier: GPL-3.0-or-later
"""Emulated checks for the trigger-condition port (bento-community-lab T2) on stock 1.6.1.

    python test_conditions.py <stock 1.6.1 bento1.bin> <m1 build dir>

M7: decision table for all 35 A:B values, pass counting (increment, restart,
owner/row change), native values untouched; the patched gate and loop hook on
the real image behave like stock except for the condition decision.
M4: label table (100 native + 35 A:B), list-count patch, and the editor value
conversions round-trip probability <-> list index <-> condition.
"""
import json, struct, sys, unittest
from pathlib import Path
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS
from unicorn.arm_const import *
sys.path.insert(0, str(Path(__file__).resolve().parent))
from bases import from_build
S = from_build(sys.argv[2], Path(sys.argv[1]).read_bytes())   # the base table this build was made from
D2 = S.D2_SLICE                                                # our shared slice (per base)

BASE = 0x08040000
SENT = 0x08000100
STACK = 0x2407F000  # addr-ok: harness
CFG = D2 + 0x1E0
MAGIC = 0x31474144
COUNTERS = D2 + 0x660
SEQ = 0x24030000  # addr-ok: harness
REGS = [UC_ARM_REG_R0 + i for i in range(13)] + [UC_ARM_REG_SP, UC_ARM_REG_LR]

STOCK = Path(sys.argv[1]).read_bytes()
OUT = Path(sys.argv[2])
IMG = (OUT / "bento1.bin").read_bytes()
SYM7 = {k: int(v, 16) for k, v in json.loads((OUT / "manifest.json").read_text())["m7_symbols"].items()}
# S3: the M4 probability editor clamps (group cond_ui) are S4 on 1.6.8 and not in that image
COND_UI = "cond_ui" not in json.loads((OUT / "manifest.json").read_text()).get("omitted", [])
S4 = "S4 on this base: the M4 probability editor clamps (cond_ui) are not in this image"
LABELS = [f"{a}:{b}" for b in range(2, 9) for a in range(1, b + 1)]          # stored 100..134
STORED = [170, 171, 172, 173] + [v for k in range(35) for v in (100 + k, 135 + k)]  # list order
SHOWN = ["1ST", "!1ST", "PRE", "!PRE"] + [l for x in LABELS for l in (x, "!" + x)]

def step_make(cond=0, hits=0, div=3, ramp=0, locks=0):
    """v2 per-step word (diag_shared.h)."""
    f = 0 if div == 3 else div + 1
    r = 0 if ramp == 0 else int(ramp / 5) + 21
    if not cond and not hits and not f and not r and not locks:
        return 0
    return (0xB6 << 24) | ((cond & 0x7F) << 17) | ((hits & 0xF) << 13) | ((f & 0xF) << 9) | (r << 3) | (locks & 7)

def fields(w):
    """(condition, hits, division, ramp) from a v1 or v2 word."""
    tag = w >> 24
    if tag not in (0xB5, 0xB6):
        return (0, 0, 3, 0)
    f = (w >> 9) & 0xF
    if tag == 0xB5:
        r = w & 0xFF; ramp = r - 256 if r > 127 else r
    else:
        r = (w >> 3) & 0x3F; ramp = (r - 21) * 5 if 1 <= r <= 41 else 0
    return ((w >> 17) & 0x7F, (w >> 13) & 0xF, f - 1 if 1 <= f <= 11 else 3, ramp)

def locks(w):
    return w & 7 if w >> 24 == 0xB6 else 0

def emu(img, cfg_gen=1):
    u = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    u.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M7)
    u.mem_map(0x08000000, 0x200000)
    u.mem_write(BASE, img)
    u.mem_write(SENT, b"\xfe\xe7")
    for a, n in ((0x24000000, 0x80000), (0x30000000, 0x48000), (0xE0000000, 0x100000)):
        u.mem_map(a, n)
    if cfg_gen:
        u.mem_write(CFG, struct.pack("<8I", MAGIC, 0, 0, cfg_gen, 0, 0, 0, 0))
    seq(u)
    return u

def w32(u, a, v): u.mem_write(a, struct.pack("<I", v & 0xFFFFFFFF))
def r32(u, a): return struct.unpack("<I", u.mem_read(a, 4))[0]

def seq(u, owner=7, row=2, restart=False):
    w32(u, SEQ + 12, owner); w32(u, SEQ + 0x86C0, row); w32(u, SEQ + 0x14, 0x80000000 if restart else 5)

def call(u, fn, *args):
    for i, v in enumerate(args):
        u.reg_write(UC_ARM_REG_R0 + i, v)
    u.reg_write(UC_ARM_REG_SP, STACK)
    u.reg_write(UC_ARM_REG_LR, SENT | 1)
    u.emu_start(fn | 1, SENT, count=200000)
    return u.reg_read(UC_ARM_REG_R0)

class Decide(unittest.TestCase):
    def test_all_35_conditions_over_8_passes(self):
        for idx, label in enumerate(LABELS):
            a, b = map(int, label.split(":"))
            u = emu(IMG)
            plays = []
            for p in range(2 * b):
                call(u, SYM7["cond_loop"], SEQ)              # first boundary: loop 0, then loop++
                plays.append(call(u, SYM7["cond_decide"], SEQ, 100 + idx, 0))
            with self.subTest(label=label):
                self.assertEqual(plays, [1 if p % b == a - 1 else 0 for p in range(2 * b)])

    def test_native_values_are_left_to_stock(self):
        u = emu(IMG)
        for v in (0, 1, 50, 99, 174, 200, 255):
            self.assertEqual(call(u, SYM7["cond_decide"], SEQ, v, 0), 2, v)

    def test_restart_and_clip_change_reset_the_count(self):
        u = emu(IMG)
        for _ in range(3):
            call(u, SYM7["cond_loop"], SEQ)                  # loop 0, 1, 2
        self.assertEqual(call(u, SYM7["cond_decide"], SEQ, 100 + LABELS.index("3:3", 0)), 1)
        seq(u, restart=True); call(u, SYM7["cond_loop"], SEQ); seq(u)   # launch/restart: loop 0
        self.assertEqual(call(u, SYM7["cond_decide"], SEQ, 100 + LABELS.index("1:2", 0)), 1)
        call(u, SYM7["cond_loop"], SEQ)                      # loop 1
        seq(u, row=3)                                        # another clip on the same sequence
        self.assertEqual(call(u, SYM7["cond_decide"], SEQ, 100 + LABELS.index("1:2", 0)), 1, "count restarts")

    def test_owner_change_resets_the_count(self):
        """P2 review (C3): the owner word (+0x0C, the player's ldr r3, [r5, #0xc]; build.py witness) restarts the count."""
        u = emu(IMG)
        for _ in range(2):
            call(u, SYM7["cond_loop"], SEQ)                  # loop 0, 1
        self.assertEqual(call(u, SYM7["cond_decide"], SEQ, 100 + LABELS.index("2:2"), 0), 1, "pass 2")
        w32(u, SEQ + 16, 99)                                 # another word moves: the count stays
        self.assertEqual(call(u, SYM7["cond_decide"], SEQ, 100 + LABELS.index("2:2"), 0), 1)
        seq(u, owner=8)                                      # the owner changes: pass 1 again
        self.assertEqual(call(u, SYM7["cond_decide"], SEQ, 100 + LABELS.index("1:2"), 0), 1, "count restarts")

    def test_count_zero_is_a_running_pass(self):
        """P2 review (C8): stock reaches the second boundary call with the step count (+0x14) at 0 when the clip is one
        step long (1.7.1 0x0806269A: ldr r2, [r5, #0x14]; adds r3, r2, #1; cmp r3, [sp, #0x1c]; bge), and only a negative
        count is a restart (the player stores -1)."""
        u = emu(IMG)
        w32(u, SEQ + 0x14, 0)
        call(u, SYM7["cond_loop"], SEQ); call(u, SYM7["cond_loop"], SEQ)
        self.assertEqual(call(u, SYM7["cond_decide"], SEQ, 100 + LABELS.index("2:2"), 0), 1, "the second boundary is pass 2")
        self.assertEqual(call(u, SYM7["cond_decide"], SEQ, 100 + LABELS.index("1:2"), 0), 0)

    # P2 review (C12): 16 counter slots. 1.6.x: a 17th sequence finds no slot and its conditions play as Always.
    # 1.7.1 (BE_COND_RECLAIM, typed here): track objects are heap-allocated (TRACK_CTOR after a 0x8798 B new), so the 17th
    # takes the least recently used slot and counts from pass 1.
    COND_RECLAIM = {"stock_161": False, "stock_168": False, "stock_171": True}

    def test_a_full_counter_table(self):
        u = emu(IMG)
        seqs = [SEQ + 0x100 * k for k in range(1, 18)]          # fields +0x0C/+0x14/+0x86C0 never collide
        for q in seqs:
            w32(u, q + 12, 7); w32(u, q + 0x86C0, 2); w32(u, q + 0x14, 5)
        for q in seqs[:16]:
            call(u, SYM7["cond_loop"], q)
        for q in seqs[1:16]:
            call(u, SYM7["cond_loop"], q)                    # seqs[0] is now the least recently used
        call(u, SYM7["cond_loop"], seqs[16]); call(u, SYM7["cond_loop"], seqs[16])        # its pass 2
        got = call(u, SYM7["cond_decide"], seqs[16], 100 + LABELS.index("1:2"), 0)
        slots = [r32(u, COUNTERS + 32 * i) for i in range(16)]
        if self.COND_RECLAIM[S.module]:
            self.assertEqual(got, 0, "the 17th sequence counts its own passes (pass 2 of 1:2: skip)")
            self.assertEqual(slots[0], seqs[16], "it took the least recently used slot")
            self.assertEqual(slots[1:], seqs[1:16], "the live ones keep theirs")
            self.assertEqual(r32(u, COUNTERS + 32 + 12), 1, "seqs[1] kept its count (loop 1)")
        else:
            self.assertEqual(got, 1, "no slot: a condition plays as Always")
            self.assertEqual(slots, seqs[:16])

    def test_counters_reinitialise_per_boot_generation(self):
        u = emu(IMG, cfg_gen=1)
        u.mem_write(COUNTERS, b"\xab" * 0x200)              # RAM garbage from a previous boot
        call(u, SYM7["cond_loop"], SEQ)
        self.assertEqual(r32(u, COUNTERS), SEQ, "slot 0 claimed after the table was cleared")
        if S.has("RAMCHK_D2A"):                              # 1.6.1: M4 rebooted, same RAM, generation 2
            w32(u, CFG + 12, 2)
        else:                                                # BE4.47: a reboot zeroes our RAM (the clean-start stub)
            u.mem_write(S.RAMCHK_AXI, bytes(S.D2_SLICE_END - S.RAMCHK_AXI))
            w32(u, CFG, 0x31474144); w32(u, CFG + 12, 1)     # the new boot's config line: generation 1 again
        call(u, SYM7["cond_loop"], SEQ + 0x1000)
        self.assertEqual(r32(u, COUNTERS), SEQ + 0x1000, "table cleared again for the new generation")

class Hooks(unittest.TestCase):
    def gate(self, img, value, loops):
        u = emu(img)
        for _ in range(loops):
            if img is IMG:
                call(u, SYM7["cond_loop"], SEQ)
        sp = STACK - 0x200
        frame = bytearray(0x40); frame[0x29] = value
        u.mem_write(sp, bytes(frame))
        for i, r in enumerate(REGS[:13]):
            u.reg_write(r, 0x01010101 * (i + 1))
        u.reg_write(UC_ARM_REG_R8, SEQ); u.reg_write(UC_ARM_REG_SP, sp); u.reg_write(UC_ARM_REG_LR, 0x08060001)  # addr-ok: harness
        u.emu_start(S.COND_GATE_SITE | 1, S.COND_GATE_SITE + 4, count=200000)
        return u

    def test_native_probability_path_is_stock(self):
        a, b = self.gate(STOCK, 50, 0), self.gate(IMG, 50, 0)
        self.assertEqual([a.reg_read(r) for r in REGS], [b.reg_read(r) for r in REGS])
        self.assertEqual(b.reg_read(UC_ARM_REG_R3), 50)

    def test_condition_play_and_skip(self):
        val = 100 + LABELS.index("1:2")
        u = self.gate(IMG, val, 1)                           # loop 0 -> play
        self.assertEqual(u.reg_read(UC_ARM_REG_PC), S.COND_GATE_SITE + 4)
        self.assertEqual(u.reg_read(UC_ARM_REG_R3), 0, "play = native 'always' (0)")
        self.assertEqual(u.reg_read(UC_ARM_REG_R8), SEQ)
        # loop 1 -> skip: execution goes to stock's skip path instead of resuming.
        u = emu(IMG)
        call(u, SYM7["cond_loop"], SEQ); call(u, SYM7["cond_loop"], SEQ)
        sp = STACK - 0x200
        frame = bytearray(0x40); frame[0x29] = val
        u.mem_write(sp, bytes(frame))
        u.reg_write(UC_ARM_REG_R8, SEQ); u.reg_write(UC_ARM_REG_SP, sp)
        u.emu_start(S.COND_GATE_SITE | 1, S.COND_SKIP, count=200000)
        self.assertEqual(u.reg_read(UC_ARM_REG_PC), S.COND_SKIP)
        self.assertEqual(u.reg_read(UC_ARM_REG_SP), sp, "stack balanced on the skip path")

    def test_gate_reads_the_step_word_at_sp_0x3c(self):
        """P2 review (G3): the gate trampoline's word argument is the record's +0x14 word, at the site's sp + 0x3C (the
        record is fetched to sp + 0x28; build.py witness). A condition there gates the step, then stock rolls."""
        word = step_make(cond=1 + LABELS.index("1:2"))
        for loops, want in ((1, "native"), (2, "skip")):
            with self.subTest(loops=loops):
                u = emu(IMG)
                for _ in range(loops):
                    call(u, SYM7["cond_loop"], SEQ)
                sp = STACK - 0x200
                frame = bytearray(0x80); frame[0x29] = 50
                frame[0x3C:0x40] = struct.pack("<I", word)
                frame[0x38:0x3C] = frame[0x40:0x44] = struct.pack("<I", step_make(cond=1 + LABELS.index("2:2")))  # neighbours
                u.mem_write(sp, bytes(frame))
                u.reg_write(UC_ARM_REG_R8, SEQ); u.reg_write(UC_ARM_REG_SP, sp)
                u.emu_start(S.COND_GATE_SITE | 1, S.COND_GATE_SITE + 4 if want == "native" else S.COND_SKIP, count=200000)
                self.assertEqual(u.reg_read(UC_ARM_REG_PC), S.COND_GATE_SITE + 4 if want == "native" else S.COND_SKIP)
                self.assertEqual(u.reg_read(UC_ARM_REG_SP), sp)
                if want == "native":
                    self.assertEqual(u.reg_read(UC_ARM_REG_R3), 50, "passing condition: stock rolls the 50 %")

    def test_loop_hook_is_stock_plus_count(self):
        res = []
        for img in (STOCK, IMG):
            u = emu(img)
            for i, r in enumerate(REGS[:13]):
                u.reg_write(r, 0x02020202 * (i + 1))
            u.reg_write(UC_ARM_REG_R0, SEQ); u.reg_write(UC_ARM_REG_SP, STACK); u.reg_write(UC_ARM_REG_LR, 0x08061001)  # addr-ok: harness
            u.emu_start(S.COND_LOOP_SITE | 1, S.COND_LOOP_SITE + 4, count=200000)
            sp = u.reg_read(UC_ARM_REG_SP)
            res.append(([u.reg_read(r) for r in REGS], bytes(u.mem_read(sp, STACK - sp)), u))
        self.assertEqual(res[0][0], res[1][0])
        self.assertEqual(res[0][1], res[1][1], "pushed frame identical to stock")
        self.assertEqual(r32(res[1][2], COUNTERS), SEQ, "pass counted")

    # P2: on 1.6.8 / 1.7.1 (BE_PLAY_COUNT_WRAP, typed here) the loop trampoline passes the caller's lr: the count-on mode's
    # 256-step wrap through COND_LOOP_CALL_1 (flag +0x30 set, count >= 0) is not a pass; any other boundary is.
    PLAY_COUNT_WRAP = {"stock_161": False, "stock_168": True, "stock_171": True}

    def test_count_on_wrap_is_not_a_pass(self):
        if not self.PLAY_COUNT_WRAP[S.module]:
            self.skipTest("1.6.1 has no count-on wrap")
        for lr, flag, count, counted in ((S.COND_LOOP_CALL_1 + 4, 1, 5, False), (S.COND_LOOP_CALL_1 + 4, 1, 0, False),
                                         (S.COND_LOOP_CALL_1 + 4, 1, -1, True), (0x08061000, 1, 0, True),  # addr-ok: harness
                                         (S.COND_LOOP_CALL_1 + 4, 0, 5, True), (0x08061000, 1, 5, True)):  # addr-ok: harness
            with self.subTest(lr=hex(lr), flag=flag, count=count):
                u = emu(IMG)
                u.mem_write(SEQ + 0x30, bytes([flag])); w32(u, SEQ + 0x14, count)
                u.reg_write(UC_ARM_REG_R0, SEQ); u.reg_write(UC_ARM_REG_SP, STACK); u.reg_write(UC_ARM_REG_LR, lr | 1)
                u.emu_start(S.COND_LOOP_SITE | 1, S.COND_LOOP_SITE + 4, count=200000)
                self.assertEqual(r32(u, COUNTERS), SEQ if counted else 0)


@unittest.skipUnless(COND_UI, S4)
class M4UI(unittest.TestCase):
    """Since v3.3 conditions have their own encoder: the probability list is stock's."""
    def test_probability_list_is_stock(self):
        for a, what in ((S.T2_LIST_SITE_1, "list"), (S.T2_LIST_SITE_2, "list"), (S.T2_SET_DRUM_SITE, "set_drum")):
            self.assertEqual(IMG[a - BASE:a + 4 - BASE], STOCK[a - BASE:a + 4 - BASE], f"{what} stock at {a:#x}")

    def helper(self, site, regs, stop):
        u = emu(IMG)
        for r, v in regs.items():
            u.reg_write(r, v)
        u.reg_write(UC_ARM_REG_SP, STACK)
        u.emu_start(site | 1, stop, count=1000)
        return u

    def test_drum_view_shows_percentages_and_clamps_legacy_values(self):
        store = 0x24070000  # addr-ok: harness
        def show(v):
            u = self.helper(S.PROB_SHOW_DRUM_SITE, {UC_ARM_REG_R3: v, UC_ARM_REG_R1: store}, S.PROB_SHOW_DRUM_SITE + 4)
            return r32(u, store)
        for v in range(1, 100):
            self.assertEqual(show(v), v - 1)
        for v in (100, 134, 173, 200):
            self.assertEqual(show(v), 99, "legacy condition byte shows as Always")

    def test_piano_view_shows_percentages_and_clamps_legacy_values(self):
        """P2 review (U1): the piano-roll show site (index stored through r6), as the drum view's."""
        store = 0x24070000  # addr-ok: harness
        def show(v):
            u = self.helper(S.PROB_SHOW_PIANO_SITE, {UC_ARM_REG_R3: v, UC_ARM_REG_R6: store, UC_ARM_REG_R5: store + 8},
                            S.PROB_SHOW_PIANO_SITE + 4)
            self.assertEqual((u.reg_read(UC_ARM_REG_R6), r32(u, store + 8)), (store, 0), "only [r6] is written")
            return r32(u, store)
        for v in range(1, 100):
            self.assertEqual(show(v), v - 1)
        for v in (100, 134, 173, 200):
            self.assertEqual(show(v), 99, "legacy condition byte shows as Always")


class StockBehaviour(unittest.TestCase):
    """P2 review: expected_values.BEHAVIOUR (NOTE_OFF_TIMING, LOOP_CALLS_COUNT_MODE_320) is read only by test_s3_m7, which
    does not run on 1.7.1 yet. Derive both from this base's stock code and hold the table to it."""
    @classmethod
    def setUpClass(cls):
        import build, expected_values
        cls.b, cls.B = build, expected_values.BEHAVIOUR[S.module]

    def test_note_off_timing(self):
        pre = [t for _, t in self.b._ins_before(self.b._thumb(), STOCK, S.NM_OFF_SITE_1, 0x20)]
        if "bic.w r2, r2, r2, asr #31" in pre and "subs r2, r2, r0" in pre:
            got = "offset"                                   # off - block start, clamped at 0
        elif "subs r2, r2, r1" in pre:
            got = "mirrored"                                 # (block start + block) - off
        else:
            self.fail(f"the pending note-off pass before {S.NM_OFF_SITE_1:#x} has neither shape: {pre}")
        self.assertEqual(self.B["NOTE_OFF_TIMING"], got)

    def test_loop_calls_in_count_mode(self):
        calls = self.b.thumb_branch_callers(STOCK, S.COND_LOOP_SITE)
        md = self.b._thumb()
        player = next(a for a in range(calls[0][0] & ~1, calls[0][0] - 0x400, -2)
                      if STOCK[a - BASE:a - BASE + 4] == bytes.fromhex("2de9f04f"))
        pl = [t for _, t in self.b._ins(md, STOCK, player, 0x700)]
        wrap = any(t == "cmp r3, #0xff" and pl[i + 1].startswith("ble.w") and pl[i + 5].startswith("bl ")
                   and pl[i + 6] == f"b #{S.COND_LOOP_CALL_1 - 8:#x}" for i, t in enumerate(pl[:-6]))
        self.assertEqual(self.B["LOOP_CALLS_COUNT_MODE_320"], 2 if wrap else 1, "restart (+ the 256-step wrap)")
        self.assertEqual(wrap, Hooks.PLAY_COUNT_WRAP[S.module])


class Extended(unittest.TestCase):
    def run_passes(self, value, passes, b=4):
        u = emu(IMG); out = []
        for _ in range(passes):
            call(u, SYM7["cond_loop"], SEQ)
            out.append(call(u, SYM7["cond_decide"], SEQ, value, 0))
        return u, out

    def test_not_conditions_are_the_inverse(self):
        for k, label in enumerate(LABELS):
            a, b = map(int, label.split(":"))
            _, plain = self.run_passes(100 + k, 2 * b)
            _, inv = self.run_passes(135 + k, 2 * b)
            with self.subTest(label=label):
                self.assertEqual(inv, [1 - x for x in plain])

    def test_first_and_not_first(self):
        self.assertEqual(self.run_passes(170, 4)[1], [1, 0, 0, 0])
        self.assertEqual(self.run_passes(171, 4)[1], [0, 1, 1, 1])

    def test_first_again_after_restart(self):
        u, _ = self.run_passes(170, 3)
        seq(u, restart=True); call(u, SYM7["cond_loop"], SEQ); seq(u)
        self.assertEqual(call(u, SYM7["cond_decide"], SEQ, 170, 0), 1)

    def test_pre_follows_the_last_condition_and_is_not_updated_by_itself(self):
        u = emu(IMG); call(u, SYM7["cond_loop"], SEQ)
        self.assertEqual(call(u, SYM7["cond_decide"], SEQ, 172, 0), 0, "PRE false before any condition")
        self.assertEqual(call(u, SYM7["cond_decide"], SEQ, 173, 0), 1)
        self.assertEqual(call(u, SYM7["cond_decide"], SEQ, 100, 0), 1)          # 1:2 on pass 1 -> played
        self.assertEqual(call(u, SYM7["cond_decide"], SEQ, 172, 0), 1)
        self.assertEqual(call(u, SYM7["cond_decide"], SEQ, 173, 0), 0)
        self.assertEqual(call(u, SYM7["cond_decide"], SEQ, 172, 0), 1, "PRE/!PRE did not change the state")
        self.assertEqual(call(u, SYM7["cond_decide"], SEQ, 135, 0), 0)          # !1:2 on pass 1 -> skipped
        self.assertEqual(call(u, SYM7["cond_decide"], SEQ, 172, 0), 0)
        self.assertEqual(call(u, SYM7["cond_decide"], SEQ, 2, 0), 2, "native % untouched")
        self.assertEqual(call(u, SYM7["cond_decide"], SEQ, 174, 0), 2, "unknown values left to stock")

    def test_pre_resets_with_the_clip(self):
        u = emu(IMG); call(u, SYM7["cond_loop"], SEQ)
        call(u, SYM7["cond_decide"], SEQ, 100, 0)
        seq(u, row=5)
        self.assertEqual(call(u, SYM7["cond_decide"], SEQ, 172, 0), 0)

    # piano roll: 1-based list values (1..99 %, 100 Always); legacy values clamp to Always
    def piano_reference(self, stored):
        u = emu(IMG); sp = STACK - 0x300
        u.mem_write(sp, bytes(0x100)); u.mem_write(sp + 0x25, bytes([stored]))
        u.reg_write(UC_ARM_REG_SP, sp); u.emu_start(S.PROB_PIANO_REF_SITE | 1, S.PROB_PIANO_REF_BACK, count=1000)
        return u.reg_read(UC_ARM_REG_R3)

    def piano_edit(self, stored, delta):
        u = emu(IMG); sp = STACK - 0x300
        u.mem_write(sp, bytes(0x100)); u.mem_write(sp + 0x19, bytes([stored]))
        u.mem_write(sp + 0x84, struct.pack("<i", delta))
        u.reg_write(UC_ARM_REG_SP, sp); u.emu_start(S.PROB_PIANO_EDIT_SITE | 1, S.PROB_PIANO_EDIT_BACK, count=1000)
        return bytes(u.mem_read(sp + 0x31, 1))[0]

    @unittest.skipUnless(COND_UI, S4)
    def test_piano_probability_only(self):
        self.assertEqual(self.piano_reference(0), 100)
        self.assertEqual(self.piano_reference(50), 50)
        self.assertEqual(self.piano_reference(150), 100, "legacy condition -> Always")
        self.assertEqual(self.piano_edit(50, +1), 51)
        self.assertEqual(self.piano_edit(99, +1), 0, "99% -> Always")
        self.assertEqual(self.piano_edit(0, +1), 0, "Always is the top")
        self.assertEqual(self.piano_edit(0, -1), 99)
        self.assertEqual(self.piano_edit(1, -3), 1)
        self.assertEqual(self.piano_edit(150, -1), 99, "legacy value edits from Always")

class Word(unittest.TestCase):
    """v3.3: the condition lives in the note's +20 word; probability then rolls natively."""
    def word(self, cond_value):
        return step_make(cond=cond_value - 99)

    def test_word_condition_gates_then_native_probability(self):
        k = LABELS.index("1:2")
        u = emu(IMG)
        call(u, SYM7["cond_loop"], SEQ)                                      # pass 1
        self.assertEqual(call(u, SYM7["cond_decide"], SEQ, 50, self.word(100 + k)), 2, "pass -> stock rolls 50%")
        call(u, SYM7["cond_loop"], SEQ)                                      # pass 2
        self.assertEqual(call(u, SYM7["cond_decide"], SEQ, 50, self.word(100 + k)), 0, "fail -> skip")

    def test_every_condition_through_the_word_matches_the_byte(self):
        for v in range(100, 174):
            for passes in range(1, 9):
                a, b = emu(IMG), emu(IMG)
                ra = rb = None
                for _ in range(passes):
                    call(a, SYM7["cond_loop"], SEQ); call(b, SYM7["cond_loop"], SEQ)
                    ra = call(a, SYM7["cond_decide"], SEQ, v, 0)
                    rb = call(b, SYM7["cond_decide"], SEQ, 0, self.word(v))
                with self.subTest(value=v, passes=passes):
                    self.assertEqual(rb, 2 if ra else 0)

    def test_plain_or_foreign_words_are_ignored(self):
        u = emu(IMG)
        for w in (0, 0x51000005, 0x80001234, step_make(hits=3)):
            self.assertEqual(call(u, SYM7["cond_decide"], SEQ, 50, w), 2, hex(w))

if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0], "-v"])
