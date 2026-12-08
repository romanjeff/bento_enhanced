# SPDX-License-Identifier: GPL-3.0-or-later
"""P3 (docs/plan-171-port.md, "P3 as built"): stock-derived witnesses for the step group (m4_step.c, m4_holdstep.c and
build.py per_step's wrappers).

Every view field, slot geometry value, UI event id, registry key and stock constant the step code names (bases: S_DRUM_V_*,
S_PIANO_*, S_SLOT_*, S_EV_*, ...) is read back here from the base image's own code, and the build refuses unless the
table says the same. The witnesses decode instructions and sum split immediates (1.7.1 encodes &v[SEQ] as add.w + adds,
1.6.x as add.w + add.w); they search inside each function rather than at fixed entry offsets wherever 1.6.1 / 1.6.8 / 1.7.1
differ, so all three bases pass and a moved field on a new base refuses the build instead of corrupting the view (P2: on
1.7.1 the 1.6.x literals wrote tick stamps over the drum view's sequence handle).

derive(img, s) returns {name: value} for the table names it can read from stock's code and raises Refused for a shape it
does not recognise; check(img, s) compares that with the table. Labels in the messages: what stock has, what we expected.
"""
import re
import struct

BASE = 0x08040000
M4_RAM = 0x30000000
# m4_step.c's slot choices (its #defines; check_c_constants() reads them back from the source)
PIANO_SLOT, AT_SLOT_REC, AT_SLOT_OUT = 6, 4, 5
FIL_BYTES = 88                      # m4_step.c / m4_diag.c: u32 file[22] (stock's DOC_READ memsets its FIL with this)
NOTE_LOOP = 511                     # m4_step.c: for (j = 0; j < 511; j++) over a note container
HELD_N = 32                         # the drum view's held-step list (STEP_PRESS: cmp r1, #0x1f)


class Refused(SystemExit):
    pass


def _md():
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB, CS_MODE_MCLASS
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
    md.skipdata = True                      # jump tables inside a function (1.6.8's BUTTON_EVENT) decode as .byte
    return md


REG = {"sb": "r9", "sl": "r10", "fp": "r11", "ip": "r12"}
def _r(x):
    return REG.get(x, x)


def _imm(t):
    return int(t.lstrip("#"), 0)


class Code:
    """Disassembly helpers over one stock image."""
    def __init__(self, img, label):
        self.img, self.label, self.md = img, label, _md()

    def fail(self, msg):
        raise Refused(f"step witness ({self.label}): {msg}")

    def ins(self, at, n):
        return list(self.md.disasm(bytes(self.img[at - BASE:at - BASE + n]), at))

    def txt(self, i):
        return f"{i.mnemonic} {i.op_str}".strip()

    def u16(self, a):
        return struct.unpack_from("<H", self.img, a - BASE)[0]

    def u32(self, a):
        return struct.unpack_from("<I", self.img, a - BASE)[0]

    def lit(self, i):
        """The word a PC-relative ldr reads (None if i is not one)."""
        m = re.fullmatch(r"(\w+), \[pc, #(-?0x[0-9a-f]+|-?\d+)\]", i.op_str)
        if not m or not i.mnemonic.startswith("ldr") or i.mnemonic.startswith(("ldrb", "ldrh", "ldrd")):
            return None
        return self.u32(((i.address + 4) & ~3) + int(m.group(2), 0))

    def bl(self, i):
        if i.mnemonic in ("bl", "b.w", "b", "blo", "beq", "bne", "bhi", "bls", "beq.w", "bne.w", "bhi.w", "bls.w", "blt", "bgt"):
            return _imm(i.op_str)
        return None

    def decode_bl(self, at):
        i = self.ins(at, 4)
        if not i or i[0].mnemonic != "bl":
            self.fail(f"{at:#x}: expected a bl, stock has {[self.txt(x) for x in i[:1]]}")
        return _imm(i[0].op_str)

    def body(self, entry, limit=0x800):
        """The function's instructions from entry up to (not including) the next push (or limit bytes)."""
        out = []
        for i in self.ins(entry, limit):
            if out and i.mnemonic.startswith("push"):
                break
            out.append(i)
        return out

    def table_branch(self, i, k):
        """Target of entry k of the tbb / tbh at instruction i."""
        tb = i.address + 4
        if i.mnemonic == "tbb":
            return tb + 2 * self.img[tb + k - BASE]
        return tb + 2 * self.u16(tb + 2 * k)

    def callers(self, target, lo=0x08100000, hi=None):
        """Every T32 bl in [lo, hi) to target (decoded at every halfword)."""
        img, out = self.img, []
        hi = min(hi or BASE + len(img), BASE + len(img)) - 4
        for o in range(lo - BASE, hi - BASE, 2):
            h1, h2 = struct.unpack_from("<HH", img, o)
            if h1 >> 11 != 0x1E or (h2 & 0xD000) != 0xD000:
                continue
            s = (h1 >> 10) & 1
            imm = (s << 24) | ((1 - (((h2 >> 13) & 1) ^ s)) << 23) | ((1 - (((h2 >> 11) & 1) ^ s)) << 22) \
                | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
            if BASE + o + 4 + (imm - (1 << 25) if s else imm) == target:
                out.append(BASE + o)
        return out

    def trace(self, at, n, init):
        """Follow registers that hold (view + k) or a literal through a straight run of code (branches ignored), and
        record the view fields it reads / writes and the arguments of each bl. init: {reg: ("v", k) | ("c", value)}.
        Returns [(insn, kind, value, extra)]: kind "ld" / "st" (value = field, extra = (size, target register,
        writeback)), "ldi" / "sti" (an indexed field: view + 4 x idx + value), "bl" (value = target, extra = the
        r0-r3 values), "lit" (value = the literal word, extra = the destination register)."""
        regs = {_r(k): v for k, v in init.items()}
        out = []
        for i in self.ins(at, n):
            m, ops = i.mnemonic, i.op_str
            base_m = re.sub(r"(eq|ne|lo|hs|hi|ls|ge|lt|gt|le|mi|pl|cs|cc)$", "", m) if m not in ("bls", "bhs", "blo", "bhi") else m
            mem = re.fullmatch(r"(\w+), \[(\w+)(?:, #(-?0x[0-9a-f]+|-?\d+))?\](!)?", ops)
            mem_post = re.fullmatch(r"(\w+), \[(\w+)\], #(-?0x[0-9a-f]+|-?\d+)", ops)
            if base_m.startswith(("ldr", "str")) and mem and mem.group(2) == "pc":
                w = self.lit(i)
                regs[_r(mem.group(1))] = ("c", w)
                out.append((i, "lit", w, _r(mem.group(1))))
                continue
            if base_m.startswith(("ldr", "str")) and not base_m.startswith(("ldrd", "strd", "ldm", "stm")) and (mem or mem_post):
                g = mem or mem_post
                rt, rb, off = _r(g.group(1)), _r(g.group(2)), int(g.group(3), 0) if g.group(3) else 0
                size = "b" if re.match(r"(ldr|str)s?b", base_m) else "h" if re.match(r"(ldr|str)s?h", base_m) else "w"
                b = regs.get(rb)
                if mem_post:
                    field = b[1] if b and b[0] in ("v", "vi") else None
                    if b and b[0] in ("v", "vi"):
                        out.append((i, ("ld" if base_m.startswith("ldr") else "st") + ("i" if b[0] == "vi" else ""), field, (size, rt, True)))
                        regs[rb] = (b[0], b[1] + off)
                else:
                    if b and b[0] in ("v", "vi"):
                        out.append((i, ("ld" if base_m.startswith("ldr") else "st") + ("i" if b[0] == "vi" else ""), b[1] + off,
                                    (size, rt, bool(mem.group(4)))))
                        if mem.group(4):
                            regs[rb] = (b[0], b[1] + off)
                if base_m.startswith("ldr"):
                    regs[rt] = None
                continue
            if m in ("bl", "blx"):
                if m == "bl":
                    out.append((i, "bl", _imm(ops), {r: regs.get(r) for r in ("r0", "r1", "r2", "r3")}))
                for r in ("r0", "r1", "r2", "r3", "r12", "lr"):
                    regs[r] = None
                continue
            a = [_r(x) for x in ops.split(", ")] if ops else []
            def val(x):
                return regs.get(x)
            new = "keep"
            if base_m in ("mov", "movs") and len(a) == 2 and not a[1].startswith("#"):
                new = val(a[1])
            elif base_m in ("add", "adds", "add.w", "adds.w", "addw", "sub", "subs", "sub.w", "subs.w", "subw") and a:
                sign = -1 if base_m.startswith("sub") else 1
                if len(a) == 2 and a[1].startswith("#"):
                    v = val(a[0]); new = (v[0], v[1] + sign * _imm(a[1])) if v else None
                elif len(a) == 3 and a[2].startswith("#"):
                    v = val(a[1]); new = (v[0], v[1] + sign * _imm(a[2])) if v else None
                elif len(a) == 2 and sign == 1:
                    x, y = val(a[0]), val(a[1])
                    new = (x[0], x[1] + y[1]) if x and y and x[0] in ("v", "vi") and y[0] == "c" else \
                          (y[0], y[1] + x[1]) if x and y and y[0] in ("v", "vi") and x[0] == "c" else None
                elif len(a) == 4 and a[3] == "lsl #2" and sign == 1:
                    x = val(a[1]); new = ("vi", x[1]) if x and x[0] == "v" else None
                else:
                    new = None
            if new != "keep":
                if a:
                    regs[a[0]] = new
                continue
            if base_m.startswith(("cmp", "cmn", "tst", "teq", "b", "cb", "it", "nop", "push", "vst", "vcmp", "vmrs")) \
                    and not base_m.startswith(("bic", "bfi", "bfc")):
                continue
            if base_m.startswith(("pop", "ldm")):
                for r in re.findall(r"r\d+|sb|sl|fp|ip|lr", ops):
                    regs[_r(r)] = None
                continue
            if a:
                regs[a[0]] = None
        return out

    def fields(self, tr, kind, size=None):
        return [(i, v, x) for i, k, v, x in tr if k == kind and (size is None or x[0] == size)]


def derive(img, s, doc_read_callers=None):
    """{table name: value read from stock's code} for the step group; raises Refused on a shape it does not know."""
    c = Code(img, s.label)
    fail, T = c.fail, c.txt
    got = {}

    def put(name, v, where):
        if name in got and got[name] != v:
            fail(f"{name}: {where} gives {v:#x}, an earlier witness {got[name]:#x}")
        got[name] = v

    V = {"r0": ("v", 0)}
    # ---- drum view fields -------------------------------------------------------------------------------------------
    tr = c.trace(s.SNAPSHOT, 0x68, V)
    lds = c.fields(tr, "ld")
    if not lds:
        fail(f"SNAPSHOT {s.SNAPSHOT:#x}: reads no view field")
    put("DRUM_V_CONTAINER", lds[0][1], "SNAPSHOT's first view read (the note container)")
    allins = c.ins(s.SNAPSHOT, 0x68)
    prev = {i.address: p for p, i in zip(allins, allins[1:])}
    pad = [v for i, v, x in lds if prev.get(i.address) is not None and T(prev[i.address]) == "ldrh.w r2, [sp, #2]"]
    if len(pad) != 1:
        fail(f"SNAPSHOT: expected one view read compared with the record's pad (after ldrh.w r2, [sp, #2]), found {pad}")
    put("DRUM_V_PAD", pad[0], "SNAPSHOT's pad compare")
    if not any(k == "bl" and v == s.STEP_MATCH for _, k, v, _ in c.trace(s.SNAPSHOT, 0x100, V)):
        fail(f"SNAPSHOT does not call STEP_MATCH {s.STEP_MATCH:#x}")

    tr = c.trace(s.DRUM_SET_TAB, 0x18, V)
    st = c.fields(tr, "st", "b")
    if len(st) != 1 or not any(k == "bl" and v == s.DRUM_HEADER for _, k, v, _ in tr):
        fail(f"DRUM_SET_TAB {s.DRUM_SET_TAB:#x}: expected one byte store of r1 to the view then bl DRUM_HEADER, stock has "
             f"{[T(i) for i, *_ in tr]}")
    put("DRUM_V_TAB", st[0][1], "DRUM_SET_TAB's store")

    lds = c.fields(c.trace(s.DRUM_ENCODER, 0x8, V), "ld")
    if not lds:
        fail(f"DRUM_ENCODER {s.DRUM_ENCODER:#x}: does not start with the sequence read")
    put("DRUM_V_SEQ", lds[0][1], "DRUM_ENCODER's first read (the bound sequence)")

    ins = c.ins(s.STEP_PRESS, 0x48)
    if [T(i) for i in ins[:2]] != ["cmp r1, #0xf", f"bhi #{s.STEP_PRESS_SKIP:#x}"] or c.u16(s.STEP_PRESS_SKIP) != 0x4770:
        fail(f"STEP_PRESS {s.STEP_PRESS:#x}: not cmp r1, #15; bhi STEP_PRESS_SKIP (bx lr)")
    tr = c.trace(s.STEP_PRESS, 0x48, V)
    nxt = {i.address: n for i, n in zip(ins, ins[1:])}
    for i, v, x in c.fields(tr, "ld"):
        n = T(nxt[i.address])
        if n == "adds r1, r1, r3":
            put("DRUM_V_STEP_OFFSET", v, "STEP_PRESS: step = pad + [view + offset]")
        elif n == "subs r1, r1, r3":
            put("DRUM_V_FIRST", v, "STEP_PRESS: idx = step - [view + first]")
    texts = [T(i) for i in ins]
    if "cmp r1, #0x1f" not in texts:
        fail("STEP_PRESS: the visible-step bound cmp r1, #0x1f (32 held stamps) is gone")
    for k in range(len(ins) - 2):
        a = re.fullmatch(r"add\.w r1, r1, #(0x[0-9a-f]+)", texts[k])
        b = re.fullmatch(r"adds r1, #(0x[0-9a-f]+|\d+)", texts[k + 1])
        if a and b:
            if "str.w r3, [r0, r1, lsl #2]" not in texts[k:]:
                fail("STEP_PRESS: the held stamp is not stored at [view, idx << 2]")
            put("DRUM_V_HELD", (int(a.group(1), 0) + int(b.group(1), 0)) * 4, "STEP_PRESS's held-stamp index")
            lits = [c.lit(i) for i in ins[k + 2:k + 4] if c.lit(i) is not None]
            if not lits:
                fail("STEP_PRESS: no tick literal after the held index")
            put("UI_TICK_MS", lits[0], "STEP_PRESS's tick read")
            break
    else:
        fail("STEP_PRESS: no add.w r1, r1, #a; adds r1, #b (the held-stamp index)")
    for site_name in ("HOLD_TAP_PAD", "HOLD_TAP_TOUCH"):
        site = getattr(s, site_name)
        pre = c.ins(site - 0x1C, 0x20)
        if [T(i) for i in pre[:2]] != ["add.w r3, r0, r1, lsl #2", "add.w r3, r3, #0x11000"] or T(pre[-1]) != "cmp.w r3, #0x3e8":
            fail(f"{site_name} {site:#x}: not add.w r3, r0, r1, lsl #2; add.w r3, r3, #0x11000 ... cmp.w r3, #1000")
        ldi = c.fields(c.trace(site - 0x1C, 0x1C, V), "ldi")
        if not ldi:
            fail(f"{site_name}: no held-stamp read before the tap test")
        put("DRUM_V_HELD", ldi[0][1], f"{site_name}'s held-stamp read")
        lits = [c.lit(i) for i in pre if c.lit(i) is not None]
        if len(lits) != 1:
            fail(f"{site_name}: expected one tick literal before the tap test")
        put("UI_TICK_MS", lits[0], f"{site_name}'s tick read")
        blo = c.ins(site + 4, 2)
        if not blo or blo[0].mnemonic != "blo":
            fail(f"{site_name}: no blo after the tap test")
        tgt = c.ins(c.bl(blo[0]), 4)
        if not tgt or tgt[0].mnemonic != "bl" or _imm(tgt[0].op_str) != s.STEP_TOGGLE:
            fail(f"{site_name}: a tap (< 1000 ms) does not reach bl STEP_TOGGLE {s.STEP_TOGGLE:#x}")

    DEF_NAMES = ("DRUM_V_DEF_VEL", "DRUM_V_DEF_PROB", "DRUM_V_DEF_OFFSET")
    stores = []
    for f, site_name in enumerate(("STEP_EDIT_VEL", "STEP_EDIT_PROB", "STEP_EDIT_OFFSET")):
        b = c.body(getattr(s, site_name), 0x180)
        hits = []
        for i, j in zip(b, b[1:]):
            m = re.fullmatch(r"str(?:\.w)? (\w+), \[r5, #(0x[0-9a-f]+)\]", T(j))
            if T(i) == "add.w r5, r5, #0x11000" and m:
                hits.append(0x11000 + int(m.group(2), 0))
        if len(hits) != 1:
            fail(f"{site_name}: expected one add.w r5, r5, #0x11000; str [r5, #imm] (the new-step field it edits), found {hits}")
        stores.append(hits[0])
        put(DEF_NAMES[f], hits[0], f"{site_name}'s new-step store")
    tr = c.trace(s.STEP_DEFAULTS_READ, 0x10, {"r4": ("v", 0)})
    lds = c.fields(tr, "ld")
    if T(c.ins(s.STEP_DEFAULTS_READ, 4)[0]) != "add.w r2, r4, #0x11000" or len(lds) < 2 or lds[0][2][0] != "b":
        fail(f"STEP_DEFAULTS_READ {s.STEP_DEFAULTS_READ:#x}: not add.w r2, r4, #0x11000; ldrb.w r1, [r2, #vel]; ...; "
             f"ldr.w r2, [r2, #prob]")
    put("DRUM_V_DEF_VEL", lds[0][1], "STEP_DEFAULTS_READ's velocity read")
    put("DRUM_V_DEF_PROB", lds[1][1], "STEP_DEFAULTS_READ's probability read")
    add = c.decode_bl(s.STEP_TOGGLE + 0x1A)
    if not s.STEP_TOGGLE - 0x400 < add < s.STEP_DEFAULTS_READ < s.STEP_TOGGLE or \
            "mov r4, r0" not in [T(i) for i in c.ins(add, 0x10)]:
        fail(f"STEP_DEFAULTS_READ is not inside STEP_TOGGLE's add-step function {add:#x} with r4 = the view (mov r4, r0)")
    if c.decode_bl(s.STEP_TOGGLE + 0x0C) != s.STEP_HAS_NOTE or [T(i) for i in c.ins(s.STEP_TOGGLE, 4)] != \
            ["push {r3, r4, r5, lr}", "cmp r1, #0x1f"]:
        fail("STEP_TOGGLE: not push {r3, r4, r5, lr}; cmp r1, #0x1f; ...; bl STEP_HAS_NOTE")
    if not any(T(i) == f"bl #{s.ANY_SELECTED:#x}" for i in c.ins(s.STEP_EDIT_VEL, 0x20)):
        fail(f"STEP_EDIT_VEL does not ask ANY_SELECTED {s.ANY_SELECTED:#x}")

    # the drum PUBLISH callers (velocity / probability / offset edits): (MODEL, view + SEQ, [view + CONTAINER]); then GRID
    pubs = [a for a in c.callers(s.PUBLISH) if s.STEP_EDIT_VEL <= a < s.STEP_EDIT_OFFSET + 0x180]
    if len(pubs) != 3:
        fail(f"expected 3 PUBLISH calls in the drum edit functions, found {[hex(a) for a in pubs]}")
    for a in pubs:
        tr = c.trace(a - 0x14, 0x18, {"r5": ("v", 0)})
        bl = [x for i, k, v, x in tr if k == "bl" and v == s.PUBLISH]
        ld2 = [v for i, k, v, x in tr if k == "ld" and x[1] == "r2"]
        if not bl or bl[0]["r1"] is None or bl[0]["r1"][0] != "v" or not ld2 or bl[0]["r0"] != ("c", s.MODEL):
            fail(f"PUBLISH caller {a:#x}: not (MODEL literal, view + seq, [view + container])")
        put("DRUM_V_SEQ", bl[0]["r1"][1], f"PUBLISH caller {a:#x}'s sequence argument")
        put("DRUM_V_CONTAINER", ld2[-1], f"PUBLISH caller {a:#x}'s container argument")
        nx = c.ins(a + 4, 6)
        if len(nx) < 2 or not re.fullmatch(r"mov r0, r\d", T(nx[0])) or T(nx[1]) != f"bl #{s.GRID:#x}":
            fail(f"PUBLISH caller {a:#x}: not followed by mov r0, rX; bl GRID {s.GRID:#x}")
    for a in c.callers(s.PUBLISH):
        w = [c.lit(i) for i in c.ins(a - 0x14, 0x14) if c.lit(i) is not None and T(i).startswith("ldr r0")]
        if w and w[-1] != s.MODEL:
            fail(f"PUBLISH caller {a:#x} passes {w[-1]:#x} as the model, not MODEL {s.MODEL:#x}")

    # ---- the drum header: tab byte, slot keys, bar ----------------------------------------------------------------
    tr = c.trace(s.DRUM_HEADER, 0x80, V)
    tab = c.fields(tr, "ld", "b")
    if not tab:
        fail("DRUM_HEADER: no tab byte read")
    put("DRUM_V_TAB", tab[0][1], "DRUM_HEADER's tab test")
    ldrne = [c.lit(i) for i in c.ins(s.DRUM_HEADER, 0x20) if i.mnemonic == "ldrne"]
    if len(ldrne) != 1:
        fail("DRUM_HEADER: no ldrne r0, =<Step tab key table>")
    put("DRUM_KEYS", ldrne[0], "DRUM_HEADER's Step-tab key table literal")
    bars = [x["r0"][1] for i, k, v, x in tr if k == "bl" and x["r0"] and x["r0"][0] == "v" and x["r1"] and x["r1"][0] == "v"]
    if not bars:
        fail("DRUM_HEADER: no bar call (view + bar, view + slot descriptor)")
    put("DRUM_BAR", bars[0], "DRUM_HEADER's bar call")
    sub = [re.fullmatch(r"subw r3, r1, #(0x[0-9a-f]+)", T(i)) for i in c.ins(s.DRUM_ENCODER, 0x30)]
    sub = [int(m.group(1), 0) for m in sub if m]
    cmpn = [re.fullmatch(r"cmp r3, #(0x[0-9a-f]+|\d+)", T(i)) for i in c.ins(s.DRUM_ENCODER, 0x30)]
    cmpn = [int(m.group(1), 0) for m in cmpn if m]
    if len(sub) != 1 or not cmpn:
        fail("DRUM_ENCODER: no subw r3, r1, #first; cmp r3, #n (the Step-tab key switch)")
    off = s.DRUM_KEYS - M4_RAM
    if off < 0 or off + 16 > s.M4_DATA_INIT_LEN:
        fail(f"DRUM_KEYS {s.DRUM_KEYS:#x} is not inside the M4 .data block")
    boot = [c.u16(s.M4_DATA_INIT + off + 2 * k) for k in range(8)]
    if any(boot[4:]) or not all(0 <= k - sub[0] <= cmpn[-1] for k in boot[:4]):
        fail(f"DRUM_KEYS at boot {[hex(k) for k in boot]}: slots 5-8 must be empty (ours) and 1-4 stock's Step keys "
             f"{sub[0]:#x}..{sub[0] + cmpn[-1]:#x}")
    if sum(1 for o in range(0, len(img) - 3, 4) if c.u32(BASE + o) == s.DRUM_KEYS) != 1:
        fail(f"DRUM_KEYS {s.DRUM_KEYS:#x}: more than one image word holds it (another reader / writer of the key table)")

    # ---- slot geometry -----------------------------------------------------------------------------------------
    if c.ins(s.BAR_TEXT, 6) and [T(i) for i in c.ins(s.BAR_TEXT, 6)] != ["cmp r1, #7", f"bls #{s.BAR_TEXT + 6:#x}", "bx lr"]:
        fail(f"BAR_TEXT {s.BAR_TEXT:#x}: not cmp r1, #7; bls; bx lr")
    ins = c.ins(s.BAR_TEXT, 0x80)
    texts = [T(i) for i in ins]
    for k in range(len(texts) - 4):
        a = re.fullmatch(r"mov\.w r3, #(0x[0-9a-f]+)", texts[k])
        if a and texts[k + 1] == "mla r0, r3, r1, r0":
            b = re.fullmatch(r"adds r0, #(0x[0-9a-f]+)", texts[k + 2])
            d = re.fullmatch(r"strb\.w r3, \[r0, #(0x[0-9a-f]+)\]", texts[k + 4])
            if b and texts[k + 3] == "movs r3, #0" and d:
                put("SLOT_STRIDE", int(a.group(1), 0), "the clear-slot helper's mla")
                put("BAR_SLOT0", int(b.group(1), 0), "the clear-slot helper's first slot")
                put("SLOT_TEXT_OVR", int(d.group(1), 0), "the clear-slot helper's text-override store")
                break
    else:
        fail("BAR_TEXT: no clear-slot helper (mov.w r3, #stride; mla r0, r3, r1, r0; adds r0, #slot0; movs r3, #0; "
             "strb.w r3, [r0, #text])")
    own = [int(m.group(1), 0) for m in (re.fullmatch(r"mov\.w r3, #(0x[0-9a-f]+)", x) for x in texts[:12]) if m]
    if not own or own[0] != got["SLOT_STRIDE"]:
        fail(f"SLOT_STRIDE: BAR_TEXT's own stride {own[:1]} disagrees with the clear-slot helper's")
    refresh = c.decode_bl(s.SLOT_SET + 0x3E)
    rb = c.ins(refresh, 0x180)
    titles = [re.fullmatch(r"add\.w r0, r4, #(0x[0-9a-f]+)", T(i)) for i, j in zip(rb, rb[1:])
              if T(j) == f"bl #{s.SLOT_TITLE:#x}"]
    if not titles or not titles[0]:
        fail(f"SLOT_SET's refresh {refresh:#x}: no add.w r0, r4, #title; bl SLOT_TITLE")
    put("SLOT_TITLE_OFF", int(titles[0].group(1), 0), "SLOT_SET's title call")

    # ---- event ids ---------------------------------------------------------------------------------------------
    b = c.body(s.DRUM_EVENT, 0x200)
    bt = [T(i) for i in b]
    for k in range(len(b) - 1):
        m = re.fullmatch(r"cmp r3, #(0x[0-9a-f]+)", bt[k])
        if m and b[k + 1].mnemonic == "beq":
            t = [T(i) for i in c.ins(_imm(b[k + 1].op_str), 8)]
            if t[:3] == ["ldr r2, [r1, #0xc]", "ldrh r1, [r1, #8]", f"bl #{s.DRUM_ENCODER:#x}"]:
                put("EV_ENCODER", int(m.group(1), 0), "DRUM_EVENT's encoder case")
                break
    else:
        fail("DRUM_EVENT: no cmp r3, #id; beq to ldr r2, [r1, #0xc]; ldrh r1, [r1, #8]; bl DRUM_ENCODER")
    for k in range(len(b) - 3):
        m = re.fullmatch(r"subs r3, #(0x[0-9a-f]+)", bt[k])
        if m and bt[k + 1] == "cmp r3, #9" and b[k + 3].mnemonic == "tbb":
            first = int(m.group(1), 0)
            for idx, want in ((2, "#0"), (3, "#1")):
                t = [T(i) for i in c.ins(c.table_branch(b[k + 3], idx), 8)]
                if t[0] != f"movs r1, {want}" or f"bl #{s.DRUM_SET_TAB:#x}" not in t[1:3]:
                    fail(f"DRUM_EVENT's tab case {idx} is {t[:3]}, not movs r1, {want}; ...; bl DRUM_SET_TAB")
            put("EV_TAB_EVENT", first + 2, "DRUM_EVENT's Step tab case")
            put("EV_TAB_SEQUENCE", first + 3, "DRUM_EVENT's Sequence tab case")
            break
    else:
        fail("DRUM_EVENT: no subs r3, #first; cmp r3, #9; bhi; tbb (the header tabs)")
    for k in range(len(b) - 1):
        m = re.fullmatch(r"movw r2, #(0x[0-9a-f]+)", bt[k])
        if m and bt[k + 1] == "cmp r3, r2" and b[k + 2].mnemonic.startswith("bhi"):
            got["ACT_BOUND_CODE"] = int(m.group(1), 0)
            break
    else:
        fail("DRUM_EVENT: no movw r2, #last; cmp r3, r2; bhi (the header actions' upper bound)")
    p = c.ins(s.PIANO_EVENT, 0x60)
    pt = [T(i) for i in p]
    subs = [(k, int(re.fullmatch(r"subs r3, #(0x[0-9a-f]+)", x).group(1), 0)) for k, x in enumerate(pt)
            if re.fullmatch(r"subs r3, #(0x[0-9a-f]+)", x)]
    tabs = [(k, v) for k, v in subs if pt[k + 1] == "cmp r3, #4"]
    encs = [(k, v) for k, v in subs if pt[k + 1] == "cmp r3, #0x1b"]
    if len(tabs) != 1 or len(encs) != 1:
        fail(f"PIANO_EVENT {s.PIANO_EVENT:#x}: expected subs r3, #k; cmp r3, #4 (tabs) and subs r3, #k; cmp r3, #0x1b")
    put("EV_TAB_EVENT", tabs[0][1], "PIANO_EVENT's tab range")
    put("EV_TAB_AUTOMATION", tabs[0][1] + 2, "PIANO_EVENT's tab range (Event, Sequence, Automation)")
    k, first = encs[0]
    tbh = p[k + 3]
    if tbh.mnemonic != "tbh":
        fail("PIANO_EVENT: the encoder range is not a tbh")
    t = [T(i) for i in c.ins(c.table_branch(tbh, 2), 8)]
    if t[:2] != ["ldr r2, [r1, #0xc]", "ldrh r1, [r1, #8]"] or not t[2].startswith("bl "):
        fail(f"PIANO_EVENT: case {first + 2:#x} is {t[:3]}, not the encoder handler (key ldrh [ev, #8], value [ev, #0xc])")
    put("EV_ENCODER", first + 2, "PIANO_EVENT's encoder case")
    if c.u32(s.DRUM_VIEW_VT + 48) != s.DRUM_EVENT | 1 or c.u32(s.PIANO_VIEW_VT + 48) != s.PIANO_EVENT | 1:
        fail("the drum / piano view vtables' event slot (+48) is not DRUM_EVENT / PIANO_EVENT")

    # ---- piano roll ---------------------------------------------------------------------------------------------
    PH = s.PIANO_HEADER
    tr = c.trace(PH, 0x100, V)
    bls = [(i, v, x) for i, k, v, x in tr if k == "bl"]
    if not bls or not bls[0][2]["r0"] or bls[0][2]["r0"][0] != "v":
        fail("PIANO_HEADER: does not start by clearing its bar's slots (r0 = view + bar)")
    put("PIANO_BAR", bls[0][2]["r0"][1], "PIANO_HEADER's slot-clear loop")
    cg = [x for i, v, x in bls if v == s.CONTEXT_GET]
    if not cg or not cg[0]["r1"] or cg[0]["r1"][0] != "v" or cg[0]["r0"] != ("c", s.MODEL):
        fail("PIANO_HEADER: its first CONTEXT_GET is not (MODEL, view + note context, ...)")
    put("PIANO_V_NOTE_CTX", cg[0]["r1"][1], "PIANO_HEADER's first CONTEXT_GET")
    ps = [x for i, v, x in bls if v == s.PIANO_SELECTED]
    if not ps or not ps[0]["r1"] or ps[0]["r1"][0] != "v":
        fail("PIANO_HEADER: its first PIANO_SELECTED is not (view, view + selection list, ...)")
    put("PIANO_SEL", ps[0]["r1"][1], "PIANO_HEADER's first PIANO_SELECTED")
    ins = c.ins(PH, 0x120)
    nxt = {i.address: n for i, n in zip(ins, ins[1:])}
    mode = [(i, v) for i, v, x in c.fields(c.trace(PH, 0x120, V), "ld", "b") if T(nxt[i.address]) == "cmp r3, #1"]
    if not mode:
        fail("PIANO_HEADER: no mode byte read followed by cmp r3, #1")
    put("PIANO_V_SEQMODE", mode[0][1], "PIANO_HEADER's mode dispatch")
    k = [i.address for i in ins].index(mode[0][0].address)
    d = ins[k + 1:k + 7]
    if [i.mnemonic for i in d] != ["cmp", "beq.w", "cmp", "beq.w", "cmp", "bne.w"] or \
            [T(i) for i in d[0::2]] != ["cmp r3, #1", "cmp r3, #2", "cmp r3, #0"]:
        fail(f"PIANO_HEADER: the mode dispatch is {[T(i) for i in d]}, not 1 Sequence / 2 / 0 note edit")
    seq, mode0 = _imm(d[1].op_str), d[5].address + 4
    # mode 0 (note edit): the flash key table [Event, Start, Note, Length, Vel, Prob, 0, Auto]; our slot 7 must be empty
    tr = c.trace(mode0, 0x20, {"r4": ("v", 0)})
    keytab = [v for i, k, v, x in tr if k == "lit" and x == "r7"]
    if not keytab or not BASE <= keytab[0] < BASE + len(img) or c.u16(keytab[0] + 2 * PIANO_SLOT):
        fail(f"PIANO_HEADER: the note-edit key table's slot {PIANO_SLOT + 1} is not empty in flash ({keytab})")
    got["NOTE_KEYTAB"] = keytab[0]
    # Sequence: the RAM key table (two of them, by the note context's +0x10 word), keys / ctx / values arrays
    tr = c.trace(seq, 0x60, {"r4": ("v", 0)})
    si = c.ins(seq, 0x10)
    if len(si) < 4 or T(si[2]) != "cmp r3, #0" or si[3].mnemonic != "beq":
        fail(f"PIANO_HEADER's Sequence branch {seq:#x}: not ldr [note ctx + 0x10]; cmp r3, #0; beq")
    nctx = c.fields(c.trace(seq, 8, {"r4": ("v", 0)}), "ld")
    if not nctx or nctx[0][1] != got["PIANO_V_NOTE_CTX"] + 0x10:
        fail(f"PIANO_HEADER's Sequence branch: its table choice does not read the note context's +0x10 word")
    tabs = [v for i, k, v, x in tr if k == "lit" and x == "r3"][:1]
    alt = [c.lit(i) for i in c.ins(_imm(si[3].op_str), 4) if c.lit(i) is not None]
    if not tabs or not alt:
        fail("PIANO_HEADER's Sequence branch: its two key tables are not loaded by ldr r3, =table")
    got["SEQ_KEYTABS"] = tabs + alt[:1]
    for t in tabs + alt[:1]:
        o = t - M4_RAM
        if not 0 <= o <= s.M4_DATA_INIT_LEN - 16:
            fail(f"Sequence key table {t:#x} is not in the M4 .data block")
        if c.u16(s.M4_DATA_INIT + o + 2 * AT_SLOT_REC) or c.u16(s.M4_DATA_INIT + o + 2 * AT_SLOT_OUT):
            fail(f"Sequence key table {t:#x}: slots {AT_SLOT_REC + 1} / {AT_SLOT_OUT + 1} (AT Rec / AT Out) are not empty")
        if sum(1 for q in range(0, len(img) - 3, 4) if c.u32(BASE + q) == t) != 1:
            fail(f"Sequence key table {t:#x}: more than one image word holds it")
    keys = [v for i, k, v, x in tr if k == "st" and x[0] == "h" and x[2]]
    ctxs = [v for i, k, v, x in tr if k == "st" and x[0] == "w" and x[2]]
    cgs = [x for i, k, v, x in tr if k == "bl" and v == s.CONTEXT_GET]
    if not keys or not ctxs or not cgs or not cgs[0]["r3"] or cgs[0]["r3"][0] != "v":
        fail("PIANO_HEADER's Sequence loop: not strh [keys, #2]!; str [ctx, #4]!; CONTEXT_GET(.., values)")
    put("PIANO_SLOT_KEYS", keys[0], "the Sequence loop's key store")
    put("PIANO_SLOT_CTX", ctxs[0], "the Sequence loop's context store")
    put("PIANO_SLOT_VALS", cgs[0]["r3"][1], "the Sequence loop's value pointer")
    tail = [x for i, k, v, x in c.trace(seq, 0xC0, {"r4": ("v", 0)}) if k == "bl" and x["r1"] and x["r1"] == ("v", got["PIANO_SLOT_CTX"])]
    if not tail:
        fail("PIANO_HEADER: the bar is not filled from the slot descriptor (bl with r1 = view + ctx)")

    # ---- model, header, page ids --------------------------------------------------------------------------------
    h = c.ins(s.HEADER_GEN, 0x20)
    hl = [re.fullmatch(r"ldrb\.w (r\d), \[r0, #(0x[0-9a-f]+)\]", T(i)) for i in h]
    hl = [m for m in hl if m]
    if len(hl) != 2:
        fail("HEADER_GEN: expected ldrb.w rX, [r0, #header_on] and ldrb.w rY, [r0, #page] in its first 0x20 B")
    put("MODEL_HEADER_ON", int(hl[0].group(2), 0), "HEADER_GEN's enable byte")
    put("MODEL_PAGE", int(hl[1].group(2), 0), "HEADER_GEN's page byte")
    ht = [T(i) for i in c.ins(s.HEADER_TICK, 0x30)]
    m = [re.fullmatch(r"mov\.w r2, #(0x[0-9a-f]+)", x) for x in ht]
    m = [x for x in m if x]
    a = [re.fullmatch(r"add\.w r1, r6, #(0x[0-9a-f]+)", x) for x in ht]
    a = [x for x in a if x]
    if not m or not a or f"bl #{s.HEADER_GEN:#x}" not in ht:
        fail("HEADER_TICK: not mov.w r2, #desc size; ...; bl HEADER_GEN; ...; add.w r1, r6, #applied")
    put("HEADER_DESC_SIZE", int(m[0].group(1), 0), "HEADER_TICK's description copy")
    put("HEADER_APPLIED", int(a[0].group(1), 0), "HEADER_TICK's compare with the applied header")
    hi = c.ins(s.HEADER_ROOT_INIT, 0x18)
    st = [k for k, i in enumerate(hi) if re.fullmatch(r"str r3, \[r0\], #(0x[0-9a-f]+)", T(i))]
    if not st or c.lit(hi[st[0] - 1]) is None:
        fail("HEADER_ROOT_INIT: no ldr r3, =vtable; str r3, [r0], #applied")
    put("HEADER_ROOT_VTABLE", c.lit(hi[st[0] - 1]), "HEADER_ROOT_INIT's vtable store")
    put("HEADER_APPLIED", int(re.fullmatch(r"str r3, \[r0\], #(0x[0-9a-f]+)", T(hi[st[0]])).group(1), 0), "HEADER_ROOT_INIT")
    rc = c.callers(s.HEADER_ROOT_INIT)
    if len(rc) != 1 or c.lit(c.ins(rc[0] - 2, 2)[0]) is None:
        fail(f"HEADER_ROOT_INIT: expected one caller passing ldr r0, =root, found {[hex(x) for x in rc]}")
    put("HEADER_ROOT", c.lit(c.ins(rc[0] - 2, 2)[0]), "HEADER_ROOT_INIT's caller")
    hb = c.body(s.HEADER_BUILD, 0x600)
    hbt = [T(i) for i in hb]
    for k in range(len(hb) - 2):
        a = re.fullmatch(r"add\.w r7, (r\d), #(0x[0-9a-f]+)", hbt[k])
        f1 = re.fullmatch(r"addw (\w+), r4, #(0x[0-9a-f]+)", hbt[k + 1])
        f2 = re.fullmatch(r"addw (\w+), r4, #(0x[0-9a-f]+)", hbt[k + 2])
        if a and f1 and f2:
            put("HEADER_DESC_ACTIONS", int(a.group(2), 0), "HEADER_BUILD's first action record")
            lo_, hi_ = int(f1.group(2), 0), int(f2.group(2), 0)
            stride = [int(re.fullmatch(rf"adds {f1.group(1)}, #(0x[0-9a-f]+)", x).group(1), 0) for x in hbt
                      if re.fullmatch(rf"adds {f1.group(1)}, #(0x[0-9a-f]+)", x)]
            rec = [int(re.fullmatch(r"adds r7, #(0x[0-9a-f]+)", x).group(1), 0) for x in hbt if re.fullmatch(r"adds r7, #(0x[0-9a-f]+)", x)]
            if len(stride) != 1 or len(rec) != 1 or (hi_ - lo_) % stride[0]:
                fail("HEADER_BUILD: the action loop's strides (adds button, #w; adds r7, #record) are not unique")
            put("HEADER_ACTIONS", (hi_ - lo_) // stride[0], "HEADER_BUILD's button loop")
            put("HEADER_ACTION_SIZE", rec[0], "HEADER_BUILD's record stride")
            break
    else:
        fail("HEADER_BUILD: no add.w r7, rD, #actions; addw rA, r4, #first; addw rB, r4, #last")
    loop = [i.address for i in hb if T(i) == f"adds r7, #{got['HEADER_ACTION_SIZE']:#x}"][0]
    hbt = [T(i) for i in hb if loop - 0x30 <= i.address < loop + 0x60]     # the action loop around its record stride
    def one(rx, name, what):
        v = sorted({int(re.fullmatch(rx, x).group(1), 0) for x in hbt if re.fullmatch(rx, x)})
        if len(v) != 1:
            fail(f"HEADER_BUILD: {what} {v}")
        put(name, v[0], f"HEADER_BUILD's {what}")
    rx = r"ldrb\.w r1, \[(r\d), #(0x[0-9a-f]+)\]"
    em = sorted({(re.fullmatch(rx, x).group(1), int(re.fullmatch(rx, x).group(2), 0)) for x in hbt if re.fullmatch(rx, x)})
    if len(em) != 2 or em[0][0] != em[1][0] or em[1][1] != em[0][1] + 1:
        fail(f"HEADER_BUILD: the empty / lit byte reads {em} (one record register, adjacent bytes)")
    rec_reg = em[0][0]
    put("HEADER_ACTION_EMPTY", em[0][1], "HEADER_BUILD's empty-label read")
    put("HEADER_ACTION_LIT", em[1][1], "HEADER_BUILD's lit read")
    one(rf"ldrh(?:\.w)? r1, \[{rec_reg}, #(0x[0-9a-f]+)\]", "HEADER_ACTION_ID", "action id read")
    one(r"ldrb\.w r3, \[r7, #(0x[0-9a-f]+)\]", "HEADER_ACTION_GROUP", "tab group read")
    arm = [int(re.fullmatch(r"ldrb\.w r3, \[(\w+), #(0x[0-9a-f]+)\]", x).group(2), 0) for x in hbt
           if re.fullmatch(r"ldrb\.w r3, \[(sl|sb|fp|r8), #(0x[0-9a-f]+)\]", x)]
    hball = [T(i) for i in hb]
    k10 = any(f"add.w {r}, r4, #0x1000" in hball for r in ("sl", "sb", "fp", "r8"))
    if len(set(arm)) != 1 or not k10:
        fail(f"HEADER_BUILD: the armed flag read (add.w rK, r4, #0x1000; ldrb.w r3, [rK, #x]) {arm}")
    put("HEADER_ARMED", 0x1000 + arm[0], "HEADER_BUILD's layout flag")
    tl = c.ins(s.HEADER_TPL_LOAD, 0x80)
    tlt = [T(i) for i in tl]
    n_tpl = [int(re.fullmatch(r"cmp r3, #(0x[0-9a-f]+)", x).group(1), 0) for x in tlt if re.fullmatch(r"cmp r3, #(0x[0-9a-f]+)", x)]
    tpl = [c.lit(i) for i in tl if c.lit(i) is not None and BASE <= c.lit(i) < BASE + len(img)]
    if not n_tpl or s.HEADER_TEMPLATES not in tpl:
        fail(f"HEADER_TPL_LOAD: no template count / no literal HEADER_TEMPLATES {s.HEADER_TEMPLATES:#x}")
    ids = []
    pages = {}
    for t in range(n_tpl[0]):
        tb = s.HEADER_TEMPLATES + t * got["HEADER_DESC_SIZE"]
        pages[img[tb + got["HEADER_DESC_SIZE"] - 2 - BASE]] = t
        for r in range(got["HEADER_ACTIONS"]):
            ids.append(c.u16(tb + got["HEADER_DESC_ACTIONS"] + r * got["HEADER_ACTION_SIZE"] + got["HEADER_ACTION_ID"]))
    # P3 review: every M4 code immediate in 0x1000..0x10FF (cmp / mov / sub / add forms) bounds our ids too: 1.7.1 has a
    # movw #0x104C above DRUM_EVENT's 0x1047 bound (1.6.1 0x109A, 1.6.8 0x104A, 1.7.1 0x104C, M). Linear decode of
    # 0x08100000..M4_DATA_INIT (~0.8 s per base).
    imms = [0]
    lo, hi = 0x08100000, s.M4_DATA_INIT
    for i in c.md.disasm(bytes(img[lo - BASE:hi - BASE]), lo):
        if i.mnemonic.split(".")[0] in ("cmp", "cmn", "movw", "mov", "movs", "subw", "sub", "subs", "addw"):
            m = re.search(r"#(0x[0-9a-f]+)$", i.op_str)
            if m and 0x1000 <= int(m.group(1), 0) <= 0x10FF:
                imms.append(int(m.group(1), 0))
    got["ACT_BOUND_IMM"] = max(imms)
    got["ACT_BOUND"] = max(max(ids), got["ACT_BOUND_CODE"], got["ACT_BOUND_IMM"])
    for name in ("PAGE_SEQ", "PAGE_SEQ_DRUM"):
        if getattr(s, name) not in pages:
            fail(f"{name} {getattr(s, name):#x}: no header template has that page byte")
    sq = s.HEADER_TEMPLATES + pages[s.PAGE_SEQ] * got["HEADER_DESC_SIZE"] + got["HEADER_DESC_ACTIONS"]
    sid = [c.u16(sq + r * got["HEADER_ACTION_SIZE"] + got["HEADER_ACTION_ID"]) for r in range(got["HEADER_ACTIONS"])]
    if sid[1:4] != [got["EV_TAB_EVENT"], got["EV_TAB_EVENT"] + 1, got["EV_TAB_AUTOMATION"]]:
        fail(f"the SEQ page's template tabs are {[hex(x) for x in sid]}, not Event / Sequence / Automation")
    be = c.ins(s.BUTTON_EVENT, 0xA00)
    bet = [T(i) for i in be]
    for k in range(len(be) - 4):
        m = re.fullmatch(r"cmp r0, #(0x[0-9a-f]+)", bet[k])
        if m and be[k - 1].mnemonic == "bl" and be[k + 1].mnemonic == "beq":
            j = k + 3 if bet[k + 2] == "mov r0, r6" else k + 2           # 1.6.1 reloads the model first
            pg = re.fullmatch(r"ldrb\.w r3, \[r\d, #(0x[0-9a-f]+)\]", bet[j])
            if pg and int(pg.group(1), 0) == got["MODEL_PAGE"] and bet[j + 1] == f"cmp r3, #{s.PAGE_SEQ:#x}":
                put("TYPE_ONESHOT", int(m.group(1), 0), "BUTTON_EVENT's SEQ button: one-shot type test")
                # P3 review: read the page each path sets, not "some cmp / movs nearby" (PAGE_SEQ's own cmp passed for a
                # PAGE_SEQ_DRUM of 0x17). Melodic path (fall-through): movs r1, #PAGE_SEQ; bl SET_PAGE. One-shot path (the
                # beq target): cmp r3, #PAGE_SEQ; beq; cmp r3, #drum; beq; ...; movs r1, #drum; mov r0, r6; bl SET_PAGE.
                def page_set(at, n):
                    for q in range(at, min(at + n, len(be) - 3)):
                        mv = re.fullmatch(r"movs r1, #(0x[0-9a-f]+)", bet[q])
                        bl = [be[q + d] for d in (1, 2) if be[q + d].mnemonic == "bl"]
                        if mv and bl:
                            return int(mv.group(1), 0), _imm(bl[0].op_str)
                    return None, None
                mel, setp = page_set(j + 2, 12)
                tgt = _imm(be[k + 1].op_str)
                t = next((q for q, i in enumerate(be) if i.address == tgt), None)
                cq = [q for q in range(t or 0, min((t or 0) + 24, len(be) - 3)) if t is not None
                      and bet[q] == f"cmp r3, #{s.PAGE_SEQ:#x}" and be[q + 1].mnemonic.startswith("beq")]
                cm = re.fullmatch(r"cmp r3, #(0x[0-9a-f]+)", bet[cq[0] + 2]) if cq else None
                drum, setd = page_set(cq[0] + 4, 16) if cq else (None, None)
                if mel != s.PAGE_SEQ or setp is None or not cm or setd != setp or drum != int(cm.group(1), 0):
                    fail(f"BUTTON_EVENT: the SEQ button's paths are not melodic movs r1, #PAGE_SEQ; bl SET_PAGE and one-shot "
                         f"cmp r3, #drum; ...; movs r1, #drum; bl SET_PAGE (found {mel}, {cm and cm.group(1)}, {drum})")
                if drum != s.PAGE_SEQ_DRUM or s.PAGE_SEQ_DRUM == s.PAGE_SEQ:
                    fail(f"PAGE_SEQ_DRUM {s.PAGE_SEQ_DRUM:#x}: BUTTON_EVENT's one-shot SEQ path sets page {drum:#x}")
                break
    else:
        fail("BUTTON_EVENT: no bl; cmp r0, #type; beq; ldrb.w r3, [model, #page]; cmp r3, #PAGE_SEQ (the SEQ button)")
    sp = c.ins(s.SEQ_PAGE_INSERT, 0x80)
    spt = [T(i) for i in sp]
    for k in range(2, len(sp) - 1):
        if spt[k] == "mov r0, r5" and spt[k + 1] == f"bl #{s.PROJECT_TOUCH:#x}":
            a = re.fullmatch(r"add\.w (\w+), r5, #(0x[0-9a-f]+)", spt[k - 2])
            b = re.fullmatch(r"strb(?:\.w)? \w+, \[(\w+), #(0x[0-9a-f]+)\]", spt[k - 1])
            if a and b and a.group(1) == b.group(1):
                put("MODEL_DIRTY", int(a.group(2), 0) + int(b.group(2), 0), "SEQ_PAGE_INSERT's dirty flag before PROJECT_TOUCH")
                break
    else:
        fail("SEQ_PAGE_INSERT: no add.w rY, r5, #a; strb rZ, [rY, #b]; mov r0, r5; bl PROJECT_TOUCH")
    works = []
    for a in c.callers(s.SEQ_COPY):
        pre = c.ins(a - 0x40, 0x40)
        if not pre or pre[-1].address + pre[-1].size != a:
            continue
        pt = [T(i) for i in pre]
        mv = [re.fullmatch(r"mov r2, (\w+)", x) for x in pt[-6:]]
        mv = [m.group(1) for m in mv if m]
        if not mv:
            continue
        for k in range(len(pt) - 1, -1, -1):
            m = re.fullmatch(rf"add\.w {mv[-1]}, \w+, #(0x[0-9a-f]+)", pt[k])
            if m:
                n = re.fullmatch(rf"adds {mv[-1]}, #(0x[0-9a-f]+)", pt[k + 1]) if k + 1 < len(pt) else None
                works.append(int(m.group(1), 0) + (int(n.group(1), 0) if n else 0))
                break
    if len(works) < 4 or len(set(works)) != 1:
        fail(f"SEQ_COPY's callers disagree on the model's working container: {[hex(w) for w in works]}")
    put("MODEL_WORK", works[0], "SEQ_COPY's callers' destination")
    r = c.ins(s.REG_BUILD, 0x14)
    rt = [T(i) for i in r]
    n = [re.fullmatch(r"movw? r0, #(0x[0-9a-f]+)|mov\.w r0, #(0x[0-9a-f]+)", x) for x in rt]
    n = [int(m.group(1) or m.group(2), 0) for m in n if m]
    lit = [c.lit(i) for i in r if c.lit(i) is not None]
    if not n or n[0] % 32 or f"bl #{s.UI_BUMP_ALLOC:#x}" not in rt or not lit:
        fail("REG_BUILD: not mov r0, #keys x 32; bl UI_BUMP_ALLOC; ldr r3, =REGISTRY; str r0, [r3]")
    put("REG_KEYS", n[0] // 32, "REG_BUILD's allocation")
    put("REGISTRY", lit[0], "REG_BUILD's registry pointer")
    sel = [T(i) for i in c.ins(s.SELECT_TRACK, 0x30)]
    m = [k for k, x in enumerate(sel) if re.fullmatch(r"movw r1, #0x[0-9a-f]+", x) and sel[k + 1] == "adds r0, r5, #4"]
    if not m or sel[0] != "cmp r1, #7":
        fail("SELECT_TRACK: not cmp r1, #7 (8 tracks); ...; movw r1, #key; adds r0, r5, #4")
    put("KEY_SEL_TRACK", _imm(sel[m[0]].split(", ")[1]), "SELECT_TRACK's property")
    sc = []
    for a in c.callers(s.SCALE_CONTEXT):
        t = [T(i) for i in c.ins(a + 4, 0x1C)]
        ks = [int(re.fullmatch(r"movs r2, #(0x[0-9a-f]+)", x).group(1), 0) for x in t if re.fullmatch(r"movs r2, #(0x[0-9a-f]+)", x)]
        if len(ks) == 2 and ks[1] == ks[0] - 1 and t.count(f"bl #{s.CONTEXT_GET:#x}") == 2:   # Root, then Scale (= Root - 1)
            sc.append(ks)
    if len(sc) != 1:
        fail(f"SCALE_CONTEXT: expected one caller reading two keys with CONTEXT_GET (Root, Scale), found {sc}")
    put("KEY_ROOT", sc[0][0], "the scale summary's first key")
    put("KEY_SCALE", sc[0][1], "the scale summary's second key")
    midi = []
    gp = c.callers(s.GET_PROPERTY)
    gps = set(gp)
    for a in gp:
        t = [T(i) for i in c.ins(a - 4, 4)]
        m1 = re.fullmatch(r"movs r1, #(0x[0-9a-f]+)", t[0]) if len(t) == 2 else None
        m2 = re.fullmatch(r"ldr r0, \[sp, #(0x[0-9a-f]+)\]", t[1]) if len(t) == 2 else None
        if not (m1 and m2):
            continue
        for b2 in (a + 6, a + 8, a + 10):
            if b2 + 4 in gps:
                u = [T(i) for i in c.ins(b2, 4)]
                if len(u) == 2 and u[1] == m2.group(0) and re.fullmatch(r"movs r1, #(0x[0-9a-f]+)", u[0]):
                    midi.append((int(m1.group(1), 0), _imm(u[0].split(", ")[1])))
    if not midi:
        fail("GET_PROPERTY: no paired read of two properties of one object (movs r1, #k; ldr r0, [sp, #x]; bl twice)")
    got["MIDI_PAIRS"] = midi                    # check(): the table's (channel, port) must be one of stock's pairs

    # ---- the note record path ------------------------------------------------------------------------------------
    sv = s.STEP_SAVE_SITE
    if [T(i) for i in c.ins(sv, 8)] != ["ldrb.w r3, [sp, #8]", "subs r3, #1", "cmp r3, #3"]:
        fail("STEP_SAVE_SITE: not ldrb.w r3, [sp, #8]; subs r3, #1; cmp r3, #3 (the record's kind at sp + 8)")
    if c.decode_bl(sv - 0x0A) != s.XML_ADD or c.decode_bl(sv - 4) != s.XML_SET_U32:
        fail("STEP_SAVE_SITE: not after bl XML_ADD; ...; bl XML_SET_U32 (the 'chan' attribute)")
    pre = c.ins(sv - 0x80, 0x80)
    pt = [T(i) for i in pre]
    r4 = [k for k, x in enumerate(pt) if re.match(r"\w+(\.w)? r4,", x) or x.startswith(("mov r4", "pop", "ldm"))]
    ng = [k for k, x in enumerate(pt) if x == f"bl #{s.NOTE_GET:#x}" and pt[k - 3] == "add r2, sp, #8"]
    if not r4 or pt[r4[-1]] != "mov r4, r0" or pre[r4[-1] - 1].mnemonic != "bl" or not ng or ng[-1] > r4[-1]:
        fail("STEP_SAVE_SITE: the node is not r4 (mov r4, r0 after the add-child bl, then untouched) or the record is "
             "not NOTE_GET's sp + 8")
    ld = s.STEP_LOAD_SITE
    pre = [T(i) for i in c.ins(ld - 0x14, 0x14)]
    want = ["mov r0, r4", f"bl #{s.XML_FIND:#x}", None, "add r1, sp, #0x20", f"bl #{s.XML_GET_U32:#x}", "ldr r3, [sp, #0x20]",
            "strb.w r3, [sp, #0x25]"]
    if len(pre) != len(want) or any(w is not None and w != p for w, p in zip(want, pre)) or not pre[2].startswith("cbz r0"):
        fail(f"STEP_LOAD_SITE: the 0x14 B before it are {pre}, not stock's 'cond' parse into the record at sp + 0x24 "
             f"(node in r4)")
    if [T(i) for i in c.ins(ld, 4)] != ["add r1, sp, #0x24", "ldr r0, [sp, #0x3c]"] or c.ins(ld + 4, 4)[0].mnemonic != "bl":
        fail("STEP_LOAD_SITE: not add r1, sp, #0x24; ldr r0, [sp, #0x3c]; bl (the insert)")
    if T(c.ins(s.NOTE_GET, 4)[0]) != "add.w r3, r0, #0x3000" or \
            not any("add.w ip, r0, r1, lsl #3" == T(i) for i in c.ins(s.NOTE_GET, 0x20)):
        fail("NOTE_GET: not add.w r3, r0, #0x3000 (the count) ... 24-byte records")
    app = [_imm(i.op_str) for i in c.ins(s.NOTE_PUT, 0x40) if i.mnemonic == "bl"]
    if not app or not any(T(i) == "cmp.w r5, #0x200" for i in c.ins(app[0], 0x20)) or NOTE_LOOP >= 0x200:
        fail("NOTE_PUT's append helper is not capped at 512 notes (cmp.w r5, #0x200): our loops visit 511")
    for site_name, fn in (("SEQ_PAGE_INSERT", s.NOTE_INSERT), ("MEL_NOTE_ON", s.NOTE_INSERT), ("MEL_NOTE_OFF", s.NOTE_UPDATE)):
        site = getattr(s, site_name)
        if c.decode_bl(site - 4) != fn:
            fail(f"{site_name} {site:#x}: the call before it is not NOTE_INSERT / NOTE_UPDATE")
        pt = [T(i) for i in c.ins(site - 0x24, 0x20)]
        if not any(re.fullmatch(r"mov r2, r\d", x) for x in pt[-6:]) or not any(re.fullmatch(r"ldr(\.w)? r0, \[\w+\]", x) for x in pt[-3:]):
            fail(f"{site_name}: the call's record (mov r2, rK) / model (ldr r0, [rM]) setup is not stock's")
    if "mov r4, r2" not in [T(i) for i in c.ins(s.NOTE_INSERT, 0x0C)] or "mov r4, r2" not in [T(i) for i in c.ins(s.NOTE_UPDATE, 8)]:
        fail("NOTE_INSERT / NOTE_UPDATE: the record is not r2 (mov r4, r2)")
    dr = [T(i) for i in c.ins(s.DOC_READ, 0x2C)]
    if dr[-1] != f"bl #{s.FS_OPEN:#x}" or f"movs r2, #{FIL_BYTES:#x}" not in dr or "movs r2, #1" not in dr:
        fail(f"DOC_READ: not memset(FIL, 0, {FIL_BYTES}); FS_OPEN(FIL, path, 1): our sidecar FIL (u32 file[22]) and FA_READ")
    if doc_read_callers is not None and len(c.callers(s.DOC_READ)) != doc_read_callers:
        fail(f"DOC_READ has {len(c.callers(s.DOC_READ))} callers, the base's settings say {doc_read_callers}: a new reader "
             f"(doc_begin's 'the last document read is the project') must be reviewed")
    eo = [T(i) for i in c.body(s.STEP_EDIT_OFFSET, 0x180)]
    lits = {c.lit(i) for i in c.body(s.STEP_EDIT_OFFSET, 0x180) if c.lit(i) is not None}
    if "cmp.w r7, #0x1d6" not in eo or 0xFFFFFE2A not in lits or 0x88888889 not in lits or "cmp.w r3, #0x1e0" not in eo:
        fail("STEP_EDIT_OFFSET: the offset clamp +-470 (0x1d6 / 0xfffffe2a) or the 960-tick step (0x88888889, 0x1e0) "
             "changed: m4_step.c's note_set / offset_of copy them")
    for w in ("UI_BUMP_CUR", "UI_BUMP_END"):
        v = c.u32(s.M4_DATA_INIT + getattr(s, w) - M4_RAM)
        if not 0xC0000000 <= v <= 0xC8000000:
            fail(f"{w}'s initial value {v:#x} is outside the SDRAM window mod_cfg_block / pads() accept")
    if c.u32(s.M4_DATA_INIT + s.UI_BUMP_END - M4_RAM) <= c.u32(s.M4_DATA_INIT + s.UI_BUMP_CUR - M4_RAM):
        fail("the UI bump arena is empty at boot")
    return got


# ---- the registry (P3 review): stock's REG_BUILD run in emulation, as test_keys does ---------------------------------
SU_KEYS = 11                        # m4_step.c: claim() takes this many empty keys, top down from CLAIM_TOP - 1
# The keys claim() takes per base (typed, M: test_keys' emulated registry). 1.7.1 must take 1.6.8's set: its new plugin
# block 0x1F2..0x219 has two holes (0x214 / 0x215) that its M7 dispatches, so a CLAIM_TOP above 0x1F2 would take them.
# What is proven for these keys is parity (test_keys test_claimed_keys_have_no_new_use_on_171), so the set is the witness.
CLAIM_168 = (0x1E3, 0x1D9, 0x1D1, 0x1D0, 0x1CF, 0x1CE, 0x1C8, 0x1C4, 0x1C3, 0x1C2, 0x1C1)
CLAIM_KEYS = {"stock_161": (0x1E4, 0x1DA, 0x1D3, 0x1D2, 0x1D1, 0x1D0, 0x1CA, 0x1C6, 0x1C5, 0x1C4, 0x1C3),   # v3.72's
              "stock_168": CLAIM_168, "stock_171": CLAIM_168}
# stock keys the compiled step code names (m4_step.c's Note Mod / LFO rows): (title, type, choices), as on 1.6.1
REG_WANT = {"KEY_LFO_SHAPE": ("LFO Shape", 7, 9), "KEY_LFO_RATE": ("LFO Rate", 10, 0),
            "KEY_LFO_DEPTH": ("LFO Depth", 10, 0), "KEY_LFO_SRATE": ("LFO Rate", 7, 15)}


def registry(img, s):
    """{key index: (key, title, type, count)} as stock's REG_BUILD leaves the registry (unicorn; ~0.2 s)."""
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_PC, UC_ARM_REG_LR, UC_ARM_REG_SP
    sent, heap = 0x20000100, [0xC0100000]
    u = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    u.mem_map(0x08000000, 0x200000); u.mem_write(BASE, bytes(img[:0x200000 - (BASE - 0x08000000)]))
    for a, n in ((0x20000000, 0x20000), (0x24000000, 0x80000), (0x30000000, 0x48000), (0xC0000000, 0x1000000),
                 (0xE0000000, 0x100000)):
        u.mem_map(a, n)
    u.mem_write(sent, b"\xfe\xe7")

    def malloc(uc, a, sz, _):                                  # stock's M4 allocator: a fresh block, 8-aligned
        n = uc.reg_read(UC_ARM_REG_R0); p = heap[0]; heap[0] += (n + 7) & ~7
        uc.reg_write(UC_ARM_REG_R0, p); uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
    u.hook_add(UC_HOOK_CODE, malloc, begin=s.UI_BUMP_ALLOC, end=s.UI_BUMP_ALLOC)   # = M4_MALLOC on every base
    u.reg_write(UC_ARM_REG_SP, 0x2001F000); u.reg_write(UC_ARM_REG_LR, sent | 1); u.reg_write(UC_ARM_REG_R0, 0x24070000)
    from unicorn import UcError
    try:                                       # P4 review: a wrong REGISTRY / REG_BUILD refuses by name, not a traceback
        u.emu_start(s.REG_BUILD | 1, sent, count=20_000_000)
        r = struct.unpack("<I", u.mem_read(s.REGISTRY, 4))[0]
        out = {}
        for k in range(s.REG_KEYS):
            e = bytes(u.mem_read(r + k * 32, 32))
            key, typ = struct.unpack_from("<HB", e)
            if key:
                title = bytes(u.mem_read(struct.unpack_from("<I", e, 4)[0], 48)).split(b"\0")[0].decode("latin1")
                out[k] = (key, title, typ, struct.unpack_from("<I", e, 12)[0])
    except UcError as x:
        raise Refused(f"step witness ({s.label}): stock's registry builder REG_BUILD {s.REG_BUILD:#x} / REGISTRY "
                      f"{s.REGISTRY:#x} did not run in emulation ({x} at pc {u.reg_read(UC_ARM_REG_PC):#x})")
    return out


def claim_keys(reg, claim_top):
    """The keys m4_step.c claim() takes from this registry: empty entries, top down from claim_top - 1."""
    return tuple([k for k in range(claim_top - 1, 0xFF, -1) if k not in reg][:SU_KEYS])


TABLE_NAMES = ("DRUM_V_CONTAINER", "DRUM_V_TAB", "DRUM_V_SEQ", "DRUM_V_FIRST", "DRUM_V_PAD", "DRUM_V_STEP_OFFSET",
               "DRUM_V_HELD", "DRUM_V_DEF_VEL", "DRUM_V_DEF_PROB", "DRUM_V_DEF_OFFSET", "DRUM_BAR", "BAR_SLOT0",
               "SLOT_STRIDE", "SLOT_TEXT_OVR", "SLOT_TITLE_OFF", "DRUM_KEYS", "UI_TICK_MS", "EV_ENCODER", "EV_TAB_EVENT",
               "EV_TAB_SEQUENCE", "EV_TAB_AUTOMATION", "PIANO_BAR", "PIANO_V_NOTE_CTX", "PIANO_SEL", "PIANO_V_SEQMODE",
               "PIANO_SLOT_KEYS", "PIANO_SLOT_CTX", "PIANO_SLOT_VALS", "MODEL_HEADER_ON", "MODEL_PAGE", "HEADER_DESC_SIZE",
               "HEADER_APPLIED", "HEADER_ROOT_VTABLE", "HEADER_ROOT", "HEADER_DESC_ACTIONS", "HEADER_ACTIONS",
               "HEADER_ACTION_SIZE", "HEADER_ACTION_ID", "HEADER_ACTION_GROUP", "HEADER_ACTION_EMPTY", "HEADER_ACTION_LIT",
               "HEADER_ARMED", "TYPE_ONESHOT", "MODEL_DIRTY", "MODEL_WORK", "REG_KEYS", "REGISTRY", "KEY_SEL_TRACK",
               "KEY_ROOT", "KEY_SCALE")
OUR_ACTIONS = ("ACT_STRIKE", "ACT_ROWS", "ACT_MOD", "ACT_NM")
# every table entry derive() / check() read (build.py adds them to GROUP_NAMES["step"]: plan() then requires them reviewed)
READS = ("ANY_SELECTED", "BAR_TEXT", "BUTTON_EVENT", "CONTEXT_GET", "DOC_READ", "DRUM_ENCODER", "DRUM_EVENT", "DRUM_HEADER",
         "DRUM_SET_TAB", "DRUM_VIEW_VT", "FS_OPEN", "GET_PROPERTY", "GRID", "HEADER_BUILD", "HEADER_GEN", "HEADER_ROOT_INIT",
         "HEADER_TEMPLATES", "HEADER_TICK", "HEADER_TPL_LOAD", "HOLD_TAP_PAD", "HOLD_TAP_TOUCH", "M4_DATA_INIT",
         "M4_DATA_INIT_LEN", "MEL_NOTE_OFF", "MEL_NOTE_ON", "MODEL", "NOTE_GET", "NOTE_INSERT", "NOTE_PUT", "NOTE_UPDATE",
         "PAGE_SEQ", "PAGE_SEQ_DRUM", "PIANO_EVENT", "PIANO_HEADER", "PIANO_SELECTED", "PIANO_VIEW_VT", "PROJECT_TOUCH",
         "PUBLISH", "REG_BUILD", "SCALE_CONTEXT", "SELECT_TRACK", "SEQ_COPY", "SEQ_PAGE_INSERT", "SLOT_SET", "SLOT_TITLE",
         "SNAPSHOT", "STEP_DEFAULTS_READ", "STEP_EDIT_OFFSET", "STEP_EDIT_PROB", "STEP_EDIT_VEL", "STEP_HAS_NOTE",
         "STEP_LOAD_SITE", "STEP_MATCH", "STEP_PRESS", "STEP_PRESS_SKIP", "STEP_SAVE_SITE", "STEP_TOGGLE", "UI_BUMP_ALLOC",
         "UI_BUMP_CUR", "UI_BUMP_END", "XML_ADD", "XML_FIND", "XML_GET_U32", "XML_SET_U32", "CLAIM_TOP", "KEY_MIDI_CH",
         "KEY_MIDI_PORT") + TABLE_NAMES + OUR_ACTIONS + tuple(REG_WANT)


def check(img, s, doc_read_callers=None):
    """Refuse unless every table value the step code names equals what stock's code says (derive)."""
    got = derive(img, s, doc_read_callers)
    bad = [f"{n}: the table has {getattr(s, n):#x}, stock's code {got[n]:#x}" for n in TABLE_NAMES if getattr(s, n) != got[n]]
    if (s.KEY_MIDI_CH, s.KEY_MIDI_PORT) not in got["MIDI_PAIRS"]:
        bad.append(f"KEY_MIDI_CH / KEY_MIDI_PORT {s.KEY_MIDI_CH:#x} / {s.KEY_MIDI_PORT:#x}: stock never reads them as a pair "
                   f"of one object (its pairs: {got['MIDI_PAIRS']})")
    if got["REG_KEYS"] < s.CLAIM_TOP or s.CLAIM_TOP < 0x100 + 11:
        bad.append(f"CLAIM_TOP {s.CLAIM_TOP:#x}: must be at most REG_KEYS {got['REG_KEYS']:#x} (claim() scans below it)")
    for n in OUR_ACTIONS:
        if getattr(s, n) <= got["ACT_BOUND"]:
            bad.append(f"{n} {getattr(s, n):#x}: stock's header actions / M4 immediates reach {got['ACT_BOUND']:#x}")
    reg = registry(img, s)
    taken = claim_keys(reg, s.CLAIM_TOP)
    if taken != CLAIM_KEYS.get(s.module):
        bad.append(f"CLAIM_TOP {s.CLAIM_TOP:#x}: claim() would take {[hex(k) for k in taken]} from stock's registry, the "
                   f"reviewed set is {[hex(k) for k in CLAIM_KEYS.get(s.module) or ()]}")
    for n, want in REG_WANT.items():
        e = reg.get(getattr(s, n))
        if not e or e[1:] != want:
            bad.append(f"{n} {getattr(s, n):#x}: stock's registry has {e and e[1:]}, the step code means {want}")
    if bad:
        raise Refused(f"step witness ({s.label}): the table disagrees with stock's code:\n  " + "\n  ".join(bad))
    return got


C_SOURCES = ("m4_step.c", "m4_holdstep.c")
# Stock view / screen-data offsets must come from the table (S_ names), never as literals in the step C (P3): the 1.6.x
# literals corrupted the 1.7.1 drum view. Comments are stripped first. Our own slice offsets go through SLICE(), the
# mx-only Mod Matrix offsets (BE_OMIT_MX on 1.7.1) are outside these patterns.
FORBIDDEN = (r"0x1[12][0-9A-Fa-f]{3,4}u?\b", r"0x468u?\b", r"0x470u?\b", r"0xEBF0u?\b", r"0x55F0u?\b", r"0x2C8u?\b",
             r"0x3C8u?\b", r"\b0x0?[Ff]u?\)", r"0x10u?\)")


def _strip_comments(src):
    src = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), src, flags=re.S)
    return re.sub(r"//[^\n]*", "", src)


def grep_gate(here):
    """Leftover stock view literals in the step C (file:line list); build.py refuses any."""
    bad = []
    for name in C_SOURCES:
        for n, line in enumerate(_strip_comments((here / name).read_text()).splitlines(), 1):
            for p in FORBIDDEN:
                if re.search(p, line):
                    bad.append(f"{name}:{n}: {line.strip()} (matches {p})")
    return bad


def check_c_constants(here):
    """The slot numbers / loop bound this module assumes are the ones m4_step.c uses."""
    src = (here / "m4_step.c").read_text()
    want = {"PIANO_SLOT": PIANO_SLOT, "AT_SLOT_REC": AT_SLOT_REC, "AT_SLOT_OUT": AT_SLOT_OUT}
    bad = []
    for k, v in want.items():
        m = re.search(rf"#define {k} (\d+)u?", src)
        if not m or int(m.group(1)) != v:
            bad.append(f"m4_step.c {k} is {m.group(1) if m else 'missing'}, step_witness.py assumes {v}")
    if src.count("u32 file[22]") < 1 or FIL_BYTES != 22 * 4:
        bad.append("m4_step.c's sidecar FIL is not u32 file[22]")
    return bad
