/* SPDX-License-Identifier: GPL-3.0-or-later */
/* Per-step retrigger (ratchets), M7 scheduler. R2 prototype.
 *
 * Stock posts each accepted note once, through note_route (0x0805F8E0), with a
 * sample offset into the current audio block. Its event queues are per block,
 * so we cannot post future-dated events; instead we keep pending bursts and
 * post each extra hit from the block that contains it:
 *   retrig_accept  after stock's note_route at 0x08060B9A: queue a burst of N
 *                  hits at tick + k * division (playback ticks, 960 per quarter);
 *                  any new note on the same track + pad cancels a pending burst
 *   retrig_emit    at the entry of the timed-note processor (0x08060820), once
 *                  per track per block: post the hits that fall in this window
 *                  through note_route, using stock's tick -> sample conversion
 *                  (0x080A2200), so tempo is followed.
 * Hits more than LATE_SAMPLES behind (transport stopped, clip changed) are
 * dropped. Velocity of hit k (1..N) = vel * (1 + ramp% * k / N), 1..127.
 *
 * Hits go to the internal sound through note_route with MIDI out masked; on a
 * MIDI-out track each hit also goes straight to the MIDI queue (R4), not
 * through the poly cap's same-note rule (that would owe a native Note Off per
 * hit, which never comes: the last note would hang):
 *   - original note still sounding (voice list): Note Off + Note On, so the
 *     voice re-articulates and stock's own Note Off still ends it;
 *   - original already released (short gate): Note On, closed by our own
 *     Note Off half a division later.
 * An own note still open when the burst ends early (late, cut off by a new
 * note on the pad) is closed at once: nothing hangs.
 */
#include "diag_shared.h"

#define FN(a, t) ((t)((a) | 1u))
#define NOTE_ROUTE S_NOTE_ROUTE
#define TICK_TO_OFFSET S_TICK_TO_OFFSET   /* (clock, &tick64) -> sample offset from clock[0] */
#define MIDI_OUT_FLAG 0x86D1u        /* track byte checked by note_route */
#define LATE_SAMPLES 2400            /* 50 ms at 48 kHz */
#define BURSTS 16u

typedef struct {
    u32 track, router;
    u32 tick_lo, tick_hi;            /* the stock hit (k = 0) */
    u16 note, pad, vel, div;         /* div in playback ticks */
    u8 n, k, used, open;             /* open: our own MIDI Note On awaits its Note Off */
    int ramp;                        /* percent, -100..100 */
} Burst; /* 32 bytes */

_Static_assert(BURSTS * sizeof(Burst) <= RETRIG_BYTES, "burst table larger than its slot");
void *m1_retrig_table(void); /* m7_polyat.c: validated for this boot, zeroed with the region */
static volatile Burst *bursts(void) { return (volatile Burst *)m1_retrig_table(); }
void curve_start(u32 track, u32 note, u32 word, u32 tick_lo, u32 tick_hi, u32 bus, u32 pad, u32 len);   /* m7_polyat.c (M2-2) */
void curve_emit(u32 track, u32 clock, int start, int len);

typedef void (*route_fn)(u32 track, u32 note, u32 vel, u32 timing, u32 pad, u32 router);
int m1_note_sounding(u32 track, u32 note);   /* m7_polyat.c: the poly cap's voice list */

#define MSG_SEND S_MSG_SEND
/* A MIDI note event as note_route builds it: {type, timing, port, ch, note, vel}. */
static void midi_note(u32 router, u32 type, u32 track, u32 note, u32 vel, u32 timing) {
    u32 ev[6] = {type, timing, *(volatile u8 *)(track + 0x31u), *(volatile u8 *)(track + 0x32u), note & 0x7Fu, vel};
    FN(MSG_SEND, void (*)(u32, const u32 *))(router + 0x7C8u, ev);
}
/* The MIDI note of a hit. BE4.22 (note0): what the step's own Note On sent (m7_note0.c remembers it per slot and pad):
 * stock's drum note where the pad had an internal sound, else 0 (BE4.21: 0 after a 44). */
#if (defined(BE_OMIT_NOTE0) || defined(BE_NO_NOTE0)) && defined(BE_MSENT_DRUM_MAP)
/* P2 (1.7.1, note0 left out): stock's note_route sends a stored note 0 on MIDI as the pad's drum note (pad <= 7: +0x2C,
 * <= 15: +0x1C, else 0x34; build.py m7_engine_witness reads that map from stock's code). Without this the hits of a
 * note-0 drum step went out as MIDI note 0 while the step itself went out as the drum note. */
static u32 drum_note(u32 pad) { return pad <= 7u ? pad + 0x2Cu : pad <= 15u ? pad + 0x1Cu : 0x34u; }
#define MSENT(x) ((x)->note ? (u32)(x)->note : drum_note((x)->pad))
#elif defined(BE_OMIT_NOTE0) || defined(BE_NO_NOTE0)
#define MSENT(x) ((x)->note)
#else
u32 m1_note0_sent(u32 track, u32 pad, u32 router);
#define MSENT(x) ((x)->note ? (u32)(x)->note : m1_note0_sent((x)->track, (x)->pad, (x)->router))
#endif
static void close_open(volatile Burst *x, u32 timing) {
    if (!x->open) return;
    midi_note(x->router, 0x5C, x->track, MSENT(x), 0x64, timing);
    x->open = 0;
}
typedef int (*offset_fn)(u32 clock, const u32 *tick64);

static const u16 DIV_TICKS[11] = {480, 320, 720, 240, 160, 360, 120, 80, 180, 60, 40};
/* 1/8, 1/8T, 1/8., 1/16, 1/16T, 1/16., 1/32, 1/32T, 1/32., 1/64, 1/64T */

static u32 ramp_vel(u32 vel, int ramp, u32 k, u32 n) {
    int v = (int)vel + (int)vel * ramp * (int)k / (100 * (int)n);
    return v < 1 ? 1u : v > 127 ? 127u : (u32)v;
}

/* Settings from the note's per-step word (diag_shared.h, written by m4_step.c). */
static int settings(u32 pad, const u32 *rec_word, u32 *n, u32 *div, int *ramp) {
    (void)pad;
    u32 w = *rec_word;
    *n = step_hits(w);
    *div = DIV_TICKS[step_div(w)];
    *ramp = step_ramp(w);
    return *n != 0;
}

/* csp = the caller's stack: [0] pad, [1] router, +0x20 tick64, +0x3C note word.
 * note and pad are what went to note_route (after Note Mod), so the burst and the
 * curve follow a shifted note. */
__attribute__((used, retain)) void retrig_accept(u32 track, u32 note, const u32 *csp, u32 clock, u32 vel, u32 pad_sent) {
    curve_start(track, note, csp[0x3C / 4], csp[0x20 / 4], csp[0x24 / 4], csp[1], pad_sent & 0xFFFFu,
                csp[0x30 / 4]);   /* bus = router; the note record (sp+0x28): length at +8 */
    volatile Burst *b = bursts();
    if (!b) return;
    (void)clock;
    u32 pad = pad_sent & 0xFFFFu, n, div;
    int ramp;
    volatile Burst *free_b = 0;
    for (u32 i = 0; i < BURSTS; i++) {
        if (b[i].used && b[i].track == track && b[i].pad == pad) { close_open(&b[i], 0); b[i].used = 0; }   /* cut off */
        if (!b[i].used && !free_b) free_b = &b[i];
    }
    if (!settings(pad, &csp[0x3C / 4], &n, &div, &ramp) || !free_b) return;
    free_b->track = track; free_b->router = csp[1];
    free_b->tick_lo = csp[0x20 / 4]; free_b->tick_hi = csp[0x24 / 4];
    free_b->note = (u16)note; free_b->pad = (u16)pad; free_b->vel = (u16)vel; free_b->div = (u16)div;
    free_b->n = (u8)n; free_b->k = 1; free_b->ramp = ramp; free_b->open = 0;
    free_b->used = 1;
}

/* Called at the timed-note processor's entry: (track, clock, start, len, router). */
void mod_block(u32 track, const u32 *clock, int start, u32 router);   /* m7_mod.c (F1) */
void nm_block(u32 track);                                             /* m7_mod.c (F5) */
__attribute__((used, retain)) void retrig_emit(u32 track, u32 clock, int start, int len, u32 router) {
    curve_emit(track, clock, start, len);
    mod_block(track, (const u32 *)clock, start, router);
    nm_block(track);
    volatile Burst *b = bursts();
    if (!b) return;
    (void)router;
    for (u32 i = 0; i < BURSTS; i++) {
        volatile Burst *x = &b[i];
        if (!x->used || x->track != track) continue;
        for (;;) {
            if (x->open) {                                     /* our own note: close at hit + div / 2 */
                u32 add = (u32)x->div * (x->k - 1u) + x->div / 2u, t[2];
                t[0] = x->tick_lo + add;
                t[1] = x->tick_hi + (t[0] < add);
                int off = FN(TICK_TO_OFFSET, offset_fn)(clock, t);
                if (off >= start + len) break;
                close_open(x, (u32)(off < start ? start : off));
                continue;
            }
            if (x->k > x->n) break;
            u32 add = (u32)x->div * x->k, t[2];
            t[0] = x->tick_lo + add;
            t[1] = x->tick_hi + (t[0] < add);
            int off = FN(TICK_TO_OFFSET, offset_fn)(clock, t);
            if (off >= start + len) break;                     /* due in a later block */
            if (off < start - LATE_SAMPLES) { x->k = (u8)(x->n + 1u); break; }   /* late: give up */
            if (off < start) off = start;
            u32 vel = ramp_vel(x->vel, x->ramp, x->k, x->n);
            volatile u8 *midi = (volatile u8 *)(track + MIDI_OUT_FLAG);
            u8 keep = *midi;
            *midi = 0;
            FN(NOTE_ROUTE, route_fn)(track, x->note, vel, (u32)off, x->pad, x->router);
            *midi = keep;
#ifdef BE_NO_RMIDI
            keep = 0;                                          /* BE_DISABLE=rmidi: internal hits only */
#endif
#ifdef BE_NOTES_ABOVE_127
            if (x->note > 0x7Fu) keep = 0;                     /* 1.6.8: the M4 drops it; note & 0x7F would be wrong */
#endif
            if (keep) {                                        /* R4: the MIDI hit */
                if (m1_note_sounding(track, MSENT(x))) {
                    midi_note(x->router, 0x5C, track, MSENT(x), 0x64, (u32)off);
                    midi_note(x->router, 0x5B, track, MSENT(x), vel, (u32)off);
                } else {
                    midi_note(x->router, 0x5B, track, MSENT(x), vel, (u32)off);
                    x->open = 1;
                }
            }
            x->k++;
        }
        if (x->k > x->n && !x->open) x->used = 0;     /* an open note closes first (late: at once) */
    }
}
