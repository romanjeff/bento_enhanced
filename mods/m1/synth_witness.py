# SPDX-License-Identifier: GPL-3.0-or-later
"""P4 (docs/plan-171-port.md, "P4 as built"): stock-derived witnesses for the analog group (the Wavetable synth engine:
dsp/analog*.cpp, dsp/wt_*.cpp, m4_synth.c and build.py's m7_dsp / synth_ui / fmenv_connect wrappers).

Every stock struct offset, frame slot, event id, template bound and stock constant the analog code names is read back
here from the base image's own code, and the build refuses unless the table (or the C literal) says the same: the P1 / P3
lesson (a value that compiles and passes every emulated suite can still be wrong on the device when stock's compiler moved
a register, a frame slot or a field). derive() searches inside each function for an ordered run of instruction shapes
(so a moved instruction is found, a changed one refuses), never at a fixed offset where 1.6.8 and 1.7.1 differ.

derive(img, s, here) -> {name: value} (table names, plus "shim.*" values build.py uses directly: the frame slots its
wrappers read, the FM Env voice registers, the template's bound form) and raises Refused on a shape it does not
recognise; check(img, s, here, settings) compares the table names with the table and the C literals with the sources.
"""
import re
import struct

import step_witness as sw
from step_witness import Refused, BASE

# Table names derive() reads (build.py adds them to GROUP_NAMES["analog"]): the anchors it starts from, the names it
# measures (MEASURED: check() refuses unless derive() returned exactly these, so a witness that is lost or skipped refuses
# the build instead of shipping the table's value unchecked; P4 review) and our keys (checked absent from stock's registry).
ANCHORS = ("WT_OSC_RENDER", "WT_KERNEL", "WT_NOTE_START", "WT_OSC_PROPERTY", "WT_OSC_CONNECT", "WT_VOICE_ALLOC", "WT_VOICE_OSC1",
         "WT_OSC_VT_SLOT", "SUB_VT_SLOT", "SUB_RENDER", "PARAM_VALUE", "LEVEL_CURVE", "SMOOTH_SET", "SMOOTH_APPLY", "MIX_INTO",
         "SCRATCH_PTR", "SCRATCH_SIZE", "BUF_FRAMES", "NOTE_OCT", "OCT_RATIO", "FMENV_IDX_TBH", "FMENV_SUB_TBH",
         "PROP_TEMPLATE", "PROP_TEMPLATE_CMP_A", "PROP_TEMPLATE_CMP_B", "PROP_TEMPLATE_LAST", "PROP_TEMPLATE_LIT_A",
         "PROP_TEMPLATE_LIT_B", "SYNTH_VIEW_TICK", "SYNTH_VIEW_TICK_SLOT", "SYNTH_VIEW_NOTIFY", "SYNTH_ROW_SHOW",
         "PAGE_KEYS_COPY", "M4_MEMCPY", "PANE_TEXT_1", "PANE_TEXT_3", "PANE_TEXT_5", "PANE_TEXT_6", "PANE_TITLE_SITE",
         "SLOT_TITLE", "CONTEXT_GET", "BROWSE_POST_SITE", "UI_POST", "OBJ_TYPE", "VALUE_TEXT_1", "VALUE_TEXT_2", "VALUE_TEXT_3",
         "ENC_POS_SET", "WT_PANE_PAINT", "WT_PANE_PAINT_SLOT", "GFX_FILL", "WIDGET_PAINT_KIDS", "MX_SRC_VALID", "MX_SRC_NAME",
         "MX_WT_ROWS_SITE", "MX_WT_ROWS", "MX_WT_SRC_LIT", "PR_LANE_TOGGLE", "NODE_CLONE", "OBJ_HANDLE_CTR",
         "UI_BUMP_ALLOC", "REG_BUILD", "REGISTRY", "REG_KEYS", "EV_ENCODER", "MODEL_CHILD_EDIT", "SET_PROPERTY", "LOAD_RING")
MEASURED = ("OSC_KERNEL", "OSC_DETUNE_MILLI", "OSC_OCTAVES", "OSC_PITCH_PARAM", "OSC_NOTE", "OSC_POSITION_PARAM",
         "OSC_LEVEL_PARAM", "OSC_SMOOTH", "OSC_MOVING", "OSC_RATE_DIV", "OSC_POSITION", "OSC_RATE", "OSC_RESET_FLAG",
         "OSC_KFRAC", "OSC_KIDX", "OSC_KLEN", "PARAM_ORDER", "PARAM_COUNT", "PARAM_CACHE", "SUB_DETUNE", "SUB_FINE_MILLI",
         "SUB_NOTE", "SUB_PITCH_PARAM", "SUB_OCT_DIV", "SUB_PW_PARAM", "SUB_CORE", "VOICE_WT1", "VOICE_WT2", "VOICE_SUB",
         "VOICE_OSC1_PTR", "ROOT_HANDLE", "BUF_CAPACITY", "MSG_KEY", "MSG_VALUE", "KEY_WT_OSC_RESET", "KEY_FILENAME",
         "SYNTH_VIEW_KEYS", "VIEW_WT_PANE", "WT_PANE_STRIDE", "WT_PANE_HINT", "VIEW_PANE_TITLE", "PANE_TITLE_STRIDE",
         "WT_PANE_FLAGS", "WT_PANE_REDRAW", "SYNTH_VIEW_SHOWN", "SYNTH_SHOWN_ROW", "SYNTH_VIEW_HANDLES", "SYNTH_SLOT0",
         "SYNTH_SLOT_STRIDE", "SLOT_HANDLE", "SLOT_STEP", "SLOT_STEP_LAST", "SLOT_KEY", "SLOT_CUR", "SLOT_VALUE",
         "STEP_INDEX", "WIDGET_PARENT", "WIDGET_HIDDEN", "EV_ROW_REFRESH", "EV_SYN_BUILD", "EV_ROW_SHOW", "EV_SEL_OSC",
         "EV_WT_BROWSE", "EV_MX_ROUTE", "MXV_TYPE", "MXV_SRC_N", "MXV_SRC_LIST", "TYPE_WAVETABLE", "NODE_CHILDREN",
         "NODE_CHILD_N", "NODE_CHILD_CAP", "OBJ_HANDLE", "TYPE_WT_OSC",
            # P4 review: values the image uses that had only a reviewer's record (literal count, expected_values) behind them
            "ENGINE_PTR", "GFX_FRAME", "M4_TICK_MS", "LOAD_RING_IDX", "LOAD_RING_VALUES", "LOAD_RING_START")
OUR_KEYS = ("KEY_OSC_TYPE", "KEY_OSC_SHAPE", "KEY_OSC_SYNC", "KEY_OSC_GLIDE", "KEY_OSC_SUBFM", "KEY_OSC_FM12",
            "KEY_OSC_FMATK", "KEY_OSC_FMDEC")
READS = ANCHORS + MEASURED + OUR_KEYS
M4_VECTORS = 0x08100000              # the M4 image half's vector table (build.AUX_END; build.py reads its sp word there too)
NUM = r"(#-?0x[0-9a-f]+|#-?\d+)"


def _n(t):
    return int(t.lstrip("#"), 0)


class Code(sw.Code):
    def fail(self, msg):
        raise Refused(f"synth witness ({self.label}): {msg}")

    def run(self, at, n, steps, what):
        """Match an ordered run of instruction shapes in the code from `at` (n bytes): steps are (regex, name) with one
        capture group (the immediate, or a register; name None = only located) or ("bl", target) (the next bl / b.w goes
        there). Each step is searched from where the last one matched. -> ({name: value}, [matched insns])."""
        ins, k, got, hits = self.ins(at, n), 0, {}, []
        for pat, name in steps:
            while k < len(ins):
                i = ins[k]
                k += 1
                t = self.txt(i)
                if pat == "bl":
                    if i.mnemonic in ("bl", "b.w") and re.fullmatch(r"#0x[0-9a-f]+", i.op_str) and _n(i.op_str) == name:
                        hits.append(i)
                        break
                    if i.mnemonic in ("bl", "blx"):
                        self.fail(f"{what}: expected bl {name:#x}, stock calls {t} at {i.address:#x} first")
                    continue
                m = re.fullmatch(pat, t)
                if m:
                    if name:
                        v = m.group(1)
                        v = _n(v) if v.startswith("#") else v
                        if name in got and got[name] != v:
                            self.fail(f"{what}: {name} read as {got[name]} and {v}")
                        got[name] = v
                    hits.append(i)
                    break
            else:
                self.fail(f"{what}: no '{pat if pat != 'bl' else f'bl {name:#x}'}' after "
                          f"{hits[-1].address if hits else at:#x} (stock's shape changed)")
        return got, hits

    def word(self, a):
        return self.u32(a)

    def ins_to(self, end, span):
        """The instructions in [end - span, end) from the earliest start whose linear decode lands exactly on end (a
        window that starts inside a 32-bit instruction or a literal pool resynchronises, or is skipped)."""
        for start in range(end - span, end, 2):
            got = self.ins(start, end - start)
            if got and got[-1].address + got[-1].size == end:
                return got
        self.fail(f"no instruction boundary at {end:#x}")

    def bl_target(self, i):
        return _n(i.op_str) if i.mnemonic in ("bl", "b.w") else None

    def splits(self, ins, reg, base_reg):
        """Sum the add.w / adds / addw immediates that build reg from base_reg in a straight run (reg = base + k)."""
        k, have = 0, False
        for i in ins:
            t = self.txt(i)
            m = re.fullmatch(rf"(?:add\.w|addw) {reg}, {base_reg}, {NUM}", t)
            if m:
                k, have = _n(m.group(1)), True
                continue
            m = re.fullmatch(rf"(?:adds|add\.w|addw) {reg}(?:, {reg})?, {NUM}", t)
            if m and have:
                k += _n(m.group(1))
        return k if have else None


def sources(here):
    """The C literals of the analog sources that stock's code must agree with (they are not table entries: stock-derived
    constants the DSP keeps as #defines; a base that differs refuses here and they become entries then)."""
    text = "".join((here / p).read_text() for p in ("dsp/analog.h", "dsp/analog.cpp", "synth_shared.h"))
    def d(name):
        m = re.search(rf"^#define {name} (0x[0-9A-Fa-f]+|\d+)u?\b", text, re.M)
        if not m:
            raise Refused(f"synth witness: no #define {name} in the analog sources")
        return int(m.group(1), 0)
    return {n: d(n) for n in ("X2_SLOTS", "X2_VOICE_BYTES", "X2_ROOT_BYTES", "X2_VOICES", "ROOT_VOICES", "FMENV_SLACK_END",
                              "AN_AREA", "WT_MIPS")}


def derive(img, s, here):
    c = Code(img, s.label)
    out = {}
    def put(name, v, where):
        if name in out and out[name] != v:
            c.fail(f"{name}: {where} reads {v:#x}, an earlier witness {out[name]:#x}")
        out[name] = v

    # ---- M7: the Wavetable oscillator's render (S_WT_OSC_RENDER): the fields analog.cpp reads / writes, in stock's order,
    # and the helpers it calls (their order is the ABI analog.cpp copies)
    R = "r4"
    got, hits = c.run(s.WT_OSC_RENDER, 0x150, [
        (rf"add\.w sl, {R}, {NUM}", "OSC_SMOOTH"), ("bl", s.BUF_FRAMES),
        (rf"vldr s15, \[{R}, {NUM}\]", "OSC_DETUNE_MILLI"), (rf"vldr s14, \[{R}, {NUM}\]", "OSC_OCTAVES"),
        (rf"add\.w r0, {R}, {NUM}", "OSC_PITCH_PARAM"), ("bl", s.PARAM_VALUE),
        (rf"ldr r3, \[{R}, {NUM}\]", "OSC_NOTE"), ("bl", s.NOTE_OCT), ("bl", s.OCT_RATIO),
        (rf"vldr s15, \[{R}, {NUM}\]", "OSC_RATE_DIV"), (rf"add\.w r0, {R}, {NUM}", "OSC_POSITION_PARAM"), ("bl", s.PARAM_VALUE),
        (rf"add\.w r0, {R}, {NUM}", "OSC_LEVEL_PARAM"), ("bl", s.PARAM_VALUE), ("bl", s.LEVEL_CURVE),
        (rf"add\.w r0, {R}, {NUM}", "OSC_SMOOTH"), ("bl", s.SMOOTH_SET),
        (rf"vstr s16, \[{R}, {NUM}\]", "OSC_RATE"), (rf"str r5, \[{R}, {NUM}\]", "OSC_POSITION"),
        (rf"ldr\.w r3, \[{R}, {NUM}\]", "OSC_MOVING"), ("bl", s.SCRATCH_PTR), ("bl", s.SCRATCH_SIZE),
        (rf"add\.w r0, {R}, {NUM}", "OSC_KERNEL"), ("bl", s.WT_KERNEL), ("bl", s.SMOOTH_APPLY), ("bl", s.MIX_INTO)],
        "WT_OSC_RENDER")
    for k, v in got.items():
        put(k, v, "WT_OSC_RENDER")
    if [h for h in hits if h.mnemonic == "bl" and c.bl_target(h) == s.WT_KERNEL] and \
            len(c.callers(s.WT_KERNEL, 0x08040000, 0x080E0000)) != 1:
        c.fail("WT_KERNEL has another caller than WT_OSC_RENDER")
    # note start: the reset flag, the kernel area, the reset's stores (only above the Analog area: kernel + AN_AREA ..)
    got, hits = c.run(s.WT_NOTE_START, 0x30, [(r"ldrb\.w r1, \[r0, " + NUM + r"\]", "OSC_RESET_FLAG"),
                                               (r"add\.w r0, r0, " + NUM, "OSC_KERNEL"), (r"bl (#0x[0-9a-f]+)", "reset")],
                      "WT_NOTE_START")
    put("OSC_RESET_FLAG", got["OSC_RESET_FLAG"], "WT_NOTE_START"); put("OSC_KERNEL", got["OSC_KERNEL"], "WT_NOTE_START")
    k = out["OSC_KERNEL"]
    reset = c.body(got["reset"], 0x40)
    stores = []
    for i in reset:
        t = c.txt(i)
        if i.mnemonic.startswith("str"):
            m = re.search(r"\[r0, " + NUM + r"\]$", t)
            if not m:
                c.fail(f"kernel reset {i.address:#x}: '{t}' is not a store to the kernel state")
            stores.append((i, _n(m.group(1))))
        if t == "bx lr":
            break
    offs = [o for _, o in stores]
    an_area = sources(here)["AN_AREA"]
    if not stores or min(offs) < an_area:
        c.fail(f"the kernel reset writes kernel + {min(offs or [0]):#x}, inside the Analog area (kernel + 0 .. + {an_area:#x})")
    st = [(c.txt(i), o) for i, o in stores]
    put("OSC_KFRAC", k + st[0][1], "kernel reset (first store: the fraction)")
    if not st[1][0].startswith("str.w") or c.txt(stores[0][0]).split(",")[0] != st[1][0].split(",")[0]:
        c.fail(f"kernel reset: '{st[1][0]}' is not the index store")
    put("OSC_KIDX", k + st[1][1], "kernel reset (second store: the index)")
    last = [x for x in st if x[0].startswith("strd")]
    if len(last) != 2:
        c.fail(f"kernel reset: {len(last)} strd, expected 2 (min/serial, then step / length)")
    put("OSC_KLEN", k + last[1][1] + 4, "kernel reset (the second strd's second word: the length)")
    # set property: the message layout, the key switch (none of our keys handled) and the reset flag's case
    p = c.ins(s.WT_OSC_PROPERTY, 0x20)
    m = re.fullmatch(r"ldrh r3, \[r1, " + NUM + r"\]", c.txt(p[0]))
    if not m:
        c.fail(f"WT_OSC_PROPERTY starts '{c.txt(p[0])}', not ldrh r3, [r1, #key]")
    put("MSG_KEY", _n(m.group(1)), "WT_OSC_PROPERTY")
    got, hits = c.run(s.WT_OSC_PROPERTY, 0x20, [(r"cmp r3, " + NUM, "single"), (r"subs r3, " + NUM, "lo"),
                                                 (r"cmp r3, " + NUM, "n"), (r"tbb \[pc, r3\]", None)], "WT_OSC_PROPERTY switch")
    lo, n, tbb = got["lo"], got["n"], hits[-1]
    handled = {got["single"]} | set(range(lo, lo + n + 1))
    bad = [k_ for k_ in OUR_KEYS if getattr(s, k_) in handled]
    if bad:
        c.fail(f"WT_OSC_PROPERTY handles {bad} (its switch: {got['single']:#x}, {lo:#x}..{lo + n:#x})")
    case = c.table_branch(tbb, s.KEY_WT_OSC_RESET - lo)
    got2, _ = c.run(case, 0x10, [(r"ldr r3, \[r1, " + NUM + r"\]", "MSG_VALUE"), (r"strb\.w r3, \[r0, " + NUM + r"\]", "OSC_RESET_FLAG")],
                    "WT_OSC_PROPERTY's KEY_WT_OSC_RESET case")
    put("MSG_VALUE", got2["MSG_VALUE"], "WT_OSC_PROPERTY"); put("OSC_RESET_FLAG", got2["OSC_RESET_FLAG"], "WT_OSC_PROPERTY")
    put("KEY_WT_OSC_RESET", s.KEY_WT_OSC_RESET, "WT_OSC_PROPERTY's strb case")
    # the modulated parameter (PARAM_VALUE): count, order bytes, cached result
    got, _ = c.run(s.PARAM_VALUE, 0xC0, [(r"ldr r3, \[r0, " + NUM + r"\]", "PARAM_COUNT"), (r"cmp r3, #0", None),
                                         (r"ldrb\.w r2, \[r0, " + NUM + r"\]", "PARAM_ORDER"),
                                         (r"vstr s0, \[r0, " + NUM + r"\]", "PARAM_CACHE"), (r"bx lr", None)], "PARAM_VALUE")
    for k_, v in got.items():
        put(k_, v, "PARAM_VALUE")
    # connect: stock's slot count (analog.cpp X2_SLOTS) at PARAM_CONNECT, WT_OSC_CONNECT's tail call
    got, hits = c.run(s.WT_OSC_CONNECT, 0x40, [(r"cmp r2, #0xc4", None), (r"cmp r2, #0xc9", None), (r"mov r2, r3", None),
                                               (r"adds r0, " + NUM, "pos"), (r"b\.w (#0x[0-9a-f]+)", "connect")], "WT_OSC_CONNECT")
    put("OSC_POSITION_PARAM", got["pos"], "WT_OSC_CONNECT's key 0xC9 arm")
    pc = c.ins(got["connect"], 4)
    m = re.fullmatch(r"cmp r2, " + NUM, c.txt(pc[0])) if pc else None
    if not m:
        c.fail(f"PARAM_CONNECT {got['connect']:#x} does not start cmp r2, #slots - 1")
    out["src.X2_SLOTS"] = _n(m.group(1)) + 1
    # the Wavetable root ctor: voice layout, the voice's allocation (and the pool's 32 B rounding), the root's voices
    o1 = s.WT_VOICE_OSC1
    got, hits = c.run(o1, 0x20, [(r"addw r7, r4, " + NUM, "VOICE_WT1"), (r"addw r6, r4, " + NUM, "VOICE_WT2"),
                                 (r"mov r0, r7", None), (r"bl (#0x[0-9a-f]+)", "osc_ctor"), (r"mov r0, r6", None),
                                 (r"bl (#0x[0-9a-f]+)", "osc_ctor"), (r"add\.w r3, r4, " + NUM, "VOICE_SUB"),
                                 (r"strd r7, r6, \[r4, " + NUM + r"\]", "VOICE_OSC1_PTR"), (r"str\.w r3, \[r4, " + NUM + r"\]", "sub_ptr")],
                      "WT_VOICE_OSC1")
    if hits[0].address != o1 or got["sub_ptr"] != got["VOICE_OSC1_PTR"] + 8:
        c.fail("WT_VOICE_OSC1: the ctor's oscillator pointers are not WT1, WT2, sub in a row at the site")
    for k_ in ("VOICE_WT1", "VOICE_WT2", "VOICE_SUB", "VOICE_OSC1_PTR"):
        put(k_, got[k_], "WT_ROOT_CTOR")
    octor = c.ins(got["osc_ctor"], 0x30)
    if not any(c.lit(i) == s.WT_OSC_VT_SLOT for i in octor):
        c.fail(f"the oscillator ctor {got['osc_ctor']:#x} does not store WT_OSC_VT_SLOT (the class base)")
    vbase = c.ins(o1 - 4, 4)
    if not vbase or vbase[0].mnemonic != "bl":
        c.fail("the voice base ctor's bl does not come right before WT_VOICE_OSC1")
    got_v, _ = c.run(c.bl_target(vbase[0]), 0x80, [(r"adds r0, " + NUM, "sub"), (r"bl (#0x[0-9a-f]+)", "sub_ctor")],
                     "the voice base ctor's sub oscillator")
    put("VOICE_SUB", got_v["sub"], "the voice base ctor")
    if not any(c.lit(i) == s.SUB_VT_SLOT for i in c.ins(got_v["sub_ctor"], 0xC0)):
        c.fail(f"the sub ctor {got_v['sub_ctor']:#x} does not store SUB_VT_SLOT")
    if c.word(s.SUB_VT_SLOT) != s.SUB_RENDER | 1:
        c.fail("SUB_VT_SLOT does not hold SUB_RENDER")
    a = s.WT_VOICE_ALLOC
    got, _ = c.run(a, 0x10, [(r"movw r2, " + NUM, "bytes"), (r"movs r1, #2", None), (r"ldr r0, \[pc, " + NUM + r"\]", None),
                             (r"bl (#0x[0-9a-f]+)", "alloc")], "WT_VOICE_ALLOC")
    thunk = c.ins(got["alloc"], 12)
    tail = [i for i in thunk if i.mnemonic == "b.w"]
    if [c.txt(i) for i in thunk[:3]] != ["push {lr}", "mov r3, lr", "ldr lr, [sp], #4"] or not tail:
        c.fail(f"the named allocator {got['alloc']:#x} is not the thunk push {{lr}}; mov r3, lr; ldr lr, [sp], #4; b.w")
    c.run(c.bl_target(tail[0]), 0x20, [(r"mov r5, r2", None), (r"lsls r2, r2, #0x1b", None), (r"bic r2, r5, #0x1f", None),
                                       (r"adds r2, #0x20", None)], "the pool allocator's 32 B rounding")
    out["src.X2_VOICE_BYTES"] = out["src.FMENV_SLACK_END"] = (got["bytes"] + 31) & ~31
    head = c.ins(a - 0x20, 0x20)
    gr, _ = c.run(a - 0x20, 0x20, [(r"ldr r2, \[pc, " + NUM + r"\]", None), (r"add\.w r5, sb, " + NUM, "a"),
                                   (r"add\.w r8, sb, " + NUM, "b")], "WT_ROOT_CTOR's voice loop")
    vt = next(c.lit(i) for i in head if c.txt(i).startswith("ldr r2, [pc"))
    out["src.ROOT_VOICES"] = gr["a"] + 4
    out["src.X2_VOICES"] = (gr["b"] - gr["a"]) // 4
    if c.ins(c.word(vt + 0x50) & ~1, 4) and [c.txt(i) for i in c.ins(c.word(vt + 0x50) & ~1, 4)] != \
            [f"movs r0, #{out['src.X2_VOICES']:#x}", "bx lr"]:
        c.fail("the root vtable's voice count (slot 20) is not the ctor's loop count")
    m = [c.txt(i) for i in c.ins(c.word(vt + 40) & ~1, 4)]
    mm = re.fullmatch(r"str r1, \[r0, " + NUM + r"\]", m[0]) if m else None
    if not mm or m[1] != "bx lr":
        c.fail(f"the root vtable's slot 10 is {m}, not str r1, [r0, #handle]; bx lr")
    put("ROOT_HANDLE", _n(mm.group(1)), "the root vtable's slot 10")
    rb = [i for i in c.ins(c.word(vt + 4) & ~1, 0x20) if re.fullmatch(r"mov\.w r1, " + NUM, c.txt(i))]
    if not rb:
        c.fail("the root vtable's slot 1 (sized delete) has no mov.w r1, #bytes")
    out["src.X2_ROOT_BYTES"] = _n(c.txt(rb[0]).split()[-1])
    # the sub oscillator's render (its vtable slot 0)
    got, _ = c.run(s.SUB_RENDER, 0xB0, [
        (r"add\.w r7, r4, " + NUM, "SUB_CORE"), ("bl", s.BUF_FRAMES), ("bl", s.SCRATCH_SIZE), (r"add\.w r0, r4, " + NUM, None),
        ("bl", s.PARAM_VALUE), ("bl", s.LEVEL_CURVE), (r"add\.w r0, r4, " + NUM, None), ("bl", s.SMOOTH_SET),
        (r"vldr s15, \[r4, " + NUM + r"\]", "SUB_FINE_MILLI"), (r"add\.w r0, r4, " + NUM, "SUB_PITCH_PARAM"), ("bl", s.PARAM_VALUE),
        (r"ldr\.w r3, \[r4, " + NUM + r"\]", "SUB_OCT_DIV"), (r"vldr s15, \[r4, " + NUM + r"\]", "SUB_DETUNE"),
        (r"ldr r3, \[r4, " + NUM + r"\]", "SUB_NOTE"), ("bl", s.NOTE_OCT), (r"add\.w r0, r4, " + NUM, "SUB_PW_PARAM"),
        ("bl", s.PARAM_VALUE)], "SUB_RENDER")
    for k_, v in got.items():
        put(k_, v, "SUB_RENDER")
    # the audio buffer's capacity (SCRATCH_SIZE: ldr r3, [r0, #cap]; cmp r3, r1)
    t = [c.txt(i) for i in c.ins(s.SCRATCH_SIZE, 4)]
    mm = re.fullmatch(r"ldr r3, \[r0(?:, " + NUM + r")?\]", t[0]) if t else None
    if not mm or t[1] != "cmp r3, r1":
        c.fail(f"SCRATCH_SIZE starts {t}, not ldr r3, [r0, #cap]; cmp r3, r1")
    put("BUF_CAPACITY", _n(mm.group(1)) if mm.group(1) else 0, "SCRATCH_SIZE")
    # FM Env (BE4.46 S1): the voice register at each source table (the stub's addw base), from stock's load before its tbh
    for tbh, name in (("FMENV_IDX_TBH", "idx"), ("FMENV_SUB_TBH", "sub")):
        t0 = getattr(s, tbh) - 4
        run = c.ins_to(t0 + 4, 0x30)
        if not run or c.txt(run[-1]).split()[0] != "tbh":
            c.fail(f"{tbh}: no tbh right before it")
        k0 = max((j for j, i in enumerate(run) if c.txt(i) == "cmp r7, #0x21"), default=None)
        run = run[k0:] if k0 is not None else []
        loads = [re.fullmatch(r"ldr(?:\.w)? (\w+), \[(?!sp)(\w+), #4\]!?", c.txt(i)) for i in run]
        regs = [m_.group(1) for m_ in loads if m_]
        cmp = [i for i in run if c.txt(i) == "cmp r7, #0x21"]
        if len(regs) != 1 or not cmp:
            c.fail(f"{tbh}: the voice load before the tbh is {regs} (expected one ldr rV, [.., #4], after cmp r7, #0x21)")
        out[f"shim.fmenv_{name}_voice"] = sw._r(regs[0])

    # ---- M4: the property template (N1): its bound form and count, from the three sites
    form = None
    ta, tb_, tl = (c.ins(getattr(s, x), 4)[0] for x in ("PROP_TEMPLATE_CMP_A", "PROP_TEMPLATE_CMP_B", "PROP_TEMPLATE_LAST"))
    ma, mb = re.fullmatch(r"movw lr, " + NUM, c.txt(ta)), re.fullmatch(r"movw lr, " + NUM, c.txt(tb_))
    if ma and mb:
        form, na, nb = "movw", _n(ma.group(1)), _n(mb.group(1))
        ml = re.fullmatch(r"mov(?:w|\.w) r8, " + NUM, c.txt(tl))
        last_reg = "r8"
        for site, at in (("PROP_TEMPLATE_CMP_A", s.PROP_TEMPLATE_CMP_A), ("PROP_TEMPLATE_CMP_B", s.PROP_TEMPLATE_CMP_B)):
            nxt = [c.txt(i) for i in c.ins(at + 4, 0x18)]
            j = next((x for x, tt in enumerate(nxt) if tt == "cmp r3, lr"), None)
            if j is None or j + 1 >= len(nxt) or not nxt[j + 1].startswith("beq"):
                c.fail(f"{site}: no cmp r3, lr; beq after the movw (the loop's bound test)")
    else:
        ma, mb = re.fullmatch(r"cmp\.w r3, " + NUM, c.txt(ta)), re.fullmatch(r"cmp\.w r3, " + NUM, c.txt(tb_))
        if not (ma and mb):
            c.fail(f"PROP_TEMPLATE_CMP_A / _B are '{c.txt(ta)}' / '{c.txt(tb_)}': neither the cmp.w nor the movw form")
        form, na, nb = "cmp", _n(ma.group(1)), _n(mb.group(1))
        ml = re.fullmatch(r"movw r7, " + NUM, c.txt(tl))
        last_reg = "r7"
    if not ml or na != nb or _n(ml.group(1)) != na - 1:
        c.fail(f"template bounds disagree: {c.txt(ta)} / {c.txt(tb_)} / {c.txt(tl)}")
    fn = c.ins(s.PROP_TEMPLATE_LAST - 0x30, 0x60)
    if not any(c.txt(i) == f"moveq r4, {last_reg}" for i in fn):
        c.fail(f"PROP_TEMPLATE_LAST's register {last_reg} is not the builder's run end (moveq r4, {last_reg})")
    for site, lit in (("PROP_TEMPLATE_CMP_A", "PROP_TEMPLATE_LIT_A"), ("PROP_TEMPLATE_CMP_B", "PROP_TEMPLATE_LIT_B")):
        near = c.ins(getattr(s, site) - 0x10, 0x80)
        if not any(c.lit(i) == s.PROP_TEMPLATE and ((i.address + 4) & ~3) + _n(i.op_str.split("#")[-1].rstrip("]")) ==
                   getattr(s, lit) for i in near if c.lit(i) is not None):
            c.fail(f"{site}'s function does not load PROP_TEMPLATE through {lit}")
    out["shim.template_form"], out["shim.template_n"], out["shim.template_last_reg"] = form, na, last_reg

    # ---- M4: the synth page's views
    got, hits = c.run(s.PAGE_KEYS_COPY - 0x10, 0x14, [(r"movs r2, #0xb0", None), (r"ldr r1, \[pc, " + NUM + r"\]", None)],
                      "PAGE_KEYS_COPY")
    k = c.splits(c.ins(hits[-1].address, s.PAGE_KEYS_COPY - hits[-1].address), "r0", "r5")
    if k is None or c.decode_bl(s.PAGE_KEYS_COPY) != s.M4_MEMCPY:
        c.fail("PAGE_KEYS_COPY: not memcpy(view + keys, table, 0xB0)")
    put("SYNTH_VIEW_KEYS", k, "PAGE_KEYS_COPY")
    tab = c.lit(hits[-1])
    rows = struct.unpack_from("<88H", img, tab - BASE)
    if rows[0:8] != (0xC4, 0x3, 0xC9, 0, 0, 0, 0, 0) or rows[8:16] != rows[0:8]:
        c.fail(f"the Wavetable page's rows 0 / 1 are {rows[0:16]}, not Level, Pitch, Position and five free slots")
    if s.KEY_WT_OSC_RESET not in rows[16:24]:
        c.fail("KEY_WT_OSC_RESET is not on the Wavetable page's row 2")
    # panes: the tick positions both (view + pane, pane + stride)
    tick = c.ins(s.SYNTH_VIEW_TICK, 0xC0)
    if [c.txt(i) for i in tick[:4]] != ["push {r4, r5, lr}", "sub sp, #0x74", "mov r4, r0", "mov r5, r1"]:
        c.fail("SYNTH_VIEW_TICK's prologue is not push {r4, r5, lr}; sub sp, #0x74; mov r4, r0; mov r5, r1")
    panes = []
    for j, i in enumerate(tick):
        if c.txt(i).startswith("add.w r0, r4, #") and j + 2 < len(tick) and tick[j + 2].mnemonic == "bl":
            panes.append(c.splits(tick[j:j + 2], "r0", "r4"))
    if len(panes) < 2:
        c.fail("SYNTH_VIEW_TICK: the two panes' positioning calls were not found")
    put("VIEW_WT_PANE", panes[0], "SYNTH_VIEW_TICK"); put("WT_PANE_STRIDE", panes[1] - panes[0], "SYNTH_VIEW_TICK")
    if c.word(s.SYNTH_VIEW_TICK_SLOT) != s.SYNTH_VIEW_TICK | 1 or c.word(s.SYNTH_VIEW_TICK_SLOT + 0x34) != s.SYNTH_VIEW_NOTIFY | 1:
        c.fail("the synth view class's slots 0 / 13 are not SYNTH_VIEW_TICK / SYNTH_VIEW_NOTIFY")
    # the hint sites: view + pane + hint (PANE_TEXT_5 / 6 from their function's r4, stepped by the stride)
    for site in ("PANE_TEXT_1", "PANE_TEXT_3"):
        at = getattr(s, site)
        run = c.ins_to(at, 0x40)
        adds = [j for j, i in enumerate(run) if re.fullmatch(r"add\.w r0, (\w+), " + NUM, c.txt(i))]
        if not adds or c.decode_bl(at) != s.SLOT_TITLE:
            c.fail(f"{site}: no add.w r0, rX, #k before its bl SLOT_TITLE")
        base = c.txt(run[adds[-1]]).split(", ")[1]
        put("WT_PANE_HINT", c.splits(run[adds[-1]:], "r0", base) - out["VIEW_WT_PANE"], site)
        mul = [i for i in run if re.fullmatch(r"(?:mov\.w r3|and \w+, \w+), " + NUM, c.txt(i))]
        if not mul or _n(c.txt(mul[-1]).split()[-1]) != out["WT_PANE_STRIDE"]:
            c.fail(f"{site}: the row step is not WT_PANE_STRIDE")
    hint = [c.lit(i) for i in c.ins_to(s.PANE_TEXT_1, 0x10) if c.txt(i).startswith("ldr r1, [pc")]
    hint = hint[-1] if hint else c.fail("PANE_TEXT_1: no ldr r1, =hint before it")
    for site in ("PANE_TEXT_5", "PANE_TEXT_6"):
        at = getattr(s, site)
        pre = c.ins_to(at, 4)
        if [c.txt(i) for i in pre][-1:] != ["mov r0, r4"] or c.lit(pre[0]) != hint or c.decode_bl(at) != s.SLOT_TITLE:
            c.fail(f"{site}: not ldr r1, =hint; mov r0, r4; bl SLOT_TITLE (the hint label, as PANE_TEXT_1's)")
    fn = c.ins_to(s.PANE_TEXT_5, 0xA0)
    m4 = [j for j, i in enumerate(fn) if c.txt(i).startswith("add.w r4, r0, #")]
    step = [i for i in fn if re.fullmatch(r"add\.w r4, r4, " + NUM, c.txt(i))]
    if not m4 or not step:
        c.fail("PANE_TEXT_5 / 6's function: r4 = view + pane + hint and its step not found")
    put("WT_PANE_HINT", c.splits(fn[m4[0]:m4[0] + 2], "r4", "r0") - out["VIEW_WT_PANE"], "PANE_TEXT_5 / 6")
    put("WT_PANE_STRIDE", _n(c.txt(step[0]).split()[-1]), "PANE_TEXT_5 / 6")
    # the pane title (T1): and r0, rX, #stride; add.w r0, r0, #title; ...; bl SLOT_TITLE; then CONTEXT_GET(.., sp + K, 0xC9)
    pre = c.ins(s.PANE_TITLE_SITE - 0xC, 0xC)
    got, _ = c.run(s.PANE_TITLE_SITE - 0xC, 0x10, [(r"and r0, \w+, " + NUM, "PANE_TITLE_STRIDE"),
                                                   (r"add\.w r0, r0, " + NUM, "VIEW_PANE_TITLE")], "PANE_TITLE_SITE")
    put("PANE_TITLE_STRIDE", got["PANE_TITLE_STRIDE"], "PANE_TITLE_SITE"); put("VIEW_PANE_TITLE", got["VIEW_PANE_TITLE"], "PANE_TITLE_SITE")
    post = c.ins(s.PANE_TITLE_SITE + 4, 0x20)
    frame = None
    for j, i in enumerate(post):
        t = c.txt(i)
        if re.search(r"\bsp\b", t.split(",")[0]) or t.startswith(("push", "pop", "sub sp", "add sp")):
            c.fail(f"PANE_TITLE_SITE: sp changes before the CONTEXT_GET ({t})")
        if i.mnemonic == "bl":
            if c.bl_target(i) == s.CONTEXT_GET and frame is not None:
                break
            c.fail("PANE_TITLE_SITE: the next call is not CONTEXT_GET(.., sp + K, 0xC9)")
        m = re.fullmatch(r"add r1, sp, " + NUM, t)
        if m and j and c.txt(post[j - 1]) == "movs r2, #0xc9":
            frame = _n(m.group(1))
    if frame is None:
        c.fail("PANE_TITLE_SITE: no movs r2, #0xc9; add r1, sp, #K before CONTEXT_GET")
    out["shim.pane_title_frame"] = frame
    # the double-tap (B1'): the oscillator select post {EV_SEL_OSC, handle at [sp + E1 + 4]} then {EV_WT_BROWSE, ..}
    run = c.ins_to(s.BROWSE_POST_SITE + 4, 0x48)
    got, hits = c.run(run[0].address, s.BROWSE_POST_SITE + 4 - run[0].address, [
        (r"movs r2, " + NUM, "EV_SEL_OSC"), (r"strh\.w r2, \[sp, " + NUM + r"\]", "e1"), (r"str r3, \[sp, " + NUM + r"\]", "h"),
        (r"add r1, sp, " + NUM, "e1b"), (r"mov r0, r4", None), ("bl", s.UI_POST),
        (r"movs r3, " + NUM, "EV_WT_BROWSE"), (r"strh\.w r3, \[sp, " + NUM + r"\]", "e2"), (r"add r1, sp, " + NUM, "e2b"),
        (r"mov r0, r4", None), ("bl", s.UI_POST)], "BROWSE_POST_SITE")
    if hits[-1].address != s.BROWSE_POST_SITE or got["h"] != got["e1"] + 4 or got["e1b"] != got["e1"] or got["e2b"] != got["e2"]:
        c.fail("BROWSE_POST_SITE: the select post's handle is not at its event + 4, or the site is not the second post")
    put("EV_SEL_OSC", got["EV_SEL_OSC"], "the double-tap's first post"); put("EV_WT_BROWSE", got["EV_WT_BROWSE"], "its second post")
    for i in run:
        t = c.txt(i)
        if hits[2].address < i.address < s.BROWSE_POST_SITE and (
                t.startswith(("push", "pop", "sub sp", "add sp", "vpush", "vpop")) or
                re.fullmatch(rf"str\S* \w+, \[sp, #{got['h']:#x}\]", t)):
            c.fail(f"BROWSE_POST_SITE: '{t}' between the select post and the site moves sp or overwrites the handle slot")
    out["shim.browse_frame"] = got["h"]
    # encoder slots: the value text sites (key, current value, the value label), the bind (step, last, current), the turn's post
    for k_ in (1, 2, 3):
        site = getattr(s, f"VALUE_TEXT_{k_}")
        pre = c.ins(site - 4, 4)
        m = re.fullmatch(r"add\.w r0, r4, " + NUM, c.txt(pre[0])) if pre else None
        if not m or c.decode_bl(site) != s.SLOT_TITLE:
            c.fail(f"VALUE_TEXT_{k_}: not add.w r0, r4, #value; bl SLOT_TITLE")
        put("SLOT_VALUE", _n(m.group(1)), f"VALUE_TEXT_{k_}")
    got, _ = c.run(s.VALUE_TEXT_1 - 0x1C, 0x1C, [(r"ldr\.w r2, \[r4, " + NUM + r"\]", "SLOT_CUR"),
                                                  (r"ldrh\.w r1, \[r4, " + NUM + r"\]", "SLOT_KEY")], "VALUE_TEXT_1")
    put("SLOT_CUR", got["SLOT_CUR"], "VALUE_TEXT_1"); put("SLOT_KEY", got["SLOT_KEY"], "VALUE_TEXT_1")
    ep = c.ins(s.ENC_POS_SET, 0x60)
    ep = [i for j, i in enumerate(ep[:-1]) if re.fullmatch(r"bx lr|pop(\.w)? \{.*pc\}", c.txt(ep[j + 1]))
          and i.mnemonic.startswith("str")]
    m = re.fullmatch(r"str r1, \[r0, " + NUM + r"\]", c.txt(ep[0])) if ep else None
    if not m:
        c.fail("ENC_POS_SET's last store is not str r1, [r0, #index]")
    put("STEP_INDEX", _n(m.group(1)), "ENC_POS_SET")
    binds = [a_ for a_ in c.callers(s.ENC_POS_SET) if re.fullmatch(r"add\.w r0, r4, " + NUM, c.txt(c.ins(a_ - 4, 4)[0]) if c.ins(a_ - 4, 4) else "")]
    found = None
    for a_ in binds:
        try:
            got, _ = c.run(a_ - 4, 0x24, [(r"add\.w r0, r4, " + NUM, "SLOT_STEP"), ("bl", s.ENC_POS_SET),
                                          (r"ldr\.w r3, \[r4, " + NUM + r"\]", "idx"), (r"str\.w r3, \[r4, " + NUM + r"\]", "SLOT_STEP_LAST"),
                                          (r"str\.w r5, \[r4, " + NUM + r"\]", "SLOT_CUR")], "the slot bind")
        except Refused:
            continue
        found = got
        break
    if not found or found["idx"] != found["SLOT_STEP"] + out["STEP_INDEX"]:
        c.fail("the encoder slot bind (ENC_POS_SET(slot + step); last = step's index; cur = value) was not found")
    for k_ in ("SLOT_STEP", "SLOT_STEP_LAST", "SLOT_CUR"):
        put(k_, found[k_], "the encoder slot bind")
    turn = [a_ for a_ in c.callers(s.UI_POST, 0x08170000, 0x08190000)
            if any(c.txt(i) == f"movs r2, #{s.EV_ENCODER:#x}" for i in c.ins(a_ - 0x18, 0x18))]
    hs = set()
    for a_ in turn:
        run = [c.txt(i) for i in c.ins(a_ - 0x18, 0x18)]
        j = run.index(f"movs r2, #{s.EV_ENCODER:#x}")
        m = re.fullmatch(r"ldr r2, \[r4, " + NUM + r"\]", run[j + 2]) if j + 2 < len(run) else None
        if m:
            hs.add(_n(m.group(1)))
    if len(hs) != 1:
        c.fail(f"the encoder turn's post (movs r2, #EV_ENCODER; strh; ldr r2, [r4, #handle]): handles {hs}")
    put("SLOT_HANDLE", hs.pop(), "the encoder turn's post")
    # the widget tree (the pane paint's children) and the pane's flags / redraw bytes
    got, _ = c.run(s.WIDGET_PAINT_KIDS, 0x30, [(r"ldr r4, \[r0, " + NUM + r"\]", None), (r"ldr r3, \[r4, " + NUM + r"\]", "WIDGET_PARENT"),
                                               (r"cmp r3, r5", None), (r"ldrb\.w r3, \[r4, " + NUM + r"\]", "WIDGET_HIDDEN"),
                                               (r"cmp r3, #0", None)], "WIDGET_PAINT_KIDS")
    put("WIDGET_PARENT", got["WIDGET_PARENT"], "WIDGET_PAINT_KIDS"); put("WIDGET_HIDDEN", got["WIDGET_HIDDEN"], "WIDGET_PAINT_KIDS")
    t = [c.txt(i) for i in c.ins(s.UI_POST, 6)]
    if len(t) < 3 or t[2] != f"ldr r0, [r0, #{out['WIDGET_PARENT']:#x}]":
        c.fail(f"UI_POST's parent walk is not ldr r0, [r0, #WIDGET_PARENT] ({t[2:3]})")
    fl = sorted({_n(m_.group(1)) for i in c.ins(s.WT_PANE_PAINT, 0x240)
                 for m_ in [re.fullmatch(r"ldrb(?:\.w)? r\d, \[r8, " + NUM + r"\]", c.txt(i))] if m_})
    runs4 = [x for x in fl if all(x + j in fl for j in range(4))]
    if len(runs4) != 1:
        c.fail(f"WT_PANE_PAINT's byte reads {[hex(x) for x in fl]}: not one run of four flag bytes")
    put("WT_PANE_FLAGS", runs4[0], "WT_PANE_PAINT")
    if c.word(s.WT_PANE_PAINT_SLOT) != s.WT_PANE_PAINT | 1:
        c.fail("WT_PANE_PAINT_SLOT does not hold WT_PANE_PAINT")
    t = [c.txt(i) for i in c.ins(c.word(s.WT_PANE_PAINT_SLOT - 4) & ~1, 0x14)]
    m = re.fullmatch(r"ldrb\.w r2, \[r0, " + NUM + r"\]", t[1]) if len(t) > 5 else None
    if not m or t[5] != f"ldrb.w r2, [r0, #{_n(m.group(1)) + 1:#x}]":
        c.fail(f"the pane class's slot 0 (tick) does not read the two redraw bytes ({t[:6]})")
    put("WT_PANE_REDRAW", _n(m.group(1)), "the pane class's tick")
    # notifications: the build / row refresh / shown row cases of SYNTH_VIEW_NOTIFY, the shown row's fields, the slots
    got, hits = c.run(s.SYNTH_VIEW_NOTIFY, 0x24, [(r"ldrh r3, \[r1\]", None), (r"cmp r3, " + NUM, "max"), (r"cmp r3, " + NUM, "lo1"),
                                                  (r"subs r3, " + NUM, "lo"), (r"cmp r3, " + NUM, "n"), (r"tbb \[pc, r3\]", None)],
                      "SYNTH_VIEW_NOTIFY")
    tb, lo, n = hits[-1], got["lo"], got["n"]
    if got["lo1"] != lo - 1:
        c.fail("SYNTH_VIEW_NOTIFY: the tbb range's guard is not lo - 1")
    cases = {lo + j: c.table_branch(tb, j) for j in range(n + 1)}
    refresh, show, build = [], [], []
    for ev, at in cases.items():
        t = [c.txt(i) for i in c.ins(at, 0x14)]
        if t[:3] and t[0] == "add.w r3, r0, #0x2000" and t[1] == "ldr r2, [r1, #4]" and re.fullmatch(r"ldr\.w r3, \[r3, " + NUM + r"\]", t[2]):
            refresh.append((ev, 0x2000 + _n(t[2].split("#")[-1].rstrip("]"))))
        if t and t[0] == f"bl #{s.SYNTH_ROW_SHOW:#x}":
            show.append(ev)
        if len(t) >= 6 and t[0] == "ldr r3, [r1, #4]" and t[2].startswith("add r1, sp") and t[4] == "mov r0, r4" and \
                t[5] == f"bl #{s.SYNTH_ROW_SHOW:#x}":
            build.append(ev)
    if len(refresh) != 2 or len({h for _, h in refresh}) != 1 or len(show) != 1 or len(build) != 1:
        c.fail(f"SYNTH_VIEW_NOTIFY's cases: refresh {refresh}, shown row {show}, build {build} (expected 2 / 1 / 1)")
    put("EV_ROW_REFRESH", max(e for e, _ in refresh), "SYNTH_VIEW_NOTIFY (the higher row refresh id, as stock posts)")
    put("SYNTH_VIEW_HANDLES", refresh[0][1], "SYNTH_VIEW_NOTIFY's refresh case")
    put("EV_ROW_SHOW", show[0], "SYNTH_VIEW_NOTIFY"); put("EV_SYN_BUILD", build[0], "SYNTH_VIEW_NOTIFY")
    t = c.ins(s.SYNTH_ROW_SHOW, 0x20)
    tt = [c.txt(i) for i in t]
    if tt[:2] != ["push {r4, lr}", "mov r4, r0"] or not tt[3].startswith("ldr.w r3, [r3, #") or not tt[6].startswith("ldrb.w r1, [r3, #"):
        c.fail(f"SYNTH_ROW_SHOW is not the 11-instruction shown-row bind ({tt[:7]})")
    put("SYNTH_VIEW_SHOWN", _n(tt[2].split("#")[-1]) + _n(tt[3].split("#")[-1].rstrip("]")), "SYNTH_ROW_SHOW")
    put("SYNTH_SHOWN_ROW", _n(tt[5].split("#")[-1]) + _n(tt[6].split("#")[-1].rstrip("]")), "SYNTH_ROW_SHOW")
    bind = c.bl_target(t[9])
    if not bind:
        c.fail("SYNTH_ROW_SHOW's second call (the row bind) was not found")
    bi = c.ins(bind, 0x400)
    slots = None
    for j, i in enumerate(bi[:-1]):
        m = re.fullmatch(r"add\.w r0, r7, " + NUM, c.txt(i))
        if m and bi[j + 1].mnemonic == "bl":
            h = c.ins(c.bl_target(bi[j + 1]), 0x14)
            ht = [c.txt(x) for x in h]
            if ht[:3] == ["cmp r1, #7", f"bls #{h[2].address + 2:#x}", "bx lr"] and re.fullmatch(r"mov\.w r3, " + NUM, ht[4]) \
                    and ht[5] == "mla r0, r3, r1, r0" and re.fullmatch(r"adds r0, " + NUM, ht[6]):
                slots = (_n(m.group(1)) + _n(ht[6].split()[-1]), _n(ht[4].split()[-1]))
                break
    if not slots:
        c.fail("the row bind's encoder bar slot helper (cmp r1, #7; ...; mla; adds r0, #slot0) was not found")
    put("SYNTH_SLOT0", slots[0], "the row bind's bar slot helper"); put("SYNTH_SLOT_STRIDE", slots[1], "the row bind's bar slot helper")
    hk = {_n(m_.group(1)) for i in bi for m_ in [re.fullmatch(r"addw r3, sb, " + NUM, c.txt(i))] if m_}
    if hk != {out["SYNTH_VIEW_HANDLES"] // 4}:
        c.fail(f"the row bind's handle index base {[hex(x) for x in hk]} is not SYNTH_VIEW_HANDLES's")
    # the Mod Matrix (S2): the view's page type / source list / count, and the Wavetable case of MX_BUILD's switch
    for site, off in (("MX_SRC_VALID", 6), ("MX_SRC_NAME", 0x1E)):
        got, _ = c.run(getattr(s, site) + off, 8, [(r"add\.w r0, (?:r0|lr), #0x8a000", None), (r"ldrb\.w r2, \[r0, " + NUM + r"\]", "t")],
                       site)
        put("MXV_TYPE", 0x8A000 + got["t"], site)
    case = s.MX_WT_ROWS_SITE - 0x12
    got, hits = c.run(case, 0x16, [(r"add\.w r3, r4, #0x8a000", None), (r"ldr r2, \[pc, " + NUM + r"\]", None),
                                   (r"str\.w r2, \[r3, " + NUM + r"\]", "list"), (r"movs r2, " + NUM, "n"),
                                   (r"strb\.w r2, \[r3, " + NUM + r"\]", "cnt"), (r"mov r0, r4", None), ("bl", s.MX_WT_ROWS)],
                      "MX_BUILD's Wavetable case")
    if hits[0].address != case or c.lit(hits[1]) != c.word(s.MX_WT_SRC_LIT) or hits[-1].address != s.MX_WT_ROWS_SITE:
        c.fail("MX_BUILD's Wavetable case does not load MX_WT_SRC_LIT and call MX_WT_ROWS at the site")
    put("MXV_SRC_LIST", 0x8A000 + got["list"], "MX_BUILD"); put("MXV_SRC_N", 0x8A000 + got["cnt"], "MX_BUILD")
    out["src.FMENV_STOCK_N"] = got["n"]
    # MX_BUILD's switch: the tbh whose entry (type - 1) is this case
    found = []
    for back in range(0x10, 0x800, 2):
        a_ = case - back
        h1, h2 = struct.unpack_from("<HH", img, a_ - BASE)
        if h1 != 0xE8DF or (h2 & 0xFFF0) != 0xF010:
            continue
        gt = [c.txt(i) for i in c.ins_to(a_, 0x10)]
        n_ = [_n(x.split("#")[-1]) for x in gt if re.fullmatch(r"cmp r3, " + NUM, x)]
        if not n_ or "subs r3, r2, #1" not in gt:
            continue
        ti = c.ins(a_, 4)[0]
        hits_t = [j for j in range(n_[-1] + 1) if c.table_branch(ti, j) == case]
        if len(hits_t) == 1:
            found.append(hits_t[0] + 1)
    if len(found) != 1:
        c.fail(f"MX_BUILD's switch (index = type - 1) sending one entry to the Wavetable case: {found}")
    put("TYPE_WAVETABLE", found[0], "MX_BUILD's switch")
    # the piano-roll lane toggle's route posts (tests: EV_MX_ROUTE)
    ids = {_n(m_.group(1)) for i in c.ins(s.PR_LANE_TOGGLE, 0x180) for m_ in [re.fullmatch(r"movs r3, " + NUM, c.txt(i))] if m_}
    posts = [i for i in c.ins(s.PR_LANE_TOGGLE, 0x180) if c.txt(i) == "strh.w r3, [sp, #0xc]"]
    pid = {_n(c.txt(c.ins(i.address - 2, 2)[0]).split("#")[-1]) for i in posts}
    if len(pid) != 1 or len(posts) != 2:
        c.fail(f"PR_LANE_TOGGLE's two route posts carry ids {pid}")
    put("EV_MX_ROUTE", pid.pop(), "PR_LANE_TOGGLE")
    # the node's children (NODE_CLONE's append) and the object handle (OBJ_CTOR via the handle counter's reader)
    got, _ = c.run(s.NODE_CLONE, 0x100, [(r"ldr\.w r3, \[r2, " + NUM + r"\]", "NODE_CHILD_N"), (r"cmp\.w r3, " + NUM, "NODE_CHILD_CAP"),
                                         (r"add\.w r1, r2, r3, lsl #2", None), (r"str r0, \[r1, " + NUM + r"\]", "NODE_CHILDREN"),
                                         (r"str\.w r3, \[r2, " + NUM + r"\]", "NODE_CHILD_N")], "NODE_CLONE's child append")
    for k_, v in got.items():
        put(k_, v, "NODE_CLONE")
    ctrs = [a_ for a_ in range(0x08100000, BASE + len(img) - 4, 4) if c.word(a_) == s.OBJ_HANDLE_CTR]
    hv = set()
    for lit in ctrs:
        for i in c.ins(lit - 0x40, 0x40):
            if c.lit(i) == s.OBJ_HANDLE_CTR:
                after = [c.txt(x) for x in c.ins(i.address, 0x14)]
                if len(after) > 4 and re.fullmatch(r"str r2, \[r0, " + NUM + r"\]", after[4]):
                    hv.add(_n(after[4].split("#")[-1].rstrip("]")))
    if len(hv) != 1:
        c.fail(f"the object ctor's handle store (after the handle counter's increment): {hv}")
    put("OBJ_HANDLE", hv.pop(), "the object ctor")
    # our keys: empty after stock's registry builder (np_keys fills them), KEY_FILENAME a string key
    reg = sw.registry(img, s)
    bad = [k_ for k_ in OUR_KEYS if getattr(s, k_) in reg]
    if bad:
        c.fail(f"stock's registry builder fills our keys {bad}")
    if reg.get(s.KEY_FILENAME, (0, "", 0, 0))[1:3] != ("Filename", 0x13):
        c.fail(f"KEY_FILENAME is {reg.get(s.KEY_FILENAME)}, not stock's 'Filename' string key")
    put("KEY_FILENAME", s.KEY_FILENAME, "the emulated registry")
    tpl = s.PROP_TEMPLATE - BASE
    t6 = {struct.unpack_from("<H", img, tpl + 8 * j + 2)[0] for j in range(na) if img[tpl + 8 * j] == 6}
    if {3, 0xC4, 0xC9, s.KEY_FILENAME} - t6 or any(getattr(s, k_) in t6 for k_ in OUR_KEYS):
        c.fail(f"the template's type-6 run {sorted(t6)} is not the Wavetable oscillator's (or holds one of our keys)")
    put("TYPE_WT_OSC", 6, "the template's Wavetable oscillator run")

    # ---- P4 review: four values that only a reviewer's record guarded (a literal count or expected_values can be
    # regenerated together with a wrong value; these read the value from the code that uses it)
    # ENGINE_PTR: every "ldr r0, =X; ldr r0, [r0]; bl" in MODEL_CHILD_EDIT (its SET_PROPERTY call is the call m4_synth.c
    # resend() makes, with the same arguments; its ENGINE_PROPERTY calls load the same pointer)
    me, eng, sp_call = c.body(s.MODEL_CHILD_EDIT, 0x200), set(), False
    for j in range(2, len(me)):
        if me[j].mnemonic == "bl" and c.txt(me[j - 1]) == "ldr r0, [r0]" and c.txt(me[j - 2]).startswith("ldr r0, [pc"):
            eng.add(c.lit(me[j - 2]))
            sp_call |= c.bl_target(me[j]) == s.SET_PROPERTY
    if len(eng) != 1 or not sp_call:
        c.fail(f"MODEL_CHILD_EDIT's engine calls (ldr r0, =X; ldr r0, [r0]; bl, one of them SET_PROPERTY) load {eng}")
    put("ENGINE_PTR", eng.pop(), "MODEL_CHILD_EDIT's SET_PROPERTY call")
    # GFX_FRAME: the pane paint's frame call right after its press fill (bl GFX_FILL; ..; ldrb r1, [pane, #colour];
    # add.w r0, pane, #4 (the rect m4_synth.c passes too); bl GFX_FRAME)
    fills = [i.address for i in c.ins(s.WT_PANE_PAINT, 0x240) if i.mnemonic == "bl" and c.bl_target(i) == s.GFX_FILL]
    if len(fills) != 1:
        c.fail(f"WT_PANE_PAINT calls GFX_FILL {len(fills)} times (expected its one press fill)")
    got, _ = c.run(fills[0], 0x20, [("bl", s.GFX_FILL), (r"ldr r2, \[r5, #4\]", None), (r"ldrb\.w r1, \[r8, " + NUM + r"\]", None),
                                           (r"add\.w r0, r8, #4", None), (r"bl (#0x[0-9a-f]+)", "frame")], "WT_PANE_PAINT's frame")
    put("GFX_FRAME", got["frame"], "WT_PANE_PAINT's frame call")
    # M4_TICK_MS: the M4 SysTick handler's HAL_IncTick (ldr r2, =tick; ldr r1, [r2]; ldr r3, =freq; ldrb r3, [r3];
    # add r3, r1; str r3, [r2]; bx lr)
    st = c.word(M4_VECTORS + 0x3C) & ~1
    ticks = set()
    for i in c.ins(st, 0x10):
        if i.mnemonic == "bl":
            b = c.ins(c.bl_target(i), 14)
            if [c.txt(x).split(", [pc")[0] for x in b[:7]] == ["ldr r2", "ldr r1, [r2]", "ldr r3", "ldrb r3, [r3]",
                                                                "add r3, r1", "str r3, [r2]", "bx lr"]:
                ticks.add(c.lit(b[0]))
        if c.txt(i).startswith("pop"):
            break
    if len(ticks) != 1:
        c.fail(f"the M4 SysTick handler {st:#x}: its HAL_IncTick store (tick += freq) gives {ticks}")
    put("M4_TICK_MS", ticks.pop(), "the M4 SysTick handler's HAL_IncTick")
    # LOAD_RING_*: the load ring's block update, called as (ring object + (LOAD_RING & 0xFFFF)) from the render scope
    imm = s.LOAD_RING & 0xFFFF
    enc = struct.pack("<HH", 0xF240 | ((imm >> 11) & 1) << 10 | imm >> 12, ((imm >> 8) & 7) << 12 | (imm & 0xFF))
    sites = []
    o = img.find(enc, 0, 0x080E0000 - BASE)
    while o >= 0:
        if not o & 1 and c.txt(c.ins(BASE + o, 4)[0]) == f"movw r0, #{imm:#x}":
            sites.append(BASE + o)
        o = img.find(enc, o + 2, 0x080E0000 - BASE)
    ring = set()
    for a_ in sites:
        for i in c.ins(a_, 0x10):
            if i.mnemonic == "bl":
                ring.add(c.bl_target(i))
                break
    if len(ring) != 1:
        c.fail(f"LOAD_RING: the calls after movw r0, #{imm:#x} (the ring object's offset) go to {ring}")
    got, _ = c.run(ring.pop(), 0x90, [
        (r"ldr\.w r1, \[r0, " + NUM + r"\]", "LOAD_RING_START"), (r"mov lr, r0", None), (r"str\.w r2, \[lr, " + NUM + r"\]", "LOAD_RING_START"),
        (r"ldr\.w r3, \[lr, " + NUM + r"\]", "LOAD_RING_IDX"), (r"uxtb r2, r3", None), (r"adds r3, #1", None),
        (r"add\.w r2, lr, r2, lsl #2", None), (r"vstr s13, \[r2, " + NUM + r"\]", "LOAD_RING_VALUES"),
        (r"str\.w r3, \[lr, " + NUM + r"\]", "LOAD_RING_IDX")], "the load ring's block update")
    for k_, v in got.items():
        put(k_, v, "the load ring's block update")
    return out


def check(img, s, here, settings):
    """Refuse unless every table name derive() reads agrees with the table, and every stock constant the analog C keeps as
    a literal agrees with the sources. Returns the derived values (build.py uses the shim.* ones)."""
    d = derive(img, s, here)
    names = {n for n in d if not n.startswith(("src.", "shim."))}
    if names != set(MEASURED):
        raise Refused(f"synth witness ({s.label}): derive() measured {sorted(names - set(MEASURED))} beyond MEASURED and "
                      f"lost {sorted(set(MEASURED) - names)} (a witness that does not run leaves its value unchecked)")
    bad = []
    for n, v in sorted(d.items()):
        if n.startswith(("src.", "shim.")):
            continue
        if getattr(s, n) != v:
            bad.append(f"{n}: stock's code has {v:#x}, the table {getattr(s, n):#x}")
    src = sources(here)
    for n, v in sorted(d.items()):
        if n.startswith("src.") and n[4:] in src and src[n[4:]] != v:
            bad.append(f"{n[4:]}: stock's code has {v:#x}, the analog sources {src[n[4:]]:#x}")
    if d["src.FMENV_STOCK_N"] != 16:
        bad.append(f"FMENV_STOCK_N: stock's Wavetable source count is {d['src.FMENV_STOCK_N']}, build.py's 16")
    form = settings.get("prop_template_form", "cmp")
    if d["shim.template_form"] != form or d["shim.template_n"] != settings.get("prop_template_n"):
        bad.append(f"the property template's bound: stock has the {d['shim.template_form']} form, {d['shim.template_n']:#x} "
                   f"entries; BASE_SETTINGS says {form}, {settings.get('prop_template_n')}")
    if bad:
        raise Refused(f"synth witness ({s.label}): the table / sources disagree with stock's code:\n  " + "\n  ".join(bad))
    return d
