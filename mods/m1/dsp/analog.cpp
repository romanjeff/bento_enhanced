/* SPDX-License-Identifier: GPL-3.0-or-later */
/* Analog oscillators on Wavetable tracks, M7 side (S6a; per oscillator since BE4.40, docs/plan-native-props.md).
 *
 * A port of bento-playground's A1 hooks (eu4_work/drums/kick.cpp kick_analog_enter / kick_analog_osc at
 * 9fc7787, GPL-3.0-or-later), rewritten for our layout and with the plan's fixes:
 *   - BE4.40: which oscillators are Analog, and their Shape, Sync and Glide, are stock properties of the oscillator objects
 *     on the M4 (WT1 / WT2: each its own object). Stock forwards every edit, load, preset and paste to the M7 as a
 *     set_property message with the oscillator's index; the root sends it to every voice's oscillator[index] through the
 *     class's slot 8, where an_prop (N3) keeps it in the oscillator itself (AnProps, analog.h). No table of the M4's, no
 *     handles, no serial: the BE4.21..BE4.31 per-root handle cache is gone. Values are clamped here (stock never checks a
 *     range: a project file is read raw), and Type is Analog only when it is exactly 1;
 *   - glide's "previous note" is per track (a per-root line, refilled when root+0x0C changes: stock reuses roots); its time
 *     counts the oscillator's own rate (P3 Q0: the divider at osc+0x108, 2 at the device's 2N; BE4.40 glided twice as fast);
 *   - the glide offset on the sub oscillator follows stock's own rewrites of that field and is taken back when WT1 stops
 *     being Analog;
 *   - hard sync at the device's block (BE4.40 B1, docs/plan-be440-sync-identity.md): stock renders Wavetable oscillators at
 *     2N = 256 frames, so sync runs in chunks of AN_EVENTS frames (both Analog: up to AN_SYNC_FRAMES, the master's wraps in
 *     WT2's events then WT1's; a longer block renders free-running and is counted);
 *   - mixed sync (Track S, J1): a Wavetable WT1 is the master of an Analog WT2 with Sync on. WT2 keeps its own exact copy of
 *     WT1's phase (stock's own pitch formula on WT1's fields, restarted by WT1's note start through slot 2), seeded from
 *     stock's phase when sync engages mid-note or stock's kernel runs again after a freeze; stock's WT1 is never written
 *     (PARAM_VALUE's cache store is undone, wt1_oct);
 *   - Shape modulation (Track M, J4): on an Analog oscillator the sources routed to its Position parameter move Shape,
 *     ramped over the block (a step every AN_RAMP frames, each with its correction: an_reshape);
 *   - (P3 Q2 Bit Depth, BE4.41: removed in BE4.42 after device use, "not enough difference in practice": no crush, no
 *     key 0x1A4, no bits=; docs/plan-p3-fm-bits.md, BE4.42);
 *   - P3 Q4 Sub FM's modulator (plan 4.2, OD10): the sub oscillator's block, copied once per voice-block into buffer A
 *     (SA_FMBUF_A) by the first Analog oscillator with Sub FM, from the sub's state before its own render (stock's formulas,
 *     its cache words put back: sub_fill). P3 Q5: Sub FM plays it, through-zero linear FM of the oscillator's
 *     increment (an_render_fm, the index ramped over the block from msub), also for a silent sync master (E3 (b)),
 *     counted in SA_FMSTATS (fm=);
 *   - P3 Q6 FM 1>2 (plan 4.1, 4.4 E3 (a), 4.5, BD1): an Analog OSC1's block before Level, times its increment (an_feed),
 *     into buffer B (SA_FMBUF_B) while an Analog OSC2 has FM 1>2 (a silent OSC1 renders for it); OSC2
 *     adds it to its increment as a second term (I12 ramped from m12), counted as fm=, or fmx= missed where B was not
 *     written this voice-block.
 *   - BE4.43 (docs/plan-p3-fm-bits.md BE4.43, Jeff's design 2026-11-16): one FM amount per oscillator, OSC1's Sub FM and
 *     OSC2's FM 1>2 while OSC1 is Analog (else OSC2's Sub FM: OSC2's Sub FM no longer plays next to an Analog OSC1), times
 *     the oscillator's own FM envelope (FM Atk / FM Dec, fm_env_step: p3_golden fm_env's float32 law, at block rate on the
 *     index lines' two ends), retriggered at every note start (an_note, slot 2: per voice, legato included).
 *   - BE4.44 W1 (docs/plan-wt-fm.md 3.1 .. 3.3): a Wavetable oscillator keeps FM settings too (Sub FM on OSC1, FM 1>2 on OSC2,
 *     FM Atk / FM Dec), in its own area at AnOsc / AnProps's offsets behind a tag pair (wt_init, wt_prop, wt_settle), and
 *     OSC1 the feed-B bit (wt_feed); an_osc sends a tagged one to wt_fm_osc, which runs stock's render body with the saved
 *     runs put back around it (tier 2) and steps its FM envelope. W2: our table reader under FM (tier 3, wt_body, wt_play,
 *     dsp/wt_reader.cpp). W3: Sub FM's A into a Wavetable OSC1 and FM 1>2's B from an Analog OSC1 into a Wavetable OSC2
 *     (feeds), D3 (Sub FM plays as 0 while an Analog OSC2 is synced to the Wavetable OSC1), BE_WT_MIP=off (WT_MIP_OFF), the
 *     black box's wt= (SaFmStats) and our reader blocks in SaStats.
 * Four vtable words point at build.py's trampolines (in this window, before this ELF):
 *   A1  Wavetable root slot 18 (voice render): an_enter(root, voice), then stock's render
 *   A2  Wavetable oscillator slot 0 (render): an_osc(osc, scratch, out) != 0 means handled, else stock
 *   N3  Wavetable oscillator slot 8 (set property): an_prop(osc, msg) != 0 means ours, else stock's (keys 0x03, 0xC4..0xCC)
 *   S1  Wavetable oscillator slot 2 (note start): an_note(osc), then stock's (BE4.40 mixed sync)
 * Pitch, level, smoothing and mixing are stock's own helpers in stock's order (the oscillator render at
 * S_WT_OSC_RENDER, which is what this replaces for an Analog oscillator): only the wavetable read and its "table loaded"
 * gate are ours. A Wavetable oscillator, also next to an Analog one in the same voice, is stock's render untouched. The sub
 * oscillator (a different class) stays native.
 * Hard-float ELF; entry points take integers and pointers only. No libm: the glide coefficient is stock's exp2 (S_EXP2:
 * 2^x from a table over +-10 octaves; S_OCT_RATIO is the same table times C1's 32.703 Hz, the pitch), cached per root
 * while the glide time and block length stay (E5).
 * Measurement: DWT cycles in both render hooks per audio block (a block = a change of stock's LOAD ring index), into the
 * stats lines the M4 prints at save time (m4_synth.c an_print). */
#include "wt_reader.h"
#include "../synth_shared.h"

typedef unsigned u32;
typedef unsigned short u16;
typedef unsigned char u8;
#define W(p, o) (*(volatile u32 *)((u8 *)(p) + (o)))
#define F(p, o) (*(volatile float *)((u8 *)(p) + (o)))
#define FN(a, t) ((t)((a) | 1u))
#define CYCCNT (*(volatile u32 *)0xE0001004u)
#define POOL_LEFT (*(volatile u32 *)S_POOL_LEFT_RAM)
#define POOL_CUR (*(volatile u32 *)S_POOL_CUR_RAM)

#ifndef AN_E3
#define AN_E3 1      /* a silent sync master only tracks its phase */
#endif
#ifndef AN_E5
#define AN_E5 1      /* the glide coefficient is cached per root */
#endif

/* oscillator fields read the way stock's render reads them (S_WT_OSC_RENDER). P4: each stock field offset is a base-table
 * entry (bases/stock_*.py, the BE4.46 literal on 1.6.8), read back from stock's code at every build (synth_witness.py) */
#define OSC_DETUNE_MILLI S_OSC_DETUNE_MILLI /* int, 1/1000 semitone */
#define OSC_OCTAVES S_OSC_OCTAVES  /* float */
#define OSC_PITCH_PARAM S_OSC_PITCH_PARAM /* modulated parameter: pitch (octaves) */
#define OSC_NOTE S_OSC_NOTE
#define OSC_POSITION_PARAM S_OSC_POSITION_PARAM /* Position 0..1 (the wavetable frame; an Analog oscillator plays Shape instead) */
#define OSC_LEVEL_PARAM S_OSC_LEVEL_PARAM
#define OSC_SMOOTH S_OSC_SMOOTH    /* level smoother */
#define OSC_MOVING S_OSC_MOVING    /* smoother still moving: not silent at level 0 */
#define OSC_RATE_DIV S_OSC_RATE_DIV
#define OSC_POSITION S_OSC_POSITION /* written: the integer position, as stock */
#define OSC_RATE S_OSC_RATE        /* written: the playback rate, as stock */
/* BE4.40 mixed sync: stock's Wavetable oscillator, read only (S; wf/sync design, measured kstate.py / probe_param.py) */
#define OSC_RESET_FLAG S_OSC_RESET_FLAG /* WTOscReset (key 0xC6, WT_OSC_PROPERTY 0x08081AA8 strb (value != 0)); note start passes it
                                    * to the kernel reset 0x080A1FC0, which zeroes the index only when it is set; ctor 1 */
#define OSC_KFRAC S_OSC_KFRAC      /* the kernel's phase: f32 fraction (kernel +0xC0), u32 index (+0xC4) and table length */
#define OSC_KIDX S_OSC_KIDX        /* (+0xD4, 2048 / D at mip D): stock's phase is exactly (idx + frac) / len (M, kstate.py: */
#define OSC_KLEN S_OSC_KLEN        /* spread 0 at D 4 / 16 / 64, with vibrato); set by the note start and the mip select */
/* BE4.40 Shape modulation: stock's modulated parameter (PARAM_VALUE 0x080A09A0: value = clamp(sum over the slots in the
 * order bytes of amount x source+4, min, max)); slot 0 is the parameter's own value (the knob: the osc ctor's source at
 * osc+0x28 for Position), slots 1..4 the routed sources (PARAM_CONNECT 0x080A0920: (param, source, r2 0..3 -> slot r2 + 1,
 * amount s0), which rebuilds the order; the osc class's slot 10 0x08081B60 routes key 0xC9 to Position, osc+0x30) (S) */
#define PARAM_ORDER S_PARAM_ORDER
#define PARAM_COUNT S_PARAM_COUNT
#define PARAM_CACHE S_PARAM_CACHE  /* PARAM_VALUE stores its result here (0x080A0A52 vstr s0, [r0, #0x3c]) (S) */
#define SUB_DETUNE S_SUB_DETUNE    /* the sub oscillator's octave offset, reread by its render each block */
/* P3 Q4: the sub oscillator (voice +0x4C, its own class; its render 0x080A0DE0, read by hand) as its render reads it */
#define SUB_FINE_MILLI S_SUB_FINE_MILLI /* int, 1/1000 semitone (its key 3) */
#define SUB_NOTE S_SUB_NOTE
#define SUB_PITCH_PARAM S_SUB_PITCH_PARAM /* modulated parameter: pitch (octaves) */
#define SUB_OCT_DIV S_SUB_OCT_DIV  /* u32: the octaves its rate is below 48 kHz's, plus 1 (2 at the device's 2N: engine init) */
#define SUB_PW_PARAM S_SUB_PW_PARAM /* modulated parameter: the Square's pulse width 0..1 */
#define SUB_CORE S_SUB_CORE        /* its oscillator core: wave byte +0, sine table +4, phase +8, stride +0x10, width +0x18 */
#define VOICE_OSC1 S_VOICE_OSC1_PTR /* the voice's oscillator pointers (stock's root ctor: WT1, WT2, sub; rc33 p0/probe3.py) */
#define VOICE_OSC2 (S_VOICE_OSC1_PTR + 4u)
#define MSG_KEY S_MSG_KEY          /* a set_property message (SET_PROPERTY's layout): u16 key, u32 value */
#define MSG_VALUE S_MSG_VALUE
#define NO_NOTE 0xFFFFFFFFu

struct Root {                      /* per Wavetable root, M7 private: the glide's memory */
    u32 root, handle, last_note;   /* last_note NO_NOTE: none yet; handle: root+0x0C when filled */
    u32 coef_key;
    float coef;
    u32 r5, r6, r7;
};
static_assert(sizeof(Root) == 32, "one line per root");
struct Run {                       /* the hooks' running state, M7 private (two lines) */
    u32 idx;
    u32 x2n;                       /* BE4.45 X2: the X2Root entries in use (SA_X2, from the front; 0: no routing anywhere) */
    u32 voice, r3;
    Root *root;
    u32 cyc, oscs, voices;
    u32 victim;
    u32 fmtag;                     /* P3 (docs/plan-p3-fm-bits.md 3.3): which FM buffer holds this voice-block's signal
                                    * (AN_FMTAG_A the sub's copy, AN_FMTAG_B OSC1's); 0 at every an_enter that names a voice,
                                    * meaningful only while voice is the voice rendering. P3 Q4: A set by sub_fill */
    u32 inc_sub;                   /* P3: buffer A's sub increment x 2^-32 (float bits), for the golden checks (Q4: set) */
    u32 peak_b;                    /* BE4.44 W3 review: B's known peak (float bits): OSC1's increment x its Shape's peak
                                    * (an_peak), set with fmtag B by the Analog OSC1 that wrote B (wt_body's pa for B) */
    /* BE4.45 X2 (docs/plan-fm-targets.md): this voice-block's routed FM amounts (x2_enter, at every an_enter that names a
     * voice; meaningful only while voice is the voice rendering): xm the keys with a routing (X2_SUB1 / X2_FM12 / X2_SUB2),
     * xv their amounts 0..1000 (knob travel plus the routed sum, clamped) */
    u32 xm;
    u16 xv[4];
    u32 r15;
};
static_assert(sizeof(Run) == 64, "two lines");
#define AN_FMTAG_A 1u
#define AN_FMTAG_B 2u
static_assert(sizeof(SaStats) == 64 && sizeof(SaM7) == 32 && sizeof(SaM4) == 32, "line layout");
#define RUN ((Run *)SA(SA_RUN))
static_assert(S_PROBE_SCRATCH + 0x100u <= SYNTH_AREA, "the M7's price-check scratch stays below the synth area");
#define ROOTS ((Root *)SA(SA_ANCACHE))
#define M7HDR ((volatile SaM7 *)SA(SA_M7))
#define STATS ((volatile SaStats *)SA(SA_STATS))
#define FMSTATS ((volatile SaFmStats *)SA(SA_FMSTATS))
static_assert(SA_RUN + sizeof(Run) <= SA_ANCACHE && SA_ANCACHE + SA_ANCACHE_N * sizeof(Root) <= SA_FMBUF, "layout");
/* P3: the FM buffers end where the drum knob table starts; the FM stats line sits after the drum stats, inside what the M7
 * zeroes at its take (+0x40..+0x200, m7_polyat.c synth_take) */
static_assert(SA_FMBUF_A + 4u * AN_FM_FRAMES == SA_FMBUF_B && SA_FMBUF_B + 4u * AN_FM_FRAMES == SA_DKTAB, "FM buffers A, B");
static_assert(SA_FMBUF_B + 4u * AN_FM_FRAMES <= SYNTH_BYTES, "P5: the FM buffers inside this base's synth area");
static_assert(sizeof(SaFmStats) == 32 && SA_DSTATS + sizeof(SaDrumStats) <= SA_FMSTATS && SA_FMSTATS + sizeof(SaFmStats) <= 0x200u,
              "FM stats line");
/* BE4.45 X2 (docs/plan-fm-targets.md): one Wavetable root's Mod Matrix routings on our three destinations, as stock's connect
 * (WT_ROUTE, 0x0807C8A0) resolved them for its voices: key k (X2_K_*) slot s at [4 k + s], s the matrix's 0..2 or stock's
 * fixed slot 3 (PARAM slot 4: WT_ROUTE connects the mod seq lanes, seq1..seq4, ids 9..12, there whatever the matrix slot,
 * and 0x08134700's per-type post clears it: as stock's PARAMs keep it, so do we). src: 0 none;
 * else where the source's value sits, less 4 (PARAM_VALUE reads [src + 4]): in the voice (its offset, 1 .. X2_VOICE_BYTES - 8,
 * the same for every voice of the root: test_analog FmTargetsX2) or in the root (X2_ROOT_REL | its offset). amt: the
 * routing's amount as the message carried it (-1000 .. 1000; stock plays it as f32(amt) x f32(0.001), as we do). */
struct X2Root {
    u32 root, handle;              /* the root, and its handle (root + 0x0C) when the entry was made: stock reuses roots */
    u16 src[12];
    short amt[12];
};
static_assert(sizeof(X2Root) == 56 && SA_RUN + sizeof(Run) <= SA_X2 && SA_X2 + SA_X2_N * sizeof(X2Root) <= SA_ANCACHE, "X2 store");
#define X2 ((X2Root *)SA(SA_X2))
enum { X2_K_SUB1 = 0, X2_K_FM12 = 1, X2_K_SUB2 = 2 };   /* OSC1 Sub FM, OSC2 FM 1>2, OSC2 Sub FM */
#define X2_SUB1 1u
#define X2_FM12 2u
#define X2_SUB2 4u
#define X2_SLOTS 4u                /* stock's connect slots 0..3 (PARAM slots 1..4) */
#define X2_N (3u * X2_SLOTS)
#define X2_ROOT_REL 0x8000u
#define X2_VOICE_BYTES 0xBA0u      /* a voice's allocation: the root ctor's 0xB88, which the pool allocator rounds to 32 B */
#define X2_ROOT_BYTES 0x2F0u       /* a root's (its ctor's caller) */
/* BE4.46 merge: the voice's bytes are S1's slack end (both from the root ctor's movw r2, #0xb88 at 0x0809CB40 and the pool's
 * rounding at 0x080A05E6..F4: lsls r2, #27; bic r2, #0x1f; adds r2, #0x20, so 0xB88 -> 0xBA0: S), and the FM Env pseudo-sources
 * (voice + FMENV_SRC, + FMENV_SRC + 4; their floats at + FMENV_VAL, + FMENV_VAL + 4) are inside the bound x2_connect keeps:
 * a route from FM Env 1 / 2 to an FM depth is held like any per-voice source. X2 itself writes nothing in the voice. */
static_assert(X2_VOICE_BYTES == FMENV_SLACK_END && FMENV_SRC + 4u - 1u < X2_VOICE_BYTES - 8u && FMENV_SRC + 4u == FMENV_VAL &&
              FMENV_VAL + 8u <= FMENV_ON, "X2's voice bound admits FM Env 1 / 2");
#define X2_VOICES 10u              /* a Wavetable root's voices, root + 0x14 + 4 i (the ctor; its vtable 0x50 returns 10) */
#define ROOT_VOICES 0x14u

static inline void dsb() { __asm volatile("dsb" ::: "memory"); }
static inline void clean(u32 a, u32 n) {
    dsb();
    for (u32 x = a & ~31u; x < a + n; x += 32u) *(volatile u32 *)SA_DCCMVAC = x;
    dsb();
}

/* The area is ours: the M7 took the reservation this boot (m7_polyat.c synth_take). The render hooks test it: a reset can
 * leave the header and the run state in SDRAM while the pool is stock's again (review 2026-11-08). Two loads of one
 * cached line; read while stock's allocator is between its two counter writes it says "not ours" for that call, and an
 * Analog oscillator is then silent for one block (its state, kept in the oscillator, is not touched). */
static inline int area_ok() {
    return M7HDR->magic == SA_M7_MAGIC && POOL_CUR + POOL_LEFT == SYNTH_AREA;
}

/* ---- an oscillator's state and settings (analog.h) ---------------------------------------------------------------- */
static AnOsc *state(void *osc) { return (AnOsc *)((u8 *)osc + S_OSC_KERNEL); }
static AnProps *props(void *osc) { return (AnProps *)((u8 *)osc + S_OSC_KERNEL + AN_PROPS_OFF); }
static int is_analog(void *osc) { return state(osc)->magic == AN_MAGIC && props(osc)->type == 1u; }
static void reset(AnOsc *g) {
    g->magic = AN_MAGIC; g->phase = 0.f; g->delayed = 0.f;
    for (u32 i = 0; i < AN_EVENTS; i++) g->events[i] = (u8)AN_NO_EVENT;
    g->note = (u16)AN_NO_NOTE; g->fmk = AN_FE_START; g->glide = 0.f; g->sub_applied = 0.f; g->sub_written = 0.f;
    g->mphase = g->mphase_lo = 0; g->mrestart = g->mlive = 0; g->mshape = (u16)AN_NO_SHAPE; g->msnap = 0;
    g->msub = g->m12 = 0; g->fme = 0.f;
}
/* the whole kernel area to zero: stock's render then starts from a zero history (review note N1) */
static void forget(void *osc) {
    volatile u32 *a = (volatile u32 *)state(osc);
    for (u32 i = 0; i < AN_AREA / 4u; i++) a[i] = 0;
}
/* BE4.44 W1 (docs/plan-wt-fm.md 3.2, 3.3): a Wavetable oscillator's tag pair (analog.h WT_TAG_HI), and its mip read
 * bounded (a byte out of 0..WT_MIPS - 1 is HOME: it can never index the mip table). */
static inline u32 wt_tag(const void *osc) { return WT_TAG_HI | ((u32)osc >> 4 & 0xFFFFu); }
__attribute__((noinline)) static int wt_tagged(void *osc) {
    u32 t = wt_tag(osc);
    return state(osc)->magic == t && W(state(osc), 4) == ~t;
}
static inline u32 wt_mip(const AnOsc *g) { u32 m = g->wt.mipcur; return m < WT_MIPS ? m : WT_HOME; }
/* BE4.46 S1 (docs/feasibility-fm-env-sources.md; synth_shared.h FMENV_*): the oscillator's FM envelope as a mod-matrix
 * source. e0, its value at the start of the block about to render: fm_env_step's own first line, read only (the step itself
 * runs in the oscillator's render, after this, and returns this same value as env[0]): AN_FE_START (a note started) 0, or 1
 * for FM Atk 0; DEC at j 0 1 (also the hold while unset); else fme (the last step's end). 1 while the envelope is unset
 * (Atk 0 / Dec Inf: what FM depth sees) and for a Wavetable oscillator that is not tagged (its settings are the defaults:
 * unset). Analog or tagged: the same AnOsc / AnProps offsets (analog.h). */
__attribute__((noinline, minsize)) static float fm_env_e0(void *osc) {
    const AnOsc *g = state(osc);
    const AnProps *p = props(osc);
    if (!((g->magic == AN_MAGIC && p->type == 1u) || wt_tagged(osc)) || !p->envf) return 1.f;
    u32 st = (u32)g->fmk >> 13;
    if (st == AN_FE_START) return p->fmatk ? 0.f : 1.f;
    return st == AN_FE_DEC && !(g->fmk & 0x1FFFu) ? 1.f : g->fme;
}
/* the voice's two (an_enter, each block, only once a route to source 3 / 6 was connected on it: FMENV_ON) */
__attribute__((noinline, minsize)) static void fm_env_publish(u8 *v) {
    F(v, FMENV_VAL) = fm_env_e0(v + S_VOICE_WT1);
    F(v, FMENV_VAL + 4u) = fm_env_e0(v + S_VOICE_WT2);
}
/* The voice an oscillator belongs to, and which of its two it is: stock's root ctor keeps WT1 / WT2's pointers in the
 * voice (+0x178 / +0x17C), so the oscillator finds its voice without any state of ours. 0 if neither matches. */
static u8 *voice_of(void *osc, u32 *which) {
    u8 *v1 = (u8 *)osc - S_VOICE_WT1, *v2 = (u8 *)osc - S_VOICE_WT2;
    if (W(v1, VOICE_OSC1) == (u32)osc) { *which = 0; return v1; }
    if (W(v2, VOICE_OSC2) == (u32)osc) { *which = 1; return v2; }
    return 0;
}

/* The glide offset on the sub oscillator (want = the offset that should be in it now). Stock rewrites sub +0x04 at
 * every voice note start (0x0807C7F8..C80C, vstr s16, [osc, #4]): if the field is not what we left there, stock's
 * new value is the base and nothing of ours is in it any more (review 2026-11-08: a stuck detune after a note
 * that came mid-glide). */
static void sub_follow(AnOsc *g, u8 *v, float want) {
    float cur = F(v + S_VOICE_SUB, SUB_DETUNE);
    if (g->sub_applied != 0.f && cur != g->sub_written) g->sub_applied = 0.f;
    float d = want - g->sub_applied;
    if (d != 0.f) {
        cur += d;
        F(v + S_VOICE_SUB, SUB_DETUNE) = cur;
        g->sub_applied = want; g->sub_written = cur;
    }
}

/* N3, the oscillator's set property (r0 osc, r1 the message): 1 = one of our keys (stock's own slot 8 has no case for
 * them and would only return), 0 = stock's. Type 1 makes the oscillator Analog (a fresh state, default settings: the push
 * and the M4's resend bring the real ones after it); any other Type ends it now, before stock's render can read our state
 * as its history (WT1 gives the sub oscillator its glide offset back first). Shape, Sync, Glide and (P3) Sub FM and FM 1>2
 * are kept only while the oscillator is Analog (the area is stock's history otherwise), clamped to their ranges.
 * P3 OD4: the list plays what stock's widget shows for a value it has no label for (a hand-edited file): Sync any value but
 * 0 is On (M: test_synth_ui); the type-10 amounts clamp to 0..1000 while the widget shows the raw value (as Glide).
 * BE4.42: Bit Depth (0x1A4) is no longer ours. BE4.43: FM Atk (0x1A4 again, a new token) and FM Dec (0x1A0), the
 * oscillator's FM envelope, clamped to 0..127 / 0..128 (128 = Inf); a fresh Analog oscillator starts at Atk 0 / Dec Inf
 * (the template's defaults: env 1, BE4.42's sound) until the push brings its own. Runs in the M7's synth message loop,
 * between renders. */
static int ours(u32 key) {
    return key == S_KEY_OSC_TYPE || key == S_KEY_OSC_SHAPE || key == S_KEY_OSC_SYNC || key == S_KEY_OSC_GLIDE ||
           key == S_KEY_OSC_SUBFM || key == S_KEY_OSC_FM12 || key == S_KEY_OSC_FMATK || key == S_KEY_OSC_FMDEC;
}
static inline int env_set(u32 a, u32 d) { return (a | (d ^ AN_FM_DEC_INF)) != 0; }   /* BE4.43: AnProps.envf */
static u16 amount(int v) { return (u16)(v < 0 ? 0 : v > (int)AN_FM_MAX ? AN_FM_MAX : (u32)v); }
/* P3 Q5 (FD3), BE4.42 (deeper, Jeff's device feedback "more moderate than expected"): an FM amount 0..1000 (the knob's
 * travel) to its index, I = 16 (v / 1000)^1.5 (BE4.41: 8 (v / 1000)^2; 50 % now 5.66, was 2), in float32 as
 * I = f32(f32(v sqrt(v)) K), K = f32(16 / 1000^1.5): v exact, VSQRT correctly rounded, two roundings (p3_golden.an_index32
 * bit for bit; exact 2 at 250 and 16 at 1000, M). The square root is VSQRT inline: __builtin_sqrtf keeps a sqrtf call for
 * errno under -fno-builtin (build.py refuses libm by name). */
static inline float an_sqrt(float x) { float r; __asm__("vsqrt.f32 %0, %1" : "=t"(r) : "t"(x)); return r; }
static inline float an_index(u32 v) { float f = (float)v; return f * an_sqrt(f) * (float)(16.0 / 31622.776601683792); }
static u32 clamp_to(int v, u32 top) { return v < 0 ? 0u : v > (int)top ? top : (u32)v; }

/* BE4.44 W1 (docs/plan-wt-fm.md 3.1, 3.2 "Tagging", 3.3): a Wavetable oscillator's FM settings. While it is untagged its area
 * is stock's table history, never read as settings: the first value that is not a default writes the whole default state
 * first (AnProps at the template's defaults, fmk DEC at j 0 (env 1, held while unset: an envelope set mid-note starts from
 * 1, as on Analog), msub = m12 = 0, fme 0, mipcur HOME, wflags and wxf 0), then the tag pair, then the value. A default
 * value on an untagged oscillator writes nothing (a BE4.43 project at its defaults leaves stock's bytes alone). D2: OSC2's
 * slot 5 is FM 1>2 whatever OSC1 is, so a Wavetable OSC2's Sub FM and a Wavetable OSC1's FM 1>2 play nothing and are not
 * kept here (the M4 keeps and saves them). Untag (wt_settle): only when nothing is left to play or to finish: no amount,
 * no ramp memory, the mip home, no envelope, not feeding B. */
__attribute__((noinline, minsize)) static void wt_init(void *osc) {
    AnOsc *g = state(osc);
    AnProps *p = props(osc);
    *p = AnProps();
    p->fmdec = (u8)AN_FM_DEC_INF;
    g->fmk = (u16)(AN_FE_DEC << 13); g->msub = g->m12 = 0; g->fme = 0.f;
    g->wt.mipcur = (u8)WT_HOME; g->wt.wflags = 0; g->wxf = 0;
    u32 t = wt_tag(osc);
    g->magic = t; W(g, 4) = ~t;
}
__attribute__((noinline, minsize)) static void wt_settle(void *osc) {
    AnOsc *g = state(osc);
    AnProps *p = props(osc);
    if (!(p->subfm | p->fm12 | g->msub | g->m12 | p->envf | (g->wt.wflags & WT_FEED_B)) && wt_mip(g) == WT_HOME) g->magic = 0;
}
__attribute__((noinline, minsize)) static void wt_prop(void *osc, u32 which, u32 key, int v) {
    if (key == (which ? S_KEY_OSC_SUBFM : S_KEY_OSC_FM12)) return;
    u32 x = key == S_KEY_OSC_FMATK ? clamp_to(v, AN_FM_ATK_MAX) : key == S_KEY_OSC_FMDEC ? clamp_to(v, AN_FM_DEC_INF) : amount(v);
    if (!wt_tagged(osc)) {
        if (x == (key == S_KEY_OSC_FMDEC ? AN_FM_DEC_INF : 0u)) return;
        wt_init(osc);
    }
    AnProps *p = props(osc);
    if (key == S_KEY_OSC_SUBFM) p->subfm = (u16)x;
    else if (key == S_KEY_OSC_FM12) p->fm12 = (u16)x;
    else {
        if (key == S_KEY_OSC_FMATK) p->fmatk = (u8)x;
        else p->fmdec = (u8)x;
        p->envf = (u8)env_set(p->fmatk, p->fmdec);
    }
    wt_settle(osc);
}
/* 3.5's feed-B bit: a Wavetable OSC1 feeds B while OSC2 (Analog, or Wavetable and tagged) has FM 1>2, so the audio path never
 * asks voice_of for it. Recomputed on every Type and FM 1>2 message of either oscillator, so any message order (a project's
 * push, a resend) ends right; tagging OSC1 for it if needed. W4: also while OSC2's FM 1>2 still has its ramp down to run (m12,
 * as feeds keeps an Analog OSC1 feeding), so that ramp hears B; wt_body clears the bit once both are 0. */
__attribute__((noinline, minsize)) static void wt_feed(u8 *v) {
    void *o1 = v + S_VOICE_WT1, *o2 = v + S_VOICE_WT2;
    if (is_analog(o1)) return;
    u32 want = (is_analog(o2) || wt_tagged(o2)) && (props(o2)->fm12 | state(o2)->m12) ? WT_FEED_B : 0u;
    AnOsc *g = state(o1);
    if (!wt_tagged(o1)) {
        if (!want) return;
        wt_init(o1);
    }
    g->wt.wflags = (u8)((g->wt.wflags & ~WT_FEED_B) | want);
    wt_settle(o1);
}
extern "C" __attribute__((used)) int an_prop(void *osc, void *msg) {
    u32 key = *(volatile u16 *)((u8 *)msg + MSG_KEY);
    int v = (int)W(msg, MSG_VALUE);
    if (!ours(key)) return 0;
    AnOsc *g = state(osc);
    AnProps *p = props(osc);
    u32 which = 2;
    u8 *vo = voice_of(osc, &which);
    if (key == S_KEY_OSC_TYPE) {
        if (v == 1) {
            if (!is_analog(osc)) {
                forget(osc); reset(g);
                p->type = 1; p->shape = (u8)AN_SHAPE_DEFAULT; p->fmdec = (u8)AN_FM_DEC_INF;
            }
        } else if (g->magic == AN_MAGIC) {
            if (vo && which == 0) sub_follow(g, vo, 0.f);
            forget(osc);
        }
    } else if (is_analog(osc)) {
        if (key == S_KEY_OSC_SHAPE) p->shape = (u8)clamp_to(v, AN_SHAPE_MAX);
        else if (key == S_KEY_OSC_SYNC) p->sync = v != 0 ? 1u : 0u;
        else if (key == S_KEY_OSC_GLIDE) p->glide = (u16)clamp_to(v, AN_GLIDE_MAX);
        else if (key == S_KEY_OSC_SUBFM) p->subfm = amount(v);
        else if (key == S_KEY_OSC_FM12) p->fm12 = amount(v);
        else {
            if (key == S_KEY_OSC_FMATK) p->fmatk = (u8)clamp_to(v, AN_FM_ATK_MAX);
            else p->fmdec = (u8)clamp_to(v, AN_FM_DEC_INF);   /* (S_KEY_OSC_FMDEC) */
            p->envf = (u8)env_set(p->fmatk, p->fmdec);
        }
    } else if (vo && (key == S_KEY_OSC_SUBFM || key == S_KEY_OSC_FM12 || key == S_KEY_OSC_FMATK || key == S_KEY_OSC_FMDEC)) {
        wt_prop(osc, which, key, v);                          /* BE4.44 W1: a Wavetable oscillator's FM settings */
    }
    if (vo && (key == S_KEY_OSC_TYPE || key == S_KEY_OSC_FM12)) wt_feed(vo);
    if (area_ok()) STATS->props++;
    return 1;
}

/* ---- BE4.45 X2 (docs/plan-fm-targets.md): Sub FM / FM 1>2 as Mod Matrix destinations ------------------------------------
 * Stock's connect (WT_ROUTE: per voice, the source resolved for that voice) calls the oscillator class's slot 10 (osc,
 * source, key, slot, amount) for oscillator[instance]; stock's slot 10 keeps 0xC4 / 0xC9 / 3 in the oscillator's parameter
 * objects and ignores every other key. Our three destinations have no parameter object (and no room in the voice), so the
 * X2 trampoline on slot 10 hands 0x18B / 0x132 here first and every call goes on to stock's: an entry per root (X2Root),
 * which the voice render reads back per voice-block (x2_enter). Slot 9 (the root's clear of all its routings, message 0x48,
 * per voice and oscillator) clears ours the same way (x2_clear). Runs in the M7's synth message loop, between renders. */
/* the entry of a root, or 0; an entry whose root now has another handle (a track freed, the root reused) is dropped */
__attribute__((noinline, minsize)) static void x2_drop(u32 i) {
    Run *r = RUN;
    u32 n = r->x2n - 1u;
    if (i != n) X2[i] = X2[n];
    r->x2n = n;
}
__attribute__((noinline, minsize)) static X2Root *x2_find(const u8 *root) {
    Run *r = RUN;
    for (u32 i = 0; i < r->x2n; i++) {
        X2Root *e = &X2[i];
        if (e->root != (u32)root) continue;
        if (e->handle == W(root, S_ROOT_HANDLE)) return e;
        x2_drop(i);
        return 0;
    }
    return 0;
}
__attribute__((noinline, minsize)) static u32 x2_mask(const X2Root *e) {
    u32 m = 0;
    for (u32 j = 0; j < X2_N; j++)
        if (e->src[j]) m |= 1u << (j / X2_SLOTS);
    return m;
}
__attribute__((noinline, minsize)) static int x2_has_voice(const u8 *root, const u8 *v) {
    for (u32 i = 0; i < X2_VOICES; i++)
        if (W(root, ROOT_VOICES + 4u * i) == (u32)v) return 1;
    return 0;
}
/* after a routing went: on every voice of the entry's root (the connect and the clear come per voice; this runs at the
 * first, so the entry can go here once it routes nothing), a Wavetable oscillator tagged for routings no longer there
 * untags if nothing else holds it (wt_settle's rule), and OSC1, which fed B for OSC2's routed FM 1>2, goes back to what
 * the knobs ask (wt_feed: it keeps feeding while OSC2's m12 still ramps down, as after a knob turned to 0). */
__attribute__((noinline, minsize)) static void x2_tidy(X2Root *e) {
    u32 m = x2_mask(e);
    const u8 *root = (const u8 *)e->root;
    for (u32 i = 0; i < X2_VOICES; i++) {
        u8 *v = (u8 *)W(root, ROOT_VOICES + 4u * i);
        if (!v) continue;
        void *o1 = v + S_VOICE_WT1, *o2 = v + S_VOICE_WT2;
        if (!(m & X2_FM12)) wt_feed(v);
        if (!(m & (X2_SUB1 | X2_FM12)) && wt_tagged(o1)) wt_settle(o1);
        if (!(m & (X2_FM12 | X2_SUB2)) && wt_tagged(o2)) wt_settle(o2);
    }
    if (!m) x2_drop((u32)(e - X2));
}
/* Slot 10, ours first (osc, source pointer, key | slot << 16, root, amount): root is the trampoline's r4 when the call
 * comes from inside WT_ROUTE (which keeps its r0, the root, in r4 throughout: S), else 0, and is taken only if this
 * oscillator's voice is one of its voices. OSC1's FM 1>2 is not a destination (0x08134700's per-type post sends it to both
 * oscillators): ignored. Slot 3 is kept as stock keeps it (the mod seq lanes; that post's source 0 clears it, as stock's).
 * Source 0 (a null pointer) clears the slot. A source the encoding cannot hold, or a new root with the store full: not
 * kept, counted (x2_lost: once a routing, at its root's first voice). */
__attribute__((noinline, minsize)) static void x2_lose(const u8 *root, const u8 *v) {
    if (W(root, ROOT_VOICES) == (u32)v) FMSTATS->x2_lost++;
}
extern "C" __attribute__((used, minsize)) void x2_connect(void *osc, u32 src, u32 ks, u8 *root, float amt) {
    u32 key = ks & 0xFFFFu, slot = ks >> 16;
    if ((key != S_KEY_OSC_SUBFM && key != S_KEY_OSC_FM12) || slot >= X2_SLOTS || !root || !area_ok()) return;
    u32 which = 2;
    u8 *v = voice_of(osc, &which);
    if (!v || (key == S_KEY_OSC_FM12 && which == 0) || !x2_has_voice(root, v)) return;
    u32 c = 0;
    if (src) {
        /* (X2 review: x2_enter reads the float at src + 4: that word inside the voice's / root's allocation) */
        if (src - (u32)v - 1u < X2_VOICE_BYTES - 8u) c = src - (u32)v;
        else if (src - (u32)root <= X2_ROOT_BYTES - 8u) c = X2_ROOT_REL | (src - (u32)root);
        else { x2_lose(root, v); return; }
    }
    float f = amt * 1000.f;
    int a = (int)(f + (f < 0.f ? -.5f : .5f));
    a = a < -1000 ? -1000 : a > 1000 ? 1000 : a;
    u32 j = (key == S_KEY_OSC_FM12 ? X2_K_FM12 : which ? X2_K_SUB2 : X2_K_SUB1) * X2_SLOTS + slot;
    X2Root *e = x2_find(root);
    Run *r = RUN;
    if (!e) {
        if (!c) return;
        for (u32 i = r->x2n; i-- > 0;)                         /* full: first drop entries whose root is another's now */
            if (r->x2n >= SA_X2_N && X2[i].handle != W((const u8 *)X2[i].root, S_ROOT_HANDLE)) x2_drop(i);
        if (r->x2n >= SA_X2_N) { x2_lose(root, v); return; }
        e = &X2[r->x2n++];
        for (u32 i = 0; i < sizeof(X2Root) / 4u; i++) ((volatile u32 *)e)[i] = 0;
        e->root = (u32)root; e->handle = W(root, S_ROOT_HANDLE);
    }
    u32 was = e->src[j];
    e->src[j] = (u16)c; e->amt[j] = (short)(c ? a : 0);
    if (!c && was) x2_tidy(e);
}
/* Slot 9, ours first (osc): the root's clear of its routings (stock's slot 9 clears the matrix slots of Position, Pitch and
 * Level, slot 3 kept): this oscillator's keys of its root's entry (OSC1: Sub FM; OSC2: FM 1>2 and Sub FM), slots 0..2 only.
 * X3 review (R1-1): slot 3, the seq lanes' slot, is kept as stock keeps its PARAM slot 4 (0x080A0880 zeroes +8..+0x1C and
 * keeps +0x20, S), so a piano-roll lane on our keys survives the clear exactly as a lane on Position does; the explicit
 * removal (slot 3, source 0) and the per-type post's slot 3 clear still clear it. The caller's registers are not relied
 * on: the entry is the one whose root holds this voice. */
extern "C" __attribute__((used, minsize)) void x2_clear(void *osc) {
    if (!area_ok() || !RUN->x2n) return;
    u32 which = 2;
    u8 *v = voice_of(osc, &which);
    if (!v) return;
    for (u32 i = 0; i < RUN->x2n; i++) {
        X2Root *e = &X2[i];
        const u8 *root = (const u8 *)e->root;
        if (e->handle != W(root, S_ROOT_HANDLE) || !x2_has_voice(root, v)) continue;
        u32 any = 0;
        for (u32 j = which ? X2_K_FM12 * X2_SLOTS : 0u; j < (which ? X2_N : X2_SLOTS); j++) {
            if (j % X2_SLOTS == X2_SLOTS - 1u) continue;     /* slot 3: kept (above) */
            any |= e->src[j];
            e->src[j] = 0; e->amt[j] = 0;
        }
        if (any) x2_tidy(e);
        return;
    }
}
/* Per voice-block (an_enter, while some root has routings): this voice's three amounts. Q4 (Jeff): the routings move the
 * knob's travel, then the existing law: v = clamp(knob + 1000 sum amt_i src_i, 0, 1000), in float32 as
 * m = fma(f32(amt_i) x f32(0.001), src_i, m) over the slots in order, then fma(m, 1000, knob), rounded to the nearest whole
 * amount (msub / m12 keep whole amounts: the next block's ramp starts where this one ends). The knob: the oscillator's
 * stored Sub FM / FM 1>2 (OSC2's Sub FM has no knob: its stored value, normally 0; a Wavetable OSC2 keeps none, so 0). A
 * Wavetable oscillator a routing needs (its own key; OSC1 also for OSC2's FM 1>2, which it feeds) is tagged here, before
 * this voice-block's renders, so it plays FM with its knob at 0 (the gates read xm). */
__attribute__((noinline)) static void x2_enter(Run *r, u8 *root, u8 *v) {
    /* X2 review (CPU): the per-voice-block path is kept lean (x2_find / x2_mask are the message loop's): the entry by a
     * plain scan (an_enter calls this only while x2n != 0), a key's four slots tested as two words */
    X2Root *e = X2, *end = X2 + r->x2n;
    while (e->root != (u32)root)
        if (++e == end) return;
    if (e->handle != W(root, S_ROOT_HANDLE)) { x2_drop((u32)(e - X2)); return; }
    const u32 *sw = (const u32 *)e->src;
    u32 xm = (sw[0] | sw[1] ? X2_SUB1 : 0u) | (sw[2] | sw[3] ? X2_FM12 : 0u) | (sw[4] | sw[5] ? X2_SUB2 : 0u);
    if (!xm) return;
    void *o1 = v + S_VOICE_WT1, *o2 = v + S_VOICE_WT2;
    if (xm & (X2_SUB1 | X2_FM12) && state(o1)->magic != AN_MAGIC && !wt_tagged(o1)) wt_init(o1);
    if (xm & (X2_FM12 | X2_SUB2) && state(o2)->magic != AN_MAGIC && !wt_tagged(o2)) wt_init(o2);
    for (u32 k = 0; k < 3u; k++) {
        if (!(xm >> k & 1u)) continue;
        const u16 *sp = &e->src[k * X2_SLOTS];
        const short *ap = &e->amt[k * X2_SLOTS];
        float m = 0.f;
#pragma unroll
        for (u32 s = 0; s < X2_SLOTS; s++) {
            u32 c = sp[s];
            if (!c) continue;
            const u8 *p = c & X2_ROOT_REL ? root + (c & ~X2_ROOT_REL) : v + c;
            m = wtr::fma32((float)ap[s] * .001f, F(p, 4), m);
        }
        const AnProps *p = props(k ? o2 : o1);
        float f = wtr::fma32(m, 1000.f, (float)(k == X2_K_FM12 ? p->fm12 : p->subfm));
        r->xv[k] = (u16)(!(f > 0.f) ? 0u : f >= (float)AN_FM_MAX ? AN_FM_MAX : (u32)(f + .5f));
    }
    r->xm = xm;
}

/* Shape 0..127 to the kernel's shape (-1 sine, -0.5 triangle, 0 saw, 0.5 square, 1 an 8 % pulse). Above 48 BE4.40's map,
 * bit for bit: 48..88 morphs saw to square, 88..127 narrows the square to the pulse. P3 Q3 (docs/plan-p3-fm-bits.md 4.6,
 * OD6): below it the kernel's LOW regime, linear between one-sided plateaus: 0..2 the sine, 22..26 the triangle, 45..48 the
 * saw (BE4.40 played the saw on all of 0..48, so 45..127 plays as before). s is a float (Shape plus its modulation, J4); for
 * a whole s every result is exact or one rounding (s - 48, s - 88, s - 45, s - 22 are exact). s is never below 0 or NaN here
 * (the stored Shape is unsigned and an_osc clamps a modulated one to 0..127 first), so the sine for those is only the
 * fall-through, not a behaviour (Q3 review: a mutation to the saw there is equivalent). */
static float an_shape(float s) {
    if (s > (float)AN_SHAPE_SAW_END) {
        if (s <= (float)AN_SHAPE_SQUARE) return (s - (float)AN_SHAPE_SAW_END) * (0.5f / (float)(AN_SHAPE_SQUARE - AN_SHAPE_SAW_END));
        if (s > (float)AN_SHAPE_MAX) s = (float)AN_SHAPE_MAX;
        return 0.5f + (s - (float)AN_SHAPE_SQUARE) * (0.5f / (float)(AN_SHAPE_MAX - AN_SHAPE_SQUARE));
    }
    if (s >= (float)AN_SHAPE_SAW_LO) return 0.f;
    if (s > (float)AN_SHAPE_TRI_HI) return (s - (float)AN_SHAPE_SAW_LO) * (0.5f / (float)(AN_SHAPE_SAW_LO - AN_SHAPE_TRI_HI));
    if (s >= (float)AN_SHAPE_TRI_LO) return -0.5f;
    if (s > (float)AN_SHAPE_SINE_END)
        return (s - (float)AN_SHAPE_TRI_LO) * (0.5f / (float)(AN_SHAPE_TRI_LO - AN_SHAPE_SINE_END)) - 0.5f;
    return -1.f;
}
/* BE4.44 W3 review: the peak of an Analog oscillator's waveform at shape k (an_shape's), from the kernel's set_shape / wave:
 * the LOW regime's weights sum to 1 (1); the saw..square blend (k <= 0.5) 1; past the square the pulse narrows, its DC-free
 * high side 1 - dc = 1 + (k - 0.5) 1.68 (1.84 at k 1). Non-decreasing in k, so a block's ramp k0 -> k1 peaks at the larger.
 * The edges' two-point residuals stay between the step's ends; the corners' (LOW) are below inc / 0.75 (I): not counted.
 * (p3_golden.an_peak) */
static inline float an_peak(float k) { return k > .5f ? 1.f + (k - .5f) * 1.68f : 1.f; }

/* J4 (Track M): the modulation stock routes to a parameter, without the parameter's own value: the sum PARAM_VALUE takes over
 * slots 1..4 (slot 0, the knob, left out), unclamped. An Analog oscillator's Position knob is not on its page (Shape is), so
 * whatever it was left at must not bend the modulation's range: only the routed part counts. */
static float param_mod(void *param) {
    u32 n = W(param, PARAM_COUNT);
    float m = 0.f;
    if (n > 5u) n = 5u;
    for (u32 i = 0; i < n; i++) {
        u32 k = *(volatile u8 *)((u8 *)param + PARAM_ORDER + i);
        if (k == 0u || k > 4u) continue;
        void *src = (void *)W(param, 8u * k);
        if (src) m += F(param, 8u * k + 4u) * F(src, 4u);
    }
    return m;
}

/* The block just finished: its figures into the stats lines (only blocks where an Analog voice ran, or since BE4.44 W3 a
 * Wavetable oscillator played our reader: r->oscs, wt_body). */
static void finish(Run *r) {
    if (r->voices | r->oscs) {                                /* (BE4.44 W3: or a Wavetable FM render, wt_body) */
        volatile SaStats *s = STATS;
        u32 c = r->cyc;
        s->blocks++;
        s->sum16 += c >> 4;
        if (s->sum16 >= 0x80000000u) { s->sum16 >>= 1; s->blocks >>= 1; }
        if (c > s->peak) s->peak = c;
        if (r->oscs > s->osc_peak) s->osc_peak = r->oscs;
        if (r->voices > s->voices_peak) s->voices_peak = r->voices;
        u32 pm = c / 1280u;                                   /* per mille of the 1,280,000-cycle block */
        s->hist[pm < 50u ? 0 : pm < 150u ? 1 : pm < 300u ? 2 : 3]++;
        s->renders += r->oscs;
        clean(SA(SA_STATS), sizeof(SaStats));
        clean(SA(SA_FMSTATS), sizeof(SaFmStats));             /* P3: fm= (Q5), fmx= (Q4, Q6) */
    }
    r->cyc = r->oscs = r->voices = 0;
}

/* The root's glide line. Stock reuses roots: freeing a track sets the root's key to 0xFFFFFF00 and a new track takes the
 * first free root with its own handle (0x08059C28.., 0x08059C5E..), so a line is the root's only while root+0x0C is still
 * the handle it was filled for (then the track's last note starts again). */
static Root *lookup(Run *r, void *root) {
    Root *free_ = 0;
    u32 handle = W(root, S_ROOT_HANDLE);
    for (u32 i = 0; i < SA_ANCACHE_N; i++) {
        Root *e = &ROOTS[i];
        if (e->root == (u32)root) {
            if (e->handle != handle) { e->handle = handle; e->last_note = NO_NOTE; e->coef_key = 0; STATS->misses++; }
            return e;
        }
        if (!e->root && !free_) free_ = e;
    }
    Root *e = free_ ? free_ : &ROOTS[r->victim++ & (SA_ANCACHE_N - 1u)];
    e->root = (u32)root; e->handle = handle; e->last_note = NO_NOTE; e->coef_key = 0;
    STATS->misses++;
    return e;
}

/* A1, per voice before stock's voice render (r0 root, r1 voice). The voice's glide lives in WT1's state, so it acts only
 * while WT1 is Analog (on every Analog oscillator of the voice and the sub, as before; NP4: no glide for a Wavetable OSC1). */
extern "C" __attribute__((used)) void an_enter(void *root, void *voice) {
    u32 c0 = CYCCNT;
    if (!root || !voice || !area_ok()) return;
    Run *r = RUN;
    u32 idx = W(S_LOAD_RING, S_LOAD_RING_IDX);
    if (idx != r->idx) {                                      /* a new audio block */
        finish(r);
        r->idx = idx;
    }
    u8 *v = (u8 *)voice;
    /* BE4.46 S1: FM Env 1 / 2 published for the matrix (before the renders and the filters read them), only on a voice a
     * route to source 3 / 6 was connected on; else one load and a branch. Here, before a1 / a2, nothing more is live across
     * the call than across finish's (M: after them an_enter grew 64 B) */
    if (__builtin_expect(W(v, FMENV_ON) != 0u, 0)) fm_env_publish(v);
    void *o1 = v + S_VOICE_WT1, *o2 = v + S_VOICE_WT2;
    int a1 = is_analog(o1), a2 = is_analog(o2);
    r->voice = (u32)voice; r->root = 0;
    r->fmtag = 0;                                             /* P3: no FM buffer is this voice's yet (before any return) */
    r->xm = 0;                                                /* BE4.45 X2: no routed amount yet (before any return) */
    if (__builtin_expect(r->x2n != 0, 0)) x2_enter(r, (u8 *)root, v);   /* (some root has routings: this voice's amounts) */
    if (!a1 && !a2) { r->cyc += CYCCNT - c0; return; }
    r->voices++;
    if (a1) {
        Root *e = lookup(r, root);
        r->root = e;
        AnOsc *g = state(o1);
        u32 glide = props(o1)->glide;
        u32 note = W(o1, OSC_NOTE);
        if ((u16)note != g->note) {                           /* a new note: slide from the track's last one (BE4.43: 16 bits) */
            u32 last = e->last_note != NO_NOTE ? e->last_note : note;
            g->glide = glide ? (float)((int)last - (int)note) * (1.f / 12.f) : 0.f;
            g->note = (u16)note; e->last_note = note;
        }
        if (!glide || !(g->glide == g->glide)) g->glide = 0.f;
        sub_follow(g, v, g->glide);
    }
    r->cyc += CYCCNT - c0;
}

typedef float (*param_fn)(void *);
/* An oscillator's pitch in octaves (before our glide) and its playback rate: stock's own formula and helpers in stock's
 * order (S_WT_OSC_RENDER 0x08081C8A..0x08081CEA), so a Wavetable oscillator's rate comes out bit for bit as stock's +0x1E8
 * (M, test_analog Mixed: note x fine x octave x pitch modulation). After the sync designer's prototype (wf/sync). */
static float pitch_oct(void *osc) {
    param_fn param = FN(S_PARAM_VALUE, param_fn);
    float oct = (float)(int)W(osc, OSC_DETUNE_MILLI) / 1000.f / 12.f + F(osc, OSC_OCTAVES);
    oct += param((u8 *)osc + OSC_PITCH_PARAM);
    u32 note = W(osc, OSC_NOTE);
    return oct + FN(S_NOTE_OCT, float (*)(void *))(&note);
}
static float rate_of(void *osc, float oct) { return FN(S_OCT_RATIO, float (*)(float))(oct) / 23.4375f / F(osc, OSC_RATE_DIV); }
/* WT1's pitch, for the master: PARAM_VALUE caches its result in the parameter (+0x3C, so WT1 +0xAC). With a table, stock's
 * render wrote the same value this block already (WT1 renders first); with no WAV its render returns before its pitch code
 * and never writes it, so the store is undone: stock's WT1 stays stock's, byte for byte (M: rev_m7_2 probe.py, test_analog
 * Sync test_wt1_is_stocks_bit_for_bit_with_wt2_synced, no-WAV case). Rather than a copy of PARAM_VALUE: stock's own
 * function, so the rate stays stock's bit for bit (test_the_master_rate_is_stocks). */
static float wt1_oct(void *o1) {
    u32 keep = W(o1, OSC_PITCH_PARAM + PARAM_CACHE);
    float oct = pitch_oct(o1);
    W(o1, OSC_PITCH_PARAM + PARAM_CACHE) = keep;
    return oct;
}

/* P3 Q4 (plan 4.2): the sub oscillator's increment this block, as its render will compute it: stock's formula in stock's
 * order (0x080A0E18..0x080A0E68, then 0x08056E40: OCT_RATIO / 48000 x 2^32, vcvt.u32), from the fields an_enter already set
 * (our glide is in +0x04). At +0xDC = 2 it is per 96 kHz sample, as the carrier's inc. */
static u32 sub_inc(u8 *sub) {
    float oct = (float)(int)W(sub, SUB_FINE_MILLI) / 1000.f / 12.f;
    oct = oct + FN(S_PARAM_VALUE, param_fn)(sub + SUB_PITCH_PARAM);
    oct = oct + F(sub, SUB_DETUNE);
    oct = oct - (float)(W(sub, SUB_OCT_DIV) - 1u);
    u32 note = W(sub, SUB_NOTE);
    float hz = FN(S_OCT_RATIO, float (*)(float))(FN(S_NOTE_OCT, float (*)(void *))(&note) + oct);
    return (u32)(hz / 48000.f * 4096.f * 1048576.f);
}
/* P3 Q4 (plan 4.2, OD10): buffer A for this voice-block: the sub's block in increment units, DC-free (an_sub_copy), and its
 * increment x 2^-32 returned. PARAM_VALUE stores its result in the parameter (+0x3C): the pitch's (sub +0xC0) and the
 * Square's width (sub +0x120) are put back, so the sub reaches its render byte for byte as stock left it (its render
 * computes both again from the same inputs: test_analog SubCopy). The width as stock's 0x08056440: vcvt.u32 of pw x 2^32,
 * held to 1..0xFFFFFFFE. Out of line: an_osc's other paths stay as they were (M1). */
__attribute__((noinline)) static float sub_fill(u8 *sub, float *a, u32 n) {
    param_fn param = FN(S_PARAM_VALUE, param_fn);
    u32 keep = W(sub, SUB_PITCH_PARAM + PARAM_CACHE);
    u32 inc = sub_inc(sub);
    W(sub, SUB_PITCH_PARAM + PARAM_CACHE) = keep;
    u32 pend = 0;
    if (*(volatile u8 *)(sub + SUB_CORE) == 3u) {             /* the Square */
        keep = W(sub, SUB_PW_PARAM + PARAM_CACHE);
        pend = (u32)(param(sub + SUB_PW_PARAM) * 4294967296.f);
        W(sub, SUB_PW_PARAM + PARAM_CACHE) = keep;
        pend = pend > 0xFFFFFFFEu ? 0xFFFFFFFEu : pend < 1u ? 1u : pend;
    }
    an_sub_copy(sub + SUB_CORE, a, n, inc, pend);
    return (float)inc * 2.3283064365386963e-10f;
}

/* P3 (plan 4.1 .. 4.5, 4.8): an oscillator render with an FM amount, or a ramp down still to run, set (an_osc's gate;
 * out of line, so the FM-off path is an_osc's alone: M1). 1 = it renders under FM with fi.
 * Q4: Sub FM's modulator in buffer A, once per voice-block: the first oscillator that wants it fills it (OSC1; OSC2 when OSC1
 * did not: Wavetable, skipped, or no Sub FM) and tags it; valid for the whole voice-block, since nothing writes the sub
 * before it renders. Only for the voice an_enter named (the tag is that voice's). Longer blocks than the buffers: no FM,
 * counted (fmx= skipped).
 * Q5: Sub FM plays where the oscillator has it, or a ramp down still to run (msub), and A holds this voice-block's sub
 * (longer blocks, or a render with no an_enter of its voice: plain, no FM). The index ramps linearly over the block from
 * last block's amount to this one's (FD3: I = 16 (v / 1000)^1.5 since BE4.42), the parts continuing one line; msub keeps the amount the
 * block ended on (0 when it played no FM: heard again, it ramps in from 0, OD16).
 * Q6 (4.1, 4.5): FM 1>2 the same way on OSC2 (useB: twelve, its OSC1 Analog), from buffer B where OSC1 wrote it this
 * voice-block (fmtag B); wanted in a block the buffers hold but B not written (a render with no an_enter of its voice, or
 * an OSC1 that skipped) it plays without, counted (fmx= missed); m12 is msub's twin. Both routes: a = A on Sub FM's line,
 * b = B on FM 1>2's (4.3's order); one route: a its buffer, b = a at a zero line. */
/* BE4.43 (docs/plan-p3-fm-bits.md BE4.43): the FM envelope, one oscillator, one block (p3_golden fm_env, law "f32": the spec,
 * written before this code). env multiplies the index lines' two ends (fm_setup): from I(v0) e0 at frame 0 to I(v1) e1 at
 * frame 2N, so the envelope is stepped one block ahead and consecutive blocks of a note join into one ramp; nothing per
 * sample. Stages by a block counter (AnOsc.fmk), never by a float compare: AN_FE_START (a note started: e0 = 0, or 1 for
 * Atk 0: a hard retrigger whatever the last block ended on), ATK (boundary k of n_a = AN_FM_ENV_BLOCKS[Atk]: e = f32(f32(k)
 * f32(1 / n_a)), exactly 1 at n_a), DEC (j blocks after it: 1.0, then f32(e r) a block, r = ENV_R[Dec] = f32(0.001^(1 / n_d)),
 * 0 from j = n_d: -60 dB at the time Dec names, then nothing, no denormals), END (0). Dec Inf holds 1 (and stays at j 0, so a
 * Dec turned down from Inf mid-note decays from there); Atk turned mid-attack rescales the ramp at the next block; while
 * the envelope is unset an_osc holds it at DEC j 0, e 1 (one set mid-note starts from 1: no restart of the attack). Cost: a
 * counter, a VDIV in the attack (1 / n_a, the same value the spec's precomputed step is), one VMUL in the decay; the caller
 * two VMULs on the line's ends. Returns e0 (this block's start), *end = e1. */
static const u16 ENV_BLOCKS[128] = AN_FM_ENV_BLOCKS;
static const u32 ENV_R[128] = {   /* f32(0.001^(1 / AN_FM_ENV_BLOCKS[d])), as words (test_analog FmEnv: = p3_golden's) */
    0x3A83126Fu, 0x3D0186E2u, 0x3DCCCCCDu, 0x3E361887u, 0x3E809BCCu, 0x3EBEDA51u, 0x3ED7E89Bu, 0x3EEDA63Cu,
    0x3F004DCEu, 0x3F0FF59Au, 0x3F167A2Bu, 0x3F21866Cu, 0x3F263DE0u, 0x3F2E6928u, 0x3F353BEFu, 0x3F383D52u,
    0x3F3D95E5u, 0x3F423224u, 0x3F463625u, 0x3F49BD67u, 0x3F4CDD33u, 0x3F50EE8Eu, 0x3F534DB0u, 0x3F5572C0u,
    0x3F584E6Cu, 0x3F5ACE32u, 0x3F5C4DD9u, 0x3F5E56C3u, 0x3F602794u, 0x3F61C8E2u, 0x3F634199u, 0x3F650259u,
    0x3F663098u, 0x3F679CC3u, 0x3F68949Cu, 0x3F69C205u, 0x3F6AD298u, 0x3F6C04B5u, 0x3F6CE1CCu, 0x3F6DDCACu,
    0x3F6E9398u, 0x3F6F64EFu, 0x3F702383u, 0x3F70F2CFu, 0x3F71900Du, 0x3F723C99u, 0x3F72D9C2u, 0x3F73697Fu,
    0x3F74026Bu, 0x3F748D7Cu, 0x3F750C80u, 0x3F7580F6u, 0x3F75EC23u, 0x3F765C9Cu, 0x3F76CFF8u, 0x3F772DD2u,
    0x3F778ED5u, 0x3F77E7DBu, 0x3F78428Bu, 0x3F7895A0u, 0x3F78E206u, 0x3F792F43u, 0x3F797637u, 0x3F79BD51u,
    0x3F79FEA0u, 0x3F7A3FA0u, 0x3F7A7B5Au, 0x3F7AB67Bu, 0x3F7AECDBu, 0x3F7B2278u, 0x3F7B56FCu, 0x3F7B8741u,
    0x3F7BB3C4u, 0x3F7BE1E1u, 0x3F7C0C48u, 0x3F7C357Du, 0x3F7C5B79u, 0x3F7C805Fu, 0x3F7CA5BAu, 0x3F7CC817u,
    0x3F7CE931u, 0x3F7D07BDu, 0x3F7D265Fu, 0x3F7D43B7u, 0x3F7D5FCAu, 0x3F7D7A9Fu, 0x3F7D943Eu, 0x3F7DACB1u,
    0x3F7DC403u, 0x3F7DDAE8u, 0x3F7DF0A7u, 0x3F7E054Fu, 0x3F7E1975u, 0x3F7E2C8Du, 0x3F7E3F17u, 0x3F7E50A1u,
    0x3F7E619Bu, 0x3F7E7200u, 0x3F7E8179u, 0x3F7E90AEu, 0x3F7E9F00u, 0x3F7EACC2u, 0x3F7EBA2Fu, 0x3F7EC6CFu,
    0x3F7ED317u, 0x3F7EDF00u, 0x3F7EEA2Cu, 0x3F7EF525u, 0x3F7EFF93u, 0x3F7F097Du, 0x3F7F1329u, 0x3F7F1C72u,
    0x3F7F253Eu, 0x3F7F2DC7u, 0x3F7F3608u, 0x3F7F3DE9u, 0x3F7F456Eu, 0x3F7F4CACu, 0x3F7F53B4u, 0x3F7F5A62u,
    0x3F7F60D9u, 0x3F7F6708u, 0x3F7F6CF2u, 0x3F7F72AFu, 0x3F7F7827u, 0x3F7F7D71u, 0x3F7F8282u, 0x3F7F8764u,
};
__attribute__((noinline)) static void fm_env_step(AnOsc *g, const AnProps *p, float *env) {
    u32 a = p->fmatk, d = p->fmdec, st = (u32)g->fmk >> 13, k = g->fmk & 0x1FFFu;
    float e;
    if (st == AN_FE_START) { st = a ? AN_FE_ATK : AN_FE_DEC; k = 0; e = a ? 0.f : 1.f; }
    else e = st == AN_FE_DEC && k == 0 ? 1.f : g->fme;     /* (DEC j 0 is 1: also an_osc's hold while unset) */
    float e0 = e;
    if (st == AN_FE_ATK) {
        u32 na = a ? ENV_BLOCKS[a] : 0u;
        if (++k >= na) { st = AN_FE_DEC; k = 0; e = 1.f; }
        else e = (float)k * (1.f / (float)na);
    } else if (d >= AN_FM_DEC_INF) { st = AN_FE_DEC; k = 0; e = 1.f; }
    else if (st == AN_FE_DEC) {
        if (++k >= ENV_BLOCKS[d]) { st = AN_FE_END; k = 0; e = 0.f; }
        else { float rr; __builtin_memcpy(&rr, &ENV_R[d], 4); e = e * rr; }
    } else e = 0.f;
    g->fmk = (u16)(st << 13 | k); g->fme = e;
    env[0] = e0; env[1] = e;
}

/* BE4.43: env[0] / env[1] the oscillator's FM envelope over this block (fm_env_step, read only while the envelope is set;
 * 1 / 1 with FM Atk 0 / Dec Inf, the defaults: then every line is BE4.42's bit for bit). Sub FM is OSC1's, and was OSC2's
 * while OSC1 was not Analog; BE4.44 W4 (D2's last case): OSC2 always has FM 1>2 (twelve), every OSC1 type feeding B; OSC2's
 * Sub FM value is kept but plays nothing, its msub ramps out once. */
__attribute__((noinline)) static int fm_setup(Run *r, u8 *v, AnOsc *self, const AnProps *p, int twelve, u32 n, FmIn *fi,
                                              const float *env) {
    u32 v1 = twelve ? 0 : p->subfm, v0 = self->msub, x1 = twelve ? p->fm12 : 0, x0 = twelve ? self->m12 : 0;
    float e0 = 1.f, e1 = 1.f;
    if (p->envf) { e0 = env[0]; e1 = env[1]; }
    int mine = r->voice == (u32)v, fs = 0, fb = 0;
    /* BE4.45 X2: a routed key plays its routed amount (x2_enter) in place of the knob's, this voice's only; OSC2's Sub FM,
     * which plays nothing unrouted (D2), plays then as a second term next to FM 1>2 (A on Sub FM's line, B on FM 1>2's) */
    u32 xm = mine ? r->xm : 0u;
    if (__builtin_expect(xm != 0, 0)) {
        if (!twelve) { if (xm & X2_SUB1) v1 = r->xv[X2_K_SUB1]; }
        else {
            if (xm & X2_FM12) x1 = r->xv[X2_K_FM12];
            if (xm & X2_SUB2) v1 = r->xv[X2_K_SUB2];
        }
    }
    if (!(v1 | v0 | x1 | x0)) ;                               /* (OSC1 feeding B only: no FM of its own) */
    else if (n > AN_FM_FRAMES) FMSTATS->fm_skipped++;
    else {
        if ((v1 || v0) && mine) {
            if (!(r->fmtag & AN_FMTAG_A)) {
                float f = sub_fill(v + S_VOICE_SUB, (float *)SA(SA_FMBUF_A), n);
                __builtin_memcpy(&r->inc_sub, &f, 4);
                r->fmtag |= AN_FMTAG_A;
            }
            fs = 1;
        }
        if (x1 || x0) {
            fb = mine && (r->fmtag & AN_FMTAG_B);
            if (!fb) FMSTATS->fm_missed++;
        }
    }
    self->msub = fs ? (u16)v1 : 0;
    self->m12 = fb ? (u16)x1 : 0;
    if (!fs && !fb) return 0;
    const float *ba = (const float *)SA(SA_FMBUF_A), *bb = (const float *)SA(SA_FMBUF_B);
    float i0 = an_index(fs ? v0 : x0) * e0, i1 = an_index(fs ? v1 : x1) * e1;
    fi->a = fs ? ba : bb; fi->ia = i0; fi->dia = i1 != i0 ? (i1 - i0) / (float)n : 0.f; fi->off = 0;
    fi->b = fi->a; fi->ib = fi->dib = 0.f;
    if (fs && fb) {
        float j0 = an_index(x0) * e0, j1 = an_index(x1) * e1;
        fi->b = bb; fi->ib = j0; fi->dib = j1 != j0 ? (j1 - j0) / (float)n : 0.f;
    }
    FMSTATS->fm++;                                            /* the black box's fm= (renders with FM) */
    return 1;
}

/* P3 Q6 (plan 4.1): OSC1 feeds buffer B while an Analog OSC2 has FM 1>2, or its ramp down still to run (m12), for the voice
 * an_enter named, in a block the buffer holds (out of line: an_osc calls it only behind its FM gate). BE4.43: and, first,
 * the oscillator's FM envelope steps (fm_env_step) while it is set (AnProps.envf, in the gate word: so it keeps time every
 * block of the note, heard or not, with or without an amount, before the silent paths return; at the defaults the FM-off
 * path pays one byte OR). Returns B to feed, or 0. */
__attribute__((noinline)) static float *feeds(Run *r, u8 *v, u32 which, int a2, void *o2, u32 n, AnOsc *self,
                                             const AnProps *p, float *env) {
    if (p->envf) fm_env_step(self, p, env);
    /* BE4.44 W3 (docs/plan-wt-fm.md 8 W3): also for a Wavetable OSC2 with FM 1>2 (tagged: its fm12 / m12 at AnProps / AnOsc's
     * offsets), a carrier of B through the reader (wt_body) */
    /* (BE4.45 X2: or OSC2's FM 1>2 routed, this voice-block: x2_enter) */
    return which == 0 && (a2 || wt_tagged(o2)) && (props(o2)->fm12 || state(o2)->m12 || (r->xm & X2_FM12)) && n <= AN_FM_FRAMES &&
                   r->voice == (u32)v
               ? (float *)SA(SA_FMBUF_B) : 0;
}

/* S1, slot 2: the oscillator's note start (osc, ?, &note), before stock's. WT1 Wavetable starting a note with WTOscReset on
 * restarts stock's phase (its kernel reset zeroes index and fraction), so an Analog WT2 synced to it restarts its copy, and
 * its slave restarts with it (mrestart); with WTOscReset off stock's phase runs on (only its fraction is zeroed), so the
 * copy is seeded from stock's phase at the next block. The same call as stock's reset, so every caller of slot 2 (stock's
 * voice note start 0x0807C7F8, a retrigger, a legato note) is covered (I). Plan fix 2: nothing unless WT2's Sync is on. */
extern "C" __attribute__((used)) void an_note(void *osc) {
    int an = is_analog(osc);
    if (an) state(osc)->fmk = AN_FE_START;                    /* BE4.43: the FM envelope retriggers, per voice */
    else if (wt_tagged(osc)) {                                /* BE4.44 W1 (plan 3.1): the same retrigger, and the mip home, */
        AnOsc *g = state(osc);                                /* so the note's first block sees stock's fresh D (tier 2) */
        g->fmk = AN_FE_START; g->wt.mipcur = (u8)WT_HOME;
        g->wxf = 0; g->wt.wflags &= (u8)~WT_PK_OK;             /* (W4: B's frame mean and peak taken again, wt_frame_dc) */
    }
    u32 which = 2;
    u8 *v = voice_of(osc, &which);
    /* BE4.46 S1: the note's start value (0, or 1 for FM Atk 0 or an unset envelope) at once, for the readers that run before
     * the next an_enter (env 2, the LFOs and the mod sequencer tick before the voice render) */
    if (v && W(v, FMENV_ON)) F(v, FMENV_VAL + 4u * which) = fm_env_e0(osc);
    if (!v || which != 0 || an) return;
    void *o2 = v + S_VOICE_WT2;
    if (!is_analog(o2) || props(o2)->sync != 1u) return;
    AnOsc *s = state(o2);
    if (*(volatile u8 *)((u8 *)osc + OSC_RESET_FLAG)) { s->mphase = s->mphase_lo = 0; s->mrestart = 1; s->mlive = AN_LIVE_NEW; }
    else s->mlive = 0;
}
/* Mixed sync engages mid-note (Sync turned on, WT2 just Analog, WTOscReset off): the copy takes stock's own phase, read from
 * its kernel ((idx + frac) / len, exact: len is a power of two) and taken back by this block's advance (WT1 renders first,
 * 0x0809CA8E). With no WAV stock's phase does not move (its render returns early) and WT1 is silent: any phase is right. */
static void seed(AnOsc *s, void *o1, float minc, u32 n) {
    u32 len = W(o1, OSC_KLEN), idx = W(o1, OSC_KIDX);
    float frac = F(o1, OSC_KFRAC);
    s->mrestart = 0; s->mlive = AN_LIVE_NEW;
    if (len < 32u || len > 2048u || (len & (len - 1u)) || idx >= len || !(frac >= 0.f && frac < 1.f)) return;
    u32 k = 31u - (u32)__builtin_clz(len);
    unsigned long long p = ((unsigned long long)idx << (64u - k)) + ((unsigned long long)(u32)(frac * 4294967296.f) << (32u - k));
    p -= (unsigned long long)n * an_inc64(minc > .45f ? .45f : minc);
    s->mphase = (u32)(p >> 32); s->mphase_lo = (u32)p;
}
/* Review M7 (rev_m7_1 m2.py): stock's kernel stops while WT1 is at level 0 with its smoother at rest (0x08081D22..38: an
 * envelope or LFO on OSC1 Level can clamp it to 0) and while it has no WAV (0x08081C64); the copy runs on through that (the
 * classic patch, OSC1 at 0 or with no WAV, keeps its wraps), but when the kernel runs again it is at its own phase. A
 * digest of WT1's kernel phase after WT1's render, each block: unchanged = frozen; changed after frozen = running again,
 * so the copy is seeded from it. A changed digest after a note start is no resume (an_note: AN_LIVE_NEW takes a fresh one);
 * a running kernel that happens to keep its digest (a whole number of table cycles per block) only gives one extra seed,
 * which is stock's phase anyway. */
/* BE4.44 W4 (Jeff, "Decisions before W4"): while the Wavetable WT1 feeds B (OSC2 has FM 1>2: wt_body), the copy is seeded
 * again from WT1's kernel phase every block that phase moved (again), so the slave follows the phase WT1 really has, block
 * by block (sync timing quantised to the block) whatever WT1 played (a mip-home block of our reader, D9 (b)'s running at
 * Level 0); not at a note start's restart (mrestart: the copy restarts at 0 with it) and not while frozen (it runs on). */
static void watch(AnOsc *s, void *o1, float minc, u32 n, int again) {
    u32 d = W(o1, OSC_KIDX) * 0x9E3779B1u ^ W(o1, OSC_KFRAC) ^ W(o1, OSC_KLEN) << 20;
    if ((s->mlive == AN_LIVE_FROZEN || (again && !s->mrestart)) && d != s->msnap) seed(s, o1, minc, n);
    s->mlive = s->mlive == AN_LIVE_NEW || d != s->msnap ? AN_LIVE_RUNS : AN_LIVE_FROZEN;
    s->msnap = d;
}
static float glide_coef(Root *e, u32 glide, u32 n, float div) {
    /* 0..1000 = 0..2 s to a thousandth of the interval: coef = 0.001 ^ (n / (s * 48000 * div)) = 2 ^ (-9.9658 n / (s * 48000
     * div)). n counts the oscillator's samples and div (osc+0x108) is their rate over 48 kHz: 2 on the device (2N frames in
     * the 96 kHz domain, stock's engine init 0x0807F180), 1 in Rig(), where * 1.f is exact (P3 Q0, F0 bug 2: BE4.40 left
     * div out and glided in half the set time on the device). The key stays (glide, n): the root's vt[19] factor sets both
     * the 2N and the divider, so a root's n implies its div (I). */
    u32 key = (glide << 16) | n;
#if AN_E5
    if (e && e->coef_key == key) return e->coef;
#endif
    float s = (float)glide * .002f;
    float c = FN(S_EXP2, float (*)(float))(-9.965784f * (float)n / (s * 48000.f * div));
    if (e) { e->coef = c; e->coef_key = key; }
    return c;
}

template <int V> struct Tf { static constexpr int value = V; };   /* (an_osc's two part loops) */

/* BE4.44 W1 (docs/plan-wt-fm.md 3.3): a Wavetable oscillator whose magic has the tag's high half (an_osc's only extra work
 * on its non-Analog return; out of line, so an_osc's Analog paths are not touched). Tier 1, the pair not ours (a table's
 * NaN word, a check word gone): 0, stock's render, untouched. Tier 2, tagged: stock's own render body (S_WT_OSC_RENDER, not
 * the trampolined slot), with the saved runs (analog.h WT_RUN*) taken before it and put back after it: stock writes the
 * area before it reads it (plan 3.2, M), so its samples and its kernel state (+0xC0 .. +0xD8) are its own bit for bit, and
 * the settings survive its rewrites. Then the FM envelope keeps the note's time (fm_env_step while it is set; held at DEC j
 * 0 while unset, as an_osc does on Analog). W1: no reader yet, so a gate that is not 0 (an amount, ramp memory, a mip held:
 * plan 3.3) plays as gate 0. */
/* five words with one LDM and one STM (the settings run; the compiler copies it with a loop or a memcpy call otherwise) */
static inline __attribute__((always_inline)) void copy5(void *to, const void *from) {
    __asm volatile("ldm %1, {r0, r1, r2, r3, r12}\n\tstm %0, {r0, r1, r2, r3, r12}"
                   :: "r"(to), "r"(from) : "r0", "r1", "r2", "r3", "r12", "memory");
}
static_assert(WT_RUN2_W == 5, "copy5: the settings run");
/* ---- BE4.44 W2 (docs/plan-wt-fm.md 3.4): the reader, tier 3 ------------------------------------------------------------
 * Stock's kernel state, right above the area (kernel + 0xC0 .. 0xD8, kmodel.py's St): frac f32, idx, the frame playing (-1:
 * none yet), the mip's offset in the table (floats), D, len (2048 / D), the pending flag (the note start's: the mip ladder
 * runs on the next block). The reader never writes off / D / len except where stock's own ladder would (the pending flag). */
struct WtK {
    float frac;
    int idx, frame;
    u32 off, D, len;
    u8 flag;
};
#define WTK(osc) ((WtK *)((u8 *)(osc) + S_OSC_KERNEL + AN_AREA))
/* D5 (Jeff, 2026-11-16: "in between, leaning bright"): the mip under FM is the finest level k at or above the note's whose
 * peak step P (base-table samples a sample) satisfies P / 2^k < WT_MIP_THR, stock's ladder rule with its 1.25 raised: one
 * named constant, set at build time only (build.py BE_WT_MIP, default WT_MIP_DEFAULT; the manifest's wt_mip; a version
 * suffix -mipX when not the default), so W3/W4 can build a cleaner and a brighter alternate image. Hysteresis is derived
 * from it: back to a finer level only below WT_MIP_THR x WT_MIP_HYST (at stock's 1.25: 1.05, plan 3.4). */
#ifndef WT_MIP_THR
#error "WT_MIP_THR comes from build.py (BE_WT_MIP, default WT_MIP_DEFAULT)"
#endif
#define WT_MIP_HYST 0.84f
/* Stock 1.6.8's mip builder (M4 0x08112544..0x081126DE: six levels, each from the one before as one stream of all 256 frames,
 * through the 11-tap decimator 0x08113DF0 reset to 12 zeros per level 0x08113F10; docs/plan-wt-fm.md "W2: mip trace"): level
 * k's sample i is centred on level k - 1's position 2i - 7, so on level 0's 2^k i - 7 (2^k - 1). Reading level k at the same
 * sound as level 0 is reading it 7 (2^k - 1) / 2048 of a cycle later: WT_MIP_SKEW(k) in Q32 (2^32 / 2048 = 2^21, exact). The
 * note's own level is stock's phase as it is; another level reads at the difference of their skews. */
#define WT_MIP_SKEW(k) ((7u * ((1u << (k)) - 1u)) << 21)
static inline u32 wt_mip_off(u32 k) { return 0x100000u - (0x100000u >> k); }   /* level k's first float (k = 0 .. 6) */

/* One reader block, from stock's kernel state (WtK) and the block's rate and Position frame, with the FM line fi (0: none,
 * the mip-home block); its samples to s. Plan 3.4: the pending flag's ladder (stock's, bit for bit: kmodel), the phase in
 * (Q32 at the note's mip), the mip choice (WT_MIP_THR, hysteresis; the note's level while fi is 0), one change a block, the
 * phase out (idx, frac at the note's len; the frame playing), mipcur (HOME once the mip-home block is back at the note's
 * level). One change a block (W2 review: each change waits one block at most): a Position change crossfades the frame and
 * defers a wanted mip change (WT_MIP_WAIT); the next block changes the mip and defers the frame. Without the bit a Position
 * moving every block (an LFO, the knob) held the mip off for good: no coarser level under FM, no mip home after it. */
/* BE4.44 W3 (D5's bright alternate, Jeff 2026-11-17: "never go darker"): build.py BE_WT_MIP=off defines WT_MIP_OFF. The reader
 * then stays at stock's level for the note under any FM (the D5 rows' "note level" column): no peak, no mip choice, so no
 * mip-change block and no mip-home block (mipcur stays HOME: the last FM block, its line ending at index 0 at stock's own
 * level, hands back straight to stock's render). Aliasing under heavy FM is the accepted price. */
#ifndef WT_MIP_OFF
/* the finest level k >= k0 with x < thr 2^k (6 at most) */
__attribute__((noinline)) static u32 wt_mip_for(float x, float thr, u32 k) {
    while (k < WT_MIPS - 1u && x >= thr * (float)(1u << k)) k++;
    return k;
}
#endif
enum { WT_RD_PLAIN = 0, WT_RD_FRAME = 1, WT_RD_MIP = 2 };     /* wt_play's block: rd_q, rd_qx, rd_qm (the black box's wt=) */
/* pa: max |a| when it is known (buffer A: inc_sub x the sub wave's peak, wt_body), else 0: a is scanned. W2 review: a scan
 * over one block follows a slow sub's phase (at notes 24..36 its period spans blocks) and flipped the level with the sub's
 * cycle; the known peak is steady. b (B, OSC1's output, from W3) is scanned. */
struct WtBlk { const float *tab; const FmIn *fi; float *s; float rate; u32 n, pos; float pa; };
static_assert(sizeof(WtBlk) == 28, "the test harness writes it");
__attribute__((noinline)) static u32 wt_play(void *osc, const WtBlk *bk) {
    WtK *K = WTK(osc);
    AnOsc *g = state(osc);
    float rate = bk->rate;
    u32 fresh = K->flag;                                      /* (W4: a note's first block, lever (a) below) */
    if (fresh) {                                              /* stock's ladder on this block's rate (0x080A2000) */
        float x = rate;
        u32 k = 0;
        while (x >= 1.25f && k < WT_MIPS - 1u) { x *= .5f; k++; }
        K->D = 1u << k; K->len = 2048u >> k; K->off = wt_mip_off(k);
        K->idx = K->idx % (int)K->len; K->flag = 0;
    }
    u32 l = 31u - (u32)__builtin_clz(K->len | 1u), kn = 11u - l;   /* (len checked by the caller) */
    u32 pos = bk->pos, fcur = (u32)K->frame;
    if (fcur > 255u) fcur = pos;                              /* -1: take the frame, no crossfade */
    const FmIn *fi = bk->fi;
    WtRd rd;
    rd.out = bk->s; rd.n = bk->n; rd.inc = rate * (1.f / 2048.f);
    rd.ph = ((u32)K->idx << (32u - l)) + (u32)(K->frac * (float)(1u << (32u - l)));
    FmIn none;                                                /* (no FM: a zero line on buffer A, finite: + 0 a adds +0) */
    none.a = none.b = (const float *)SA(SA_FMBUF_A); none.ia = none.dia = none.ib = none.dib = 0.f;
    rd.fi = fi ? fi : &none;
    u32 kc = wt_mip(g), kt = kn;
    if (kc == WT_HOME || kc < kn) kc = kn;
#ifndef WT_MIP_OFF
    if (fi) {
        /* the peak step: |inc| + max |I| max |A| + max |J| max |B| (the lines' two ends; A's known peak, else every 4th
         * frame; B every 4th frame) */
        float nf = (float)rd.n, ma = 0.f, mb = 0.f;
        for (u32 i = 0; i < rd.n; i += 4u) {
            ma = __builtin_fmaxf(ma, __builtin_fabsf(fi->a[i]));
            mb = __builtin_fmaxf(mb, __builtin_fabsf(fi->b[i]));
        }
        if (bk->pa != 0.f) ma = bk->pa;
        float I = __builtin_fmaxf(__builtin_fabsf(fi->ia), __builtin_fabsf(fi->ia + fi->dia * nf));
        float J = __builtin_fmaxf(__builtin_fabsf(fi->ib), __builtin_fabsf(fi->ib + fi->dib * nf));
        float x = (rd.inc + I * ma + J * mb) * 2048.f;
        u32 up = wt_mip_for(x, WT_MIP_THR, kn), dn = wt_mip_for(x, WT_MIP_THR * WT_MIP_HYST, kn);
        kt = up > kc ? up : dn < kc ? dn : kc;
        /* W4 (Jeff, "Decisions before W4", lever (a)): a note's first block (stock's pending flag: its ladder has just chosen
         * the note's level, a switch with no crossfade in stock too) plays the FM level at once, no rd_qm crossfade: the
         * reader holds no mip then (an_note: HOME), so there is no earlier sound of ours to join */
        if (fresh) kc = kt;
    }
#endif
    u32 lc = 11u - kc, wf = g->wt.wflags, wait = 0, what = WT_RD_PLAIN;
    rd.l0 = rd.l1 = lc; rd.o0 = WT_MIP_SKEW(kc) - WT_MIP_SKEW(kn); rd.d1 = 0;
    rd.t0 = bk->tab + wt_mip_off(kc) + (fcur << lc);
    /* W4: a one-route line (every Wavetable carrier's) takes the loops without B's term (rd_q's / rd_qx's bit for bit) */
    int one = rd.fi->b == rd.fi->a && rd.fi->ib == 0.f && rd.fi->dib == 0.f;
    if (pos != fcur && (kt == kc || !(wf & WT_MIP_WAIT))) {   /* rd_qx: the frame, at the mip playing (a mip change waits) */
        rd.t1 = bk->tab + wt_mip_off(kc) + (pos << lc);
        (one ? wt_rdfc : wt_rdf)(&rd);
        if (kt != kc) wait = WT_MIP_WAIT;
        kt = kc;
        what = WT_RD_FRAME;
    } else if (kt != kc) {                                    /* rd_qm: the mip, the frame fixed (a frame change waits) */
        u32 lt = 11u - kt;
        rd.l1 = lt; rd.d1 = WT_MIP_SKEW(kt) - WT_MIP_SKEW(kc);
        rd.t1 = bk->tab + wt_mip_off(kt) + (fcur << lt);
        wt_rdx(&rd);
        pos = fcur;
        what = WT_RD_MIP;
    } else {
        (one ? rd.fi->dia == 0.f ? wt_rdc : wt_rdr : wt_rd)(&rd);   /* (W4: unrolled, constant or a ramp; two routes rd_q) */
    }
    K->idx = (int)(rd.ph >> (32u - l));
    K->frac = (float)(rd.ph << l) * (1.f / 4294967296.f);
    K->frame = (int)pos;
    g->wt.wflags = (u8)((wf & ~WT_MIP_WAIT) | wait);
#ifdef WT_MIP_OFF
    g->wt.mipcur = (u8)WT_HOME;                               /* (off: only the note's level, so no mip is ever held) */
#else
    g->wt.mipcur = (u8)(!fi && kt == kn ? WT_HOME : kt);
#endif
    return what;
}

/* BE4.44 W4 (plan 3.5, step 4): stock's kernel read (S_WT_KERNEL, the call stock's render body makes: kernel state, table,
 * frame, samples, n, rate) for a Wavetable OSC1 that feeds B at gate 0, with tier 2's saved runs put back around it: its
 * samples and kernel state are stock's bit for bit, and B is taken from them before Level (which stock's render applies in
 * place, so B cannot come from a call of the whole render). */
__attribute__((noinline)) static void wt_kern(void *osc, const WtBlk *bk) {
    u32 *k = (u32 *)state(osc);
    u32 a0 = k[WT_RUN0 / 4u], a1 = k[WT_RUN0 / 4u + 1u], b0 = k[WT_RUN1 / 4u], b1 = k[WT_RUN1 / 4u + 1u], c[WT_RUN2_W];
    copy5(c, k + WT_RUN2 / 4u);
    FN(S_WT_KERNEL, void (*)(void *, const float *, u32, float *, u32, float))(k, bk->tab, bk->pos, bk->s, bk->n, bk->rate);
    k[WT_RUN0 / 4u] = a0; k[WT_RUN0 / 4u + 1u] = a1; k[WT_RUN1 / 4u] = b0; k[WT_RUN1 / 4u + 1u] = b1;
    copy5(k + WT_RUN2 / 4u, c);
}
/* BE4.44 W4: B from a Wavetable OSC1, per frame (D4, decided on the W4 data: docs/plan-wt-fm.md "W4 result"): the frame's mean
 * (its DC) is taken out of B, and B's known peak about that mean is kept for a Wavetable OSC2's mip choice (W3 review: "W4
 * must set peak_b").
 * - DC: B is OSC1's block times its increment, so a frame whose mean is m moves OSC2's mean increment by J inc1 m, a detune
 *   at any amount (an Analog OSC1's shapes are DC-free; a table's frames need not be: a PWM frame's mean is up to 0.9, OSC2
 *   then runs backwards at FM 1>2 250). B = (s - m) inc (wt_feed_b), m the mean of the frame OSC1 plays at the level k it
 *   plays (kernel + 0xC8 and its len, or the reader's mip, at the block's end). W4 review (CPU: the whole level-0 frame was
 *   10.3k instructions and 8 KB of table, every block of a Position LFO at a low note), at most 128 samples read, 256 at
 *   frame 0: levels 4..6 their own frame; levels 0..3 level 4's (128 samples), its mean scaled back by stock's builder's
 *   DC gain (G = 0.9510514 a level: x G^-(4 - k); each level is the one before through its decimator); frame 0 at levels
 *   0..3 every st-th sample of k's own (st = 2^(3 - k): its coarser levels start with the builder's zero padding). Four
 *   running f32 sums (lanes j mod 4 of the samples read, then (0 + 1) + (2 + 3)), times 1 / their count. Measured against
 *   the played frame's exact mean on the synthetic families: within 1.5e-4 (band-limited saw, pulses, PWM, half-waves),
 *   2.3e-2 on a naive (aliased) sync-saw sweep (the decimator carries a neighbour frame's tail); frame 0 within 1.4e-3
 *   (1.4e-2 naive). OSC1's own FM still gives B a DC (OD17, accepted for Analog).
 * - Peak: max |x - a| over the same samples (a the mean of what was read), times G^-(4 - k) and 1.125 when not k's every
 *   sample (the samples between and the harmonics level 4 drops: a band-limited saw's played peak is 1.09 .. 1.11 x that,
 *   a pulse's 0.98 .. 1.07; a naive sync sweep's up to 1.21), rounded up to 1/4096. Steady by construction: it depends on
 *   the table, not on where in its cycle a block falls (W3: a scan of one block of B followed a slow OSC1's phase and
 *   flipped OSC2's level). A bound at levels 4..6 (and 3 at frame 0); below, an estimate (-7 % .. +15 % of the played
 *   frame's). A block whose frame or level changed played both, so its bound covers the old frame too (old peak + |old
 *   mean - new mean|).
 * - Kept in OSC1's saved runs, taken again only when the frame or level changes: wxf the mean's float bits with their low 11
 *   cleared (2^-12 of it, toward 0) and the key (frame | level << 8) in those 11, AnProps.glide (never read on a Wavetable
 *   oscillator) the peak in 1/4096, wflags' WT_PK_OK that both are set; an_note drops WT_PK_OK (a new table is read at the
 *   next note at the latest). Returns the peak (B's bound / inc1), *mean the m to take out. */
/* wt_frame_dc's scan: every ST-th sample of [f, e), eight a turn (e - f a multiple of 8 ST: 256 samples strided, or a
 * level-4..6 frame of 128..32), into the four lanes s[0..3] (sample j to lane j mod 4, in order) and s[4] / hi their min /
 * max. Inlined twice: ST = 1 (the immediate offsets: 4.4 instructions a sample, the steady case) and frame 0's stride */
static inline __attribute__((always_inline)) void dc_scan(const float *f, const float *e, u32 ST, float *s, float &hi) {
    float s0 = s[0], s1 = s[1], s2 = s[2], s3 = s[3], lo = s[4], h = hi;
    for (const float *q = f; q < e; q += 8u * ST) {
        float x0 = q[0], x1 = q[ST], x2 = q[2u * ST], x3 = q[3u * ST], x4 = q[4u * ST], x5 = q[5u * ST], x6 = q[6u * ST],
              x7 = q[7u * ST];
        s0 += x0; s1 += x1; s2 += x2; s3 += x3;
        s0 += x4; s1 += x5; s2 += x6; s3 += x7;
        lo = __builtin_fminf(lo, __builtin_fminf(__builtin_fminf(__builtin_fminf(x0, x1), __builtin_fminf(x2, x3)),
                                                 __builtin_fminf(__builtin_fminf(x4, x5), __builtin_fminf(x6, x7))));
        h = __builtin_fmaxf(h, __builtin_fmaxf(__builtin_fmaxf(__builtin_fmaxf(x0, x1), __builtin_fmaxf(x2, x3)),
                                               __builtin_fmaxf(__builtin_fmaxf(x4, x5), __builtin_fmaxf(x6, x7))));
    }
    s[0] = s0; s[1] = s1; s[2] = s2; s[3] = s3; s[4] = lo; hi = h;
}
__attribute__((noinline)) static float wt_frame_dc(void *osc, const float *tab, u32 frame, u32 k, float *mean) {
    AnOsc *g = state(osc);
    AnProps *p = props(osc);
    u32 w = g->wxf, key = k << 8 | frame, ok = g->wt.wflags & WT_PK_OK, mb = w & ~0x7FFu;
    float mo, po = (float)p->glide * (1.f / 4096.f);
    __builtin_memcpy(&mo, &mb, 4);
    if (ok && (w & 0x7FFu) == key) { *mean = mo; return po; }
    /* the level read (W4 review): k's own at 4..6; level 4 for a level-0..3 frame, its DC and peak scaled back by stock's
     * builder's gain (G = 0.9510514 a level: G^-(4 - k)); frame 0 every st-th sample of k's own (its coarser levels start
     * with the builder's zero padding) */
    u32 c = k < 4u && frame ? 4u : k, st = k < 3u && !frame ? 1u << (3u - k) : 1u;
    const float *f = tab + wt_mip_off(c) + (frame << (11u - c)), *e = f + (2048u >> c);
    float sm[5] = {0.f, 0.f, 0.f, 0.f, f[0]}, hi = f[0];       /* (the four lanes, lo) */
    if (st == 1u) dc_scan(f, e, 1u, sm, hi);
    else dc_scan(f, e, st, sm, hi);
    float lo = sm[4], mr = ((sm[0] + sm[1]) + (sm[2] + sm[3])) * (1.f / (float)((2048u >> c) / st));
    float sc = k == 0u ? 1.2223172187805176f : k == 1u ? 1.1624865531921387f : k == 2u ? 1.1055845022201538f : 1.051467776298523f;
    float m = c == k ? mr : mr * sc;
    __builtin_memcpy(&mb, &m, 4);
    mb &= ~0x7FFu;
    g->wxf = mb | key;
    __builtin_memcpy(&m, &mb, 4);
    float ab = c == k ? m : mr, pd = __builtin_fmaxf(hi - ab, ab - lo);
    if (c != k) pd *= sc;
    if (c != k || st > 1u) pd *= 1.125f;                      /* (not k's every sample: a margin) */
    u32 q = (u32)(pd * 4096.f) + 1u;
    if (q > 0xFFFFu) q = 0xFFFFu;
    p->glide = (u16)q;
    g->wt.wflags |= WT_PK_OK;
    float pk = (float)q * (1.f / 4096.f);
    if (ok) pk = __builtin_fmaxf(pk, po + __builtin_fabsf(mo - m));
    *mean = m;
    return pk;
}

/* Tier 3 (plan 3.3, 3.5's body): stock's render body in stock's order, our reader for its kernel: the table (no WAV: nothing,
 * as stock), the rate (rate_of, stock's bit for bit), the frame, Level and its smoother, the silent rule (D9 (b): a silent
 * oscillator freezes, as stock's, unless it feeds B), then the FM line (fm_setup: Sub FM from A on OSC1; OSC2's FM 1>2 from
 * B, which an Analog OSC1 writes since W3: feeds), the reader, SMOOTH_APPLY and MIX_INTO. 0: not handled (no run state, no
 * voice, a kernel state out of range, or nothing to play: the caller plays tier 2).
 * BE4.44 W3: D3 (Jeff, 2026-11-17): while an Analog OSC2 is synced to this Wavetable OSC1 (mixed sync: the slave follows a
 * copy of WT1's phase at its plain rate), OSC1's Sub FM plays as 0, its value kept: the line's target is 0 and msub is
 * dropped at once (no ramp out: one FM block would leave WT1's phase off the copy until the next note). With no mip held
 * the block is then stock's render (tier 2), bit for bit: mixed sync plays as BE4.43. The black box (SaFmStats wt= / wt_mip,
 * SaStats renders and cycles): every block the reader plays is counted, as an Analog render is in an_osc (a block with no
 * WAV or frozen at level 0 plays nothing, as stock's, and is not).
 * BE4.44 W4 (plan 3.5): a Wavetable OSC1 with the feed-B bit writes buffer B for OSC2's FM 1>2 (Analog or Wavetable, OSC2
 * having FM 1>2 or its ramp down; the voice an_enter named; a block the buffers hold): B = OSC1's block before Level times
 * its increment less the frame's DC (wt_feed_b, wt_frame_dc: D4), from our reader when OSC1 has a line or a mip held, else
 * from stock's own kernel (wt_kern: OSC1 then plays stock's samples bit for bit), with its known peak (peak_b) for a
 * Wavetable OSC2. D9 (b): at Level 0 (smoother at rest) it keeps running for B, unheard (stock's would freeze; its phase then
 * runs on). Under D3 (mixed sync) a feeding OSC1 plays stock's kernel (no line), so the slave's copy stays exact; an_osc
 * re-seeds it from WT1 every block all the same (watch). Once OSC2's FM 1>2 and its ramp are over, the bit is cleared here
 * (wt_feed kept it through the ramp) and OSC1 untags if nothing else holds it (wt_settle). */
__attribute__((noinline)) static int wt_body(void *osc, void *scratch, void *out, const float *env) {
    u32 which = 2;
    u8 *v = voice_of(osc, &which);
    u32 len = WTK(osc)->len;
    if (!area_ok() || !v || len < 32u || len > 2048u || (len & (len - 1u))) return 0;
    Run *r = RUN;
    u32 c0 = CYCCNT;
    WtBlk bk;
    void *obj = (void *)W(osc, 0x18);
    bk.tab = 0;
    if (!FN(W(W(obj, 0), 0x20), int (*)(void *, u32, u32, const float **))(obj, W(osc, 0x1C), 0, &bk.tab)) return 1;
    bk.n = FN(S_BUF_FRAMES, u32 (*)(void *))(out);
    param_fn param = FN(S_PARAM_VALUE, param_fn);
    bk.rate = rate_of(osc, pitch_oct(osc));
    int position = (int)(param((u8 *)osc + OSC_POSITION_PARAM) * 255.f);
    bk.pos = (u32)(position < 0 ? 0 : position > 255 ? 255 : position);
    float level = FN(S_LEVEL_CURVE, float (*)(float))(param((u8 *)osc + OSC_LEVEL_PARAM));
    FN(S_SMOOTH_SET, void (*)(void *, float))((u8 *)osc + OSC_SMOOTH, level);
    F(osc, OSC_RATE) = bk.rate;
    W(osc, OSC_POSITION) = bk.pos;
    AnOsc *g = state(osc);
    void *o2 = v + S_VOICE_WT2;
    float *bo = 0;                                            /* W4: B to feed */
    u32 rb = which == 0 && r->voice == (u32)v ? r->xm & X2_FM12 : 0u;   /* BE4.45 X2: OSC2's FM 1>2 routed (x2_enter) */
    if ((g->wt.wflags & WT_FEED_B) | rb) {                    /* (set on OSC1 only, wt_feed) */
        if (!(is_analog(o2) || wt_tagged(o2)) || !(props(o2)->fm12 | state(o2)->m12 | rb)) {
            g->wt.wflags &= (u8)~WT_FEED_B;                   /* OSC2's FM 1>2 and its ramp are over */
            wt_settle(osc);
        } else if (bk.n <= AN_FM_FRAMES && r->voice == (u32)v) {
            bo = (float *)SA(SA_FMBUF_B);
        }
    }
    int silent = level == 0.f && !W(osc, OSC_MOVING);
    if ((silent && !bo) || bk.n > 1024u || bk.n > W(scratch, S_BUF_CAPACITY)) {
        g->msub = g->m12 = 0;                                 /* frozen (stock's level 0); heard again, FM ramps in from 0 */
        return 1;
    }
    FmIn fi;
    const AnProps *p = props(osc);
    AnProps d3;
    if (which == 0) {                                         /* D3: an Analog OSC2 synced to this OSC1 */
        if (is_analog(o2) && props(o2)->sync == 1u) {
            d3 = *p; d3.subfm = 0; p = &d3; g->msub = 0;
            r->xm &= ~X2_SUB1;                                /* (BE4.45 X2: a routed OSC1 Sub FM too) */
            /* W3 review: with no mip held and nothing to feed, stock's render: the index-0 reader's Q32 step would drift WT1's
             * phase off the slave's copy (W4: feeding, stock's kernel below, the same samples). A held mip still gets its one
             * mip-home block */
            if (wt_mip(g) == WT_HOME && !bo) return 0;
        }
    }
    bk.fi = fm_setup(r, v, g, p, which == 1, bk.n, &fi, env) ? &fi : 0;
    /* W3 review: a block longer than the FM buffers (fm_setup: no line, fmx=) with a mip held: the mip goes home at once
     * (stock's level, no crossfade) rather than the reader's zero line reading past buffer A */
    if (!bk.fi && bk.n > AN_FM_FRAMES) { g->wt.mipcur = (u8)WT_HOME; g->wt.wflags &= (u8)~WT_MIP_WAIT; return 0; }
    /* W2 review: no line this block and no mip held (an amount that plays nothing: OSC2's FM 1>2 with B not written this
     * voice-block, fmx=; a WT OSC2's hidden Sub FM, D2; Sub FM under D3) and not feeding B: stock's render (tier 2), bit for
     * bit, not the reader at index 0. What this body set above (Level's smoother target, rate, frame) stock's body sets again
     * from the same inputs. W4: feeding B, stock's kernel instead (below) */
    int kern = !bk.fi && wt_mip(g) == WT_HOME;
    if (kern && !bo) return 0;
    bk.pa = 0.f;
#ifndef WT_MIP_OFF
    /* A's known peak (wt_play): inc_sub x the sub wave's (1; the Square's 1 + |1 - 2 pw|, its DC-free form, from the width
     * its core plays) */
    if (bk.fi && fi.a == (const float *)SA(SA_FMBUF_A)) {
        const u8 *core = v + S_VOICE_SUB + SUB_CORE;
        float pk = 1.f;
        if (core[0] == 3u) pk += __builtin_fabsf(1.f - (float)W(core, 0x18) * 4.6566128730773926e-10f);
        __builtin_memcpy(&bk.pa, &r->inc_sub, 4);
        bk.pa *= pk;
    } else if (bk.fi) {
        /* W3 review: B on its own route (a Wavetable OSC2's FM 1>2: fm_setup gives a = B) has its known peak too, OSC1's
         * increment x its peak (an_osc for an Analog OSC1, its Shape's; W4: wt_frame_dc for a Wavetable one): at low notes
         * OSC1's period spans blocks, and a scan of B flipped the level with OSC1's phase (as A's did at W2) */
        __builtin_memcpy(&bk.pa, &r->peak_b, 4);
    }
#endif
    bk.s = FN(S_SCRATCH_PTR, float *(*)(void *))(scratch);
    FN(S_SCRATCH_SIZE, void (*)(void *, u32))(scratch, bk.n);
    if (kern) {
        wt_kern(osc, &bk);                                    /* (W4: feeding B at gate 0: stock's kernel, bit for bit) */
    } else {
        u32 what = wt_play(osc, &bk);
        volatile SaFmStats *fs = FMSTATS;
        fs->wt++;
        if (what == WT_RD_MIP) fs->wt_mip++;
    }
    if (bo) {                                                 /* W4: B, before Level (3.5 step 5), its DC out, its peak */
        float inc = bk.rate * (1.f / 2048.f), m = 0.f, pb = 0.f;
        WtK *K = WTK(osc);
        u32 mp = wt_mip(g), k = mp != WT_HOME ? mp : 11u - (31u - (u32)__builtin_clz(K->len | 1u)), f = (u32)K->frame;
        if (f < 256u && k < WT_MIPS) pb = inc * wt_frame_dc(osc, bk.tab, f, k, &m);
        wt_feed_b(bk.s, bo, bk.n, inc, m);
        r->fmtag |= AN_FMTAG_B;
#ifdef WT_MIP_OFF
        pb = 0.f;                                             /* (off: no mip choice reads it) */
#endif
        __builtin_memcpy(&r->peak_b, &pb, 4);
    }
    if (!silent) {
        FN(S_SMOOTH_APPLY, void (*)(void *, float *, u32, u32))((u8 *)osc + OSC_SMOOTH, bk.s, 0, bk.n);
        FN(S_MIX_INTO, void (*)(void *, void *))(out, scratch);
    }
    r->oscs++;                                                /* (the black box: a render of ours, its cycles) */
    r->cyc += CYCCNT - c0;
    return 1;
}

/* BE4.45 X2: the FM gate's routed part for a Wavetable oscillator, this voice-block (x2_enter): its own keys (OSC1 also
 * OSC2's FM 1>2: it feeds B) while its voice is the one rendering */
__attribute__((noinline)) static u32 x2_gate(Run *r, void *osc) {
    u32 which = 2;
    u8 *v = voice_of(osc, &which);
    return v && r->voice == (u32)v ? r->xm & (which ? X2_FM12 | X2_SUB2 : X2_SUB1 | X2_FM12) : 0u;
}
__attribute__((noinline)) static int wt_fm_osc(void *osc, void *scratch, void *out) {
    AnOsc *g = state(osc);
    u32 t = wt_tag(osc);
    if (g->magic != t || W(g, 4) != ~t) return 0;
    AnProps *p = props(osc);
    float env[2];                                             /* the FM envelope keeps the note's time, every block */
    if (p->envf) fm_env_step(g, p, env);
    else g->fmk = (u16)(AN_FE_DEC << 13);
    /* the gate (plan 3.3): an amount, ramp memory, or a mip held (the mip-home block) */
    u32 x;
    __builtin_memcpy(&x, &g->msub, 4);
    Run *r = RUN;
    if (__builtin_expect(r->xm != 0, 0)) x |= x2_gate(r, osc);   /* (BE4.45 X2: or routed) */
    /* (W4: or feeding B, wt_body) */
    if ((x | p->subfm | p->fm12 | (g->wt.wflags & WT_FEED_B) | (wt_mip(g) != WT_HOME)) && wt_body(osc, scratch, out, env))
        return 1;
    u32 *k = (u32 *)g;                                       /* (not volatile: the call takes osc, so nothing is cached across it) */
    u32 a0 = k[WT_RUN0 / 4u], a1 = k[WT_RUN0 / 4u + 1u], b0 = k[WT_RUN1 / 4u], b1 = k[WT_RUN1 / 4u + 1u], c[WT_RUN2_W];
    static_assert(WT_RUN0_W == 2 && WT_RUN1_W == 2, "two words each");
    copy5(c, k + WT_RUN2 / 4u);
    FN(S_WT_OSC_RENDER, void (*)(void *, void *, void *))(osc, scratch, out);
    k[WT_RUN0 / 4u] = a0; k[WT_RUN0 / 4u + 1u] = a1; k[WT_RUN1 / 4u] = b0; k[WT_RUN1 / 4u + 1u] = b1;
    copy5(k + WT_RUN2 / 4u, c);
    return 1;
}

/* A2, the oscillator render (r0 osc, r1 scratch buffer, r2 output buffer): 1 = rendered (or silent), 0 = stock's render
 * (a Wavetable oscillator: its state is stock's, untouched). */
extern "C" __attribute__((used)) int an_osc(void *osc, void *scratch, void *out) {
    AnOsc *self = state(osc);
    if (self->magic != AN_MAGIC)                              /* a Wavetable oscillator (BE4.44: tagged, wt_fm_osc) */
        return __builtin_expect(self->magic >> 16 == WT_TAG_HI >> 16, 0) ? wt_fm_osc(osc, scratch, out) : 0;
    if (props(osc)->type != 1u) { forget(osc); return 0; }    /* (an_prop ends Analog at once; this is the guard) */
    if (!area_ok()) return 1;                                 /* not the header's word for it: silent, state kept */
    u32 which = 2;
    u8 *v = voice_of(osc, &which);
    if (!v) return 1;
    Run *r = RUN;
    u32 c0 = CYCCNT;
    void *o1 = v + S_VOICE_WT1, *o2 = v + S_VOICE_WT2;
    int a1 = is_analog(o1), a2 = is_analog(o2);
    u32 n = FN(S_BUF_FRAMES, u32 (*)(void *))(out);
    param_fn param = FN(S_PARAM_VALUE, param_fn);
    float oct = pitch_oct(osc);
    AnOsc *g = state(o1);                                     /* the voice's glide: WT1's (only while it is Analog) */
    if (a1) oct += g->glide;
    float rate = rate_of(osc, oct);
    int position = (int)(param((u8 *)osc + OSC_POSITION_PARAM) * 255.f);
    position = position < 0 ? 0 : position > 255 ? 255 : position;
    float level = FN(S_LEVEL_CURVE, float (*)(float))(param((u8 *)osc + OSC_LEVEL_PARAM));
    FN(S_SMOOTH_SET, void (*)(void *, float))((u8 *)osc + OSC_SMOOTH, level);
    F(osc, OSC_RATE) = rate;
    W(osc, OSC_POSITION) = (u32)position;
    int silent = level == 0.f && !W(osc, OSC_MOVING);
    /* hard sync, WT1 the master: both Analog (WT1's kernel writes its wraps; up to AN_SYNC_FRAMES), or mixed (WT1 Wavetable:
     * its phase copy in WT2's state moves here, whatever n, also while WT2 is silent) */
    int sync = a1 && a2 && props(o2)->sync == 1u;
    if (sync && n > AN_SYNC_FRAMES) { sync = 0; STATS->sync_skipped++; }
    int msync = which == 1 && !a1 && props(osc)->sync == 1u;
    float minc = 0.f;
    if (msync) {
        minc = rate_of(o1, wt1_oct(o1)) * (1.f / 2048.f);
        if (!self->mlive) seed(self, o1, minc, n);
        watch(self, o1, minc, n, wt_tagged(o1) && (g->wt.wflags & WT_FEED_B));
    } else if (which == 1) {
        self->mlive = 0; self->mrestart = 0;                  /* the next engage seeds; no stale restart (plan fix 2) */
    }
    if (n > STATS->n_max) STATS->n_max = n;
    u32 glide = props(o1)->glide;
    if (which == 0 && g->glide != 0.f && n <= 1024u) {        /* glide decays once per block, in WT1 */
        g->glide *= glide ? glide_coef(r->voice == (u32)v ? r->root : 0, glide, n, F(osc, OSC_RATE_DIV)) : 0.f;
        if (g->glide < .0005f && g->glide > -.0005f) g->glide = 0.f;
    }
    r->oscs++;
    AnOsc *slave = state(o2);
    int master = which == 0 && sync;
    int role = master ? AN_MASTER : which == 1 && (sync || msync) ? AN_SLAVE : AN_FREE;
    /* P3 (plan 4.8): the FM gate, one word: this oscillator's Sub FM, its ramp memory (msub, m12: one load; OSC1's m12 is
     * 0) and its FM 1>2 (OSC2's, from an Analog OSC1); OSC1 also OSC2's FM 1>2 and its ramp (it feeds B). All 0 (FM off):
     * today's path, and msub / m12 are 0 already. BE4.43: OSC2's amount is FM 1>2 next to an Analog OSC1, else Sub FM (BE4.44 W4, D2: FM 1>2 next to either). P3 Q6 (4.1): OSC1 feeds buffer B while an Analog OSC2 has FM 1>2, or its
     * ramp down still to run, for the voice an_enter named, in a block the buffer holds; so (E3 (a), 4.4) a silent OSC1
     * renders then too, unheard. */
    u32 x;
    AnProps *pp = props(osc);
    __builtin_memcpy(&x, &self->msub, 4);
    /* (BE4.44 W3: a Wavetable OSC2 with the tag's high half may have FM 1>2 too: feeds checks the whole pair; an untagged one's
     * bytes are stock's, so at worst a stray feeds call that finds nothing) */
    if (which == 0) { x |= pp->subfm; if (a2 || slave->magic >> 16 == WT_TAG_HI >> 16) x |= props(o2)->fm12 | slave->m12; }
    else x |= pp->fm12;                                       /* OSC2's one amount: FM 1>2 (BE4.44 W4, D2: next to either OSC1) */
    /* BE4.45 X2: or routed, this voice-block (x2_enter): its own keys, OSC1 also OSC2's FM 1>2 (it feeds B) */
    if (__builtin_expect(r->xm != 0, 0) && r->voice == (u32)v) x |= r->xm & (which ? X2_FM12 | X2_SUB2 : X2_SUB1 | X2_FM12);
    float env[2];                                             /* (feeds writes it while envf; in memory: no float live here) */
    /* (feeding B; BE4.43: feeds also steps the FM envelope while it is set, AnProps.envf, so it keeps time without an
     * amount too; FM itself is x's alone, below) */
    /* BE4.43 review: an envelope that is unset (Atk 0 / Dec Inf) is held at 1 in every block of the note: stage DEC at j 0,
     * e 1, what fm_env_step itself leaves for Atk 0 / Inf. So an envelope set mid-note (an Atk turned up from 0, a Dec
     * turned down from Inf, or one set again after being unset) starts from 1 at that block whatever came before: an Atk
     * takes effect at the next note, a Dec decays from there. A note start (an_note: AN_FE_START) whose values arrive
     * before the note's first block still attacks. One halfword store a block on the FM-off path (fme is not written:
     * fm_env_step reads DEC at j 0 as e 1, which is what it always holds there). */
    if (!pp->envf) self->fmk = (u16)(AN_FE_DEC << 13);
    float *bo = __builtin_expect((x | pp->envf) != 0, 0) ? feeds(r, v, which, a2, o2, n, self, pp, env) : 0;
    /* S6c review S3: SCRATCH_SIZE sets the size only when the buffer holds n, and never grows it, so a larger block
     * than the scratch buffer is rendered as silence rather than written past it (stock's are 2 x 128 frames) */
    if ((silent && !master && !bo) || n > 1024u || n > W(scratch, S_BUF_CAPACITY)) {
        if (msync) an_master(self, minc, 0, n);               /* the master's phase moves on */
        self->mshape = (u16)AN_NO_SHAPE;                      /* heard again: from its Shape then, no ramp */
        self->msub = self->m12 = 0;                           /* (P3: its FM amounts ramp in from 0: OD16) */
        r->cyc += CYCCNT - c0;
        return 1;
    }
    float inc = rate * (1.f / 2048.f);                        /* a 2048-sample cycle at the native rate */
    if (role != AN_FREE) STATS->synced++;                     /* the black box's synced= (B1: sync in chunks, below) */
    /* P3 Q4 / Q5 / Q6 (plan 4.1 .. 4.5, 4.8): an FM amount, or a ramp down still to run: fm_setup (out of line) */
    FmIn fi;
    int fm = __builtin_expect(x != 0, 0) ? fm_setup(r, v, self, pp, which == 1, n, &fi, env) : 0;
#if AN_E3
    if (silent && !bo) {                                      /* a silent master: only the wraps for WT2 (feeding B: E3 (a)) */
        self->mshape = (u16)AN_NO_SHAPE;
        if (fm) {
            /* E3 (b) (plan 4.4): an_track knows no FM, so a silent master with Sub FM (or its ramp down) renders, unheard,
             * into the scratch block for its wraps, at its stored Shape (the wraps do not depend on it; delayed stays
             * consistent for when it is heard again) */
            float *s = FN(S_SCRATCH_PTR, float *(*)(void *))(scratch);
            FN(S_SCRATCH_SIZE, void (*)(void *, u32))(scratch, n);
            float k = an_shape((float)props(osc)->shape);
            for (u32 off = 0; off < n; off += AN_EVENTS) {
                fi.off = off;
                an_render_fm(self, inc, k, s + off, n - off < AN_EVENTS ? n - off : AN_EVENTS, off ? g->events : slave->events,
                             AN_MASTER, &fi);
            }
        } else {
            for (u32 off = 0; off < n; off += AN_EVENTS)
                an_track(self, inc, off ? g->events : slave->events, n - off < AN_EVENTS ? n - off : AN_EVENTS);
        }
        r->cyc += CYCCNT - c0;
        return 1;
    }
#endif
    /* J4 (Track M): the modulation routed to Position moves Shape, Position's full range (1.0, frames 0..255) onto Shape's
     * (0..127), held to 1/AN_SHAPE_Q of a step; none routed: Shape as stored, bit for bit */
    float shape = (float)props(osc)->shape;
    float pm = param_mod((u8 *)osc + OSC_POSITION_PARAM);
    if (pm != 0.f) {
        shape += pm * (float)AN_SHAPE_MAX;
        shape = !(shape > 0.f) ? 0.f : shape > (float)AN_SHAPE_MAX ? (float)AN_SHAPE_MAX : shape;
        shape = (float)(u32)(shape * (float)AN_SHAPE_Q + .5f) * (1.f / (float)AN_SHAPE_Q);
        STATS->shape_mods++;                                  /* the black box's shape_mods= */
    }
    /* Review M7 (rev_m7_1 m7.py: a step once per block, 375 Hz, a bare pulse edge at the block start): a Shape that changed
     * since the last block (modulation, or the knob) ramps there over this block, a step every AN_RAMP frames (P3 Q3:
     * AN_RAMP_LOW where either end is below the saw), each step's jump corrected (an_reshape); the last part plays the new
     * Shape exactly. Unchanged: one shape, as before. */
    u32 sq = (u32)(shape * (float)AN_SHAPE_Q), sq0 = self->mshape;
    self->mshape = (u16)sq;
    float k1 = an_shape(shape);
    int ramp = sq0 != AN_NO_SHAPE && sq0 != sq;
    float k0 = ramp ? an_shape((float)sq0 * (1.f / (float)AN_SHAPE_Q)) : k1;
    u32 step = ramp ? (k0 < 0.f || k1 < 0.f ? AN_RAMP_LOW : AN_RAMP) : role == AN_FREE ? n : AN_EVENTS;   /* (P3 Q3: LOW) */
    u32 parts = step ? (n + step - 1u) / step : 0u;
    float *s = FN(S_SCRATCH_PTR, float *(*)(void *))(scratch);
    FN(S_SCRATCH_SIZE, void (*)(void *, u32))(scratch, n);
    /* Q6's buffer B (BD1): each part of OSC1's, once rendered (its samples are final: an_reshape only moves `delayed`), goes
     * to B before Level, times OSC1's increment (an_feed, at B + the part's offset); a silent OSC1 (E3 (a)) feeds it too.
     * BE4.42: Bit Depth's crush (part_post, an_crush, an_dc) is gone, so B is OSC1's own s. The parts: one loop,
     * instantiated twice (P3 Q6, M1): with FM or B to feed (X), or today's path alone */
    auto parts_loop = [&](auto X) __attribute__((always_inline)) {
        float kp = k0;
        for (u32 j = 0, off = 0; j < parts; j++, off += step) {
            u32 m = n - off < step ? n - off : step, co = off % AN_EVENTS;
            u8 *ev = slave->events;                           /* (unused by AN_FREE) */
            if (role != AN_FREE) {
                /* sync chunks of AN_EVENTS frames, each with its own events: both Analog, chunk 0's wraps are in WT2's
                 * events, chunk 1's in WT1's own (unused otherwise: WT1 is never a slave); mixed, WT2's, made at the chunk's
                 * start */
                ev = (msync ? self->events : off >= AN_EVENTS ? g->events : slave->events) + co;
                if (msync && !co) an_master(self, minc, self->events, n - off < AN_EVENTS ? n - off : AN_EVENTS);
            }
            float k = !ramp || j + 1u == parts ? k1 : k0 + (k1 - k0) * ((float)(j + 1u) / (float)parts);
            if (k != kp) an_reshape(self, kp, k);
            kp = k;
            if (X.value && fm) { fi.off = off; an_render_fm(self, inc, k, s + off, m, ev, role, &fi); }   /* (Q5: the parts) */
            else an_render(self, inc, k, s + off, m, ev, role);
            if (X.value && bo) an_feed(s + off, bo + off, m, inc);   /* (after FM too) */
        }
    };
    if (fm || bo) parts_loop(Tf<1>());
    else parts_loop(Tf<0>());
    if (bo) {
        r->fmtag |= AN_FMTAG_B;
        float pb = inc * an_peak(k0 > k1 ? k0 : k1);          /* B's known peak (wt_body: a Wavetable OSC2's pa) */
        __builtin_memcpy(&r->peak_b, &pb, 4);
    }
    if (!silent) {
        FN(S_SMOOTH_APPLY, void (*)(void *, float *, u32, u32))((u8 *)osc + OSC_SMOOTH, s, 0, n);
        FN(S_MIX_INTO, void (*)(void *, void *))(out, scratch);
    }
    r->cyc += CYCCNT - c0;
    return 1;
}

/* memset / memcpy (the compiler may emit calls to them): dsp_lib.cpp, shared with the drums (S6c). */
