# SPDX-License-Identifier: GPL-3.0-or-later
"""Emulated checks for the per-step Condition / Retrigger UI (m4_step.c).

    python test_step.py <stock 1.6.1 bento1.bin> <build dir>

Runs the real patched sites (note XML save/load wrappers with stock-shaped
stack frames, drum encoder and piano event wrappers, header wrappers). Stock's
XML attribute API, note lists, slot/title setters and header builders are
replaced by Python stubs that record what our code asks for.
"""
import json, re, struct, sys, unittest
from pathlib import Path
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE
from unicorn.arm_const import *
sys.path.insert(0, str(Path(__file__).resolve().parent))
from bases import from_build
S = from_build(sys.argv[2], Path(sys.argv[1]).read_bytes())   # the base table this build was made from
from expected_values import EXPECTED
X = EXPECTED[S.module]   # P3: the step code's stock view fields / slots / keys, from the independent record (not the table)
D2 = S.D2_SLICE                                                # our shared slice (per base)

BASE, SENT = 0x08040000, 0x08000100
OUT = Path(sys.argv[2])
IMG = (OUT / "bento1.bin").read_bytes()
STOCK = Path(sys.argv[1]).read_bytes()   # P3: StepWitness mutates the stock image
MAN = json.loads((OUT / "manifest.json").read_text())
CFG, MAGIC = D2 + 0x1E0, 0x31474144
REG = 0x30040000                       # fake registry (S.REG_KEYS x 32 B)  # addr-ok: harness
TOP = X["CLAIM_TOP"] - 1              # the top key claim() may take (1.6.x: the registry's last; 1.7.1: below stock's plugin block)
TAKEN = (TOP, TOP - 2)                 # keys the fake registry gives stock at the top
CLAIMED = [k for k in range(TOP, 0xFF, -1) if k not in TAKEN][:11]   # what claim() takes, top down
VIEW = 0x20000000                      # drum step view / piano view (big)
CONT = 0x20200000                      # fake note container (drum) / selection list (piano)
NODE = 0x20300000
STACK = 0x2407E000  # addr-ok: harness

XML_FIND, XML_GET, XML_ADD, XML_SET = S.XML_FIND, S.XML_GET_U32, S.XML_ADD, S.XML_SET_U32
NOTE_GET, NOTE_PUT, PUBLISH, GRID = S.NOTE_GET, S.NOTE_PUT, S.PUBLISH, S.GRID
STEP_MATCH, ANY_SELECTED, SNAPSHOT = S.STEP_MATCH, S.ANY_SELECTED, S.SNAPSHOT
SLOT_SET, SLOT_TITLE, BAR_TEXT = S.SLOT_SET, S.SLOT_TITLE, S.BAR_TEXT
PIANO_SELECTED, PIANO_COMMIT = S.PIANO_SELECTED, S.PIANO_COMMIT
DRUM_HEADER, DRUM_ENCODER, PIANO_HEADER, PIANO_EVENT = S.DRUM_HEADER, S.DRUM_ENCODER, S.PIANO_HEADER, S.PIANO_EVENT
STOCK_DRUM_HEADER, STOCK_PIANO_HEADER = S.DRUM_HEADER + 4, S.PIANO_HEADER + 4   # our replays continue here
# registers stock's header generator prologue pushes before lr: push.w {r4-r10,lr} (1.6.1), {r4-r9,lr} (1.6.8)
GEN_SAVED = {'2de9f047': 7, '2de9f043': 6}[S.orig('HEADER_GEN').hex()]
# S4+S5: the Mod Matrix page and the External INST rows (group mx) are left out of the 1.6.8 image (deferred);
# their classes run only on a build that has them, and the rig reads their (unreviewed there) entries only then
MX = "mx" not in MAN.get("omitted", [])
NO_MX = "this build leaves out mx (Mod Matrix page, External INST rows: deferred on this base)"
# P3 (1.7.1): the M7 Note Mod engine (nmod) is left out there, so m4_step.c hides its SEQ-page button (BE_NO_NMOD)
NMOD = "nmod" not in MAN.get("omitted", [])
NO_NMOD = "this build leaves out nmod: the Note Mod button is hidden (NoteModHidden)"

STORED = [170, 171, 172, 173] + [v for k in range(35) for v in (100 + k, 135 + k)]
DIVS = ["1/8", "1/8T", "1/8.", "1/16", "1/16T", "1/16.", "1/32", "1/32T", "1/32.", "1/64", "1/64T"]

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

def w32(u, a, v): u.mem_write(a, struct.pack("<I", v & 0xFFFFFFFF))
def r32(u, a): return struct.unpack("<I", u.mem_read(a, 4))[0]
def cstr(u, a):
    s = b""
    while True:
        c = bytes(u.mem_read(a, 1))
        if c == b"\0": return s.decode()
        s += c; a += 1

def note(step, pad=2, prob=0, word=0, vel=100, nid=1):
    return [1 | (prob << 8) | (pad << 16), step * 960, 960, nid, vel << 16, word]

class Rig:
    def __init__(self):
        u = self.u = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        u.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M7)
        u.mem_map(0x08000000, 0x200000); u.mem_write(BASE, IMG); u.mem_write(SENT, b"\xfe\xe7")
        for a, n in ((0x20000000, 0x400000), (0x24000000, 0x80000), (0x30000000, 0x48000), (0xE0000000, 0x100000)):
            u.mem_map(a, n)
        w32(u, CFG, MAGIC); w32(u, CFG + 12, 1)            # M4 boot generation 1
        w32(u, S.UI_BUMP_CUR, 0x20380000); w32(u, S.UI_BUMP_END, 0x203C0000)   # native bump allocator range
        w32(u, S.REGISTRY, REG)
        for k in TAKEN:                                    # some keys at the top are taken natively
            u.mem_write(REG + k * 32, struct.pack("<H", k))
        w32(u, VIEW + X["DRUM_V_SEQ"], 0x1234); w32(u, VIEW + X["DRUM_V_CONTAINER"], CONT); w32(u, VIEW + X["DRUM_V_PAD"], 2)
        w32(u, VIEW + X["PIANO_V_NOTE_CTX"], 0x5678)                   # piano view: sequence context
        self.notes = []; self.attrs = {}; self.log = []; self.selected_steps = set()
        self.addrs = []                                    # P3 review: (call, r0, r1) of the slot / bar / selection calls
        self.files = {}; self.fils = {}; self.opened = []
        u.hook_add(UC_HOOK_CODE, self.hook)

    def ret(self, v=0):
        self.u.reg_write(UC_ARM_REG_R0, v & 0xFFFFFFFF)
        self.u.reg_write(UC_ARM_REG_PC, self.u.reg_read(UC_ARM_REG_LR))

    def hook(self, u, a, size, _):
        r = lambda i: u.reg_read(UC_ARM_REG_R0 + i)
        if a == S.FS_OPEN:                                      # f_open(fil, path, mode): read-only files
            path = cstr(u, r(1)); self.opened.append(path)
            if path in self.files and r(2) == 0x01:
                self.fils[r(0)] = [path, 0]; self.ret(0)
            else:
                self.ret(4)                                      # FR_NO_FILE
            return
        if a == S.FS_READ:                                      # f_read(fil, buf, n, &got)
            f = self.fils[r(0)]; data = self.files[f[0]][f[1]:f[1] + r(2)]
            u.mem_write(r(1), data); w32(u, r(3), len(data)); f[1] += len(data); self.ret(0)
            return
        if a == S.FS_CLOSE:                                      # f_close
            self.fils.pop(r(0), None); self.ret(0)
            return
        if a == XML_FIND:
            name = cstr(u, r(1)); self.ret(0x20310000 + len(name) if name in self.attrs else 0); self._last = name
        elif a == XML_GET:
            w32(u, r(1), self.attrs[self._last]); self.ret(0)
        elif a == XML_ADD:
            self._last = cstr(u, r(1)); self.attrs[self._last] = None; self.ret(0x20320000)
        elif a == XML_SET:
            self.attrs[self._last] = r(1); self.ret()
        elif a == NOTE_GET:
            self.addrs.append(("get", r(0), r(1)))
            i = r(1)
            if i < len(self.notes):
                u.mem_write(r(2), struct.pack("<6I", *self.notes[i])); self.ret(1)
            else:
                self.ret(0)
        elif a == NOTE_PUT:
            self.addrs.append(("put", r(0), r(1)))
            rec = list(struct.unpack("<6I", u.mem_read(r(1), 24)))
            for n in self.notes:
                if n[3] == rec[3]: n[:] = rec
            self.log.append(("put", rec[3])); self.ret()
        elif a == S.SEQ_ROOT_LOOKUP:                                     # lab_seq_root_lookup (model, seq, &root)
            w32(u, r(2), 0x20170000); self.ret(1)
        elif a == S.SEQ_COPY:                                     # copy a sequence's notes (model, seq, dest)
            self.log.append(("copy", r(1), r(2))); self.ret(1)
        elif a in (PUBLISH, GRID, PIANO_COMMIT):
            self.log.append({PUBLISH: "publish", GRID: "grid", PIANO_COMMIT: "commit"}[a]); self.ret()
        elif a == STEP_MATCH:
            self.ret(1 if r(1) in self.selected_steps else 0)
        elif a == ANY_SELECTED:
            self.ret(1 if self.selected_steps else 0)
        elif a == SNAPSHOT:
            sel = [n for n in self.notes if n[1] // 960 in self.selected_steps]
            if sel: u.mem_write(r(1), struct.pack("<6I", *sel[0]))
            self.ret(1 if sel else 0)
        elif a == PIANO_SELECTED:
            self.addrs.append(("selected", r(0), r(1)))
            if self.notes: u.mem_write(r(3), struct.pack("<6I", *self.notes[0]))
            self.ret()
        elif a == SLOT_SET:
            self.addrs.append(("slot", r(0), r(1)))
            self.log.append(("slot", r(1), r(2))); self.ret()
        elif a == S.BAR_SET:                                     # bar set (bar, {ctx[8]; key[8]; val[8]})
            d = r(1)
            keys = list(struct.unpack("<8H", u.mem_read(d + 0x20, 16)))
            vals = list(struct.unpack("<8I", u.mem_read(d + 0x30, 32)))
            self.log.append(("bar", r(0), keys, vals)); self.ret()
        elif MX and a == S.EXT_BUILD + 4:                                     # stock External builder body
            self.log.append("stock-build")
            sp = u.reg_read(UC_ARM_REG_SP)
            u.reg_write(UC_ARM_REG_SP, sp + 36); u.reg_write(UC_ARM_REG_PC, r32(u, sp + 32))
        elif MX and a == S.EXT_EVENT + 4:                                     # rest of stock's External event handler
            self.log.append("stock-event"); self.ret(1)
        elif a == S.UI_POST:                                     # UI post (view, event): bubbles up
            self.log.append(("post", r32(u, r(1)) & 0xFFFF, r32(u, r(1) + 4))); self.ret()
        elif MX and a in (S.LIST_SCROLL, S.LIST_SELECT, S.MX_REFRESH):
            self.log.append(("list", a)); self.ret()
        elif a == S.BUTTON_EVENT:                                     # native button event (model, {code, ctx, id})
            self.log.append(("button", r32(u, r(1)), r32(u, r(1) + 8))); self.ret()
        elif MX and a == S.SLOT_RANGE:                                     # bar slot range (bar, slot, value, min, max)
            self.log.append(("range", r(1), r(2), r(3), r32(u, u.reg_read(UC_ARM_REG_SP)))); self.ret()
        elif MX and a == S.MX_ROWS_BUILD:                                     # matrix: redraw rows
            self.log.append("redraw"); self.ret()
        elif MX and a in (S.MX_BAR + 4, S.MX_BUILD + 4, S.MX_ROUTE + 4, S.MX_EDIT + 4):   # stock bodies after a replayed push.w
            n = 7 if a == S.MX_BAR + 4 else 9
            self.log.append(("stock", a))
            sp = u.reg_read(UC_ARM_REG_SP)
            u.reg_write(UC_ARM_REG_R0, 0)
            u.reg_write(UC_ARM_REG_SP, sp + 4 * n); u.reg_write(UC_ARM_REG_PC, r32(u, sp + 4 * (n - 1)))
        elif MX and a == S.MX_EVENT + 4:                                     # stock matrix events after push {r4, lr}; sub sp, #0x18
            self.log.append(("stock", a))
            sp = u.reg_read(UC_ARM_REG_SP) + 0x18
            u.reg_write(UC_ARM_REG_R0, 1)
            u.reg_write(UC_ARM_REG_SP, sp + 8); u.reg_write(UC_ARM_REG_PC, r32(u, sp + 4))
        elif a == SLOT_TITLE:
            self.addrs.append(("title", r(0), cstr(u, r(1))))
            self.log.append(("title", cstr(u, r(1)))); self.ret()
        elif a == BAR_TEXT:
            self.addrs.append(("text", r(0), r(1)))
            self.log.append(("text", r(1), cstr(u, r(2)) if r(2) else None)); self.ret()
        elif a == S.STEP_HAS_NOTE:                                     # step has a note? (view, visible idx)
            step = r32(u, VIEW + X["DRUM_V_FIRST"]) + r(1)
            self.ret(1 if any(n[1] // 960 == step and (n[0] >> 16) == r32(u, VIEW + X["DRUM_V_PAD"]) for n in self.notes) else 0)
        elif a == S.STEP_SET and r(2) and getattr(self, "real_add", False):
            # Stock's add path, faithfully from where it matters: the model made the note
            # (prob 0, vel 0), a refresh reset the new-step fields, then stock's own code
            # from 0x0815D078 copies the fields into the note (frame as at that point).
            step = r32(u, VIEW + X["DRUM_V_FIRST"]) + r(1); pad = r32(u, VIEW + X["DRUM_V_PAD"])
            new = note(step, pad=pad, vel=0, nid=100 + step); self.notes.append(new)
            w32(u, VIEW + X["DRUM_V_DEF_VEL"], 100); w32(u, VIEW + X["DRUM_V_DEF_PROB"], 0); w32(u, VIEW + X["DRUM_V_DEF_OFFSET"], 0)
            self.log.append(("set", step, r(2)))
            sp = u.reg_read(UC_ARM_REG_SP) - 24
            u.mem_write(sp, struct.pack("<6I", *(u.reg_read(x) for x in (UC_ARM_REG_R4, UC_ARM_REG_R5,
                        UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_LR))))
            sp -= 0x40
            u.mem_write(sp, struct.pack("<I", 0)); u.mem_write(sp + 0x14, struct.pack("<6I", *new))
            u.reg_write(UC_ARM_REG_SP, sp); u.reg_write(UC_ARM_REG_R4, VIEW)
            u.reg_write(UC_ARM_REG_R8, VIEW + X["DRUM_V_SEQ"]); u.reg_write(UC_ARM_REG_R3, step)
            u.reg_write(UC_ARM_REG_PC, S.STEP_DEFAULTS_READ | 1)
        elif a == S.STEP_SET:                                     # stock set step (view, idx, on)
            step = r32(u, VIEW + X["DRUM_V_FIRST"]) + r(1)
            pad = r32(u, VIEW + X["DRUM_V_PAD"])
            if r(2):
                self.notes.append(note(step, pad=pad, vel=r32(u, VIEW + X["DRUM_V_DEF_VEL"]), nid=100 + step))
            else:
                self.notes = [n for n in self.notes if not (n[1] // 960 == step and (n[0] >> 16) == pad)]
            self.log.append(("set", step, r(2))); self.ret()
        elif a == S.STEP_PRESS + 4:                                     # rest of stock's press handler
            self.log.append(("press", r(1))); self.ret()
        elif a == S.PROJECT_TOUCH:                                     # stock: refresh after an edit
            self.log.append("touch"); self.ret()
        elif a == S.GET_PROPERTY and r(1) == S.KEY_SEL_TRACK:       # selected track index
            self.ret(getattr(self, "selected", 2))
        elif a == S.GET_PROPERTY and r(1) in (X["KEY_MIDI_PORT"], X["KEY_MIDI_CH"]):   # a track's MIDI out port / channel
            port, ch = getattr(self, "dest", (1, 3))
            self.ret(port if r(1) == X["KEY_MIDI_PORT"] else ch)
        elif a == S.FIND_TRACK:                                     # find track -> handle
            self.model_calls = getattr(self, "model_calls", 0) + 1
            w32(u, r(2), 0x77); self.ret(1)
        elif a == S.RESOLVE_OBJECT:                                     # resolve handle -> instrument object
            obj, vt = 0x20140000, 0x20140100
            w32(u, obj, vt); w32(u, vt, 0x081FF101); w32(u, r(2), obj); self.ret(1)
        elif a == 0x081FF100:                                     # instrument vtable[0]: type
            self.ret(getattr(self, "track_kind", 0x0E))
        elif a == S.HEADER_GEN + 4:                                     # stock header generator body
            out = r(1)
            u.mem_write(out + S.HEADER_DESC_ACTIONS, bytes(S.HEADER_ACTIONS * S.HEADER_ACTION_SIZE))
            for slot, label, tab, aid in ((1, b"Step", 1, 0x1046), (2, b"Sequence", 1, 0x1047), (5, b"Undo", 0, 0x1032)):
                rec = out + S.HEADER_DESC_ACTIONS + slot * S.HEADER_ACTION_SIZE
                u.mem_write(rec, label); u.mem_write(rec + S.HEADER_ACTION_GROUP, bytes([tab])); u.mem_write(rec + S.HEADER_ACTION_ID, struct.pack("<H", aid))
            sp = u.reg_read(UC_ARM_REG_SP)                 # return from the replayed prologue's frame
            for i, reg in enumerate((UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                                     UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10)[:GEN_SAVED]):
                u.reg_write(reg, r32(u, sp + 4 * i))
            u.reg_write(UC_ARM_REG_R0, 0)
            u.reg_write(UC_ARM_REG_SP, sp + 4 * GEN_SAVED + 4); u.reg_write(UC_ARM_REG_PC, r32(u, sp + 4 * GEN_SAVED))
        elif a in (STOCK_DRUM_HEADER, STOCK_PIANO_HEADER):
            # stand-in for stock's header body: return from the replayed prologue's frame
            self.log.append("stock-header")
            sp = u.reg_read(UC_ARM_REG_SP)
            n = 7 if a == STOCK_DRUM_HEADER else 9
            u.reg_write(UC_ARM_REG_SP, sp + 4 * n)
            u.reg_write(UC_ARM_REG_PC, r32(u, sp + 4 * (n - 1)))
            for i, reg in enumerate((UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                                     UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11)[:n - 1]):
                u.reg_write(reg, r32(u, sp + 4 * i))

    def call(self, addr, *args, stop=SENT):
        for i, v in enumerate(args):
            self.u.reg_write(UC_ARM_REG_R0 + i, v)
        self.u.reg_write(UC_ARM_REG_SP, STACK); self.u.reg_write(UC_ARM_REG_LR, SENT | 1)
        self.u.emu_start(addr | 1, stop, count=500000)
        return self.u.reg_read(UC_ARM_REG_R0)

    def keys(self):
        return [k for k in range(S.REG_KEYS) if struct.unpack("<H", self.u.mem_read(REG + k * 32, 2))[0] == k
                and r32(self.u, REG + k * 32 + 4) and k not in TAKEN]

    def drum_header(self):
        self.call(DRUM_HEADER, VIEW)

@unittest.skipUnless(MX, NO_MX)
class ExtRows(unittest.TestCase):
    """F2a: the External INST page's bar cycles Main / LFO 1 / LFO 2 / Env 1 / Env 2
    (header button ROWS_ACTION); our rows use stock's LFO/env keys and our Loop
    list; turning one edits the selected track's ModTrack (odd seq while writing)."""
    EV, CFGB, HEAD = 0x20150000, 0xC6200000, D2 + 0x1FC0  # addr-ok: harness
    MAGIC = 0x37444F4D

    def rig(self, track=2, page=0x21):
        g = Rig()
        g.u.mem_map(S.EXT_POOL_END, 0x400000)
        g.selected = track
        g.u.mem_write(self.CFGB, struct.pack("<3I", self.MAGIC, 1, 2) + bytes(8 * 232 + 8 * 12 + 8))
        g.u.mem_write(self.HEAD, struct.pack("<8I", self.MAGIC, 1, self.CFGB, ~self.CFGB & 0xFFFFFFFF, 2, 0, 0, 0))
        g.u.mem_write(S.MODEL + S.MODEL_PAGE, bytes([page]))
        w32(g.u, VIEW + 0x34, 0x4321)                               # the view's track context
        return g

    def lfo(self, g, t, k):
        o = self.CFGB + 12 + t * 232 + k * 8
        return struct.unpack("<4B2H", g.u.mem_read(o, 8))           # shape, sync, srate, restart, rate, depth

    def env(self, g, t, k):
        o = self.CFGB + 12 + t * 232 + 16 + k * 12
        return struct.unpack("<4HB3x", g.u.mem_read(o, 12))         # a, d, s, r, loop

    def build(self, g):
        g.log.clear(); g.call(S.EXT_BUILD, VIEW)
        return [x for x in g.log if x == "stock-build" or (isinstance(x, tuple) and x[0] == "bar")]

    def event(self, g, *words):
        g.u.mem_write(self.EV, struct.pack("<%dI" % len(words), *words))
        g.log.clear()
        return g.call(S.EXT_EVENT, VIEW, self.EV)

    def test_main_row_is_stocks_and_the_page_is_remembered(self):
        g = self.rig()
        self.assertEqual(self.build(g), ["stock-build"])
        self.assertEqual(struct.unpack("<2I", g.u.mem_read(self.HEAD + 24, 8)), (VIEW, 0x21), "view, page")

    def test_button_cycles_the_rows(self):
        g = self.rig()
        self.assertEqual(self.event(g, 0x10F1), 0, "handled")
        self.assertEqual(r32(g.u, self.HEAD + 20), 1, "LFO 1")
        bars = [x for x in g.log if isinstance(x, tuple) and x[0] == "bar"]
        k = bars[-1][2]
        self.assertEqual((k[0], k[1], k[3], k[5:]), (0x4A, 0x4B, 0x4C, [0, 0, 0]), "Shape, Rate, Depth")
        self.assertEqual([cstr(g.u, r32(g.u, REG + k[i] * 32 + 4)) for i in (2, 4)], ["Beat Sync", "Behavior"])
        self.assertEqual([cstr(g.u, r32(g.u, r32(g.u, REG + k[4] * 32 + 8) + 4 * i)) for i in (0, 1)], ["Free-run", "Triggered"])
        self.assertEqual([cstr(g.u, r32(g.u, r32(g.u, REG + k[2] * 32 + 8) + 4 * i)) for i in (0, 1)], ["Off", "On"])
        self.assertEqual(bars[-1][1], VIEW + 0x3D0, "the view's bar")
        for want in (2, 3, 4, 5, 0):                                  # ... Env 2, Note Mod (v3.59), Main
            self.event(g, 0x10F1)
            self.assertEqual(r32(g.u, self.HEAD + 20), want)
        self.assertIn("stock-build", g.log, "back to Main: stock builds")

    def test_note_mod_row(self):
        """F5 (v3.59): the sixth row edits the selected track's Note Mod (ModCfg.nm)."""
        g = self.rig(track=2)
        for _ in range(5): self.event(g, 0x10F1)
        self.assertEqual(r32(g.u, self.HEAD + 20), 5, "Note Mod")
        k, vals = [x for x in g.log if isinstance(x, tuple) and x[0] == "bar"][-1][2:4]
        self.assertEqual((k[0], k[1], k[3], k[6:]), (0x4A, 0x4B, 0x4C, [0, 0]), "Shape, Rate, Depth (= amount)")
        self.assertEqual([cstr(g.u, r32(g.u, REG + k[i] * 32 + 4)) for i in (2, 4, 5)], ["Beat Sync", "Behavior", "Range"])
        self.assertEqual([cstr(g.u, r32(g.u, r32(g.u, REG + k[5] * 32 + 8) + 4 * i)) for i in range(4)],
                         ["1 Oct", "2 Oct", "3 Oct", "4 Oct"])
        nm = lambda t: struct.unpack("<4B2HB3x", g.u.mem_read(self.CFGB + 12 + 8 * 232 + 12 * t, 12))
        self.event(g, X["EV_ENCODER"], 0x4321, 0x4C, 250)                     # amount 25 %
        self.event(g, X["EV_ENCODER"], 0x4321, k[5], 2)                       # Range: 3 Oct
        self.event(g, X["EV_ENCODER"], 0x4321, k[4], 1)                       # Triggered
        self.assertEqual(nm(2)[3:], (1, 0, 250, 2), "restart, rate, amount, range on track 2")
        self.assertEqual(nm(0)[5], 0, "other tracks untouched")
        self.assertEqual(r32(g.u, self.CFGB + 8) & 1, 0, "seq even (M7 re-reads)")

    def test_lfo_edit_goes_to_the_selected_track(self):
        g = self.rig(track=2)
        self.event(g, 0x10F1)                                       # LFO 1
        self.event(g, X["EV_ENCODER"], 0x4321, 0x4A, 4)                        # Shape = Sine
        self.assertEqual(self.lfo(g, 2, 0)[0], 4)
        self.assertEqual(self.lfo(g, 0, 0)[0], 0, "other tracks untouched")
        self.assertEqual(r32(g.u, self.CFGB + 8), 4, "seq even, moved on (M7 re-reads)")
        sync_key = [x for x in g.log if isinstance(x, tuple) and x[0] == "bar"][-1][2][2]
        self.event(g, X["EV_ENCODER"], 0x4321, sync_key, 1)                    # Beat Sync: On
        bars = [x for x in g.log if isinstance(x, tuple) and x[0] == "bar"]
        self.assertEqual(bars[-1][2][1], 0x4F, "synced: the Sync Rate list replaces Rate")
        self.assertEqual(bars[-1][3][2], 1, "list index On (v3.46 wrote 1000: blank after a page change)")
        self.event(g, X["EV_ENCODER"], 0x4321, 0x4F, 10)                       # 1/16
        self.assertEqual(self.lfo(g, 2, 0)[1:3], (1, 10))

    def test_envelope_row_has_loop(self):
        g = self.rig(track=1)
        for _ in range(3): self.event(g, 0x10F1)                    # Env 1
        bars = [x for x in g.log if isinstance(x, tuple) and x[0] == "bar"]
        loop_key = bars[-1][2][4]
        self.assertEqual(bars[-1][2][:4], [0x1E, 0x1F, 0x20, 0x21])
        self.assertEqual(cstr(g.u, r32(g.u, REG + loop_key * 32 + 4)), "Loop")
        self.event(g, X["EV_ENCODER"], 0x4321, 0x1E, 250)
        self.event(g, X["EV_ENCODER"], 0x4321, loop_key, 33)                    # Forever
        self.assertEqual(self.env(g, 1, 0), (250, 0, 0, 0, 33))

    def test_main_row_and_other_keys_stay_stocks(self):
        g = self.rig()
        self.assertEqual(self.event(g, X["EV_ENCODER"], 0x4321, 0x0F, 2), 1, "Main: stock handles MIDI out port")
        self.assertIn("stock-event", g.log)
        self.event(g, 0x10F1)
        self.assertEqual(self.event(g, X["EV_ENCODER"], 0x4321, 0x0F, 2), 1, "a key not in our row: stock")

    def test_header_button_only_on_the_external_page(self):
        g = self.rig()
        self.build(g)                                               # External view seen on page 0x21
        out = 0x20160000
        g.call(S.HEADER_GEN, S.MODEL, out)
        recs = [struct.unpack("<H", g.u.mem_read(out + S.HEADER_DESC_ACTIONS + i * S.HEADER_ACTION_SIZE + S.HEADER_ACTION_ID, 2))[0]
                for i in range(S.HEADER_ACTIONS)]
        self.assertIn(0x10F1, recs)
        i = recs.index(0x10F1)
        self.assertEqual(cstr(g.u, out + S.HEADER_DESC_ACTIONS + i * S.HEADER_ACTION_SIZE), "Main")
        g.u.mem_write(S.MODEL + S.MODEL_PAGE, bytes([0x27]))           # another page
        g.call(S.HEADER_GEN, S.MODEL, out)
        recs = [struct.unpack("<H", g.u.mem_read(out + S.HEADER_DESC_ACTIONS + i * S.HEADER_ACTION_SIZE + S.HEADER_ACTION_ID, 2))[0]
                for i in range(S.HEADER_ACTIONS)]
        self.assertNotIn(0x10F1, recs)


@unittest.skipUnless(MX, NO_MX)
class ModMatrix(unittest.TestCase):
    """F2b: stock's Mod Matrix page for External tracks: the "Mod" button posts what
    the Modulation menu item posts; for that context the rows are 16 MIDI
    destinations (private keys 0xF000+i), routing reads/edits use our ModTrack,
    encoder 8 is Dest. Other contexts stay stock's."""
    MXV, CTX = 0x20200000, 0x4321

    def rig(self):
        g = ExtRows().rig(track=2)
        g.u.mem_write(ExtRows.HEAD, struct.pack("<9I", 0x37444F4D, 1, ExtRows.CFGB, ~ExtRows.CFGB & 0xFFFFFFFF, 2, 0, 0, 0, 0))
        g.u.mem_write(ExtRows.CFGB, struct.pack("<I", 0x37444F4D))
        return g

    def open(self, g):
        g.u.mem_write(ExtRows.EV, struct.pack("<I", 0x10F2)); g.log.clear()
        g.call(S.EXT_EVENT, VIEW, ExtRows.EV)
        ctx = 0x20210000; w32(g.u, ctx, self.CTX)
        g.log.clear(); g.call(S.MX_BUILD, self.MXV, ctx)
        return g

    def dest(self, g, i):
        o = ExtRows.CFGB + 12 + 2 * 232 + 40 + i * 12
        return struct.unpack("<5Bx3h", g.u.mem_read(o, 12))      # type, num, src[3], amt[3]

    def test_mod_button_posts_like_the_modulation_menu(self):
        g = self.rig()
        g.u.mem_write(ExtRows.EV, struct.pack("<I", 0x10F2))
        self.assertEqual(g.call(S.EXT_EVENT, VIEW, ExtRows.EV), 0)
        self.assertEqual([x for x in g.log if x[0] == "post"], [("post", 0xA8, self.CTX), ("post", 0x0A, self.CTX)])
        self.assertEqual(r32(g.u, ExtRows.HEAD + 32), self.CTX, "mx_ctx")

    def test_rows_for_the_external_context(self):
        g = self.open(self.rig())
        self.assertNotIn(("stock", S.MX_BUILD + 4), g.log)
        self.assertEqual(g.u.mem_read(self.MXV + 0x8AC4D, 2), bytes([16, 8]), "16 rows, 8 sources")
        self.assertEqual(list(struct.unpack("<16H", g.u.mem_read(self.MXV + 0x8AC50, 32))), [0xF000 + i for i in range(16)])
        src = r32(g.u, self.MXV + 0x8ACC8)
        self.assertEqual(list(struct.unpack("<8H", g.u.mem_read(src, 16))), [0, 4, 5, 1, 2, 0xD, 0x20, 0xE])
        self.assertEqual(cstr(g.u, self.MXV + 0x8AE04), "(empty)", "unassigned row")
        self.assertIn("redraw", g.log)

    def test_other_contexts_stay_stocks(self):
        g = self.rig()
        ctx = 0x20210000; w32(g.u, ctx, 0x9999)
        g.call(S.MX_BUILD, self.MXV, ctx)
        self.assertIn(("stock", S.MX_BUILD + 4), g.log)

    def test_routing_read_and_edit(self):
        g = self.open(self.rig())
        w32(g.u, self.MXV + 0x86B5C, 3)                             # row 4 selected
        for key, val in ((S.KEY_MX_FIRST + 2, 2), (S.KEY_MX_FIRST + 3, (-250) & 0xFFFFFFFF), (S.KEY_MX_FIRST, 6)):   # Source 2 = LFO 2, Amount 2, Source 1 = Pressure
            g.u.mem_write(ExtRows.EV, struct.pack("<4I", X["EV_ENCODER"], self.CTX, key, val))
            g.call(S.MX_EDIT, self.MXV, ExtRows.EV)
        t, n, s1, s2, s3, a1, a2, a3 = self.dest(g, 3)
        self.assertEqual((s1, s2, a2), (6, 2, -250), "Pressure, LFO 2 at -25 %")
        self.assertNotIn(("stock", S.MX_EDIT + 4), g.log)
        # the matrix reads it back through the model's routing call
        out, ctx = 0x20220000, 0x20210000
        u = g.u
        sp = STACK - 0x20
        u.mem_write(sp, struct.pack("<I", out))
        for i, v in enumerate((S.MODEL, ctx, 0xF003, 1)):
            u.reg_write(UC_ARM_REG_R0 + i, v)
        u.reg_write(UC_ARM_REG_SP, sp); u.reg_write(UC_ARM_REG_LR, SENT | 1)
        u.emu_start(S.MX_ROUTE | 1, SENT, count=200000)
        self.assertEqual(u.reg_read(UC_ARM_REG_R0), 1, "found")
        amt, src = struct.unpack("<iH", u.mem_read(out, 6))
        self.assertEqual((amt, src), (-250, 5), "stock source id 5 = LFO 2")

    def test_dest_on_encoder_8(self):
        g = self.open(self.rig())
        w32(g.u, self.MXV + 0x86B5C, 0)
        g.log.clear(); g.call(S.MX_BAR, self.MXV)
        bars = [x for x in g.log if isinstance(x, tuple) and x[0] == "bar"]
        dest_key = bars[-1][2][7]
        self.assertEqual(cstr(g.u, r32(g.u, REG + dest_key * 32 + 4)), "Dest")
        self.assertEqual(bars[-1][1], self.MXV + 0x38)
        labels = r32(g.u, REG + dest_key * 32 + 8)
        names = [cstr(g.u, r32(g.u, labels + 4 * i)) for i in range(13)]
        self.assertEqual(names[:4], ["None", "Pitch Bend", "Aftertouch", "Mod Wheel"])
        self.assertEqual(cstr(g.u, r32(g.u, labels + 4 * 13)), "CC 3", "numbered part: CC 0 (Bank), 1, 2 are not repeated")
        self.assertEqual(cstr(g.u, r32(g.u, labels + 4 * 120)), "CC 119", "last: CC 119 (no channel-mode messages)")
        g.u.mem_write(ExtRows.EV, struct.pack("<4I", X["EV_ENCODER"], self.CTX, dest_key, 9))   # Cutoff
        self.assertEqual(g.call(S.MX_EVENT, self.MXV, ExtRows.EV), 0, "handled")
        self.assertEqual(self.dest(g, 0)[:2], (1, 74))
        self.assertEqual(cstr(g.u, self.MXV + 0x8AE04), "Cutoff")
        self.assertEqual(g.u.mem_read(self.MXV + 0x8ADBC, 1)[0], 74, "CC column")
        g.u.mem_write(ExtRows.EV, struct.pack("<4I", X["EV_ENCODER"], self.CTX, dest_key, 1))   # Pitch Bend
        g.call(S.MX_EVENT, self.MXV, ExtRows.EV)
        self.assertEqual(self.dest(g, 0)[0], 2)
        self.assertEqual(g.u.mem_read(self.MXV + 0x8ADBC, 1)[0], 0, "no CC number")

    def test_edits_stay_ours_when_the_views_context_changes(self):
        """BE3.49 on the device: the rows were ours, but edits, Dest and Dashboard all
        fell through to stock (context check). Ours is now decided by the rows."""
        g = self.open(self.rig())
        w32(g.u, self.MXV + 0x8AC44, 0x7777)                       # stock re-set the context
        w32(g.u, self.MXV + 0x86B5C, 2)
        g.u.mem_write(ExtRows.EV, struct.pack("<4I", X["EV_ENCODER"], 0x7777, S.KEY_MX_FIRST, 1))   # Source 1 = LFO 1
        g.log.clear(); g.call(S.MX_EDIT, self.MXV, ExtRows.EV)
        self.assertNotIn(("stock", S.MX_EDIT + 4), g.log)
        self.assertEqual(self.dest(g, 2)[2], 1, "stored")
        n = r32(g.u, ExtRows.HEAD + 56)
        self.assertEqual(((n >> 10) & 0x3FF, r32(g.u, ExtRows.HEAD + 48)), (1, 0x7777), "diagnostics: one edit, its context")

    def test_a_synths_rows_are_not_ours(self):
        g = self.open(self.rig())
        g.u.mem_write(self.MXV + 0x8AC50, struct.pack("<H", 0x2))  # stock rebuilt rows for a synth
        g.u.mem_write(ExtRows.EV, struct.pack("<4I", X["EV_ENCODER"], self.CTX, S.KEY_MX_FIRST, 1))
        g.log.clear(); g.call(S.MX_EDIT, self.MXV, ExtRows.EV)
        self.assertIn(("stock", S.MX_EDIT + 4), g.log)

    def test_dashboard_presses_inst(self):
        """BE3.50: the header's Dashboard (action 3) went to a dummy dashboard; v3.51's
        page 0x21 post did nothing. Now: INST at the next UI tick (as the hold shortcuts)."""
        g = self.open(self.rig())
        for action in (3, 0x16):
            g.u.mem_write(ExtRows.EV, struct.pack("<I", action)); g.log.clear()
            self.assertEqual(g.call(S.MX_EVENT, self.MXV, ExtRows.EV), 0)
            self.assertNotIn(("stock", S.MX_EVENT + 4), g.log)
            self.assertEqual(r32(g.u, ExtRows.HEAD + 60), 1, "pending")
            g.log.clear(); g.call(S.HEADER_GEN, S.MODEL, 0x20160000)      # next UI tick (header)
            self.assertIn(("button", 0x73, 10), g.log)
            self.assertEqual(r32(g.u, ExtRows.HEAD + 60), 0)

    def test_dest_slot_gets_its_full_range(self):
        g = self.open(self.rig())
        w32(g.u, self.MXV + 0x86B5C, 0)
        g.log.clear(); g.call(S.MX_BAR, self.MXV)
        rng = [x for x in g.log if x[0] == "range"]
        self.assertEqual((rng[-1][1], rng[-1][3], rng[-1][4]), (7, 0, 120), "slot 8: all 121 destinations (<= 128)")


class StepWitness(unittest.TestCase):
    """P3: build.py refuses a stock image whose code no longer says what the step code assumes (step_witness.py): every
    view field, slot size, event id and key named in m4_step.c / m4_holdstep.c is read back from stock's code at every
    build. It must pass on this base and refuse one mutant of the stock image (or of the table) per check, with the
    message that names the moved value. The grep gate refuses a 1.6.x literal left in the step C."""
    @classmethod
    def setUpClass(cls):
        import build, step_witness
        cls.b, cls.w = build, step_witness
        cls.callers = build.BASE_SETTINGS[S.module].get("doc_read_callers")
        cls.got = step_witness.check(STOCK, S, cls.callers)

    def refused(self, img=None, s=None, callers="same"):
        with self.assertRaises(SystemExit) as e:
            self.w.check(STOCK if img is None else img, s or S, self.callers if callers == "same" else callers)
        return str(e.exception)

    def find(self, fn, n, rx):
        c = self.w.Code(STOCK, S.label)
        for i in c.ins(fn, n):
            m = re.fullmatch(rx, c.txt(i))
            if m:
                return i.address, m
        self.fail(f"{rx!r} not in {fn:#x}..{fn + n:#x}")

    def patched(self, at, src, img=None):
        img = bytearray(STOCK if img is None else img)
        code = self.b.asm(src, at)
        img[at - BASE:at - BASE + len(code)] = code
        return bytes(img)

    def bump(self, fn, n, rx, fmt, d):
        """Stock with the first instruction matching rx in [fn, fn + n) re-assembled with its immediate + d."""
        at, m = self.find(fn, n, rx)
        return self.patched(at, fmt.format(int(m.group(1), 0) + d))

    def word(self, at, v, img=None):
        img = bytearray(STOCK if img is None else img)
        struct.pack_into("<H", img, at - BASE, v)
        return bytes(img)

    def test_passes_on_this_base_with_the_table_and_the_record(self):
        for n in self.w.TABLE_NAMES:
            self.assertEqual(self.got[n], getattr(S, n), n)
            if n in X:
                self.assertEqual(self.got[n], X[n], f"{n}: expected_values (the independent record)")

    def test_moved_view_fields_are_refused(self):
        cases = [
            ("DRUM_V_CONTAINER", self.bump(S.SNAPSHOT, 0x10, r"ldr\.w r3, \[r3, #(0x[0-9a-f]+)\]", "ldr.w r3, [r3, #{:#x}]", 4)),
            ("DRUM_V_TAB", self.bump(S.DRUM_SET_TAB, 0x10, r"strb\.w r1, \[r3, #(0x[0-9a-f]+)\]", "strb.w r1, [r3, #{:#x}]", 1)),
            ("DRUM_V_HELD", self.bump(S.STEP_PRESS, 0x40, r"adds r1, #(0x[0-9a-f]+|\d+)", "adds r1, #{:#x}", 1)),
            ("DRUM_V_SEQ", self.bump(S.DRUM_ENCODER, 8, r"ldr\.w r3, \[r3, #(0x[0-9a-f]+)\]", "ldr.w r3, [r3, #{:#x}]", 4)),
            ("DRUM_V_DEF_OFFSET", self.bump(S.STEP_EDIT_OFFSET, 0x110, r"str\.w r7, \[r5, #(0x[0-9a-f]+)\]", "str.w r7, [r5, #{:#x}]", 4)),
            ("DRUM_V_DEF_VEL", self.bump(S.STEP_DEFAULTS_READ, 8, r"ldrb\.w r1, \[r2, #(0x[0-9a-f]+)\]", "ldrb.w r1, [r2, #{:#x}]", 4)),
            ("SLOT_STRIDE", self.bump(S.BAR_TEXT, 0x20, r"mov\.w r3, #(0x[0-9a-f]+)", "mov.w r3, #{:#x}", 8)),
            ("PIANO_V_SEQMODE", self.bump(S.PIANO_HEADER, 0x100, r"ldrb\.w r3, \[r3, #(0x[0-9a-f]+)\]", "ldrb.w r3, [r3, #{:#x}]", 2)),
        ]
        for name, img in cases:
            with self.subTest(name=name):
                self.assertIn(name, self.refused(img))

    def test_moved_event_ids_are_refused(self):
        enc = self.bump(S.DRUM_EVENT, 0xA0, rf"cmp r3, #({X['EV_ENCODER']:#x})", "cmp r3, #{:#x}", 2)
        self.assertIn("EV_ENCODER", self.refused(enc))
        tab = self.bump(S.PIANO_EVENT, 0x60, rf"subs r3, #({X['EV_TAB_EVENT']:#x})", "subs r3, #{:#x}", 1)
        self.assertIn("EV_TAB_EVENT", self.refused(tab))

    def test_stock_taking_our_slots_is_refused(self):
        drum = S.M4_DATA_INIT + S.DRUM_KEYS - 0x30000000 + 2 * 5
        self.assertIn("slots 5-8 must be empty", self.refused(self.word(drum, 0x1C5)))
        note = self.got["NOTE_KEYTAB"] + 2 * self.w.PIANO_SLOT
        self.assertIn("note-edit key table", self.refused(self.word(note, 0x1C5)))
        for t in self.got["SEQ_KEYTABS"]:
            with self.subTest(table=hex(t)):
                at = S.M4_DATA_INIT + t - 0x30000000 + 2 * self.w.AT_SLOT_OUT
                self.assertIn("AT Rec / AT Out", self.refused(self.word(at, 0x1C5)))

    def test_copied_constants_are_refused_when_stock_changes_them(self):
        self.assertIn("offset clamp", self.refused(self.bump(S.STEP_EDIT_OFFSET, 0x80, r"cmp\.w r7, #(0x1d6)", "cmp.w r7, #{:#x}", 2)))
        self.assertIn("memset(FIL", self.refused(self.bump(S.DOC_READ, 0x20, r"movs r2, #(0x58)", "movs r2, #{:#x}", 4)))

    def test_a_new_document_reader_is_refused(self):
        self.assertIn("DOC_READ has", self.refused(callers=self.callers + 1))

    def test_table_values_are_refused_when_stock_disagrees(self):
        class Over:
            def __init__(o, **kw): o.kw, o.label, o.module = kw, S.label, S.module
            def __getattr__(o, n): return o.kw[n] if n in o.kw else getattr(S, n)
        self.assertIn("DRUM_V_PAD: the table has", self.refused(s=Over(DRUM_V_PAD=X["DRUM_V_PAD"] + 4)))
        self.assertIn("MODEL_WORK: the table has", self.refused(s=Over(MODEL_WORK=X["MODEL_WORK"] - 0x1C)))
        self.assertIn("CLAIM_TOP", self.refused(s=Over(CLAIM_TOP=S.REG_KEYS + 1)))
        self.assertIn("ACT_STRIKE", self.refused(s=Over(ACT_STRIKE=self.got["ACT_BOUND"])))
        self.assertIn("KEY_MIDI_CH", self.refused(s=Over(KEY_MIDI_CH=0x11)))

    def test_review_witnesses(self):
        """P3 review: four values that only the suites caught now refuse the build. (1) Our action ids stay above every M4
        code immediate in 0x1000..0x10FF, not only DRUM_EVENT's bound (1.7.1 has a movw #0x104C above its 0x1047).
        (2) PAGE_SEQ_DRUM is the page BUTTON_EVENT's one-shot path sets (PAGE_SEQ's own cmp let 0x17 through).
        (3) claim()'s eleven keys, from stock's registry builder run in emulation, are the reviewed set (1.7.1: 1.6.8's;
        a CLAIM_TOP of REG_KEYS would take 0x215 / 0x214, which 1.7.1's M7 dispatches). (4) The LFO keys the compiled
        Note Mod rows name carry stock's LFO parameters."""
        class Over:
            def __init__(o, **kw): o.kw, o.label, o.module = kw, S.label, S.module
            def __getattr__(o, n): return o.kw[n] if n in o.kw else getattr(S, n)
        self.assertGreaterEqual(self.got["ACT_BOUND_IMM"], self.got["ACT_BOUND_CODE"])
        self.assertIn("ACT_NM", self.refused(s=Over(ACT_NM=self.got["ACT_BOUND_IMM"])))
        self.assertIn("PAGE_SEQ_DRUM", self.refused(s=Over(PAGE_SEQ_DRUM=S.PAGE_SEQ)))
        at, _ = self.find(S.BUTTON_EVENT, 0xA00, rf"movs r1, #({S.PAGE_SEQ_DRUM:#x})")
        self.assertIn("the SEQ button's paths", self.refused(self.patched(at, f"movs r1, #{S.PAGE_SEQ_DRUM + 1:#x}")),
                      "stock's one-shot path setting another page")
        top = max(self.w.CLAIM_KEYS[S.module])
        self.assertIn("claim() would take", self.refused(s=Over(CLAIM_TOP=top)))
        if S.REG_KEYS != S.CLAIM_TOP:
            self.assertIn("0x215", self.refused(s=Over(CLAIM_TOP=S.REG_KEYS)))
        self.assertIn("KEY_LFO_SHAPE", self.refused(s=Over(KEY_LFO_SHAPE=S.KEY_LFO_SHAPE + 1)))
        self.assertIn("KEY_LFO_SRATE", self.refused(s=Over(KEY_LFO_SRATE=S.KEY_LFO_RATE)))

    def test_grep_gate_refuses_a_literal_view_offset(self):
        import tempfile, shutil
        here = Path(__file__).resolve().parent
        self.assertEqual(self.w.grep_gate(here), [], "the step C names every stock view field")
        self.assertEqual(self.w.check_c_constants(here), [])
        with tempfile.TemporaryDirectory() as d:
            for name in self.w.C_SOURCES:
                shutil.copy(here / name, Path(d) / name)
            src = (Path(d) / "m4_holdstep.c").read_text()
            (Path(d) / "m4_holdstep.c").write_text(src.replace("S_DRUM_V_HELD + i * 4", "0x11420 + i * 4", 1))
            self.assertTrue(any("m4_holdstep.c" in b for b in self.w.grep_gate(Path(d))))


class SaveLoad(unittest.TestCase):
    def run_save(self, rec):
        g = Rig(); sp = STACK - 0x100
        g.u.mem_write(sp + 8, struct.pack("<6I", *rec))
        g.u.reg_write(UC_ARM_REG_R4, NODE); g.u.reg_write(UC_ARM_REG_SP, sp)
        g.u.emu_start(S.STEP_SAVE_SITE | 1, S.STEP_SAVE_SITE + 4, count=200000)
        self.assertEqual(g.u.reg_read(UC_ARM_REG_SP), sp)
        self.assertEqual(g.u.reg_read(UC_ARM_REG_R3), rec[0] & 0xFF, "displaced ldrb replayed")
        return g.attrs

    def run_load(self, rec, attrs):
        g = Rig(); g.attrs = dict(attrs); sp = STACK - 0x100
        g.u.mem_write(sp + 0x24, struct.pack("<6I", *rec)); w32(g.u, sp + 0x3C, 0xABCD)
        g.u.reg_write(UC_ARM_REG_R4, NODE); g.u.reg_write(UC_ARM_REG_SP, sp)
        g.u.emu_start(S.STEP_LOAD_SITE | 1, S.STEP_LOAD_SITE + 4, count=200000)
        self.assertEqual(g.u.reg_read(UC_ARM_REG_R1), sp + 0x24, "displaced add replayed")
        self.assertEqual(g.u.reg_read(UC_ARM_REG_R0), 0xABCD, "displaced ldr replayed")
        return list(struct.unpack("<6I", g.u.mem_read(sp + 0x24, 24)))

    def test_save_writes_only_our_words_on_notes(self):
        w = step_make(cond=5, hits=3, div=4, ramp=-60)
        self.assertEqual(self.run_save(note(0, word=w)), {"be_step_v1": w})
        self.assertEqual(self.run_save(note(0)), {}, "plain note: nothing extra in the project")
        self.assertEqual(self.run_save(note(0, word=0x51000005)), {}, "foreign word (Lab lock) not saved as ours")
        auto = note(0, word=step_make(hits=2)); auto[0] = (auto[0] & ~0xFF) | 2
        self.assertEqual(self.run_save(auto), {}, "automation event: +20 is stock's value2")

    def test_curve_note_saves_its_sidecar_index(self):
        """v3.26: the per-boot handle never reaches the project; the word carries the note's
        1-based index in this save, and the handle goes into the save list."""
        g = Rig(); sp = STACK - 0x100
        g.u.mem_write(D2 + 0x1840, struct.pack("<10I", 0x31565243, 1, 0x20300000, 8, 0x20310000, 5, 0, 0,
                                              0x20320000, 0))
        w = (0xB7 << 24) | (4 << 17) | (3 << 3) | 1               # condition 4, handle 3, velocity lock
        g.u.mem_write(sp + 8, struct.pack("<6I", *note(0, word=w)))
        g.u.reg_write(UC_ARM_REG_R4, NODE); g.u.reg_write(UC_ARM_REG_SP, sp)
        g.u.emu_start(S.STEP_SAVE_SITE | 1, S.STEP_SAVE_SITE + 4, count=200000)
        self.assertEqual(g.attrs, {"be_step_v1": (0xB7 << 24) | (4 << 17) | (1 << 3) | 1}, "index 1, not handle 3")
        self.assertEqual(struct.unpack("<H", g.u.mem_read(0x20320000, 2))[0], 3, "save list holds the handle")
        self.assertEqual(r32(g.u, D2 + 0x1840 + 36), 1, "nsave")
        self.assertEqual(bytes(g.u.mem_read(sp + 8 + 20, 4)), struct.pack("<I", w), "the note in RAM keeps its handle")

    def test_load_round_trip(self):
        w = step_make(cond=7, hits=15, div=10, ramp=100)
        self.assertEqual(self.run_load(note(0), {"be_step_v1": w})[5], w)
        self.assertEqual(self.run_load(note(0), {})[5], 0)
        self.assertEqual(self.run_load(note(0), {"be_step_v1": 0x51000005})[5], 0, "foreign value ignored")

    def test_load_migrates_conditions_out_of_the_probability_byte(self):
        for v in (100, 135, 170, 173):
            rec = self.run_load(note(0, prob=v), {})
            self.assertEqual((rec[0] >> 8) & 0xFF, 0, "probability -> Always")
            self.assertEqual(fields(rec[5])[0], v - 99, "condition moved to the word")
        rec = self.run_load(note(0, prob=50), {})
        self.assertEqual(((rec[0] >> 8) & 0xFF, rec[5]), (50, 0), "plain probability untouched, no lock data invented")
        rec = self.run_load(note(0, prob=120), {"be_step_v1": step_make(hits=2)})
        self.assertEqual(fields(rec[5]), (21, 2, 3, 0), "migration keeps retrigger settings")

    def test_saved_condition_wins_over_a_legacy_probability_byte(self):
        """P3 review: a note with both a be_step_v1 condition and a 100..173 probability byte keeps the word's condition;
        the byte is still cleared (Always)."""
        rec = self.run_load(note(0, prob=120), {"be_step_v1": step_make(cond=5, hits=2)})
        self.assertEqual(((rec[0] >> 8) & 0xFF, fields(rec[5])), (0, (5, 2, 3, 0)))

class DrumEncoders(unittest.TestCase):
    def setup(self):
        g = Rig()
        g.notes = [note(0, nid=1), note(4, nid=2), note(4, pad=3, nid=3)]
        g.selected_steps = {4}
        g.drum_header()
        return g

    def test_four_keys_claimed_and_put_in_slots_5_to_8(self):
        g = self.setup()
        keys = g.keys()
        self.assertEqual(len(keys), 11, "4 step keys + AT Rec + AT Out (v3.30) + Loop, Beat Sync, Behavior, Dest, Range (v3.59)")
        self.assertEqual(sorted(keys, reverse=True), CLAIMED, "empty keys from the top")
        table = struct.unpack("<8H", g.u.mem_read(S.DRUM_KEYS, 16))
        self.assertEqual(table[4:], tuple(CLAIMED[:4]))
        titles = [cstr(g.u, r32(g.u, REG + k * 32 + 4)) for k in table[4:]]
        self.assertEqual(titles, ["Condition", "Retrig", "Division", "Ramp"])
        counts = [r32(g.u, REG + k * 32 + 12) for k in table[4:]]
        self.assertEqual(counts, [75, 16, 11, 41])
        cond_labels = r32(g.u, REG + table[4] * 32 + 8)
        names = [cstr(g.u, r32(g.u, cond_labels + 4 * i)) for i in range(75)]
        self.assertEqual(names[:6], ["Off", "1ST", "!1ST", "PRE", "!PRE", "1:2"])
        self.assertEqual(names[-1], "!8:8")
        self.assertIn("stock-header", g.log)

    def test_header_shows_the_selected_step(self):
        g = Rig(); g.notes = [note(4, word=step_make(cond=STORED[5] - 99, hits=3, div=4, ramp=-60))]
        g.selected_steps = {4}; g.drum_header()
        slots = [(k, v) for t, k, v in [x for x in g.log if x[0] == "slot"]]
        self.assertEqual(slots, list(zip(CLAIMED[:4], (6, 3, 4, 8))))
        self.assertEqual([x[1] for x in g.log if x[0] == "title"], ["Condition", "Retrig", "Division", "Ramp"])
        self.assertFalse(any(x[0] == "text" and x[2] == "--" for x in g.log))

    def test_no_selection_shows_dashes(self):
        g = Rig(); g.drum_header()
        self.assertEqual([x for x in g.log if x[0] == "text" and x[2] == "--"],
                         [("text", 4, "--"), ("text", 5, "--"), ("text", 6, "--"), ("text", 7, "--")])

    def edit(self, g, which, value):
        key = struct.unpack("<8H", g.u.mem_read(S.DRUM_KEYS, 16))[4 + which]
        g.log.clear()
        return g.call(DRUM_ENCODER, VIEW, key, value)

    def test_edits_apply_to_selected_steps_on_this_pad_only(self):
        g = self.setup()
        self.assertEqual(self.edit(g, 1, 3), 0, "handled: stock's function returns 0")
        self.assertEqual(fields(g.notes[1][5]), (0, 3, 3, 0))
        self.assertEqual(g.notes[0][5], 0, "unselected step untouched")
        self.assertEqual(g.notes[2][5], 0, "other pad untouched")
        self.assertIn("publish", g.log); self.assertIn("grid", g.log); self.assertIn("stock-header", g.log)
        self.edit(g, 2, 4); self.edit(g, 3, 8); self.edit(g, 0, 6)
        self.assertEqual(fields(g.notes[1][5]), (STORED[5] - 99, 3, 4, -60))

    def test_clearing_every_field_restores_a_stock_note(self):
        g = self.setup()
        self.edit(g, 1, 3); self.edit(g, 3, 0)
        self.edit(g, 1, 0); self.edit(g, 3, 20)
        self.assertEqual(g.notes[1][5], 0)

    def test_values_clamp(self):
        g = self.setup()
        self.edit(g, 1, 99); self.edit(g, 3, 999)
        self.assertEqual(fields(g.notes[1][5])[1:], (15, 3, 100))

    def test_nothing_selected_does_nothing(self):
        g = self.setup(); g.selected_steps = set()
        self.assertEqual(self.edit(g, 1, 3), 0)
        self.assertEqual([n[5] for n in g.notes], [0, 0, 0])

    def test_stock_keys_go_to_stock(self):
        g = self.setup()
        g.u.reg_write(UC_ARM_REG_SP, STACK)
        for i, v in enumerate((VIEW, S.KEY_DRUM_STEP_PARAM, 50)):
            g.u.reg_write(UC_ARM_REG_R0 + i, v)
        g.u.emu_start(DRUM_ENCODER | 1, DRUM_ENCODER + 4, count=200000)
        self.assertEqual(g.u.reg_read(UC_ARM_REG_R3), VIEW + 0x11000, "displaced add replayed")
        self.assertEqual(g.u.reg_read(UC_ARM_REG_SP), STACK)

    # ---- P3 review: how the C uses the moved geometry (the Rig used to log only keys / values / text) ----
    def test_slots_5_to_8_at_the_bar_geometry(self):
        """Slot i (5-8) at VIEW + DRUM_BAR + BAR_SLOT0 + (4 + i) x SLOT_STRIDE (1.7.1 moved the stride 0x468 -> 0x470),
        its title at slot + SLOT_TITLE_OFF, its text override byte cleared; the bar text calls get the bar."""
        bar = VIEW + X["DRUM_BAR"]
        slots = [bar + X["BAR_SLOT0"] + (4 + i) * X["SLOT_STRIDE"] for i in range(4)]
        g = Rig(); g.notes = [note(4, word=step_make(hits=3))]; g.selected_steps = {4}
        for sl in slots:
            g.u.mem_write(sl + X["SLOT_TEXT_OVR"], bytes([0x5A]))
        g.drum_header()
        self.assertEqual([(a, k) for c, a, k in g.addrs if c == "slot"], list(zip(slots, CLAIMED[:4])))
        self.assertEqual([(a, t) for c, a, t in g.addrs if c == "title"],
                         [(sl + X["SLOT_TITLE_OFF"], t) for sl, t in zip(slots, ("Condition", "Retrig", "Division", "Ramp"))])
        self.assertEqual([bytes(g.u.mem_read(sl + X["SLOT_TEXT_OVR"], 1)) for sl in slots], [bytes(1)] * 4, "override cleared")
        g = Rig(); g.drum_header()                                   # nothing selected: "--" on the drum bar
        self.assertEqual([(a, i) for c, a, i in g.addrs if c == "text"], [(bar, 4 + i) for i in range(4)])

    def test_sequence_tab_leaves_the_slots_and_keys_alone(self):
        """drum_step_view's tab test (DRUM_V_TAB moved +0x40 on 1.7.1): on the Sequence tab (tab byte 1) the header binds
        nothing, draws nothing, and encoders 5-8's keys go to stock."""
        g = self.setup()                                             # Step tab: keys claimed and bound
        g.u.mem_write(S.DRUM_KEYS + 8, bytes(8))
        g.u.mem_write(VIEW + X["DRUM_V_TAB"], bytes([1]))
        g.log.clear(); g.addrs.clear(); g.drum_header()
        self.assertEqual(struct.unpack("<8H", g.u.mem_read(S.DRUM_KEYS, 16))[4:], (0, 0, 0, 0), "slots 5-8 left alone")
        self.assertFalse([x for x in g.addrs if x[0] in ("slot", "title", "text")])
        self.assertIn("stock-header", g.log)
        g.u.reg_write(UC_ARM_REG_SP, STACK)
        for i, v in enumerate((VIEW, CLAIMED[1], 3)):
            g.u.reg_write(UC_ARM_REG_R0 + i, v)
        g.u.reg_write(UC_ARM_REG_LR, SENT | 1)
        g.u.emu_start(DRUM_ENCODER | 1, DRUM_ENCODER + 4, count=200000)
        self.assertEqual(g.u.reg_read(UC_ARM_REG_PC), DRUM_ENCODER + 4, "our hook passed the key to stock")
        self.assertEqual([n[5] for n in g.notes], [0, 0, 0], "no step edited")

    def test_a_stock_key_in_slots_5_to_8_is_left_alone(self):
        """P3 review (1.7.1, BE_DRUM_SLOT_BACKOFF): stock leaves slots 5-8 empty (step_witness, M); if a writer we have
        not seen fills one, none of the four is bound and the bar is not drawn. 1.6.x: overwritten, as before."""
        import build
        g = Rig(); g.notes = [note(4)]; g.selected_steps = {4}
        g.u.mem_write(S.DRUM_KEYS + 2 * 6, struct.pack("<H", 0x30))   # slot 7 holds a key that is not ours
        g.drum_header()
        keys = struct.unpack("<8H", g.u.mem_read(S.DRUM_KEYS, 16))[4:]
        if "-DBE_DRUM_SLOT_BACKOFF" in build.BASE_SETTINGS[S.module]["m4_flags"]:
            self.assertEqual(keys, (0, 0, 0x30, 0))
            self.assertFalse([x for x in g.addrs if x[0] in ("slot", "title", "text")])
            g = self.setup()                                         # bound first, then stock takes slot 7
            g.u.mem_write(S.DRUM_KEYS + 2 * 6, struct.pack("<H", 0x30)); g.addrs.clear(); g.drum_header()
            self.assertEqual(struct.unpack("<8H", g.u.mem_read(S.DRUM_KEYS, 16))[4:], (CLAIMED[0], CLAIMED[1], 0x30, CLAIMED[3]))
            self.assertFalse([x for x in g.addrs if x[0] in ("slot", "title", "text")], "no slot drawn over stock's")
        else:
            self.assertEqual(keys, tuple(CLAIMED[:4]))

class Piano(unittest.TestCase):
    def test_selection_context_and_slot_7_addresses(self):
        """P3 review: PIANO_SEL and PIANO_V_NOTE_CTX moved +0xB0 on 1.7.1. The selection read gets (VIEW, VIEW + PIANO_SEL),
        the edit walks NOTE_GET / NOTE_PUT over VIEW + PIANO_SEL, slot 7's context word is the view's note context, and
        the slot / title / text calls use the piano bar's geometry."""
        g = Rig(); g.notes = [note(2, nid=9)]
        w32(g.u, VIEW + X["PIANO_SLOT_CTX"] + 4 * 6, 0xDEAD)
        g.call(PIANO_HEADER, VIEW)
        sel = VIEW + X["PIANO_SEL"]
        self.assertEqual([(a, b) for c, a, b in g.addrs if c == "selected"], [(VIEW, sel)])
        self.assertEqual(r32(g.u, VIEW + X["PIANO_SLOT_CTX"] + 4 * 6), 0x5678, "slot 7's context = the view's note context")
        bar = VIEW + X["PIANO_BAR"]; slot = bar + X["BAR_SLOT0"] + 6 * X["SLOT_STRIDE"]
        self.assertEqual([a for c, a, _ in g.addrs if c == "slot"], [slot])
        self.assertEqual([a for c, a, _ in g.addrs if c == "title"], [slot + X["SLOT_TITLE_OFF"]])
        self.assertEqual({(a, i) for c, a, i in g.addrs if c == "text"}, {(bar, 6)})
        key = struct.unpack("<H", g.u.mem_read(VIEW + X["PIANO_SLOT_KEYS"] + 12, 2))[0]
        ev = 0x20100000
        g.u.mem_write(ev, struct.pack("<5I", X["EV_ENCODER"], 0, key, 3, 0))
        g.addrs.clear()
        g.call(PIANO_EVENT, VIEW, ev)
        walked = {a for c, a, _ in g.addrs if c in ("get", "put")}
        self.assertEqual(walked, {sel}, "the edit reads and writes the selection list")
        self.assertIn("put", {c for c, _, _ in g.addrs})


    def test_condition_on_slot_7_and_edit_commits(self):
        g = Rig(); g.notes = [note(2, nid=9)]
        g.call(PIANO_HEADER, VIEW)
        self.assertIn("stock-header", g.log)
        key = struct.unpack("<H", g.u.mem_read(VIEW + X["PIANO_SLOT_KEYS"] + 12, 2))[0]
        self.assertEqual(key, CLAIMED[0])
        self.assertIn(("slot", CLAIMED[0], 0), g.log)
        ev = 0x20100000
        g.u.mem_write(ev, struct.pack("<5I", X["EV_ENCODER"], 0, key, 3, 0))
        g.log.clear()
        g.u.reg_write(UC_ARM_REG_R1, ev)
        self.assertEqual(g.call(PIANO_EVENT, VIEW, ev), 0)
        self.assertEqual(fields(g.notes[0][5])[0], STORED[2] - 99, "PRE")
        self.assertIn("commit", g.log)

    def test_other_piano_events_go_to_stock(self):
        g = Rig(); g.call(PIANO_HEADER, VIEW)
        ev = 0x20100000
        g.u.mem_write(ev, struct.pack("<5I", X["EV_ENCODER"], 0, S.KEY_DRUM_STEP_PARAM, 3, 0))
        g.u.reg_write(UC_ARM_REG_SP, STACK)
        g.u.reg_write(UC_ARM_REG_R0, VIEW); g.u.reg_write(UC_ARM_REG_R1, ev)
        g.u.emu_start(PIANO_EVENT | 1, PIANO_EVENT + 4, count=200000)
        self.assertEqual(g.u.reg_read(UC_ARM_REG_SP), STACK - 20 - 0x174, "replayed push + sub")

class AtSettings(unittest.TestCase):
    """M2-5: piano roll Sequence view, encoders 5/6 = AT Rec (Off/On) and AT Out
    (Off/Poly/Channel) for the selected track; published for the M7 by the track's
    MIDI out port/channel; AT Rec Off stops curves attaching."""
    AT_SET, AT_DEST = D2 + 0x1F40, D2 + 0x1F80

    def rig(self, selected=2):
        g = Rig(); g.selected = selected; g.dest = (1, 3)
        g.u.mem_write(VIEW + X["PIANO_V_SEQMODE"], b"\x01")                 # Sequence view (not note edit)
        g.call(PIANO_HEADER, VIEW)
        return g

    def slot_key(self, g, s):
        return struct.unpack("<H", g.u.mem_read(VIEW + X["PIANO_SLOT_KEYS"] + 2 * s, 2))[0]

    def turn(self, g, key, value):
        ev = 0x20100000
        g.u.mem_write(ev, struct.pack("<5I", X["EV_ENCODER"], 0, key, value, 0))
        g.log.clear()
        return g.call(PIANO_EVENT, VIEW, ev)

    def test_defaults_shown_on_encoders_5_and_6(self):
        g = self.rig()
        rec, out = self.slot_key(g, 4), self.slot_key(g, 5)
        self.assertEqual((rec, out), (CLAIMED[4], CLAIMED[5]))
        self.assertIn(("slot", rec, 1), g.log, "AT Rec: On")
        self.assertIn(("slot", out, 1), g.log, "AT Out: Poly")
        self.assertIn(("title", "AT Rec"), g.log)
        self.assertEqual(self.slot_key(g, 6), 0, "note-edit Condition slot untouched in Sequence view")

    def test_slots_5_and_6_context_and_geometry(self):
        """P3 review: AT Rec / Out's slot context words are the view's note context (PIANO_V_NOTE_CTX, moved +0xB0 on
        1.7.1), and the slot / title / text calls use the piano bar's geometry."""
        g = self.rig()
        bar = VIEW + X["PIANO_BAR"]
        slots = [bar + X["BAR_SLOT0"] + s * X["SLOT_STRIDE"] for s in (4, 5)]
        self.assertEqual([r32(g.u, VIEW + X["PIANO_SLOT_CTX"] + 4 * s) for s in (4, 5)], [0x5678, 0x5678])
        self.assertEqual([a for c, a, _ in g.addrs if c == "slot"], slots)
        self.assertEqual([a for c, a, _ in g.addrs if c == "title"], [sl + X["SLOT_TITLE_OFF"] for sl in slots])
        self.assertEqual({(a, i) for c, a, i in g.addrs if c == "text"}, {(bar, 4), (bar, 5)})

    def test_turning_sets_the_selected_track_and_publishes(self):
        g = self.rig(selected=2)
        self.assertEqual(self.turn(g, self.slot_key(g, 5), 0), 0, "handled")
        self.assertEqual(bytes(g.u.mem_read(self.AT_SET + 8 + 16 + 2, 1))[0], 1, "track 2: out Off")
        self.assertEqual(r32(g.u, self.AT_DEST), 0x31544441, "published")
        d = bytes(g.u.mem_read(self.AT_DEST + 8 + 4 * 2, 4))
        self.assertEqual(tuple(d), (1, 3, 1, 1), "track 2: port 1, ch 3, mode Off, valid")
        self.turn(g, self.slot_key(g, 4), 0)
        self.assertEqual(bytes(g.u.mem_read(self.AT_SET + 8 + 2, 1))[0], 1, "track 2: rec Off")

    def test_a_change_marks_the_project_modified(self):
        g = self.rig()
        g.u.mem_write(S.MODEL + S.MODEL_DIRTY, b"\x00")
        self.turn(g, self.slot_key(g, 5), 0)
        self.assertEqual(bytes(g.u.mem_read(S.MODEL + S.MODEL_DIRTY, 1))[0], 1, "modified: Save enabled")
        self.assertIn("touch", g.log)

    def test_rec_off_stops_curves_attaching(self):
        c = CurveAttach(); g = c.rig()
        g.selected = 2
        g.u.mem_write(self.AT_SET, struct.pack("<II", 0x32544541, 1) + bytes([0, 0, 1]) + bytes(29))
        c.slot(g, 5, 1, 1, [10, 20])
        self.assertEqual(c.note_off(g, 60)[5], 0, "AT Rec Off: no curve")
        g.u.mem_write(self.AT_SET + 8 + 2, b"\x00")
        self.assertEqual(c.note_off(g, 60)[5] >> 24, 0xB7, "back On: curve")


class LegacyLocks(unittest.TestCase):
    """Notes without lock data load unlocked (v3.4's 100/Always/0 rule locked
    typical steps whose value simply wasn't 100; it is gone)."""
    def load(self, rec, attrs=None):
        return SaveLoad.run_load(SaveLoad(), rec, attrs or {})

    def test_no_lock_data_means_unlocked(self):
        for rec in (note(0), note(0, vel=80), note(0, prob=30)):
            self.assertEqual(self.load(rec)[5], 0)

    def test_v1_words_keep_settings(self):
        v1 = (0xB5 << 24) | (5 << 17) | (3 << 13) | ((4 + 1) << 9) | ((-60) & 0xFF)
        w = self.load(note(0, vel=70), {"be_step_v1": v1})[5]
        self.assertEqual((fields(w), locks(w)), ((5, 3, 4, -60), 0))

    def test_v2_lock_bits_survive_a_round_trip(self):
        w = step_make(hits=2, locks=1)
        self.assertEqual(self.load(note(0), {"be_step_v1": w})[5], w)

class Defaults(unittest.TestCase):
    VEL, PROB, OFFSET = S.STEP_EDIT_VEL, S.STEP_EDIT_PROB, S.STEP_EDIT_OFFSET

    def rig(self, notes, selected=()):
        g = Rig(); g.notes = notes; g.selected_steps = set(selected)
        w32(g.u, VIEW + X["DRUM_V_DEF_VEL"], 100); w32(g.u, VIEW + X["DRUM_V_DEF_PROB"], 0); w32(g.u, VIEW + X["DRUM_V_DEF_OFFSET"], 0)
        return g

    def vel(self, n): return n[4] >> 16

    def test_default_change_moves_unlocked_notes_only(self):
        g = self.rig([note(0, nid=1), note(1, nid=2), note(2, vel=80, nid=3),
                      note(3, vel=60, word=step_make(locks=1), nid=4), note(4, pad=3, nid=5)])
        g.call(self.VEL, VIEW, 90)
        self.assertEqual(r32(g.u, VIEW + X["DRUM_V_DEF_VEL"]), 90, "stock set the default")
        self.assertEqual([self.vel(n) for n in g.notes], [90, 90, 80, 60, 100])
        self.assertEqual([locks(n[5]) for n in g.notes], [0, 0, 1, 1, 0], "recorded 80 got locked, other pad untouched")
        self.assertIn("publish", g.log)

    def test_editing_a_held_step_locks_it_and_back_to_default_unlocks(self):
        g = self.rig([note(0, nid=1), note(1, nid=2)], selected={1})
        g.call(self.VEL, VIEW, 70)
        self.assertEqual((self.vel(g.notes[1]), locks(g.notes[1][5])), (70, 1))
        g.call(self.VEL, VIEW, 100)
        self.assertEqual((self.vel(g.notes[1]), g.notes[1][5]), (100, 0), "back to default: plain note again")
        g.selected_steps = set(); g.call(self.VEL, VIEW, 110)
        self.assertEqual([self.vel(n) for n in g.notes], [110, 110])

    def test_locked_note_keeps_value_through_default_changes(self):
        g = self.rig([note(0, nid=1), note(1, nid=2)], selected={1})
        g.call(self.VEL, VIEW, 70)
        g.selected_steps = set()
        g.call(self.VEL, VIEW, 70); g.call(self.VEL, VIEW, 40)
        self.assertEqual([self.vel(n) for n in g.notes], [40, 70], "a lock is a lock even if it once matched")

    def test_stock_field_reset_does_not_lock_the_steps(self):
        # the v3.4 device bug: steps at 80, stock reset its field to 100, encoder turned
        g = self.rig([note(0, vel=80, nid=1), note(1, vel=80, nid=2), note(2, vel=50, nid=3)])
        w32(g.u, VIEW + X["DRUM_V_DEF_VEL"], 100)
        g.call(self.VEL, VIEW, 90)
        self.assertEqual([self.vel(n) for n in g.notes], [90, 90, 50])
        self.assertEqual([locks(n[5]) for n in g.notes], [0, 0, 1])

    def test_probability_and_offset_defaults(self):
        g = self.rig([note(0, nid=1), note(1, prob=20, nid=2)])
        g.call(self.PROB, VIEW, 49)                                  # list index 49 -> stored 50
        self.assertEqual([(n[0] >> 8) & 0xFF for n in g.notes], [50, 20])
        self.assertEqual(locks(g.notes[1][5]), 2)
        g.call(self.OFFSET, VIEW, 12)                                # 120 ticks
        self.assertEqual([n[1] for n in g.notes], [120, 960 + 120])

    def test_default_set_with_every_step_locked_survives_stocks_reset(self):
        """Jeff: with no unlocked step the pad default fell back to 100 after stock's
        reset. A default set by hand is kept per sequence and pad (v3.57)."""
        g = self.rig([note(0, vel=60, word=step_make(locks=1), nid=1), note(1, vel=40, word=step_make(locks=1), nid=2)])
        g.call(self.VEL, VIEW, 77)
        self.assertEqual([self.vel(n) for n in g.notes], [60, 40], "locked steps keep theirs")
        w32(g.u, VIEW + X["DRUM_V_DEF_VEL"], 100); g.drum_header()          # stock's reset, then the header
        self.assertEqual(r32(g.u, VIEW + X["DRUM_V_DEF_VEL"]), 77, "the default you set")
        w32(g.u, VIEW + X["DRUM_V_PAD"], 5); w32(g.u, VIEW + X["DRUM_V_DEF_VEL"], 100); g.drum_header()
        self.assertEqual(r32(g.u, VIEW + X["DRUM_V_DEF_VEL"]), 100, "another pad: not this pad's default")
        w32(g.u, VIEW + X["DRUM_V_PAD"], 2); w32(g.u, VIEW + X["DRUM_V_SEQ"], 0x99); w32(g.u, VIEW + X["DRUM_V_DEF_VEL"], 100); g.drum_header()
        self.assertEqual(r32(g.u, VIEW + X["DRUM_V_DEF_VEL"]), 100, "another sequence: not this one's default")

    def test_unlocked_steps_still_set_the_default(self):
        g = self.rig([note(0, vel=60, word=step_make(locks=1), nid=1)])
        g.call(self.VEL, VIEW, 77)
        g.notes.append(note(2, vel=50, nid=2))                 # an unlocked step at 50
        w32(g.u, VIEW + X["DRUM_V_DEF_VEL"], 100); g.drum_header()
        self.assertEqual(r32(g.u, VIEW + X["DRUM_V_DEF_VEL"]), 50, "the notes win while any step is unlocked")

    def test_switching_pad_loads_its_defaults(self):
        g = self.rig([note(0, vel=80, nid=1), note(1, vel=80, nid=2), note(2, vel=50, nid=3),
                      note(3, vel=30, word=step_make(locks=1), nid=4), note(0, pad=5, vel=64, nid=5)])
        g.drum_header()
        self.assertEqual(r32(g.u, VIEW + X["DRUM_V_DEF_VEL"]), 80, "most common unlocked value on pad 2")
        w32(g.u, VIEW + X["DRUM_V_PAD"], 5); g.drum_header()
        self.assertEqual(r32(g.u, VIEW + X["DRUM_V_DEF_VEL"]), 64)
        w32(g.u, VIEW + X["DRUM_V_DEF_VEL"], 100); g.drum_header()
        self.assertEqual(r32(g.u, VIEW + X["DRUM_V_DEF_VEL"]), 64, "stock's reset of its field is corrected from the notes")


class StrikeVelocity(unittest.TestCase):
    STRIKE = D2 + 0x960

    def rig(self, base=0):
        g = Rig(); w32(g.u, VIEW + X["DRUM_V_DEF_VEL"], 100); w32(g.u, VIEW + X["DRUM_V_FIRST"], base)
        g.u.mem_write(S.MODEL + S.MODEL_PAGE, bytes([0x27])); w32(g.u, S.HEADER_ROOT, S.HEADER_ROOT_VTABLE)
        StrikeButton().generate(g)                    # first UI tick: per-pad state exists before any press
        return g

    def strike(self, g, seq, vel, pad=4):
        g.u.mem_write(self.STRIKE + pad, bytes([seq & 0xFF]))        # per-pad press counter
        g.u.mem_write(self.STRIKE + 16 + pad, bytes([vel]))          # per-pad peak velocity

    def tap(self, g, pad, ms=5000):
        w32(g.u, S.UI_TICK_MS, ms)
        g.call(S.STEP_PRESS, VIEW, pad)                 # press (our hook, then stock's handler)
        g.call(S.STEP_TOGGLE, VIEW, pad)                 # stock's release -> toggle

    def test_tapped_step_takes_the_strike_and_locks(self):
        g = self.rig(); self.strike(g, 1, 37)
        self.tap(g, 4)
        self.assertIn(("press", 4), g.log)
        self.assertEqual([(n[1] // 960, n[4] >> 16, locks(n[5])) for n in g.notes], [(4, 37, 1)])

    def test_strike_equal_to_default_is_not_a_lock(self):
        g = self.rig(); self.strike(g, 1, 100)
        self.tap(g, 2)
        self.assertEqual([(n[4] >> 16, n[5]) for n in g.notes], [(100, 0)])

    def test_stale_or_touch_keeps_the_default(self):
        g = self.rig(); self.strike(g, 1, 37); self.tap(g, 4)
        g.call(S.STEP_TOGGLE, VIEW, 6)                   # touchscreen toggle: no press
        self.assertEqual([n[4] >> 16 for n in g.notes], [37, 100], "touch = default")
        g = self.rig(); self.strike(g, 1, 37); self.tap(g, 4)
        self.tap(g, 4); self.tap(g, 4)                # off, on again: no new press of pad 4
        self.assertEqual([n[4] >> 16 for n in g.notes][-1], 100, "a strike is used once")

    def test_new_step_takes_the_pad_default_not_stocks_100(self):
        """Jeff (v3.54, v3.55): a new step came in at 100 and the pad default showed 100
        again. Stock resets its new-step fields between our toggle hook and its own copy
        into the note (0x0815D078), so the defaults are filled in right there."""
        g = self.rig(); g.real_add = True
        g.notes = [note(1, pad=2, prob=90, vel=64, nid=1), note(3, pad=2, prob=90, vel=64, nid=2),
                   note(5, pad=2, prob=40, vel=30, word=0xB6000003, nid=3)]   # a locked step
        g.call(S.STEP_TOGGLE, VIEW, 6)                   # touch: a new step, no strike
        n = g.notes[-1]
        self.assertEqual((n[1] // 960, n[4] >> 16, (n[0] >> 8) & 0xFF), (6, 64, 90),
                         "the new step takes the pad's defaults (unlocked steps), not 100 / Always")
        self.assertIn(("put", 106), g.log)

    def test_new_step_after_a_reset_with_a_strike(self):
        g = self.rig(); g.real_add = True
        g.notes = [note(1, pad=2, prob=90, vel=64, nid=1)]
        self.strike(g, 1, 37, pad=6); self.tap(g, 6)
        n = g.notes[-1]
        self.assertEqual((n[4] >> 16, (n[0] >> 8) & 0xFF, locks(n[5])), (37, 90, 1),
                         "strike velocity (locked), default probability")

    def test_pads_hit_together_each_get_their_own_velocity(self):
        g = self.rig()
        for pad, vel in ((2, 30), (5, 90), (9, 61)):
            self.strike(g, 1, vel, pad=pad)
        w32(g.u, S.UI_TICK_MS, 5000)
        for pad in (2, 5, 9):
            g.call(S.STEP_PRESS, VIEW, pad)             # all three pressed
        for pad in (9, 2, 5):
            g.call(S.STEP_TOGGLE, VIEW, pad)             # released in another order
        self.assertEqual(sorted((n[1] // 960, n[4] >> 16) for n in g.notes), [(2, 30), (5, 90), (9, 61)])

    def test_removing_a_step_changes_nothing(self):
        g = self.rig(); g.notes = [note(4, vel=90, nid=1)]; self.strike(g, 1, 37)
        self.tap(g, 4)
        self.assertIn(("set", 4, 0), g.log)
        self.assertEqual(g.notes, [], "removed, and the strike didn't create anything")

    def test_scrolled_view_uses_the_absolute_step(self):
        g = self.rig(base=16); w32(g.u, VIEW + X["DRUM_V_STEP_OFFSET"], 16)          # bank 16 shown (pads = steps 16..31)
        self.strike(g, 1, 64, pad=3)
        self.tap(g, 3)
        self.assertEqual([(n[1] // 960, n[4] >> 16) for n in g.notes], [(19, 64)])

    def test_visible_window_and_pad_bank_differ(self):
        """P3 review: the test above set FIRST = STEP_OFFSET = 16, so swapping them changed nothing. Window from step 8
        (FIRST), pads on bank 16..31 (STEP_OFFSET): pad 3 is step 19, visible index 11."""
        g = self.rig(base=8); w32(g.u, VIEW + X["DRUM_V_STEP_OFFSET"], 16)
        self.strike(g, 1, 64, pad=3)
        w32(g.u, S.UI_TICK_MS, 5000)
        g.call(S.STEP_PRESS, VIEW, 3)                    # physical pad 3
        g.call(S.STEP_TOGGLE, VIEW, 11)                  # stock's toggle gets the visible index
        self.assertEqual([(n[1] // 960, n[4] >> 16) for n in g.notes], [(19, 64)])

    def test_pending_strike_window_is_3_seconds(self):
        """P3 review: STRIKE_WINDOW_MS (press to toggle) pinned at its boundary: 3000 ms takes the strike, 3001 does not."""
        for ms, vel in ((3000, 37), (3001, 100)):
            g = self.rig(); self.strike(g, 1, 37)
            w32(g.u, S.UI_TICK_MS, 5000); g.call(S.STEP_PRESS, VIEW, 4)
            w32(g.u, S.UI_TICK_MS, 5000 + ms); g.call(S.STEP_TOGGLE, VIEW, 4)
            self.assertEqual([n[4] >> 16 for n in g.notes], [vel], f"{ms} ms")

    @unittest.skipUnless(S.has("DRUM_MENU_SITE") and S.has("DRUM_MENU_TABLE"), "the drum menu entries are not reviewed on this base")
    def test_drum_menu_is_stock(self):
        stock = Path(sys.argv[1]).read_bytes()
        for a, n in ((S.DRUM_MENU_SITE, 2), (S.DRUM_MENU_TABLE, 20)):
            self.assertEqual(IMG[a - BASE:a - BASE + n], stock[a - BASE:a - BASE + n], hex(a))

@unittest.skipUnless(NMOD, NO_NMOD)
class NoteModSeq(unittest.TestCase):
    """F5 N2 (v3.62): a "Note Mod" button on the SEQ page (any track) swaps the bar to
    Note Mod's six encoders: piano roll slots 1-6, drum Step view slots 3-8."""
    CFGB, HEAD, MAGIC, OUT, ROOT = 0xC6200000, D2 + 0x1FC0, 0x37444F4D, 0x20180000, S.HEADER_ROOT  # addr-ok: harness
    NM_KEYS = [0x4A, 0x4B, CLAIMED[7], 0x4C, CLAIMED[8], CLAIMED[10]]   # Shape, Rate, Beat Sync, Depth, Behavior, Range
    EV = 0x20100000

    def rig(self, kind=0x10, track=2):
        g = Rig(); g.u.mem_map(S.EXT_POOL_END, 0x400000); g.selected = track; g.track_kind = kind
        g.u.mem_write(self.CFGB, struct.pack("<3I", self.MAGIC, 1, 2) + bytes(8 * 232 + 8 * 12 + 32))
        g.u.mem_write(self.HEAD, struct.pack("<8I", self.MAGIC, 1, self.CFGB, ~self.CFGB & 0xFFFFFFFF, 2, 0, 0, 0))
        g.u.mem_write(S.MODEL + S.MODEL_PAGE, bytes([0x27])); w32(g.u, self.ROOT, S.HEADER_ROOT_VTABLE)
        return g

    PIANO_VT, DRUM_VT = S.PIANO_VIEW_VT, S.DRUM_VIEW_VT

    def press(self, g, handler):
        w32(g.u, VIEW, self.DRUM_VT if handler == S.DRUM_EVENT else self.PIANO_VT)
        g.u.mem_write(self.EV, struct.pack("<HH4I", 0x10F3, 0, 0, 0, 0, 0))
        return g.call(handler, VIEW, self.EV)

    def piano_keys(self, g):
        return [struct.unpack("<H", g.u.mem_read(VIEW + X["PIANO_SLOT_KEYS"] + 2 * s, 2))[0] for s in range(6)]

    def test_mode_belongs_to_one_track(self):
        g = self.rig(track=2)
        self.press(g, PIANO_EVENT); g.call(PIANO_HEADER, VIEW)
        self.assertEqual(self.piano_keys(g), self.NM_KEYS)
        g.selected = 3
        g.call(PIANO_HEADER, VIEW)
        self.assertNotEqual(self.piano_keys(g), self.NM_KEYS, "track 3 keeps stock's bar")
        self.assertIn(("Note Mod", 0, 0x10F3), StrikeButton().generate(g)[1], "unlit on track 3")
        g.selected = 2
        g.call(PIANO_HEADER, VIEW)
        self.assertEqual(self.piano_keys(g), self.NM_KEYS, "still on for track 2")

    def test_a_document_load_turns_every_track_off(self):
        g = self.rig()
        StrikeButton().generate(g)
        self.press(g, PIANO_EVENT); g.call(PIANO_HEADER, VIEW)
        self.assertIn(("Note Mod", 1, 0x10F3), StrikeButton().generate(g)[1])
        g.u.mem_write(D2 + 0x1E80 + 24, b"Projects\\A\\kick.wav\0")
        w32(g.u, D2 + 0x1E80 + 4, r32(g.u, D2 + 0x1E80 + 4) + 1)   # LoadState.doc_seq: not a project
        self.assertIn(("Note Mod", 1, 0x10F3), StrikeButton().generate(g)[1], "a patch read leaves it on")
        g.u.mem_write(D2 + 0x1E80 + 24, b"Projects\\A\\PROJECT.XML\0")
        w32(g.u, D2 + 0x1E80 + 4, r32(g.u, D2 + 0x1E80 + 4) + 1)
        self.assertIn(("Note Mod", 0, 0x10F3), StrikeButton().generate(g)[1])

    def test_an_unknown_view_is_left_alone(self):
        g = self.rig()
        w32(g.u, VIEW, 0x08000001)
        g.u.mem_write(self.EV, struct.pack("<HH4I", 0x10F3, 0, 0, 0, 0, 0))
        g.log.clear()
        self.assertEqual(g.call(PIANO_EVENT, VIEW, self.EV), 0, "consumed")
        self.assertNotIn(("Note Mod", 1, 0x10F3), StrikeButton().generate(g)[1])

    def nm(self, g, t):
        return struct.unpack("<4B2HB3x", g.u.mem_read(self.CFGB + 12 + 8 * 232 + 12 * t, 12))

    def test_button_for_every_track_type(self):
        for kind, page in ((0x0E, 0x27), (0x0E, 0x17), (0x0F, 0x17), (0x10, 0x17), (0x12, 0x17), (0x14, 0x17), (0x16, 0x17)):
            g = self.rig(kind); g.drum_header()
            g.u.mem_write(S.MODEL + S.MODEL_PAGE, bytes([page]))
            recs = StrikeButton().generate(g)[1]
            self.assertIn(("Note Mod", 0, 0x10F3), recs, (hex(kind), hex(page)))

    def test_piano_bar_shows_note_mod_and_edits_the_track(self):
        g = self.rig()
        g.u.mem_write(VIEW + X["DRUM_V_TAB"], b"\x01")                       # a piano view object, not the drum Step view
        self.assertEqual(self.press(g, PIANO_EVENT), 0, "handled")
        g.log.clear(); g.call(PIANO_HEADER, VIEW)
        keys = [struct.unpack("<H", g.u.mem_read(VIEW + X["PIANO_SLOT_KEYS"] + 2 * s, 2))[0] for s in range(6)]
        self.assertEqual(keys, self.NM_KEYS)
        self.assertIn(("title", "Range"), g.log)
        self.assertIn(("Note Mod", 1, 0x10F3), StrikeButton().generate(g)[1], "lit")
        g.u.mem_write(self.EV, struct.pack("<5I", X["EV_ENCODER"], 0, 0x4C, 500, 0))
        self.assertEqual(g.call(PIANO_EVENT, VIEW, self.EV), 0)
        self.assertEqual(self.nm(g, 2)[5], 500, "track 2: Depth 50 %")
        self.assertEqual(self.nm(g, 0)[5], 0)
        self.press(g, PIANO_EVENT); g.call(PIANO_HEADER, VIEW)
        self.assertNotEqual(struct.unpack("<H", g.u.mem_read(VIEW + X["PIANO_SLOT_KEYS"], 2))[0], 0x4A, "off: stock's bar again")

    def test_drum_step_bar_uses_slots_3_to_8_and_restores_stocks_keys(self):
        g = self.rig(kind=0x0E); g.drum_header()
        before = struct.unpack("<8H", g.u.mem_read(S.DRUM_KEYS, 16))
        self.assertEqual(self.press(g, S.DRUM_EVENT), 0, "handled")
        g.drum_header()
        keys = struct.unpack("<8H", g.u.mem_read(S.DRUM_KEYS, 16))
        self.assertEqual(list(keys[2:]), self.NM_KEYS)
        self.assertEqual(keys[:2], before[:2], "Velocity / Probability stay")
        g.call(DRUM_ENCODER, VIEW, CLAIMED[10], 3)                    # Range: 4 Oct
        self.assertEqual(self.nm(g, 2)[6], 3)
        self.press(g, S.DRUM_EVENT); g.drum_header()
        self.assertEqual(struct.unpack("<8H", g.u.mem_read(S.DRUM_KEYS, 16)), before, "stock's keys back")


@unittest.skipIf(NMOD, "this build has nmod: NoteModSeq covers the button")
class NoteModHidden(unittest.TestCase):
    """P3 (1.7.1, nmod left out): no Note Mod button on either SEQ page, and its action id changes no bar."""
    def test_no_button_on_either_seq_page(self):
        for kind, page in ((0x0E, 0x27), (0x0E, 0x17), (0x10, 0x17)):
            g = NoteModSeq.rig(NoteModSeq(), kind); g.drum_header()
            g.u.mem_write(S.MODEL + S.MODEL_PAGE, bytes([page]))
            self.assertNotIn(S.ACT_NM, [r[2] for r in StrikeButton().generate(g)[1]], (hex(kind), hex(page)))

    def test_its_action_leaves_the_bars_alone(self):
        t = NoteModSeq(); g = t.rig(kind=0x0E); g.drum_header()
        before = struct.unpack("<8H", g.u.mem_read(S.DRUM_KEYS, 16))
        t.press(g, S.DRUM_EVENT); g.drum_header()
        self.assertEqual(struct.unpack("<8H", g.u.mem_read(S.DRUM_KEYS, 16)), before, "drum Step keys unchanged")
        t.press(g, PIANO_EVENT); g.call(PIANO_HEADER, VIEW)
        self.assertNotEqual(t.piano_keys(g), t.NM_KEYS, "piano bar is stock's")


class StrikeButton(unittest.TestCase):
    OUT, ROOT = 0x20180000, S.HEADER_ROOT

    def rig(self, kind=0x0E):
        g = Rig()
        g.u.mem_write(S.MODEL + S.MODEL_PAGE, bytes([0x27]))           # SEQ page
        w32(g.u, self.ROOT, S.HEADER_ROOT_VTABLE)                             # header root vtable
        g.track_kind = kind                                         # selected track's instrument type
        return g

    def generate(self, g):
        changed = g.call(S.HEADER_GEN, S.MODEL, self.OUT, 0x20190000, 1)
        recs = []
        for i in range(S.HEADER_ACTIONS):
            raw = bytes(g.u.mem_read(self.OUT + S.HEADER_DESC_ACTIONS + i * S.HEADER_ACTION_SIZE, S.HEADER_ACTION_SIZE))
            recs.append((raw[:raw.index(b"\0")].decode(), raw[S.HEADER_ACTION_LIT], struct.unpack_from("<H", raw, S.HEADER_ACTION_ID)[0]))
        return changed, recs

    def test_button_left_of_undo_lit_while_on(self):
        g = self.rig(); g.drum_header()
        changed, recs = self.generate(g)
        self.assertEqual(changed, 1)
        self.assertEqual(recs[4], ("Strike Vel", 1, 0x10F0))
        self.assertEqual([r[0] for r in recs], ["", "Step", "Sequence", "", "Strike Vel", "Undo"])
        self.assertEqual(bytes(g.u.mem_read(self.ROOT + S.HEADER_ARMED, 1))[0], 1, "layout re-armed so the slot shows")

    def test_survives_v3_11_leftovers_in_reserved_ram(self):
        """Reserved RAM survives a reset: v3.11 left StrikeSet {'SVE2', off, view=UI ms}.
        v3.12 read that field as a pointer and faulted on every boot (boot loop)."""
        for stale in (2204624, 1, 0xDEADBEE0):
            g = self.rig(); g.drum_header()
            g.u.mem_write(D2 + 0x948, struct.pack("<6I", 0x32455653, 0, stale, 0, 0, 0))
            changed, recs = self.generate(g)                        # must not fault
            self.assertEqual(recs[4], ("Strike Vel", 1, 0x10F0))
        g = self.rig(); g.drum_header()                             # same layout, unchecked pointer
        g.u.mem_write(D2 + 0x948, struct.pack("<6I", 0x33455653, 0, 0xDEADBEE0, 0, 0, 0))
        self.assertEqual(self.generate(g)[1][4], ("Strike Vel", 1, 0x10F0))

    def test_no_button_for_a_pitched_track(self):
        g = self.rig(kind=0x10); g.drum_header()                    # piano roll (pitched instrument)
        changed, recs = self.generate(g)
        self.assertNotIn(0x10F0, [r[2] for r in recs])
        self.assertEqual(r32(g.u, D2 + 0x948 + 16) & 0xFF, 0xF0, "diag: drum=0, slot=none")

    def test_button_shows_even_if_the_piano_header_ran_last(self):
        g = self.rig(); g.drum_header(); g.call(S.PIANO_HEADER, VIEW)
        changed, recs = self.generate(g)
        self.assertEqual(recs[4][2], 0x10F0)
        self.assertEqual(r32(g.u, D2 + 0x948 + 16) & 0x1FF, 0x141, "diag: drum=1, slot=4, inserted")

    def test_button_toggles_lit_and_the_behaviour(self):
        g = self.rig(); g.drum_header()
        ev = 0x20100000; g.u.mem_write(ev, struct.pack("<HH4I", 0x10F0, 0, 0, 0, 0, 0))
        self.assertEqual(g.call(S.DRUM_EVENT, VIEW, ev), 0, "handled")
        self.assertEqual(self.generate(g)[1][4], ("Strike Vel", 0, 0x10F0), "outline off")
        sv = StrikeVelocity(); sv.STRIKE = D2 + 0x960
        w32(g.u, VIEW + X["DRUM_V_DEF_VEL"], 100); sv.strike(g, 1, 37); sv.tap(g, 4)
        self.assertEqual(g.notes[-1][4] >> 16, 100, "off: tapped step gets the default")
        g.call(S.DRUM_EVENT, VIEW, ev)
        self.assertEqual(self.generate(g)[1][4][1], 1, "on again")

    def test_sequence_tab_press_arrives_at_the_piano_view_object(self):
        g = self.rig(); g.drum_header()
        ev = 0x20100000; g.u.mem_write(ev, struct.pack("<HH4I", 0x10F0, 0, 0, 0, 0, 0))
        self.assertEqual(g.call(S.PIANO_EVENT, VIEW, ev), 0, "handled by the piano-roll event hook")
        self.assertEqual(self.generate(g)[1][4], ("Strike Vel", 0, 0x10F0))

    def test_press_on_a_pitched_track_is_ignored(self):
        g = self.rig(kind=0x10)
        ev = 0x20100000; g.u.mem_write(ev, struct.pack("<HH4I", 0x10F0, 0, 0, 0, 0, 0))
        g.u.reg_write(UC_ARM_REG_SP, STACK); g.u.reg_write(UC_ARM_REG_R0, VIEW); g.u.reg_write(UC_ARM_REG_R1, ev)
        g.u.emu_start(S.PIANO_EVENT | 1, S.PIANO_EVENT + 4, count=200000)
        self.assertEqual(g.u.reg_read(UC_ARM_REG_PC), S.PIANO_EVENT + 4, "went on to stock")

    def test_other_drum_events_go_to_stock(self):
        g = self.rig()
        ev = 0x20100000; g.u.mem_write(ev, struct.pack("<HH4I", 0xCE, 0, 0, 0, 0, 0))
        g.u.reg_write(UC_ARM_REG_SP, STACK); g.u.reg_write(UC_ARM_REG_R0, VIEW); g.u.reg_write(UC_ARM_REG_R1, ev)
        g.u.emu_start(S.DRUM_EVENT | 1, S.DRUM_EVENT + 4, count=200000)
        self.assertEqual(g.u.reg_read(UC_ARM_REG_SP), STACK - 4 - 0x6C, "replayed push {lr}; sub sp, #0x6c")

class StrikeInsert(unittest.TestCase):
    """Notes created by any view (drum Sequence page) through stock's insert 0x0812E070."""
    def rig(self, kind=0x0E):
        g = StrikeButton().rig(kind)
        return g

    def press(self, g, seq, vel, ms, pad=2, tick=True):
        StrikeButton().generate(g)                    # per-pad state exists (old presses don't count)
        g.u.mem_write(D2 + 0x960 + pad, bytes([seq])); g.u.mem_write(D2 + 0x970 + pad, bytes([vel]))
        w32(g.u, S.UI_TICK_MS, ms)
        if tick:
            StrikeButton().generate(g)                # a UI tick sees the strike (stamp)

    def insert(self, g, rec, ms, caller=None):
        w32(g.u, S.UI_TICK_MS, ms)
        at = 0x20110000; g.u.mem_write(at, struct.pack("<6I", *rec))
        g.u.reg_write(UC_ARM_REG_SP, STACK)
        if caller is not None:
            g.u.reg_write(UC_ARM_REG_LR, caller | 1)                # else: the caller set LR (e.g. CurveAttach)
        for i, v in enumerate((S.MODEL, 0x1234, at)):
            g.u.reg_write(UC_ARM_REG_R0 + i, v)
        g.u.emu_start(S.NOTE_INSERT | 1, S.NOTE_INSERT + 4, count=200000)
        self.assertEqual(g.u.reg_read(UC_ARM_REG_SP), STACK - 16 - 0x20, "replayed push + sub")
        return list(struct.unpack("<6I", g.u.mem_read(at, 24)))

    def test_fresh_strike_sets_velocity_and_locks_once(self):
        g = self.rig(); self.press(g, 5, 44, 10000)
        rec = self.insert(g, note(2, nid=0), 10200)
        self.assertEqual((rec[4] >> 16, locks(rec[5])), (44, 1))
        rec = self.insert(g, note(3, nid=0), 10250)
        self.assertEqual((rec[4] >> 16, rec[5]), (100, 0), "a strike is used once")

    def test_sequence_page_velocity_settles_after_the_press(self):
        """BE3.52 on the device: Sequence-page steps got 100 (first-contact pressure 0).
        The page inserts at press time; 60 ms later the settled peak goes into the note."""
        g = self.rig(); self.press(g, 5, 3, 10000, pad=2)          # first contact: barely pressed
        rec = self.insert(g, note(2, pad=7, nid=0), 10005, caller=S.SEQ_PAGE_INSERT)
        g.notes = [rec]
        g.u.mem_write(D2 + 0x970 + 2, bytes([88]))                 # the peak over the next samples
        w32(g.u, S.UI_TICK_MS, 10040); StrikeButton().generate(g)
        self.assertEqual(g.notes[0][4] >> 16, 3, "not yet: still measuring")
        g.log.clear(); w32(g.u, S.UI_TICK_MS, 10070); StrikeButton().generate(g)
        self.assertEqual((g.notes[0][4] >> 16, locks(g.notes[0][5])), (88, 1), "settled velocity, locked")
        self.assertIn("publish", g.log)
        self.assertIn(("copy", 0x1234, S.MODEL + S.MODEL_WORK), g.log, "a copy in stock's working container, not the root")
        g.log.clear(); w32(g.u, S.UI_TICK_MS, 10200); StrikeButton().generate(g)
        self.assertNotIn("publish", g.log, "done once")

    def test_sequence_page_new_press_cancels_the_late_fix(self):
        g = self.rig(); self.press(g, 5, 30, 10000, pad=2)
        rec = self.insert(g, note(2, pad=7, nid=0), 10005, caller=S.SEQ_PAGE_INSERT)
        g.notes = [rec]
        g.u.mem_write(D2 + 0x960 + 2, bytes([6])); g.u.mem_write(D2 + 0x970 + 2, bytes([120]))   # pad hit again
        w32(g.u, S.UI_TICK_MS, 10100); StrikeButton().generate(g)
        self.assertEqual(g.notes[0][4] >> 16, 30, "the other press's velocity is not this note's")

    def test_stale_strike_is_ignored(self):
        g = self.rig(); self.press(g, 5, 44, 10000)
        self.assertEqual(self.insert(g, note(2, nid=0), 10600)[4] >> 16, 100)

    def test_fresh_window_is_500_ms_after_the_tick_that_saw_it(self):
        """P3 review: STRIKE_FRESH_MS pinned at its boundary (first seen at 10000: 10500 fresh, 10501 stale)."""
        for ms, vel in ((10500, 44), (10501, 100)):
            g = self.rig(); self.press(g, 5, 44, 10000)
            self.assertEqual(self.insert(g, note(2, nid=0), ms)[4] >> 16, vel, ms)

    def test_recorded_word_log(self):
        """1.6.8 (BE_REC_WORD_LOG): the black box counts melodic recording inserts (MEL_NOTE_ON) and keeps the
        last nonzero +0x14 stock handed in, before any of our code; other inserts don't count. 1.6.1: off."""
        g = self.rig(0x01)                                        # melodic track
        self.insert(g, note(2, nid=0), 10000, caller=S.SEQ_PAGE_INSERT)
        magic, n, nz, last = struct.unpack("<4I", g.u.mem_read(D2 + 0x1D50, 16))
        if S.module in ("stock_161", "stock_171"):   # 1.7.1: no new runtime diagnostics (BE_REC_WORD_LOG is 1.6.8's)
            self.assertEqual(magic, 0, "no recorded-word log on this base (1.6.1: byte-identical v3.72; 1.7.1: not built)")
            return
        self.assertEqual((magic, n, nz), (0x31574352, 0, 0), "a Sequence-page insert is not a recorded note")
        self.insert(g, note(3, nid=0), 10010, caller=S.MEL_NOTE_ON)
        self.insert(g, note(4, nid=0, word=0x12345678), 10020, caller=S.MEL_NOTE_ON)
        self.assertEqual(struct.unpack("<4I", g.u.mem_read(D2 + 0x1D50, 16)), (0x31574352, 2, 1, 0x12345678))

    def test_pitched_tracks_and_non_notes_untouched(self):
        g = self.rig(kind=0x10); self.press(g, 5, 44, 10000)
        self.assertEqual(self.insert(g, note(2, nid=0), 10100)[4] >> 16, 100)
        g = self.rig(); self.press(g, 5, 44, 10000)
        auto = note(2, nid=0); auto[0] = (auto[0] & ~0xFF) | 2
        self.assertEqual(self.insert(g, auto, 10100), auto)

    def test_step_view_path_is_not_applied_twice(self):
        g = self.rig(); self.press(g, 5, 44, 10000)
        w32(g.u, S.UI_TICK_MS, 10050); g.call(S.STEP_PRESS, VIEW, 2)   # the Step view's press used pad 2's strike
        self.assertEqual(self.insert(g, note(2, nid=0), 10100)[4] >> 16, 100)

    def test_insert_before_any_ui_tick_still_counts_as_fresh(self):
        g = self.rig(); self.press(g, 5, 44, 10000, tick=False)
        self.assertEqual(self.insert(g, note(2, nid=0), 10010)[4] >> 16, 44)

    def test_sequence_page_pads_are_steps(self):
        g = self.rig(); self.press(g, 3, 20, 10000, pad=5); self.press(g, 4, 110, 10000, pad=9)
        self.assertEqual(self.insert(g, note(9, pad=2, nid=0), 10100)[4] >> 16, 110, "step 9 <- pad 9")
        self.assertEqual(self.insert(g, note(21, pad=2, nid=0), 10100)[4] >> 16, 20, "step 21 <- pad 5 (page 2)")

    def test_any_fresh_pad_when_the_position_doesnt_match(self):
        g = self.rig(); self.press(g, 3, 77, 10000, pad=11)
        self.assertEqual(self.insert(g, note(4, pad=2, nid=0), 10100)[4] >> 16, 77)

    def test_insert_uses_the_note_s_own_pad(self):
        g = self.rig(); self.press(g, 5, 44, 10000, pad=2); self.press(g, 7, 99, 10000, pad=6)
        self.assertEqual(self.insert(g, note(12, pad=6, nid=0), 10100)[4] >> 16, 99, "no pad at step 12: drum's pad")
        self.assertEqual(self.insert(g, note(12, pad=2, nid=0), 10100)[4] >> 16, 44)

    def test_off_means_off(self):
        g = self.rig(); self.press(g, 5, 44, 10000)
        w32(g.u, D2 + 0x948 + 4, 1)                   # StrikeSet.off
        self.assertEqual(self.insert(g, note(2, nid=0), 10100)[4] >> 16, 100)

class CurveAttach(unittest.TestCase):
    """M2-1: melodic live recording (FUN_081373EE). Note-on inserts the note with length 0
    (insert returns to 0x081377CE) and binds its pitch to the oldest held, unbound pad;
    note-off sets the length through the model update 0x0812E0CE (returns to
    0x081378F8), which attaches that pad's pressure curve (16 samples/step, tag 0xB7)."""
    BLOCK, SLOT, ON_LR, OFF_LR = 0x20200000, 1056, S.MEL_NOTE_ON | 1, S.MEL_NOTE_OFF | 1

    def rig(self, kind=0x10):                               # melodic (piano roll)
        g = StrikeButton().rig(kind)
        w32(g.u, S.UI_BUMP_CUR, 0x20280000); w32(g.u, S.UI_BUMP_END, 0x203C0000)   # room for the pool
        w32(g.u, D2 + 0x1820 + 4, self.BLOCK); w32(g.u, D2 + 0x1820 + 8, ~self.BLOCK & 0xFFFFFFFF)
        w32(g.u, D2 + 0x1820, 0x31504143)
        g.u.mem_write(D2 + 0x1D60, bytes(0x104))               # binding table: empty
        return g

    def slot(self, g, pad, k, seq, samples, t0=1000, t_end=1056, done=1):
        a = self.BLOCK + (pad * 2 + k) * self.SLOT
        g.u.mem_write(a, struct.pack("<8I", seq, t0, t_end, len(samples), 0, done, 0, 0) + bytes(samples))

    def release(self, g, pad, k):
        w32(g.u, self.BLOCK + (pad * 2 + k) * self.SLOT + 20, 1)

    insert = StrikeInsert.insert                            # the real patched insert entry

    def note_on(self, g, pitch, lr=None):
        g.u.reg_write(UC_ARM_REG_LR, self.ON_LR if lr is None else lr)
        return self.insert(g, [1, 2 * 960, 0, 0, pitch | (90 << 16), 0], 10000)

    def note_off(self, g, pitch, length=960, word=0, lr=None):
        at = 0x20110000
        g.u.mem_write(at, struct.pack("<6I", 1, 2 * 960, length, 7, pitch | (90 << 16), word))
        g.u.reg_write(UC_ARM_REG_SP, STACK)
        for i, v in enumerate((S.MODEL, 0x1234, at)):
            g.u.reg_write(UC_ARM_REG_R0 + i, v)
        g.u.reg_write(UC_ARM_REG_LR, self.OFF_LR if lr is None else lr)
        g.u.emu_start(S.NOTE_UPDATE | 1, S.NOTE_UPDATE + 4, count=200000)
        self.assertEqual(g.u.reg_read(UC_ARM_REG_SP), STACK - 8 - 8, "replayed push + sub")
        return list(struct.unpack("<6I", g.u.mem_read(at, 24)))

    def curve(self, g, h):
        pool, table = r32(g.u, D2 + 0x1840 + 8), r32(g.u, D2 + 0x1840 + 16)
        off = r32(g.u, table + 4 * h)
        n = struct.unpack("<H", g.u.mem_read(pool + off, 2))[0]
        return list(g.u.mem_read(pool + off + 2, n))

    def test_note_on_binds_note_off_attaches(self):
        g = self.rig()
        self.slot(g, 5, 1, 1, [10, 20, 30, 40, 50, 60, 70, 80], done=0)   # pad 5 held
        self.note_on(g, 60)
        self.release(g, 5, 1)
        w = self.note_off(g, 60)[5]
        self.assertEqual((w >> 24, (w >> 3) & 0x3FFF), (0xB7, 1))
        data = self.curve(g, 1)
        self.assertEqual(len(data), 16, "960 ticks = one step = 16 samples")
        self.assertEqual((data[0], data[-1]), (10, 80))
        self.assertEqual(data, sorted(data))
        log = g.u.mem_read(D2 + 0x1880 + 64, 64)
        self.assertEqual(struct.unpack_from("<IHHH", log, 0), (1, 1, 16, 5), "seq, handle, n_out, pad")

    def test_chord_maps_pad_by_pad(self):
        g = self.rig()
        self.slot(g, 5, 1, 1, [100] * 4, t0=1000, done=0)    # pressed first
        self.slot(g, 9, 1, 1, [20] * 4, t0=1004, done=0)     # pressed 4 ms later
        self.note_on(g, 60); self.note_on(g, 64)               # note-ons in press order
        self.release(g, 5, 1); self.release(g, 9, 1)
        w64 = self.note_off(g, 64)[5]; w60 = self.note_off(g, 60)[5]   # released in any order
        self.assertEqual(self.curve(g, (w64 >> 3) & 0x3FFF)[0], 20, "pitch 64 <- pad 9")
        self.assertEqual(self.curve(g, (w60 >> 3) & 0x3FFF)[0], 100, "pitch 60 <- pad 5")

    def test_unbound_note_off_takes_the_latest_release(self):
        g = self.rig()
        self.slot(g, 1, 1, 1, [5, 5], t_end=2000)
        self.slot(g, 9, 1, 1, [99, 99], t_end=3000)
        w = self.note_off(g, 62)[5]
        self.assertEqual(self.curve(g, (w >> 3) & 0x3FFF)[0], 99)

    def test_other_callers_and_drum_tracks_get_no_curve(self):
        g = self.rig()
        self.slot(g, 5, 1, 1, [10, 20])
        self.assertEqual(self.note_off(g, 60, lr=0x08159001)[5], 0, "not the recording note-off")  # addr-ok: harness
        g = self.rig(kind=0x0E)
        self.slot(g, 5, 1, 1, [10, 20])
        self.assertEqual(self.note_off(g, 60)[5], 0, "drum track")

    def test_condition_and_locks_kept_alongside_the_curve(self):
        g = self.rig()
        self.slot(g, 5, 1, 1, [10, 20])
        w = self.note_off(g, 60, word=(0xB6 << 24) | (12 << 17) | 1)[5]
        self.assertEqual((w >> 24, (w >> 17) & 0x7F, w & 7), (0xB7, 12, 1))

def encode_curve(data):
    """The sidecar encoding (diag_shared.h): literals, runs, two packed deltas."""
    out, prev, i = [], None, 0
    while i < len(data):
        v, run = data[i], 0
        while prev is not None and i + run < len(data) and data[i + run] == prev and run < 64:
            run += 1
        if run:
            out.append(0x80 | (run - 1)); i += run; continue
        if prev is not None and i + 1 < len(data):
            d1, d2 = v - prev, data[i + 1] - v
            if -4 <= d1 <= 3 and -4 <= d2 <= 3:
                out.append(0xC0 | ((d1 + 4) << 3) | (d2 + 4)); prev = data[i + 1]; i += 2; continue
        out.append(v); prev = v; i += 1
    return bytes(out)


def sidecar(curves):
    blob = b"BNTC" + struct.pack("<HH", 1, len(curves))
    for c in curves:
        enc = encode_curve(c) if isinstance(c, list) else c[1]
        blob += struct.pack("<HH", len(c) if isinstance(c, list) else c[0], len(enc)) + enc
    return blob


class SidecarLoad(unittest.TestCase):
    """M2-3b: a project's curve notes get their curves back from ...\curves.bnt. The
    document reader (0x08130A18) remembers the path; the first curve note decodes
    the sidecar into the pool; index i -> handle base + i - 1."""
    PATH = 0x20140000
    CURVES = [[10, 11, 12, 13, 13, 13, 13, 40, 41, 42], [5] * 30, list(range(0, 64)) + list(range(64, 0, -1))]

    def rig(self, project=r"\Projects\H\project.xml", files=None):
        g = Rig()
        w32(g.u, S.UI_BUMP_CUR, 0x20280000); w32(g.u, S.UI_BUMP_END, 0x203C0000)   # room for the pool
        g.u.mem_write(D2 + 0x1E80, bytes(0xB8))                    # load state: empty
        g.files = files if files is not None else {r"\Projects\H\curves.bnt": sidecar(self.CURVES)}
        g.u.mem_write(self.PATH, project.encode() + bytes(1))
        g.u.reg_write(UC_ARM_REG_R0, self.PATH); g.u.reg_write(UC_ARM_REG_SP, STACK)
        g.u.emu_start(S.DOC_READ | 1, S.DOC_READ + 4, count=200000)  # the reader's entry: path remembered
        self.assertEqual(g.u.reg_read(UC_ARM_REG_SP), STACK - 36, "replayed push.w {r4-r11, lr}")
        return g

    def test_plugin_files_leave_the_load_state_alone(self):
        """P3 (1.7.1, BE_DOC_SKIP_PLUGINS): stock 1.7.1's document reader also reads /Plugins/loaded.xml and
        /Plugins/index.xml (after a project load, and by their own commands). Those leave LOADSTATE as the project left
        it (doc_seq, path, the sidecar's base / count), so 'a project was read' still sees the project. 1.6.x: every
        document is remembered, as before (byte-identical)."""
        g = self.rig()
        before = bytes(g.u.mem_read(D2 + 0x1E80, 0xB8))
        for path in ("/Plugins/index.xml", "/plugins/LOADED.XML", r"\Plugins\index.xml", "0:/Plugins/loaded.xml"):
            g.u.mem_write(self.PATH, path.encode() + bytes(1))
            g.u.reg_write(UC_ARM_REG_R0, self.PATH); g.u.reg_write(UC_ARM_REG_SP, STACK)
            g.u.emu_start(S.DOC_READ | 1, S.DOC_READ + 4, count=200000)
            after = bytes(g.u.mem_read(D2 + 0x1E80, 0xB8))
            if S.module == "stock_171":
                self.assertEqual(after, before, path)
            else:
                self.assertNotEqual(after, before, f"{path}: remembered on this base")
                return
        g.u.mem_write(self.PATH, b"/Projects/B/project.xml" + bytes(1))
        g.u.reg_write(UC_ARM_REG_R0, self.PATH); g.u.reg_write(UC_ARM_REG_SP, STACK)
        g.u.emu_start(S.DOC_READ | 1, S.DOC_READ + 4, count=200000)
        self.assertEqual(r32(g.u, D2 + 0x1E80 + 4), r32(self.rig().u, D2 + 0x1E80 + 4) + 1, "the next project is counted")

    def test_a_project_in_a_folder_named_plugins_is_a_project(self):
        """P3 review: only the card root's /Plugins/ is stock's; a project saved as 'Plugins' (/Projects/Plugins/...) is
        counted and loads its own sidecar (the first filter matched /plugins/ anywhere: this project kept the previous
        project's LOADSTATE and curves)."""
        proj = r"\Projects\Plugins\project.xml"
        g = self.rig(project=proj, files={r"\Projects\Plugins\curves.bnt": sidecar(self.CURVES)})
        self.assertEqual(r32(g.u, D2 + 0x1E80 + 4), r32(self.rig().u, D2 + 0x1E80 + 4), "counted like any project")
        self.assertEqual(cstr(g.u, D2 + 0x1E80 + 24), proj, "LOADSTATE holds this project's path")
        w = (0xB7 << 24) | (1 << 3)                                  # curve note, sidecar index 1
        self.assertEqual(self.load(g, w) >> 24, 0xB7, "its own sidecar's curve attached")
        self.assertIn(r"\Projects\Plugins\curves.bnt", g.opened)

    def load(self, g, word):
        sp = STACK - 0x100
        g.attrs = {"be_step_v1": word}
        g.u.mem_write(sp + 0x24, struct.pack("<6I", *note(0))); w32(g.u, sp + 0x3C, 0xABCD)
        g.u.reg_write(UC_ARM_REG_R4, NODE); g.u.reg_write(UC_ARM_REG_SP, sp)
        g.u.emu_start(S.STEP_LOAD_SITE | 1, S.STEP_LOAD_SITE + 4, count=2000000)
        return r32(g.u, sp + 0x24 + 20)

    def curve(self, g, h):
        pool, table = r32(g.u, D2 + 0x1840 + 8), r32(g.u, D2 + 0x1840 + 16)
        off = r32(g.u, table + 4 * h)
        n = struct.unpack("<H", g.u.mem_read(pool + off, 2))[0]
        return list(g.u.mem_read(pool + off + 2, n))

    def test_round_trip(self):
        g = self.rig()
        w2 = self.load(g, (0xB7 << 24) | (6 << 17) | (2 << 3) | 1)   # index 2, condition 6, velocity lock
        base = r32(g.u, D2 + 0x1E80 + 12)
        self.assertEqual((w2 >> 24, (w2 >> 17) & 0x7F, w2 & 7), (0xB7, 6, 1))
        self.assertEqual((w2 >> 3) & 0x3FFF, base + 1, "index 2 -> base + 1")
        for i, c in enumerate(self.CURVES):
            self.assertEqual(self.curve(g, base + i), c, f"curve {i + 1} decoded exactly")
        w1 = self.load(g, (0xB7 << 24) | (1 << 3))
        self.assertEqual((w1 >> 3) & 0x3FFF, base, "index 1 -> base; the file was read once")
        self.assertEqual(g.opened.count(r"\Projects\H\curves.bnt"), 1)
        self.assertEqual(r32(g.u, D2 + 0x1E80 + 20), 4, "status ok")

    def test_each_project_load_starts_the_pool_over(self):
        """M2-4: v3.37 and earlier appended every load's curves after the previous
        project's (base 1, then 4, 7, ...); now each project load starts at handle 1."""
        g = self.rig()
        self.load(g, (0xB7 << 24) | (1 << 3))
        first = (r32(g.u, D2 + 0x1E80 + 12), r32(g.u, D2 + 0x1840 + 12), r32(g.u, D2 + 0x1840 + 20))
        for _ in range(3):                                          # load the project again
            g.u.mem_write(D2 + 0x1E80 + 4, bytes(16))
            g.u.reg_write(UC_ARM_REG_R0, self.PATH); g.u.reg_write(UC_ARM_REG_SP, STACK)
            g.u.emu_start(S.DOC_READ | 1, S.DOC_READ + 4, count=200000)
            w = self.load(g, (0xB7 << 24) | (2 << 3))
            again = (r32(g.u, D2 + 0x1E80 + 12), r32(g.u, D2 + 0x1840 + 12), r32(g.u, D2 + 0x1840 + 20))
            self.assertEqual(again, first, "base handle, pool used, next handle: as after the first load")
            self.assertEqual(self.curve(g, (w >> 3) & 0x3FFF), self.CURVES[1])

    def test_missing_sidecar_keeps_condition_and_locks(self):
        g = self.rig(files={})
        w = self.load(g, (0xB7 << 24) | (6 << 17) | (1 << 3) | 1)
        self.assertEqual((w >> 24, (w >> 17) & 0x7F, w & 7), (0xB6, 6, 1), "no curve; condition + lock kept")
        self.assertEqual(r32(g.u, D2 + 0x1E80 + 20), 2)

    def test_track_settings_load_with_the_project(self):
        trailer = b"TRKS" + struct.pack("<H", 16) + bytes([0, 1] + [0] * 14) + bytes([2, 1] + [0] * 14)
        g = self.rig(files={r"\Projects\H\curves.bnt": sidecar(self.CURVES) + trailer})
        g.u.mem_write(D2 + 0x1F40, struct.pack("<II", 0x32544541, 1) + bytes([1] * 32))   # previous project's
        self.load(g, 0)                                       # any note: the sidecar loads
        at = bytes(g.u.mem_read(D2 + 0x1F40 + 8, 32))
        self.assertEqual((at[0], at[1], at[16], at[17]), (0, 1, 2, 1), "rec/out from the sidecar")
        self.assertEqual(at[2:16], bytes(14), "others back to defaults")

    def test_modulation_settings_load_with_the_project(self):
        """F2a: the MODS chunk after TRKS restores each track's ModTrack; a project
        without one leaves nothing from the previous project."""
        CFGB, HEAD, MAG = 0xC6200000, D2 + 0x1FC0, 0x37444F4D  # addr-ok: harness
        rec = bytearray(232); rec[0] = 4; rec[6:8] = struct.pack("<H", 700)      # LFO 1: Sine, depth 700
        trailer = (b"TRKS" + struct.pack("<H", 16) + bytes(32) + b"MODS" + struct.pack("<HH", 8, 232)
                   + bytes(232) + bytes(rec) + bytes(232 * 6))
        for files, want in (({r"\Projects\H\curves.bnt": sidecar(self.CURVES) + trailer}, (4, 700)),
                            ({r"\Projects\H\curves.bnt": sidecar(self.CURVES)}, (4, 1000))):
            g = self.rig(files=files)
            g.u.mem_map(S.EXT_POOL_END, 0x400000)
            g.u.mem_write(CFGB, struct.pack("<3I", MAG, 1, 2) + bytes([9]) * (8 * 232))   # previous project's
            g.u.mem_write(HEAD, struct.pack("<8I", MAG, 1, CFGB, ~CFGB & 0xFFFFFFFF, 2, 0, 0, 0))
            self.load(g, 0)
            t1 = bytes(g.u.mem_read(CFGB + 12 + 232, 8))
            self.assertEqual((t1[0], struct.unpack_from("<H", t1, 6)[0]), want)
            t0 = bytes(g.u.mem_read(CFGB + 12, 232))
            if want == (4, 1000):                             # no MODS: defaults, no routing
                self.assertEqual((t0[0], struct.unpack_from("<H", t0, 6)[0]), (4, 1000), "track 0: defaults (Sine, full depth)")
            else:                                             # MODS: exactly what the file holds
                self.assertEqual(t0, bytes(232), "track 0 as saved")
            self.assertEqual(t0[40:], bytes(192), "track 0: no routing")
            self.assertEqual(r32(g.u, CFGB + 8) % 2, 0, "seq even after the load")

    def test_note_mod_settings_load_with_the_project(self):
        """F5: the NMOD chunk after MODS restores each track's Note Mod; an older
        sidecar (MODS only) loads with Note Mod off (the defaults)."""
        CFGB, HEAD, MAG = 0xC6200000, D2 + 0x1FC0, 0x37444F4D  # addr-ok: harness
        NM = CFGB + 12 + 8 * 232
        base = b"TRKS" + struct.pack("<H", 16) + bytes(32) + b"MODS" + struct.pack("<HH", 8, 232) + bytes(8 * 232)
        rec = struct.pack("<4B2HB3x", 8, 1, 3, 1, 0, 600, 2)                       # Random, synced, 1/2, Triggered, 60 %, 3 Oct
        nmod = b"NMOD" + struct.pack("<HH", 8, 12) + bytes(12) * 3 + rec + bytes(12) * 4
        for trailer, want in ((base + nmod, (8, 1, 3, 1, 0, 600, 2)), (base, (4, 0, 0, 0, 400, 0, 0))):
            g = self.rig(files={r"\Projects\H\curves.bnt": sidecar(self.CURVES) + trailer})
            g.u.mem_map(S.EXT_POOL_END, 0x400000)
            g.u.mem_write(CFGB, struct.pack("<3I", MAG, 1, 2) + bytes([9]) * (8 * 232 + 8 * 12))   # previous project's
            g.u.mem_write(HEAD, struct.pack("<8I", MAG, 1, CFGB, ~CFGB & 0xFFFFFFFF, 2, 0, 0, 0))
            self.load(g, 0)
            self.assertEqual(struct.unpack("<4B2HB3x", g.u.mem_read(NM + 12 * 3, 12)), want)
            self.assertEqual(struct.unpack("<4B2HB3x", g.u.mem_read(NM, 12))[5], 0, "track 0: off")

    def test_loading_never_walks_the_track_model(self):
        """v3.30 published AT destinations at the first note of a load, walking the
        model's track list while stock was rebuilding it: restart loop on autoload."""
        g = self.rig()
        g.model_calls = 0
        self.load(g, (0xB7 << 24) | (1 << 3)); self.load(g, 0)
        self.assertEqual(g.model_calls, 0, "no track-model calls during a load")
        self.assertEqual(r32(g.u, D2 + 0x1F80), 0, "M7 table cleared: defaults until published")
        self.assertEqual(r32(g.u, D2 + 0x1F40 + 40), 1, "publish pending")

    def test_project_without_sidecar_resets_settings(self):
        g = self.rig(files={})
        g.u.mem_write(D2 + 0x1F40, struct.pack("<II", 0x32544541, 1) + bytes([1] * 32))
        self.load(g, 0)
        self.assertEqual(bytes(g.u.mem_read(D2 + 0x1F40 + 8, 32)), bytes(32))

    def test_patch_documents_never_open_a_sidecar(self):
        g = self.rig(project=r"\Patches\P\patch.xml")
        self.load(g, (0xB7 << 24) | (1 << 3))
        self.assertEqual(g.opened, [])
        self.assertEqual(r32(g.u, D2 + 0x1E80 + 20), 1)

    def test_damaged_curve_plays_nothing_others_load(self):
        bad = (8, bytes([0x10, 0xFF, 0xFF, 0xFF]))               # deltas run below 0
        g = self.rig(files={r"\Projects\H\curves.bnt": sidecar([self.CURVES[0], bad, self.CURVES[2]])})
        self.load(g, (0xB7 << 24) | (1 << 3))
        base = r32(g.u, D2 + 0x1E80 + 12)
        self.assertEqual(self.curve(g, base), self.CURVES[0])
        self.assertEqual(self.curve(g, base + 1), [], "damaged: empty, plays nothing")
        self.assertEqual(self.curve(g, base + 2), self.CURVES[2])


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0], "-v"])

