# SPDX-License-Identifier: GPL-3.0-or-later
"""Emulated checks for the retrigger scheduler (settings from the per-step word).

    python test_retrig.py <stock 1.6.1 bento1.bin> <build dir>

Runs the real patched sites: the accept stub around stock's bl note_route at
0x08060B9A (with a caller frame laid out as stock's timed-note processor has
it) and the entry trampoline of the timed-note processor at 0x08060820.
Stock's note_route (0x0805F8E0) is replaced by a recorder; the tick -> sample
conversion (0x080A2200) by offset = tick - clock[0] (1 tick = 1 sample).
"""
import json, re, struct, sys, unittest
from pathlib import Path
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE
from unicorn.arm_const import *
sys.path.insert(0, str(Path(__file__).resolve().parent))
from bases import from_build
S = from_build(sys.argv[2], Path(sys.argv[1]).read_bytes())   # the base table this build was made from
D2 = S.D2_SLICE                                                # our shared slice (per base)

BASE = 0x08040000
SENT = 0x08000100
CFG, REGION, MAGIC = D2 + 0x1E0, S.REGION, 0x31474144
CLOCK = 0x24071000  # addr-ok: harness
ROUTER = 0x24060000  # addr-ok: harness
CALLER_SP = 0x2407E000                       # caller stack pointer at the bl site (addr-ok: harness)
NOTE_ROUTE, TO_OFFSET = S.NOTE_ROUTE, S.TICK_TO_OFFSET
ACCEPT, AFTER_ACCEPT, EMIT, AFTER_EMIT = S.RETRIG_ACCEPT_SITE, S.RETRIG_ACCEPT_SITE + 4, S.RETRIG_EMIT_SITE, S.RETRIG_EMIT_SITE + 4

OUT = Path(sys.argv[2])
IMG = (OUT / "bento1.bin").read_bytes()
STOCK = Path(sys.argv[1]).read_bytes()

SYM7 = {k: int(v, 16) for k, v in json.loads((OUT / "manifest.json").read_text())["m7_symbols"].items()}
POISON = 0xDEAD0BAD                          # caller stack words the emit trampoline must not read as the router
WORD = (0xB5 << 24) | (3 << 13) | ((4 + 1) << 9) | ((-60) & 0xFF)   # 3 hits, 1/16T, -60 %

def w32(u, a, v): u.mem_write(a, struct.pack("<I", v & 0xFFFFFFFF))
def r32(u, a): return struct.unpack("<I", u.mem_read(a, 4))[0]

class Rig:
    def __init__(self, region=True):
        u = self.u = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        u.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M7)
        u.mem_map(0x08000000, 0x200000); u.mem_write(BASE, IMG); u.mem_write(SENT, b"\xfe\xe7")
        for a, n in ((0x24000000, 0x80000), (0x30000000, 0x48000), (S.PROBE_SCRATCH, 0x10000), (S.EXT_POOL_END, 0x200000), (0xE0000000, 0x100000)):
            u.mem_map(a, n)
        w32(u, S.POOL_LEFT_RAM, 3405824); w32(u, S.POOL_CUR_RAM, S.EXT_POOL_END - 3405824)   # stock's ext pool: left, cursor
        if region:
            u.mem_write(CFG, struct.pack("<8I", MAGIC, REGION, 0x1000, 1, 0, 0, 0, 0))
        self.t1, self.t2 = 0x24064000, 0x2406D000  # addr-ok: harness
        for t in (self.t1, self.t2):
            u.mem_write(t, bytes(0x8800)); u.mem_write(t + 0x86D1, b"\x01\x01")   # MIDI out + internal on
        self.calls, self.emit_routers = [], []
        u.hook_add(UC_HOOK_CODE, self.hook)

    def hook(self, u, addr, size, _):
        r = lambda i: u.reg_read(UC_ARM_REG_R0 + i)
        if addr == NOTE_ROUTE:
            sp = u.reg_read(UC_ARM_REG_SP)
            self.calls.append(dict(track=r(0), note=r(1), vel=r(2), timing=r(3), pad=r32(u, sp) & 0xFFFF,
                                   router=r32(u, sp + 4), midi=bytes(u.mem_read(r(0) + 0x86D1, 1))[0]))
        elif addr == TO_OFFSET:
            tick = r32(u, r(1)); off = (tick - r32(u, r(0))) & 0xFFFFFFFF
            u.reg_write(UC_ARM_REG_R0, off)
        elif addr == SYM7["retrig_emit"]:                   # P2 review: the 5th argument the trampoline passes
            self.emit_routers.append(r32(u, u.reg_read(UC_ARM_REG_SP)))
            return
        else:
            return
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    def accept(self, track, pad, tick, note=36, vel=100, clock0=1000, word=None, length=0):
        u = self.u
        w32(u, CLOCK, clock0)
        u.mem_write(CALLER_SP, bytes(0x90))
        w32(u, CALLER_SP, pad); w32(u, CALLER_SP + 4, ROUTER); w32(u, CALLER_SP + 0x20, tick); w32(u, CALLER_SP + 0x24, 0)
        w32(u, CALLER_SP + 0x3C, (WORD if pad == 15 else 0) if word is None else word)
        w32(u, CALLER_SP + 0x30, length)                                    # the note record's length (+8)
        for i, v in enumerate((track, note, vel, tick - clock0)):
            u.reg_write(UC_ARM_REG_R0 + i, v)
        u.reg_write(UC_ARM_REG_R6, CLOCK); u.reg_write(UC_ARM_REG_SP, CALLER_SP)
        u.emu_start(ACCEPT | 1, AFTER_ACCEPT, count=200000)
        assert u.reg_read(UC_ARM_REG_SP) == CALLER_SP and u.reg_read(UC_ARM_REG_R6) == CLOCK

    def emit(self, track, start, length, clock0=1000):
        u = self.u
        w32(u, CLOCK, clock0); w32(u, CALLER_SP, ROUTER)
        w32(u, CALLER_SP + 4, POISON); w32(u, CALLER_SP + 8, POISON)   # P2 review: only [sp] is the router (accept leaves one at +4)
        n = len(self.emit_routers)
        for i, v in enumerate((track, CLOCK, start, length)):
            u.reg_write(UC_ARM_REG_R0 + i, v)
        u.reg_write(UC_ARM_REG_SP, CALLER_SP)
        u.emu_start(EMIT | 1, AFTER_EMIT, count=200000)
        assert u.reg_read(UC_ARM_REG_SP) == CALLER_SP - 36, "replayed push.w {r4-r11, lr}"
        assert [u.reg_read(UC_ARM_REG_R0 + i) for i in range(4)] == [track, CLOCK, start, length]
        assert self.emit_routers[n:] == [ROUTER], f"retrig_emit got router {[hex(r) for r in self.emit_routers[n:]]}"

    def hits(self): return [(c["timing"], c["vel"]) for c in self.calls[1:]]

class Retrig(unittest.TestCase):
    def test_stock_note_is_routed_unchanged(self):
        g = Rig(); g.accept(g.t1, pad=3, tick=1000)
        self.assertEqual(g.calls, [dict(track=g.t1, note=36, vel=100, timing=0, pad=3, router=ROUTER, midi=1)])

    def test_burst_lands_in_the_right_blocks_with_the_ramp(self):
        g = Rig(); g.accept(g.t1, pad=15, tick=1000)
        g.emit(g.t1, 0, 100); self.assertEqual(g.hits(), [])
        g.emit(g.t1, 100, 100); self.assertEqual(g.hits(), [(160, 80)])
        g.emit(g.t1, 200, 200); self.assertEqual(g.hits(), [(160, 80), (320, 60)])
        g.emit(g.t1, 400, 200); self.assertEqual(g.hits(), [(160, 80), (320, 60), (480, 40)])
        g.emit(g.t1, 600, 2000); self.assertEqual(len(g.hits()), 3, "burst finished")

    def test_hits_go_to_internal_sound_only(self):
        g = Rig(); g.accept(g.t1, pad=15, tick=1000); g.emit(g.t1, 0, 1000)
        self.assertEqual([c["midi"] for c in g.calls], [1, 0, 0, 0])
        self.assertEqual(bytes(g.u.mem_read(g.t1 + 0x86D1, 1))[0], 1, "MIDI flag restored")
        self.assertTrue(all(c["pad"] == 15 and c["note"] == 36 and c["router"] == ROUTER for c in g.calls))

    def test_other_pads_and_tracks_unaffected(self):
        g = Rig(); g.accept(g.t1, pad=14, tick=1000); g.emit(g.t1, 0, 2000)
        self.assertEqual(g.hits(), [])
        g.accept(g.t1, pad=15, tick=1000); g.emit(g.t2, 0, 2000)
        self.assertEqual(len(g.calls), 2, "a burst only fires from its own track's processor")

    def test_next_hit_on_the_same_pad_cuts_the_burst(self):
        g = Rig(); g.accept(g.t1, pad=15, tick=1000)
        g.emit(g.t1, 100, 100)                              # hit 1 at 160
        g.accept(g.t1, pad=15, tick=1250)                   # next step on pad 16 (new burst)
        g.emit(g.t1, 200, 1000)
        self.assertEqual([c["timing"] for c in g.calls], [0, 160, 250, 410, 570, 730],
                         "stock 0, hit 160, stock 250 (cuts), new burst 410/570/730; old 320/480 never fire")

    def test_another_pad_does_not_cut(self):
        g = Rig(); g.accept(g.t1, pad=15, tick=1000)
        g.accept(g.t1, pad=2, tick=1100)
        g.emit(g.t1, 0, 1000)
        self.assertEqual([c["timing"] for c in g.calls if c["pad"] == 15][1:], [160, 320, 480])

    def test_late_burst_is_dropped(self):
        g = Rig(); g.accept(g.t1, pad=15, tick=1000)
        g.emit(g.t1, 5000, 100)                             # far past (transport stopped)
        self.assertEqual(g.hits(), [])

    def test_slightly_late_hit_is_posted_at_block_start(self):
        g = Rig(); g.accept(g.t1, pad=15, tick=1000)
        g.emit(g.t1, 170, 100)                              # hit 1 (160) is 10 samples late
        self.assertEqual(g.hits()[0], (170, 80))

    def test_late_edge(self):
        """P2 review (R8): a hit more than LATE_SAMPLES (2400 = 50 ms at 48 kHz, I: the rate is inferred) behind the block
        start is dropped; at exactly 2400 it still plays at the block start."""
        for start, want in ((160 + 2400, [(2560, 80)]), (161 + 2400, [])):
            with self.subTest(start=start):
                g = Rig(); g.accept(g.t1, pad=15, tick=1000)
                g.emit(g.t1, start, 100)
                self.assertEqual(g.hits()[:1], want)

    def test_settings_come_from_the_word(self):
        g = Rig(); g.accept(g.t1, pad=3, tick=1000, word=(0xB5 << 24) | (2 << 13) | ((0 + 1) << 9) | 20)   # 2 x 1/8, +20 %
        g.emit(g.t1, 0, 2000)
        self.assertEqual(g.hits(), [(480, 110), (960, 120)])
        g = Rig(); g.accept(g.t1, pad=15, tick=1000, word=0x51000005)   # Lab lock word: not ours
        g.emit(g.t1, 0, 2000)
        self.assertEqual(g.hits(), [])

    def test_v2_words_and_lock_bits_dont_matter_to_playback(self):
        w = (0xB6 << 24) | (2 << 13) | ((4 + 1) << 9) | ((-20 // 5 + 21) << 3) | 5     # 2 x 1/16T, -20 %, locks
        g = Rig(); g.accept(g.t1, pad=3, tick=1000, word=w); g.emit(g.t1, 0, 2000)
        self.assertEqual(g.hits(), [(160, 90), (320, 80)])

    def test_no_region_no_bursts(self):
        g = Rig(region=False); g.accept(g.t1, pad=15, tick=1000); g.emit(g.t1, 0, 2000)
        self.assertEqual(len(g.calls), 1)

class RetrigMidi(unittest.TestCase):
    """R4: on a MIDI-out track each retrigger hit also goes to MIDI, straight to
    the queue (not through the poly cap). Original still held: Note Off + Note On
    (stock's Note Off ends the last); already released: Note On, closed by our
    own Note Off half a division (80 ticks) later. Nothing is left hanging."""
    QUEUE = ROUTER + 0x7C8
    SYM = {k: int(v, 16) for k, v in json.loads((OUT / "manifest.json").read_text())["m7_symbols"].items()}

    def midi(self, g):
        n = r32(g.u, self.QUEUE + 0x600)
        evs = [struct.unpack("<6I", g.u.mem_read(self.QUEUE + 24 * i, 24)) for i in range(n)]
        return [(e[0], e[1], e[4], e[5] & 0xFFFF) for e in evs]

    def hold(self, g, note=36):
        """The original Note On through the poly cap (its voice list)."""
        ev = 0x24070000  # addr-ok: harness
        g.u.mem_write(ev, struct.pack("<6I", 0x5B, 0, 0, 0, note, 100))
        g.u.reg_write(UC_ARM_REG_R0, self.QUEUE); g.u.reg_write(UC_ARM_REG_R1, ev); g.u.reg_write(UC_ARM_REG_R2, g.t1)
        g.u.reg_write(UC_ARM_REG_SP, 0x2407F000); g.u.reg_write(UC_ARM_REG_LR, SENT | 1)  # addr-ok: harness
        g.u.emu_start(self.SYM["h_note"] | 1, SENT, count=200000)
        w32(g.u, self.QUEUE + 0x600, 0)                            # forget the original in the log

    def test_released_original_hits_close_themselves(self):
        g = Rig(); g.accept(g.t1, pad=15, tick=1000); g.emit(g.t1, 0, 1000)
        self.assertEqual(self.midi(g), [(0x5B, 160, 36, 80), (0x5C, 240, 36, 0x64),
                                        (0x5B, 320, 36, 60), (0x5C, 400, 36, 0x64),
                                        (0x5B, 480, 36, 40), (0x5C, 560, 36, 0x64)])

    def test_held_original_rearticulates(self):
        g = Rig(); self.hold(g); g.accept(g.t1, pad=15, tick=1000); g.emit(g.t1, 0, 1000)
        self.assertEqual(self.midi(g), [(0x5C, 160, 36, 0x64), (0x5B, 160, 36, 80),
                                        (0x5C, 320, 36, 0x64), (0x5B, 320, 36, 60),
                                        (0x5C, 480, 36, 0x64), (0x5B, 480, 36, 40)])

    def test_close_waits_for_its_block(self):
        g = Rig(); g.accept(g.t1, pad=15, tick=1000)
        g.emit(g.t1, 0, 200)                                       # hit at 160; its Note Off (240) later
        self.assertEqual(self.midi(g), [(0x5B, 160, 36, 80)])
        g.emit(g.t1, 200, 100)
        self.assertEqual(self.midi(g)[-1], (0x5C, 240, 36, 0x64))

    def test_new_note_on_the_pad_closes_an_open_hit(self):
        g = Rig(); g.accept(g.t1, pad=15, tick=1000); g.emit(g.t1, 0, 200)
        g.accept(g.t1, pad=15, tick=1210, word=0)                  # plain note cuts the burst off
        self.assertEqual(self.midi(g)[-1][:1] + self.midi(g)[-1][2:], (0x5C, 36, 0x64))
        g.emit(g.t1, 200, 2000)
        self.assertEqual(len(self.midi(g)), 2, "nothing more from the old burst")

    def test_stopped_transport_closes_an_open_hit(self):
        g = Rig(); g.accept(g.t1, pad=15, tick=1000); g.emit(g.t1, 0, 200)
        g.emit(g.t1, 9000, 100)                                    # far later: late
        self.assertEqual([e[0] for e in self.midi(g)], [0x5B, 0x5C])
        g.emit(g.t1, 9100, 100)
        self.assertEqual(len(self.midi(g)), 2)

    def test_midi_off_track_sends_no_midi(self):
        g = Rig(); g.u.mem_write(g.t1 + 0x86D1, b"\x00")
        g.accept(g.t1, pad=15, tick=1000); g.emit(g.t1, 0, 1000)
        self.assertEqual(self.midi(g), [])
        self.assertEqual(len(g.hits()), 3, "internal hits unchanged")

    # P2 (1.7.1): with note0 left out, a hit of a stored note 0 goes to MIDI as stock's drum note (BE_MSENT_DRUM_MAP; stock's
    # note_route maps the step itself the same way: pad <= 7 +0x2C, <= 15 +0x1C, else 0x34). Typed per base, not read
    # from build.py: 1.6.1 (note0 left out, no map) keeps note 0; 1.6.8 builds note0 (m1_note0_sent).
    NOTE0_MAP = {"stock_171": True, "stock_161": False}

    def test_note0_hits_go_out_as_stocks_drum_note(self):
        if S.module not in self.NOTE0_MAP:
            self.skipTest("note0 is built on this base (m1_note0_sent picks the hit's note)")
        for pad, drum in ((3, 0x2C + 3), (7, 0x33), (8, 0x24), (12, 0x1C + 12), (15, 0x2B), (16, 0x34), (20, 0x34)):
            g = Rig(); g.accept(g.t1, pad=pad, tick=1000, note=0, word=WORD); g.emit(g.t1, 0, 1000)
            want = drum if self.NOTE0_MAP[S.module] else 0
            self.assertEqual({e[2] for e in self.midi(g)}, {want}, f"pad {pad}")
            self.assertEqual([c["note"] for c in g.calls], [0] * 4, "note_route still gets the stored note")


class StockFrame(unittest.TestCase):
    """P2: the hooks against stock's own code, not frames the test builds. build.py m7_engine_witness reads the frames,
    registers and offsets from the base image at every build; here it must pass on this base and refuse a base where one
    of them moved (mutants of the stock image). Then stock's own argument setup before RETRIG_ACCEPT_SITE runs into our
    stub, from a frame laid out as the processor lays it out (router [sp, #0x80], pad [sp, #0x2a], tick64 sp+0x20, step
    word sp+0x3C, track r8, note r4, velocity fp, clock r6)."""
    @classmethod
    def setUpClass(cls):
        import build
        cls.b = build
        cls.flags = build.BASE_SETTINGS[S.module]["m7_flags"]

    def witness(self, img):
        self.b.m7_engine_witness(img, {"cond_engine", "retrig"}, s=S, flags=self.flags)

    def test_witness_passes_on_this_base(self):
        self.witness(STOCK)

    def mutate(self, at, src, img=None):
        img = bytearray(STOCK if img is None else img)
        code = self.b.asm(src, at)
        img[at - BASE:at - BASE + len(code)] = code
        return bytes(img)

    def before(self, site, n):
        return self.b._ins_before(self.b._thumb(), STOCK, site, 0x40)[-n:]

    def find(self, start, n, text, last=False):
        """The address of the instruction `text` in [start, start + n) of stock (the first, or the last)."""
        hits = [a for a, t in self.b._ins(self.b._thumb(), STOCK, start, n) if t == text]
        self.assertTrue(hits, f"{text!r} not in {start:#x}..{start + n:#x}")
        return hits[-1] if last else hits[0]

    def mutants(self):
        """(what, the witness message it must fail with, image or (at, src) list, s override, clean_ranges override)"""
        md, ins = self.b._thumb(), self.b._ins
        P, gate = S.RETRIG_EMIT_SITE, S.COND_GATE_SITE
        acc = dict((t, a) for a, t in self.before(S.RETRIG_ACCEPT_SITE, 12))
        nr = dict((t, a) for a, t in ins(md, STOCK, S.NOTE_ROUTE, 0x60))
        t8 = next(t.split(",")[0][6:] for t in nr if t.startswith("add.w") and t.endswith("r0, #0x8000"))
        out = [
            ("accept passes r5 as the track", "RETRIG_ACCEPT_SITE", [(acc["mov r0, r8"], "mov r0, r5")]),
            ("accept reads the pad from [sp, #0x2c]", "RETRIG_ACCEPT_SITE", [(acc["ldrh.w r3, [sp, #0x2a]"], "ldrh.w r3, [sp, #0x2c]")]),
            ("the router moved to [sp, #0x84]", "RETRIG_ACCEPT_SITE", [(acc["ldr r3, [sp, #0x80]"], "ldr r3, [sp, #0x84]")]),
            ("the gate compares with 0x63", "COND_GATE_SITE", [(gate + 0x12, "cmp r3, #0x63")]),
            ("the gate loads another byte", "COND_GATE_SITE", [(gate, "ldrb.w r3, [sp, #0x2b]")]),
            ("the processor's track register is rewritten", "rewrites r8", [(P + 0xC, "mov r8, r5")]),
            ("the MIDI-out byte moved", "MIDI-out byte", [(nr[f"ldrb.w r3, [{t8}, #0x6d1]"], f"ldrb.w r3, [{t8}, #0x6d3]")]),
            ("the internal-sound byte moved", "skip exactly", [(nr[f"ldrb.w r3, [{t8}, #0x6d2]"], f"ldrb.w r3, [{t8}, #0x6d4]")]),
            ("the MIDI queue moved", "MIDI branch", [(nr["add.w r0, r3, #0x7c8"], "addw r0, r3, #0x7cc")]),
        ]
        loops = self.b.thumb_branch_callers(STOCK, S.COND_LOOP_SITE)
        l2 = dict((t, a) for a, t in self.before(loops[1][0], 4))
        out.append(("a loop boundary call passes r4", "does not pass r5", [(l2["mov r0, r5"], "mov r0, r4")]))
        # P2 review: one mutant per witness check that had none (W1..W26 in the review's numbering)
        body = ins(md, STOCK, P, gate + 0x20 - P)
        sizes = {x[0]: y[0] - x[0] for x, y in zip(body, body[1:])}
        out.append(("the processor's frame is 0x84", "processor entry", [(self.find(P, 12, "sub sp, #0x5c"), "sub sp, #0x60")]))
        two = next(a for k, (a, t) in enumerate(body) if k >= 12 and sizes.get(a) == 2 and not t.startswith(("b", "cb", "it")))
        out.append(("a push before the gate (the processor ends early)", "does not reach the gate", [(two, "push {r0}")]))
        out.append(("the compaction's sb save moved", "sb save / restore", [(self.find(P, gate - P, "str r2, [sp, #0x10]"), "str r2, [sp, #0x14]")]))
        restore = self.find(P, gate - P, "mov sb, r2", last=True)
        out.append(("sb restored from r3", "unexpected sb write", [(restore, "mov sb, r3")]))
        self.assertEqual([t for _, t in ins(md, STOCK, restore + 2, 4)], ["nop.w"], "the restore is followed by padding")
        out.append(("the gate block is entered by fall-through with sb clobbered", "fall-through",
                    [(restore, "nop"), (restore + 2, "ldrb.w sb, [r3, #0x48]")]))
        head = self.find(P, gate - P, "ldrb.w sb, [r3, #0x48]")
        back = next(a for a, t in body if a < gate and t == f"bne #{head:#x}")
        out.append(("the compaction loop branches to the gate block", "branches to the gate block", [(back, f"bne #{gate - 4:#x}")]))
        t64 = next((a, t) for a, t in body if a < gate and re.fullmatch(r"str r\d, \[sp, #0x24\]", t))
        out.append(("the tick64 high word moved", "tick64", [(t64[0], t64[1].replace("#0x24", "#0x28"))]))
        blk = self.b._target(ins(md, STOCK, S.COND_SKIP, 8)[1][1])
        out.append(("the next record goes to sp+0x2c", "next-record block", [(self.find(blk, 0x10, "add r1, sp, #0x28"), "add r1, sp, #0x2c")]))
        roll = self.b._target(ins(md, STOCK, gate - 4, 0x24)[7][1])
        out.append(("the roll compares another register", "the roll at", [(self.find(roll, 0x24, "cmp r0, r3"), "cmp r0, r2")]))
        out.append(("the roll fails elsewhere", "fail branch", [(self.find(roll, 0x24, f"b #{S.COND_SKIP:#x}"), f"b #{S.COND_SKIP + 4:#x}")]))
        out.append(("a third loop boundary call", "expected exactly two bl", [(S.NM_OFF_SITE_1, f"bl #{S.COND_LOOP_SITE:#x}")]))
        player = next(a for a in range(loops[0][0] & ~1, loops[0][0] - 0x400, -2) if STOCK[a - BASE:a - BASE + 4] == bytes.fromhex("2de9f04f"))
        pl = ins(md, STOCK, player, 0x700)
        out.append(("the player reads the owner from +0x10", "the player",
                    [(a, "ldr r3, [r5, #0x10]") for a, t in pl if t == "ldr r3, [r5, #0xc]"]))
        out.append(("the player's prologue changed", "no player entry", [(player, "push.w {r4, r5, r6, r7, r8, sb, sl, lr}")]))
        i = next(i for i, (_, t) in enumerate(pl) if t == "str.w r3, [sl, #0x6c0]")
        cnt = next(a for a, t in pl[i:i + 10] if t == "str r3, [r5, #0x14]")
        out.append(("the clip swap's restart count moved", "clip swap", [(cnt, "str r3, [r5, #0x18]")]))
        cs = self.b.thumb_branch_callers(STOCK, P)
        out.append(("a second caller of the processor", f"the processor {P:#x} has callers", [(S.NM_OFF_SITE_1, f"bl #{P:#x}")]))
        setup = dict((t, a) for a, t in self.before(cs[0][0], 6))
        out.append(("the router goes to [sp, #4]", "5th argument", [(setup["str r3, [sp]"], "str r3, [sp, #4]")]))
        out.append(("a second caller of note_route", "NOTE_ROUTE has callers", [(S.NM_OFF_SITE_1, f"bl #{S.NOTE_ROUTE:#x}")]))
        if "-DBE_PLAY_COUNT_WRAP" in self.flags:
            c1 = dict((t, a) for a, t in self.before(S.COND_LOOP_CALL_1, 11))
            out.append(("the count-on flag moved", "count-on flag", [(c1["ldrb.w r2, [r5, #0x30]"], "ldrb.w r2, [r5, #0x31]")]))
            out.append(("the count moved", "count-on flag", [(c1["ldr r3, [r5, #0x14]"], "ldr r3, [r5, #0x18]")]))
            wrap = self.b._target(next(t for t in c1 if t.startswith("bne.w")))
            out.append(("the wrap compares 0xfe", "count-on wrap", [(wrap, "cmp r3, #0xfe")]))
            callee = self.b._target(ins(md, STOCK, wrap, 0x14)[5][1])
            ci = ins(md, STOCK, callee, 0x40)
            st = next(a for (a, t), (b, _) in zip(ci[1:], ci[2:]) if b - a == 2 and not t.startswith(("b", "cb", "it", "push")))
            out.append(("the wrap callee writes the count", "the wrap function writes", [(st, "str r3, [r4, #0x14]")]))
            out.append(("COND_LOOP_CALL_1 is not a call", "is not a loop boundary call", [], dict(COND_LOOP_CALL_1=S.COND_LOOP_CALL_1 + 2)))
        if not S.has("RAMCHK_D2A"):
            out.append(("the counters outside the clean start", "condition counters", [], None, True))
        if "-DBE_MSENT_DRUM_MAP" in self.flags:
            k = next(a for a, t in ins(md, STOCK, S.NOTE_ROUTE, 0x60) if t == "cmp r1, #0")
            out.append(("note_route tests note 1", "note-0 test", [(k, "cmp r1, #1")]))
            mp = self.b._target(ins(md, STOCK, k, 4)[1][1])
            pad = ins(md, STOCK, mp, 2)[0][1].split()[1].rstrip(",")
            out.append(("the drum map's first bound is 8", "drum map", [(self.find(mp, 0x24, f"cmp {pad}, #7"), f"cmp {pad}, #8")]))
            out.append(("the drum map's second bound is 14", "drum map", [(self.find(mp, 0x24, f"cmp {pad}, #0xf"), f"cmp {pad}, #0xe")]))
        return [m + (None,) * (5 - len(m)) for m in out]

    def test_witness_refuses_a_moved_register_or_offset(self):
        md = self.b._thumb()
        for what, msg, edits, over, no_clean in self.mutants():
            with self.subTest(what):
                img = STOCK
                for at, src in edits:
                    img = self.mutate(at, src, img)
                    # the mutant keeps the instruction boundaries
                    self.assertEqual(self.b._ins(md, img, at, 8)[1][0], self.b._ins(md, STOCK, at, 8)[1][0], what)
                s = S
                if over:
                    s = type("Over", (), {"__getattr__": lambda _, k: over[k] if k in over else getattr(S, k)})()
                keep = self.b.clean_ranges
                if no_clean:
                    self.b.clean_ranges = lambda _s: []
                try:
                    with self.assertRaisesRegex(SystemExit, re.escape(msg), msg=what):
                        self.b.m7_engine_witness(img, {"cond_engine", "retrig"}, s=s, flags=self.flags)
                finally:
                    self.b.clean_ranges = keep

    def test_stock_caller_setup_reaches_emit_with_the_router(self):
        """P2 review (R3): stock's own setup before its one bl to the processor (router at [sp, #0x14] of SEQ_PLAYER's
        frame, stored to [sp]) runs into the emit trampoline, every other frame word poisoned: retrig_emit gets the
        router and a queued burst plays."""
        g = Rig(); g.accept(g.t1, pad=15, tick=1000)
        u = g.u
        site = self.b.thumb_branch_callers(STOCK, S.RETRIG_EMIT_SITE)[0][0]
        start = self.before(site, 6)[0][0]
        frame = 0x2407C000                                    # addr-ok: harness (SEQ_PLAYER's sp)
        u.mem_write(frame, struct.pack("<32I", *[POISON] * 32))
        w32(u, frame + 0x14, ROUTER); w32(u, frame + 0x10, CLOCK); w32(u, CLOCK, 1000)
        for r, v in ((UC_ARM_REG_R5, g.t1), (UC_ARM_REG_R9, 0), (UC_ARM_REG_R4, 1000), (UC_ARM_REG_SP, frame)):
            u.reg_write(r, v)
        u.emu_start(start | 1, S.RETRIG_EMIT_SITE + 4, count=200000)
        self.assertEqual(g.emit_routers, [ROUTER])
        self.assertEqual([u.reg_read(UC_ARM_REG_R0 + i) for i in range(4)], [g.t1, CLOCK, 0, 1000])
        self.assertEqual(g.hits(), [(160, 80), (320, 60), (480, 40)])

    def test_stock_argument_setup_reaches_route_and_burst(self):
        g = Rig()
        u, start = g.u, self.before(S.RETRIG_ACCEPT_SITE, 12)[0][0]
        frame = 0x2407D000                                    # addr-ok: harness (the processor's sp)
        u.mem_write(frame, bytes(0x90))
        w32(u, CLOCK, 1000)
        w32(u, frame + 0x80, ROUTER)                          # the processor's 5th argument
        u.mem_write(frame + 0x2A, struct.pack("<H", 15))      # the record's pad
        w32(u, frame + 0x20, 1000); w32(u, frame + 0x24, 0)   # tick64
        w32(u, frame + 0x3C, WORD)                            # the record's step word (3 hits, 1/16T, -60 %)
        for r, v in ((UC_ARM_REG_R8, g.t1), (UC_ARM_REG_R4, 36), (UC_ARM_REG_R11, 100), (UC_ARM_REG_R6, CLOCK),
                     (UC_ARM_REG_SP, frame)):
            u.reg_write(r, v)
        u.emu_start(start | 1, S.RETRIG_ACCEPT_SITE + 4, count=200000)
        self.assertEqual(u.reg_read(UC_ARM_REG_SP), frame)
        self.assertEqual(g.calls, [dict(track=g.t1, note=36, vel=100, timing=0, pad=15, router=ROUTER, midi=1)])
        g.emit(g.t1, 0, 1000)
        self.assertEqual(g.hits(), [(160, 80), (320, 60), (480, 40)])


class CurvePlayback(unittest.TestCase):
    """M2-2: a note whose word carries a curve handle (tag 0xB7) plays its recorded
    pressure as poly aftertouch (0x5F) on its External track. v3.27: per block only
    the latest due value, sent when the note's share of its port allows."""
    CURVES, POOL, TABLE, MSG_SEND, CYC = D2 + 0x1840, 0xC6180000, 0xC61C0000, S.MSG_SEND, 0xE0001004  # addr-ok: harness
    MS = 480000

    def rig(self, samples=(10, 10, 20, 30)):
        g = Rig()
        u = g.u
        for t in (g.t1, g.t2):
            u.mem_write(t + 0x86D2, b"\x00")                        # External only (internal: CurveInternal)
        w32(u, self.TABLE + 4, 0)                                   # handle 1 -> pool offset 0
        u.mem_write(self.POOL, struct.pack("<H", len(samples)) + bytes(samples))
        u.mem_write(self.CURVES, struct.pack("<8I", 0x31565243, 1, self.POOL, 8, self.TABLE, 2, 0, 0))
        g.sent = []
        def send(uc, addr, size, _):
            ev = struct.unpack("<6I", uc.mem_read(uc.reg_read(UC_ARM_REG_R1), 24))
            g.sent.append((uc.reg_read(UC_ARM_REG_R0), ev[0], ev[2], ev[4], ev[5], r32(uc, self.CYC)))
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
        u.hook_add(UC_HOOK_CODE, send, begin=self.MSG_SEND, end=self.MSG_SEND)
        w32(u, self.CYC, 1000 * self.MS)
        return g

    def start(self, g, track=None, note=60, word=(0xB7 << 24) | (1 << 3), tick=1000, length=0):
        g.accept(g.t1 if track is None else track, pad=0, tick=tick, note=note, word=word, length=length)
        w32(g.u, REGION + 48, 0x2403A118)                           # MIDI-out queue seen at a note-on (addr-ok: harness)

    def emit(self, g, track, start, length, ms):
        w32(g.u, self.CYC, ms * self.MS)
        g.emit(track, start, length)

    def values(self, g):
        return [(x[3], x[4]) for x in g.sent]

    def test_latest_due_value_per_block(self):
        g = self.rig(); self.start(g)
        self.emit(g, g.t1, 0, 40, 1010)                             # k0 10, k1 10, k2 20 due: 20 goes
        self.assertEqual(self.values(g), [(60, 20)])
        self.assertEqual(r32(g.u, REGION + 56), 1, "the unsent 10 was thinned")
        self.emit(g, g.t1, 40, 40, 1030)                            # k3 30: the last value
        self.assertEqual(self.values(g)[-1], (60, 30))
        self.assertEqual(r32(g.u, REGION + 32), 1, "curve_starts")
        n = len(g.sent); self.emit(g, g.t1, 80, 40, 1050)
        self.assertEqual(len(g.sent), n, "finished after its last sample")

    def test_a_note_waits_its_gap(self):
        g = self.rig(samples=(10, 20, 30, 40, 50, 60, 70, 80))
        self.start(g)
        self.emit(g, g.t1, 0, 16, 1010)                             # k0, k1 due -> 20
        self.emit(g, g.t1, 16, 15, 1011)                            # 1 ms later: k2 30 waits (8 ms gap)
        self.assertEqual(self.values(g), [(60, 20)])
        self.emit(g, g.t1, 31, 15, 1020)                            # 9 ms after the send: latest (k3 40)
        self.assertEqual(self.values(g)[-1], (60, 40))

    def test_other_tracks_and_plain_notes_send_nothing(self):
        g = self.rig(); self.start(g, word=0)
        self.emit(g, g.t1, 0, 100, 1010)
        self.assertEqual(g.sent, [])
        g = self.rig(); self.start(g)
        self.emit(g, g.t2, 0, 100, 1010)                            # another track's block
        self.assertEqual(g.sent, [])

    def test_midi_out_off_or_bad_handle_starts_nothing(self):
        g = self.rig(); g.u.mem_write(g.t1 + 0x86D1, bytes(1)); self.start(g)
        self.emit(g, g.t1, 0, 100, 1010)
        self.assertEqual(g.sent, [])
        g = self.rig(); self.start(g, word=(0xB7 << 24) | (5 << 3))   # handle 5 >= next
        self.emit(g, g.t1, 0, 100, 1010)
        self.assertEqual((g.sent, r32(g.u, REGION + 44)), ([], 1), "skipped")

    def test_late_player_is_dropped(self):
        g = self.rig(); self.start(g)
        self.emit(g, g.t1, 5000, 40, 1010)                          # transport jumped far ahead
        self.assertEqual((g.sent, r32(g.u, REGION + 40)), ([], 1), "late")


class CurveStepSize(unittest.TestCase):
    """v3.43: curve samples follow the sequence's step size (stock: duration = ticks
    per step x length / 960), so changing 1/8 -> 1/2 stretches the curve with its
    notes. Sequence object at track+0x86C0: word 0 = step-size index, +0x38 = steps."""
    SEQ = 0x24072000  # addr-ok: harness

    def due(self, idx, steps=1, length=0):
        pb = CurvePlayback(); g = pb.rig(samples=(10, 20, 30, 40, 50, 60, 70, 80))
        w32(g.u, g.t1 + 0x86C0, self.SEQ)
        g.u.mem_write(self.SEQ, struct.pack("<I", idx) + bytes(0x34) + bytes([steps]))
        pb.start(g, length=length)
        times = {}
        for start in range(0, 1200, 4):                        # 4-tick blocks: when does each value appear
            pb.emit(g, g.t1, start, 4, 1010 + start)
            for _, _, _, note, v, _ in g.sent[len(times):]:
                times.setdefault(v, start)
        return times

    def test_sixteenth_steps_keep_15_ticks(self):
        t = self.due(10)
        self.assertAlmostEqual(t[80] - t[10], 7 * 15, delta=4)   # 4-tick blocks

    def test_half_note_steps_stretch_8x(self):
        t = self.due(4)                                        # 1/2: 1920 ticks per step -> 120 per sample
        self.assertAlmostEqual(t[30] - t[10], 2 * 120, delta=4)

    def test_eighth_steps(self):
        t = self.due(8)                                        # 1/8: 480 -> 30 per sample
        self.assertAlmostEqual(t[40] - t[10], 3 * 30, delta=4)

    def test_raw_tick_lengths(self):
        t = self.due(8, steps=0)                               # lengths in ticks: 60 per sample
        self.assertAlmostEqual(t[20] - t[10], 60, delta=4)

    def test_lengthened_note_stretches_its_curve(self):
        """8 samples recorded over half a step (480 units); the note was then
        lengthened to a whole step (960) at 1/16: 240 ticks / 8 = 30 per sample."""
        t = self.due(10, length=960)
        self.assertAlmostEqual(t[80] - t[10], 7 * 30, delta=4)

    def test_shortened_note_squeezes_its_curve(self):
        t = self.due(10, length=240)                          # quarter step: 60 ticks / 8 = 7.5
        self.assertAlmostEqual(t[80] - t[10], 52, delta=4)

    def test_note_length_and_step_size_combine(self):
        t = self.due(4, length=960)                           # 1/2 steps, one step: 1920 / 8 = 240
        self.assertAlmostEqual(t[20] - t[10], 240, delta=4)


class CurveDestMode(unittest.TestCase):
    """M2-5: the player looks its track's MIDI port/channel up in the M4's table;
    AT Out Off (or Channel, until v3.31) starts nothing; no match = poly."""
    def table(self, g, port, ch, mode, *more):
        e = bytes([port, ch, mode, 1]) + b"".join(bytes([p, c, m, 1]) for p, c, m in more)
        g.u.mem_write(D2 + 0x1F80, struct.pack("<II", 0x31544441, 1) + e + bytes(32 - len(e)))

    def test_off_for_this_destination(self):
        pb = CurvePlayback(); g = pb.rig()
        g.u.mem_write(g.t1 + 0x31, bytes([2, 5]))               # M7: port 2, channel byte 5
        self.table(g, 2, 6, 1)                                  # M4: channel 6 (1-based), Off
        pb.start(g)
        pb.emit(g, g.t1, 0, 100, 1010)
        self.assertEqual((g.sent, r32(g.u, REGION + 44)), ([], 1), "skipped")
        self.assertEqual(r32(g.u, REGION + 60), 2 | (5 << 8) | (1 << 16) | (1 << 24), "track 1's entry")

    def test_device_v333_non_external_tracks_never_match(self):
        """v3.33 on the device: track 1 = 0/1/Off, tracks 2-4 = 0/0/Poly (M4 channel
        0 = not External); M7 byte 0. The exact pass hit track 2: Off ignored."""
        pb = CurvePlayback(); g = pb.rig()
        g.u.mem_write(g.t1 + 0x31, bytes([0, 0]))
        self.table(g, 0, 1, 1, (0, 0, 0), (0, 0, 0), (0, 0, 0))
        pb.start(g)
        pb.emit(g, g.t1, 0, 100, 1010)
        self.assertEqual(g.sent, [], "Off honoured")
        self.assertEqual(r32(g.u, REGION + 60) >> 24, 1, "matched track 1, not track 2")

    def test_other_destination_or_no_table_plays(self):
        pb = CurvePlayback(); g = pb.rig()
        g.u.mem_write(g.t1 + 0x31, bytes([2, 5]))
        self.table(g, 2, 9, 1)                                  # Off, but for another channel
        pb.start(g)
        pb.emit(g, g.t1, 0, 40, 1010)
        self.assertTrue(g.sent, "default poly")


class CurveChannelMode(unittest.TestCase):
    """M2-5b AT Out Channel: the track's curve notes become one Channel Pressure
    stream (event 0x60) on its port/channel: the highest current value of the
    sounding notes, changed values only, 0 when the last one ends."""
    def setUp(self):
        self.pb = CurvePlayback()

    def rig(self, samples):
        g = self.pb.rig(samples=samples)
        g.u.mem_write(g.t1 + 0x31, bytes([1, 3]))               # M7: port 1, channel byte 3
        CurveDestMode.table(None, g, 1, 4, 2)                     # M4: channel 4, Channel
        return g

    def chan(self, g):
        return [(x[2], x[3]) for x in g.sent if x[1] == 0x60]

    def test_single_note_goes_out_as_channel_pressure(self):
        g = self.rig((10, 10, 20, 30))
        self.pb.start(g)
        self.pb.emit(g, g.t1, 0, 40, 1010)
        self.assertEqual([x[1] for x in g.sent], [0x60], "no poly for a Channel track")
        self.assertEqual(self.chan(g), [(1, 20)])
        self.pb.emit(g, g.t1, 40, 40, 1030)
        self.assertEqual(self.chan(g)[-1], (1, 30))
        self.pb.emit(g, g.t1, 80, 40, 1050)                       # ended: release to 0
        self.assertEqual(self.chan(g)[-1], (1, 0))
        n = len(g.sent); self.pb.emit(g, g.t1, 120, 40, 1070)
        self.assertEqual(len(g.sent), n, "settled: nothing more")

    def test_chord_sends_the_highest(self):
        g = self.rig((40, 40, 40, 40, 40, 40, 40, 40))
        self.pb.start(g, note=60)
        w32(g.u, self.pb.TABLE + 8, 0x40)                       # handle 2 -> a second curve
        g.u.mem_write(self.pb.POOL + 0x40, struct.pack("<H", 8) + bytes([90] * 8))
        w32(g.u, self.pb.CURVES + 20, 3)                        # next handle
        self.pb.start(g, note=64, word=(0xB7 << 24) | (2 << 3))
        self.pb.emit(g, g.t1, 0, 40, 1010)
        self.assertEqual(self.chan(g), [(1, 90)], "one message, the louder note")
        self.assertFalse([x for x in g.sent if x[1] == 0x5F], "no poly")
        self.assertEqual(r32(g.u, REGION + 32), 2, "both notes started")

    def test_values_wait_the_gap(self):
        g = self.rig((10, 20, 30, 40, 50, 60, 70, 80))
        self.pb.start(g)
        self.pb.emit(g, g.t1, 0, 16, 1010)                        # 20
        self.pb.emit(g, g.t1, 16, 15, 1011)                       # 1 ms later: waits
        self.assertEqual(self.chan(g), [(1, 20)])
        self.pb.emit(g, g.t1, 31, 15, 1020)
        self.assertEqual(self.chan(g)[-1], (1, 40))

    def test_poly_track_unchanged(self):
        g = self.pb.rig()
        self.pb.start(g)
        self.pb.emit(g, g.t1, 0, 40, 1010)
        self.assertEqual([x[1] for x in g.sent], [0x5F])

@unittest.skipIf("inta_curve" in json.loads((OUT / "manifest.json").read_text()).get("omitted", []),
                 "inta_curve is left out of this image (-DBE_NO_INTA_CURVE: curve_start plays no internal curve)")
class CurveInternal(unittest.TestCase):
    """M2-2b: a recorded curve on an internal instrument track posts stock's live
    pressure event {0x0E, 0, key, note, value} through the engine bus (the router
    note_route got, 0x0809ECA0), as the pad router does. AT Out by track index
    (track+0x86D4) from the M4 table, applied only to non-External entries."""
    BUS_POST, KEY, IDX = S.BUS_POST, 0x0123, 2

    def rig(self, mode=None, samples=(10, 10, 20, 30), ext_entry=False):
        pb = CurvePlayback()
        g = pb.rig(samples=samples)
        u = g.u
        u.mem_write(g.t1 + 0x86D1, b"\x00\x01")                    # no MIDI out; instrument
        u.mem_write(g.t1 + 0x10, struct.pack("<H", 0))             # device: +0x10 was 0 on a granular track
        w32(u, g.t1 + 0x86DC, self.KEY)                           # its per-pad key (pad 0), as note_route reads it
        w32(u, g.t1 + 0x86D4, self.IDX)
        if mode is not None:
            e = bytes(4 * self.IDX) + bytes([0, 5 if ext_entry else 0, mode, 1])
            u.mem_write(D2 + 0x1F80, struct.pack("<II", 0x31544441, 1) + e + bytes(32 - len(e)))
        g.posts = []
        def post(uc, addr, size, _):
            ev = struct.unpack("<6I", uc.mem_read(uc.reg_read(UC_ARM_REG_R1), 24))
            g.posts.append((uc.reg_read(UC_ARM_REG_R0), ev[0], ev[2], ev[3], ev[4]))
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
        u.hook_add(UC_HOOK_CODE, post, begin=self.BUS_POST, end=self.BUS_POST)
        return pb, g

    def test_poly_posts_the_voice_pressure_event(self):
        pb, g = self.rig(0)
        pb.start(g)
        pb.emit(g, g.t1, 0, 40, 1010)
        self.assertEqual(g.posts, [(ROUTER, 0x0E, self.KEY, 60, 20)])
        self.assertEqual(g.sent, [], "no MIDI")
        pb.emit(g, g.t1, 40, 40, 1030)
        self.assertEqual(g.posts[-1][3:], (60, 30), "last value")
        n = len(g.posts); pb.emit(g, g.t1, 80, 40, 1050)
        self.assertEqual(len(g.posts), n, "finished")
        self.assertEqual(r32(g.u, REGION + 64), self.KEY | (self.IDX << 16), "int_dest: key, idx, Poly")

    def test_key_falls_back_to_the_track_word(self):
        pb, g = self.rig(0)
        w32(g.u, g.t1 + 0x86DC, 0xFFFFFF00)                       # no per-pad key
        g.u.mem_write(g.t1 + 0x10, struct.pack("<H", 0x0456))
        pb.start(g); pb.emit(g, g.t1, 0, 40, 1010)
        self.assertEqual(g.posts[0][2], 0x0456)

    def test_off_posts_nothing(self):
        pb, g = self.rig(1)
        pb.start(g); pb.emit(g, g.t1, 0, 100, 1010)
        self.assertEqual(g.posts, [])

    def test_no_table_or_external_entry_is_poly(self):
        for kw in (dict(mode=None), dict(mode=1, ext_entry=True)):
            pb, g = self.rig(**kw)
            pb.start(g); pb.emit(g, g.t1, 0, 40, 1010)
            self.assertEqual([x[3:] for x in g.posts], [(60, 20)], kw)

    def test_channel_gives_every_voice_the_highest(self):
        pb, g = self.rig(2, samples=(40,) * 8)
        pb.start(g, note=60)
        w32(g.u, pb.TABLE + 8, 0x40)
        g.u.mem_write(pb.POOL + 0x40, struct.pack("<H", 8) + bytes([90] * 8))
        w32(g.u, pb.CURVES + 20, 3)
        pb.start(g, note=64, word=(0xB7 << 24) | (2 << 3))
        pb.emit(g, g.t1, 0, 40, 1010)
        self.assertEqual(sorted(x[3:] for x in g.posts), [(60, 90), (64, 90)])

    def test_external_and_instrument_both_play(self):
        pb, g = self.rig(None)
        g.u.mem_write(g.t1 + 0x86D1, b"\x01\x01")
        pb.start(g); pb.emit(g, g.t1, 0, 40, 1010)
        self.assertEqual((len(g.sent), len(g.posts)), (1, 1), "MIDI poly AT and the instrument")


class CurveWorstCase(unittest.TestCase):
    """Jeff's worst case: 8 External tracks x 6 voices = 48 curve notes at once, all
    on one MIDI port, each curve changing on every sample (a sawtooth, 256 samples
    = 16 steps). Timing model: 15 ticks per curve sample ~ 7.8 ms at 120 BPM, so a
    32-tick block ~ 16.7 ms. Checks: no curve is cut off, the port never exceeds
    its budget (400/s + a 4-message burst), every note keeps updating, and the M7
    cost per block stays small."""
    TRACKS, VOICES, N = 8, 6, 256
    BLOCK, BLOCK_MS = 4, 2.08                                     # ~2 ms of audio per block

    def test_48_notes_on_one_port(self):
        pb = CurvePlayback()
        g = pb.rig(samples=tuple((i * 7) % 120 for i in range(self.N)))
        # S3: below our RAM on both bases (1.6.8's slice is AXI 0x2404D000..; the old stride 0x9000 from
        # 0x24010000 put tracks 6 and 7 on it, over CFG and CURVES)
        tracks = [0x24008000 + t * 0x8800 for t in range(self.TRACKS)]  # addr-ok: harness
        ours = [(S.D2_SLICE, S.D2_SLICE_END), (S.RAMCHK_AXI, S.RAMCHK_AXI_END)]
        self.assertFalse([t for t in tracks for lo, hi in ours if t < hi and lo < t + 0x8800], "harness tracks on our RAM")
        for t in tracks:
            g.u.mem_write(t, bytes(0x8800)); g.u.mem_write(t + 0x86D1, b"\x01\x00")   # External only
        for ti, t in enumerate(tracks):
            for v in range(self.VOICES):
                pb.start(g, track=t, note=40 + ti * 8 + v)
        self.assertEqual(r32(g.u, REGION + 32), 48, "all 48 started")
        steps = 0
        ins = [0]
        def count(uc, a, sz, _): ins[0] += 1
        blocks = (self.N * 15) // self.BLOCK + 3
        worst = 0
        for b in range(blocks):
            ms = 1000 + int(b * self.BLOCK_MS)
            h = g.u.hook_add(UC_HOOK_CODE, count) if b == 400 else None
            before = ins[0]
            for t in tracks:
                pb.emit(g, t, b * self.BLOCK, self.BLOCK, ms)
            if h is not None:
                g.u.hook_del(h)
                worst = ins[0] - before
        seconds = blocks * self.BLOCK_MS / 1000.0
        self.assertEqual(r32(g.u, REGION + 52), 48, "peak players: none cut off")
        self.assertEqual(r32(g.u, REGION + 40), 0, "nothing late")
        total = len(g.sent)
        self.assertLessEqual(total, int(400 * seconds) + 4 + 48, "port budget (+ one final value each)")
        per_note = {}
        for x in g.sent:
            per_note.setdefault(x[3], []).append(x[5])
        self.assertEqual(len(per_note), 48, "every note was heard")
        slowest = min(len(v) for v in per_note.values())
        self.assertGreaterEqual(slowest, int(seconds / (48 * 0.0025)) - 4, "each note keeps updating (~1/(48 x 2.5 ms))")
        spread = max(len(v) for v in per_note.values()) - slowest
        self.assertLessEqual(spread, 3, "fair: every note gets about the same number of updates")
        self.assertLess(worst, 60000, "M7 instructions for one block across 8 tracks")
        print(f"\n  worst case: {total} sends in {seconds:.2f} s ({total / seconds:.0f}/s), slowest note "
              f"{slowest} updates, {worst} M7 instructions per block (8 tracks x 48 players)")

if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0], "-v"])
