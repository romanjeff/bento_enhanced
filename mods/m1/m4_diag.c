/* SPDX-License-Identifier: GPL-3.0-or-later */
/* M1 diagnostic, M4 side ("black box"): drain the M7 trace, format it as text
 * and write \BENTO_DIAG.log from the UI thread (defaultTask). Never runs in an
 * interrupt: it is reached only through the redirected BL in the defaultTask
 * loop (see build.py).
 *
 * Normal logging: records are formatted as they arrive; the file is written
 * (created on the first write of a boot, appended afterwards) once the pads have
 * been idle for IDLE_MS.
 *
 * Crash capture: every poll watches the M7 heartbeat. When it stops while the UI
 * keeps running (an M7-only crash), it immediately appends the M7 counters (incl.
 * lowest stack pointers) and the last trace records.
 *
 * BE4.47 (docs/plan-v4.47-clean-start.md): every boot starts clean. The M7 startup
 * stub (build.py clean_start) zeroes all of our RAM at every reset, so nothing of
 * an earlier run is reused or trusted, whatever magic or generation words it held:
 * no post-mortem of the previous run from RAM any more (the project file is what
 * persists). The RTC and its backup registers (stock's crash record) are only
 * printed, as untrusted hex/BCD, never used to decide anything.
 *
 * File I/O uses the stock FatFS entry points Lab's K6/K7 builds used on
 * hardware (FIL = 0x58 bytes); append mode relies on stock f_open honouring the
 * seek-end bit.
 *
 * M4-owned state: M4 header r[0] boot generation (1 on every boot since BE4.47:
 * the RAM was zeroed), r[1] buffer, r[2] length, r[3] last poll ms, r[4] saved
 * length, r[5] last record ms; config line r[1] spare (BE4.47; was the crash count at
 * boot), r[2] last heartbeat, r[3] ms of last heartbeat change, r[4] flags (bit0
 * heartbeat seen moving, bit1 stall reported).
 */
#include "diag_shared.h"
#ifndef BE_OMIT_SYNTH
#include "synth_shared.h"                          /* SYNTH_TAKE (counters: the Region's stats only after this boot's take) */
#endif
M7_BOUNDS_WITNESS                                  /* P0: moved bases only (diag_shared.h) */

#define FN(a, t) ((t)((a) | 1u))
#define TICK_MS (*(volatile u32 *)S_M4_TICK_MS)     /* native HAL tick (Lab-verified) */
#define BUMP_CUR (*(volatile u32 *)S_UI_BUMP_CUR)    /* native UI bump allocator */
#define BUMP_END (*(volatile u32 *)S_UI_BUMP_END)
#define BUF_BYTES 0x40000u                          /* 256 KB session log */
#define IDLE_MS 1500u
#define CLOG_DONE (*(volatile u32 *)SLICE(0x1804u))   /* last CURVELOG seq formatted (M4) */
#define BOOT_WRITE_MS 20000u   /* the one card write per boot (v3.19): after autoload */
/* Live card writing (pre-v3.19 behaviour) only if this word holds the magic:
 * never set on the device; the tests set it to keep covering that code. */
#define LOG_LIVE (*(volatile u32 *)SLICE(0x1800u))
#define LOG_LIVE_MAGIC 0x54495257u /* "WRIT" */
#define STALL_MS 3000u
#define BKP ((volatile u32 *)0x58004050u)           /* RTC_BKP0R..BKP31R: stock crash record (printed only, BE4.47 R2) */

typedef void (*orig_fn)(u32, u32);

static void zero(void *p, u32 n) { for (u32 i = 0; i < n; i++) ((volatile u8 *)p)[i] = 0; }

typedef struct { char *buf; u32 len; } Out;

#define SCRATCH_BYTES 512u /* tail of the log buffer: file-copy scratch, never text */
#define TRACE_RESERVE 0x8000u /* v3.58: the last 32 KB are kept for save summaries and alarms */
#define TRACE_LIMIT (BUF_BYTES - SCRATCH_BYTES - TRACE_RESERVE)

static void puts_(Out *o, const char *s) {
    while (*s && o->len < BUF_BYTES - SCRATCH_BYTES - 64u) o->buf[o->len++] = *s++;
}
static void hex(Out *o, u32 v, u32 digits) {
    char t[9];
    for (u32 i = 0; i < digits; i++) t[i] = "0123456789abcdef"[(v >> (4 * (digits - 1 - i))) & 15];
    t[digits] = 0;
    puts_(o, t);
}
static void dec(Out *o, u32 v) {
    char t[11]; u32 n = 0;
    do { t[n++] = (char)('0' + v % 10); v /= 10; } while (v && n < 10);
    char r[11]; for (u32 i = 0; i < n; i++) r[i] = t[n - 1 - i];
    r[n] = 0; puts_(o, r);
}

/* Stock FatFS (same entry points Lab's K6/K7 diagnostics used). */
#define F_OPEN(f, p, m) FN(S_FS_OPEN, u32 (*)(void *, const char *, u32))((f), (p), (m))
#define F_READ(f, b, n, d) FN(S_FS_READ, u32 (*)(void *, void *, u32, u32 *))((f), (b), (n), (d))
#define F_WRITE(f, b, n, d) FN(S_FS_WRITE, u32 (*)(void *, const void *, u32, u32 *))((f), (b), (n), (d))
#define F_CLOSE(f) FN(S_FS_CLOSE, u32 (*)(void *))((f))
#define FA_READ 0x01u
#define FA_CREATE_WRITE 0x0Au /* FA_CREATE_ALWAYS | FA_WRITE */
#define FA_APPEND_WRITE 0x32u /* FA_OPEN_APPEND | FA_WRITE: stock f_open honours the seek-end bit */
static const char LOG[] = "\\BENTO_DIAG.log";
static const char PREV[] = "\\BENTO_DIAG_prev.log";

/* Keep the previous boot's log. Done at the first real write of a boot (the
 * card is certainly mounted by then; at the first UI-loop pass it may not be). */
static void preserve_previous(u8 *scratch) {
    u32 src[22], dst[22];
    zero(src, sizeof(src));
    zero(dst, sizeof(dst));
    if (F_OPEN(src, LOG, FA_READ)) return; /* no log yet */
    if (!F_OPEN(dst, PREV, FA_CREATE_WRITE)) {
        for (u32 guard = 0; guard < 1024; guard++) { /* logs are <= 256 KB */
            u32 got = 0, put = 0;
            if (F_READ(src, scratch, SCRATCH_BYTES, &got) || !got) break;
            if (F_WRITE(dst, scratch, got, &put) || put != got) break;
        }
        F_CLOSE(dst);
    }
    F_CLOSE(src);
}

/* Crash history: one line per boot (at its first save), and one when a save finds the
 * file gone or empty ("fresh"), appended forever to BENTO_CRASHES.log; each line carries
 * stock's crash record as it reads (untrusted hex), so every reset stays attributable. */
/* RTC wall clock (BCD). Reading TR locks DR's shadow until DR is read. Untrusted (BE4.47 R2: a drained battery resets
 * it, and it can hold anything): printed through fixed masks as hex digits only, never compared or used as a number. */
#define RTC_TR (*(volatile u32 *)0x58004000u)
#define RTC_DR (*(volatile u32 *)0x58004004u)
static void rtc_print(Out *o, u32 tr, u32 dr) {
    hex(o, dr & 0xFF1F3Fu, 6); puts_(o, "-"); hex(o, tr & 0x3F7F7Fu, 6);   /* yymmdd-hhmmss */
}
static void rtc_now(Out *o) { u32 tr = RTC_TR, dr = RTC_DR; rtc_print(o, tr, dr); }
/* The visible label (stock's version string, patched by build.py). */
static void version(Out *o) {
    char v[9]; const volatile char *p = (const volatile char *)S_VERSION_STR;
    for (u32 i = 0; i < 8; i++) v[i] = p[i];
    v[8] = 0; puts_(o, v);
}
static const char HIST[] = "\\BENTO_CRASHES.log";
static void history(const char *why) {
    Out o = {(char *)M4H->r[1] + BUF_BYTES - SCRATCH_BYTES, 0};   /* scratch: free between copies */
    puts_(&o, why);
    puts_(&o, " fw="); version(&o);
    puts_(&o, " rtc="); rtc_now(&o);
    puts_(&o, " gen="); dec(&o, M4H->r[0]);
    puts_(&o, " ms="); dec(&o, TICK_MS);
    puts_(&o, " count="); dec(&o, BKP[24]);
    puts_(&o, " cause="); hex(&o, BKP[25], 8);
    puts_(&o, " pc="); hex(&o, BKP[31], 8);
    puts_(&o, " core="); hex(&o, BKP[27], 8);
    puts_(&o, " lr="); hex(&o, BKP[11], 8);
    puts_(&o, " frame_pc="); hex(&o, BKP[12], 8);
    puts_(&o, " bkp=");
    for (u32 i = 0; i < 32; i++) { if (i) puts_(&o, ","); hex(&o, BKP[i], 8); }
    puts_(&o, "\r\n");
    u32 file[22], done = 0;
    zero(file, sizeof(file));
    if (F_OPEN(file, HIST, FA_APPEND_WRITE)) return;
    F_WRITE(file, o.buf, o.len, &done);
    F_CLOSE(file);
}

/* Every save's summary, and each boot's header, go in their own small append (v3.67). Long
 * BENTO_DIAG.log writes kept dying on a busy card, while short appends have always landed:
 * BENTO_CRASHES.log, curves.bnt. Runs right after stock's own project write. */
static const char SAVES[] = "\\BENTO_SAVES.log";
/* BE4.47 R3: is the file gone? An open for reading that fails (FR_NO_FILE, or any other refusal: the append after it then
 * fails or lands the same way) counts as gone, so its writer starts it with this boot's line or header. So does an empty
 * file (review: a full card lets the append create both files but writes 0 bytes; once space is freed the next save would
 * otherwise find them present and start them with a bare summary): one byte read through FatFS's own sector window into
 * the black box's SDRAM scratch (a read under a sector never goes to the SD DMA straight). */
static int missing(const char *path) {
    u32 file[22], got = 0;
    zero(file, sizeof(file));
    if (F_OPEN(file, path, FA_READ)) return 1;
    u8 *one = (u8 *)M4H->r[1] + BUF_BYTES - SCRATCH_BYTES;   /* callers: only with the buffer up (r[1] > 1) */
    if (F_READ(file, one, 1u, &got)) got = 0;
    F_CLOSE(file);
    return got == 0;
}
#define SD_DIRECT_BELOW 511u
static void saves_append(u32 from, u32 to) {
    if (M4H->r[1] <= 1u) return;
    u32 file[22];
    zero(file, sizeof(file));
    if (F_OPEN(file, SAVES, FA_APPEND_WRITE)) return;
    /* v3.72: under one sector per call. At a sector boundary with 512 bytes or more left, f_write
     * hands the caller's pointer to the SD DMA, which rounds it down to 4 bytes: an unaligned source
     * duplicated k bytes at the start of the run and lost k at its end (BE3.67-3.71). Under 512
     * always goes through FatFS's own window. */
    for (u32 at = from; at < to; ) {
        u32 n = to - at > SD_DIRECT_BELOW ? SD_DIRECT_BELOW : to - at, done = 0;
        if (F_WRITE(file, (const char *)M4H->r[1] + at, n, &done) || done != n) break;
        at += n;
    }
    F_CLOSE(file);
}

/* Write only what is new since the last flush. */
static void flush(void) {
    u32 saved = M4H->r[4], len = M4H->r[2];
    if (len <= saved) return;
    if (!saved) {
        preserve_previous((u8 *)M4H->r[1] + BUF_BYTES - SCRATCH_BYTES);
        history("boot");
    }
    u32 file[22];
    zero(file, sizeof(file));
    if (F_OPEN(file, LOG, saved ? FA_APPEND_WRITE : FA_CREATE_WRITE)) return;
    /* In 16 KB pieces: a ~250 KB single write (a long session's first save) left a
     * 0-byte log (BE-MT3, v3.53); ~100 KB in one went through (BE-MT4). */
    for (u32 at = saved; at < len; ) {
        u32 n = len - at > 0x4000u ? 0x4000u : len - at, done = 0;
        if (F_WRITE(file, (const char *)M4H->r[1] + at, n, &done) || done != n) break;
        at += n;
    }
    F_CLOSE(file);
    M4H->r[4] = len;
}

static const char *kind_name(u32 k) {
    switch (k) {
    case K_PAD: return "PAD ";
    case K_SEND: return "SEND";
    case K_RING: return "RING";
    case K_CONSUME: return "CONS";
    case K_VOICE: return "VOIC";
    }
    return "????";
}

static void rec_line(Out *o, u32 ms, volatile Rec *r) {
    dec(o, ms); puts_(o, " "); hex(o, r->cyc, 8); puts_(o, " ");
    puts_(o, kind_name(r->kind & 0xFFFFu)); puts_(o, " "); hex(o, r->kind >> 16, 4);
    puts_(o, " lr="); hex(o, r->lr, 8);
    puts_(o, " obj="); hex(o, r->obj, 8);
    puts_(o, " ev=");
    for (u32 i = 0; i < 6; i++) { hex(o, r->ev[i], 8); puts_(o, i < 5 ? "," : ""); }
    puts_(o, " x="); hex(o, r->extra, 8);
    puts_(o, "\r\n");
}

static void crash_record(Out *o) {
    puts_(o, "stock crash record: count="); dec(o, BKP[24]);
    puts_(o, " cause="); hex(o, BKP[25], 8);
    puts_(o, " pc="); hex(o, BKP[31], 8);
    puts_(o, " core="); hex(o, BKP[27], 8);
    puts_(o, " | frame r0-r3,r12,lr,pc,xpsr (bkp6-13):");
    for (u32 i = 6; i <= 13; i++) { puts_(o, " "); hex(o, BKP[i], 8); }
    puts_(o, "\r\nrtc_bkp0..31:");
    for (u32 i = 0; i < 32; i++) { puts_(o, " "); hex(o, BKP[i], 8); }
    puts_(o, "\r\n");
}

/* Audio DMA stall monitor. The M7 main audio loop (FUN_0808DF00) refreshes the
 * window watchdog only while the audio DMA advances; stock checks DMA2 streams
 * 5 and 7 there. Stock's crash record (cause 5) cannot say why audio stopped,
 * so we sample those streams from the M4 every UI-loop pass: if a stream seen
 * running stops moving (NDTR unchanged >= STALL_DMA_MS, or EN cleared), we
 * snapshot its registers into M4-only RAM and log an alarm (and, live, a history
 * line). BE4.47: boot-local; the next boot no longer prints it (its RAM is zeroed). */
#define DMA2_BASE 0x40020400u
#define STALL_DMA_MS 30u
typedef struct {
    u32 magic, gen, ndtr[2], since[2], seen, reported;
    u32 snap_magic, snap_gen, snap_ms, snap_why, lisr, hisr;
    u32 regs[2][6];      /* CR, NDTR, PAR, M0AR, M1AR, FCR */
    u32 periph[2][2];    /* if PAR is a SAI DR: SR (DR-8), CR1 (DR-0x1C) */
    u32 r_[2];           /* BE4.47: was the RTC at the last UI-loop pass, for the next boot */
} AudioMon;
#define AMON ((volatile AudioMon *)SLICE(0x0u))   /* M4-only; start of our D2 slice (v3.16) */
#define AMON_MAGIC 0x314E4F4Du /* "MON1" */
#define SNAP_MAGIC 0x50414E53u /* "SNAP" */
_Static_assert(SLICE(0x0u) + sizeof(AudioMon) <= SLICE(0x80u), "audio monitor overlaps the M7 stall record");
static const u32 STREAMS[2] = {5u, 7u};
static volatile u32 *dma_stream(u32 n) { return (volatile u32 *)(DMA2_BASE + 0x10u + 0x18u * n); }

static void snap_print(Out *o, const char *title) {
    puts_(o, title); puts_(o, " at ms "); dec(o, AMON->snap_ms);
    puts_(o, " gen "); dec(o, AMON->snap_gen);
    puts_(o, ": stream "); dec(o, AMON->snap_why & 0xFFu);
    puts_(o, (AMON->snap_why & 0x100u) ? " stopped advancing" : " disabled");
    puts_(o, " | DMA2 LISR="); hex(o, AMON->lisr, 8); puts_(o, " HISR="); hex(o, AMON->hisr, 8);
    for (u32 i = 0; i < 2; i++) {
        puts_(o, "\r\n  S"); dec(o, STREAMS[i]); puts_(o, " CR,NDTR,PAR,M0AR,M1AR,FCR =");
        for (u32 j = 0; j < 6; j++) { puts_(o, " "); hex(o, AMON->regs[i][j], 8); }
        puts_(o, " | periph SR="); hex(o, AMON->periph[i][0], 8); puts_(o, " CR1="); hex(o, AMON->periph[i][1], 8);
    }
    puts_(o, "\r\n");
}

/* Returns 1 when a stall was detected on this pass. */
static int audio_watch(Out *o, u32 now) {
    if (AMON->magic != AMON_MAGIC || AMON->gen != M4H->r[0]) {   /* this boot's first pass */
        for (u32 i = 0; i < 8; i++) ((volatile u32 *)AMON)[i] = 0;
        AMON->snap_magic = 0;                   /* BE4.47: no snapshot survives into a boot (zeroed at reset anyway) */
        AMON->gen = M4H->r[0];
        AMON->magic = AMON_MAGIC;
    }
    if (AMON->reported) return 0;
    for (u32 i = 0; i < 2; i++) {
        volatile u32 *s = dma_stream(STREAMS[i]);
        u32 cr = s[0], nd = s[1], bit = 1u << i, why = 0;
        if (cr & 1u) {
            if (!(AMON->seen & bit) || nd != AMON->ndtr[i]) { AMON->ndtr[i] = nd; AMON->since[i] = now; AMON->seen |= bit; }
            else if (now - AMON->since[i] >= STALL_DMA_MS) why = 0x100u | STREAMS[i];
        } else if (AMON->seen & bit) {
            why = STREAMS[i];
        }
        if (!why) continue;
        AMON->snap_ms = now; AMON->snap_gen = M4H->r[0]; AMON->snap_why = why;
        AMON->lisr = *(volatile u32 *)DMA2_BASE; AMON->hisr = *(volatile u32 *)(DMA2_BASE + 4u);
        for (u32 k = 0; k < 2; k++) {
            volatile u32 *t = dma_stream(STREAMS[k]);
            for (u32 j = 0; j < 6; j++) AMON->regs[k][j] = t[j];
            /* Only read status from a SAI block data register (A at +0x20, B at
             * +0x40 of SAI1..4): SR and CR1 reads have no side effects there. */
            u32 par = AMON->regs[k][2], blk = par & 0xFFFu, sai = par & ~0x3FFu;
            int periph = (blk & 0x3FFu) == 0x20u || (blk & 0x3FFu) == 0x40u;
            periph = periph && (sai == 0x40015800u || sai == 0x40015C00u || sai == 0x40016000u || sai == 0x58005400u);
            AMON->periph[k][0] = periph ? *(volatile u32 *)(par - 8u) : 0u;
            AMON->periph[k][1] = periph ? *(volatile u32 *)(par - 0x1Cu) : 0u;
        }
        AMON->snap_magic = SNAP_MAGIC;
        AMON->reported = 1;
        puts_(o, "!!! AUDIO DMA STALL at ms "); dec(o, now); puts_(o, "\r\n");
        snap_print(o, "audio stall");
        return 1;
    }
    return 0;
}

/* Native bump allocator (0x08104C08): advance-only, so free space now is this
 * boot's minimum. Sizing data for M2's pressure-curve pool. */
/* D2 canary (v3.16): our slice moved into D2 SRAM2 that no stock linker
 * section uses. Fill the 1.5 KB above it with a known pattern (BE4.47: at every
 * boot, the reset zeroed it) and report any word that changes: nonzero = something
 * in stock uses this area after all. */
#define WD ((volatile u32 *)S_M4_WD_COUNTERS)
#define MP_START 1000u
#define MP_EVERY 100u
#define MP_STACK 2500u
typedef struct {
    u32 magic, gen, events, n, gap, stack_gap, frame, from_psp;
    u32 max_main, max_pcm, r_[6];
    u32 pc[40], lr[40];
    u16 at[40];
    u32 stack[64];
} MProf;
#define MPROF ((volatile MProf *)SLICE(0x1400u))
#define MPROF_MAGIC 0x3150524Du /* "MRP1" */
_Static_assert(SLICE(0x1400u) + sizeof(MProf) <= SLICE(0x1800u), "M4 profile past its 1 KB");

#define CANARY ((volatile u32 *)SLICE(0xA00u))
#ifdef BE_OMIT_SYNTH
#define CANARY_WORDS ((SLICE(0xF20u) - SLICE(0xA00u)) / 4u)   /* its last 224 B became D0, scan and probe lines (v3.64-v3.69) */
#else
#define CANARY_WORDS ((SLICE(AN4_SLICE) - SLICE(0xA00u)) / 4u)   /* S6a: and the 256 B below those, m4_synth.c's table */
#endif
#define CANARY_MAGIC 0x59524E43u /* "CNRY" */
static u32 canary_word(u32 i) { return 0xA5C30000u ^ (i * 0x9E3779B1u); }
static void canary_arm(void) {
    if (CANARY[0] == CANARY_MAGIC) return;
    for (u32 i = 1; i < CANARY_WORDS; i++) CANARY[i] = canary_word(i);
    CANARY[0] = CANARY_MAGIC;
}
static void ram(Out *o) {
    u32 cur = BUMP_CUR, end = BUMP_END, bad = 0;
    puts_(o, " | ram bump cur="); hex(o, cur, 8);
    puts_(o, " end="); hex(o, end, 8);
    puts_(o, " free="); dec(o, end > cur ? end - cur : 0u);
    if (CANARY[0] != CANARY_MAGIC) bad = CANARY_WORDS;
    else for (u32 i = 1; i < CANARY_WORDS; i++) bad += CANARY[i] != canary_word(i);
#ifdef S_RAMCHK_D2A
    puts_(o, " d2 canary changed="); dec(o, bad);
#else
    puts_(o, " slice canary changed="); dec(o, bad);   /* 1.6.8: the slice is in AXI */
#endif
    puts_(o, " | wd worst gap main="); dec(o, MPROF->max_main);
    puts_(o, "/3333 pcm="); dec(o, MPROF->max_pcm); puts_(o, "/6249");
}

/* D0 (v3.64): would the RAM the synth and FX ports want be safe to use? No linker section
 * or reference points at these three blocks, but the M4 was never emulated, so fill them
 * once with a pattern and report any word that changes: lowest and highest address show
 * how far a user reaches. The first word holds the magic (BE4.47: armed at every boot, the reset zeroed
 * it; v4.46 kept a fill across resets, and a new one meant power was lost). Limit: a line the M7 holds dirty in its cache shows only once
 * it is evicted. */
typedef struct { char name[4]; u32 lo, hi; } RamBlock;
#ifdef S_RAMCHK_D2A                                   /* 1.6.1: our slice in D2, AXI above the M7 stack free */
static const RamBlock RAM_BLOCKS[3] = {
    {"axi", S_RAMCHK_AXI, S_RAMCHK_AXI_END},          /* above the M7 stack, below the M4 pool */
    {"d2a", S_RAMCHK_D2A, S_D2_SLICE},           /* above the M4 stack, below our slice */
    {"d2b", S_RAMCHK_D2B, S_D2_SLICE_END},          /* above our slice */
};
#else                                                 /* 1.6.8 (S2): D2 is stock's, our slice is in AXI */
static const RamBlock RAM_BLOCKS[2] = {
    {"axi", S_RAMCHK_AXI, S_RAMCHK_AXI_END},          /* above the M7 stack, below our slice (guard band) */
#ifdef BE_OMIT_DRUMS
    {"top", S_RAMCHK_D2B, S_D2_SLICE_END},            /* above the used part of our slice */
#else
    {"top", SLICE(DK4_SLICE_END), S_D2_SLICE_END},    /* S6c-2: its first 1152 B are the drum knob table (DK4, m4_synth.c) */
#endif
};
#ifndef BE_OMIT_DRUMS
_Static_assert(SLICE(DK4_SLICE) == S_RAMCHK_D2B, "DK4 takes the start of RAMCHK top");
/* P0 review: on 1.7.1 the slice is 0x2480 B and DK4 would take all of RAMCHK top: ramchk_arm would then write its magic at
 * S_D2_SLICE_END, outside our slice (stock's Device RAM). A drums build must make room first (no byte change: assert only). */
_Static_assert(SLICE(DK4_SLICE_END) < S_D2_SLICE_END, "RAMCHK top is empty: DK4 reaches the end of the slice");
#else
_Static_assert(S_RAMCHK_D2B < S_D2_SLICE_END, "RAMCHK top is empty");
#endif
_Static_assert(S_RAMCHK_AXI < S_RAMCHK_AXI_END, "RAMCHK axi is empty");
_Static_assert(S_RAMCHK_AXI_END == S_D2_SLICE && S_RAMCHK_D2B == S_D2_SLICE + 0x2000u, "RAMCHK blocks around the slice");
#endif
#define RAMCHK_N (sizeof(RAM_BLOCKS) / sizeof(RAM_BLOCKS[0]))
#define RAMCHK_MAGIC 0x32524E43u /* "CNR2" */
static u32 ramchk_word(u32 a) { return 0x5AC30000u ^ (a * 0x9E3779B1u); }
static void ramchk_arm(void) {
    for (u32 b = 0; b < RAMCHK_N; b++) {
        volatile u32 *p = (volatile u32 *)RAM_BLOCKS[b].lo;
        if (*p == RAMCHK_MAGIC) continue;
        for (u32 a = RAM_BLOCKS[b].lo + 4u; a < RAM_BLOCKS[b].hi; a += 4u) *(volatile u32 *)a = ramchk_word(a);
        *p = RAMCHK_MAGIC;
    }
}
static void ramchk_line(Out *o) {
    puts_(o, "RAMCHK");
    for (u32 b = 0; b < RAMCHK_N; b++) {
        const RamBlock *r = &RAM_BLOCKS[b];
        puts_(o, " | "); puts_(o, r->name);
        if (*(volatile u32 *)r->lo != RAMCHK_MAGIC) { puts_(o, " not armed"); continue; }
        u32 bad = 0, low = 0, high = 0;
        for (u32 a = r->lo + 4u; a < r->hi; a += 4u) {
            if (*(volatile u32 *)a == ramchk_word(a)) continue;
            if (!bad) low = a;
            high = a; bad++;
        }
        puts_(o, " changed="); dec(o, bad);
        if (bad) { puts_(o, " low="); hex(o, low, 8); puts_(o, " high="); hex(o, high, 8); }
    }
    puts_(o, "\r\n");
}

static void pct(Out *o, u32 pm) { dec(o, pm / 10u); puts_(o, "."); dec(o, pm % 10u); puts_(o, "%"); }
static void d0_lines(Out *o) {
    volatile D0Top *d = D0A;
    volatile D0Count *c = D0C;
    volatile D0Load *l = D0L;
    if (d->magic == D0_MAGIC) {
        puts_(o, "LOAD render blocks="); dec(o, l->seen);
        puts_(o, " avg=");
        u32 seen = l->seen, sum = l->sum;
        if (seen && sum != 0xFFFFFFFFu) pct(o, sum / seen); else puts_(o, "-");
        puts_(o, " peak="); pct(o, l->peak);
        puts_(o, " <50="); dec(o, l->h[0]); puts_(o, " 50-80="); dec(o, l->h[1]);
        puts_(o, " 80-100="); dec(o, l->h[2]); puts_(o, " 100+="); dec(o, l->h[3]);
        puts_(o, " missed="); dec(o, c->missed);
        puts_(o, "\r\nAUDIO blocks="); dec(o, c->blocks); puts_(o, " events="); dec(o, c->events);
        puts_(o, " waited="); dec(o, c->waited); puts_(o, " timeouts="); dec(o, c->timeouts);
        puts_(o, " max_polls="); dec(o, c->max_polls);
        puts_(o, " wrong_half="); dec(o, d->wrong_half);
        puts_(o, " head_min=");
        if (d->head_min >> 31) { puts_(o, "-"); dec(o, 0u - d->head_min); } else dec(o, d->head_min);
        puts_(o, " gap_under="); dec(o, c->gap_under); puts_(o, " gap_over="); dec(o, d->gap_over);
        puts_(o, " gap_max="); dec(o, d->gap_max);
        puts_(o, " seq"); for (u32 i = 0; i < 8u; i++) { puts_(o, " "); dec(o, ((volatile u32 *)PROBE)[i]); }
        puts_(o, "\r\nM7MEM heap free="); dec(o, d->heap_free); puts_(o, " min="); dec(o, d->heap_min);
        puts_(o, " chunks="); dec(o, d->chunks); puts_(o, " largest="); dec(o, d->largest);
        puts_(o, " bad="); dec(o, d->bad);
        puts_(o, " | dtcm used="); dec(o, d->dtcm_used); puts_(o, " axi used="); dec(o, d->axi_used);
        puts_(o, " ext left="); dec(o, d->ext_left); puts_(o, " shared left="); dec(o, d->shared_left);
        puts_(o, " | m4 pool cur="); hex(o, *(volatile u32 *)S_M4_POOL_CUR, 8);
        puts_(o, " used="); dec(o, *(volatile u32 *)S_M4_POOL_USED);
        volatile D0Link *k = D0LINK;
        puts_(o, "\r\nLINK rx="); dec(o, k->rx); puts_(o, " bad="); dec(o, k->bad);
        puts_(o, " fw_boots="); dec(o, k->fw_boots); puts_(o, " crc_changes="); dec(o, k->crc_changes);
        puts_(o, " tx="); dec(o, k->tx);
        puts_(o, " restarts="); dec(o, k->restarts);
        puts_(o, " version="); hex(o, k->version, 4); puts_(o, " reboots="); dec(o, k->reboots);
        puts_(o, " spi="); dec(o, k->spi_state);
        puts_(o, " frame_type="); dec(o, k->frame_type);
        puts_(o, " btn_changes="); dec(o, k->btn_changes); puts_(o, " btn_or="); hex(o, k->btn_or, 4);
        puts_(o, " btn_now="); hex(o, k->btn_prev, 4);
        puts_(o, "\r\n");
    }
    ramchk_line(o);
}

static void counters(Out *o) {
    puts_(o, "m7 dropped="); dec(o, M7H->dropped);
    puts_(o, " | poly sent="); dec(o, M7H->r[0]);
    puts_(o, " budget_drops="); dec(o, M7H->r[1]);
    puts_(o, " stolen="); dec(o, M7H->r[2] & 0xFFFFu);
    puts_(o, " retrig="); dec(o, M7H->r[2] >> 16);
    puts_(o, " swallowed="); dec(o, M7H->r[3]);
    puts_(o, " | midi ring max_fill="); dec(o, RINGSTAT->max_fill);
    puts_(o, " overflows="); dec(o, RINGSTAT->overflows);
    puts_(o, " | m7 stack min_msp="); hex(o, RINGSTAT->min_msp, 8);
    if (RINGSTAT->min_msp >= M7_STACK_BOTTOM && RINGSTAT->min_msp < M7_STACK_TOP) {
        puts_(o, " ("); dec(o, RINGSTAT->min_msp - M7_STACK_BOTTOM); puts_(o, " B above bottom)");
    }
    puts_(o, " min_sp="); hex(o, RINGSTAT->min_sp, 8);
    puts_(o, " heartbeat="); dec(o, RINGSTAT->heartbeat);
    /* M2-2 curve playback (M7 region: read only here, the M7 cleans these lines,
     * so they are at most one publish old, older if its main loop stalled first).
     * Follow CFG's pointer only if the line is ours and the pointer is the one address
     * it can be (v3.25-v3.31 checked only for non-zero: the M4 faulted here at boot,
     * so every warm reset looped). BE4.47: and only once the M7 has taken (and
     * zeroed) the region this boot (SYNTH_TAKE, a slice word the M7 writes at the
     * take: zero after every reset), so its SDRAM is never read as the last run left it. */
    u32 rg = CFG->region;
#ifndef BE_OMIT_SYNTH
    int taken = (SYNTH_TAKE >> 24) == SYNTH_TAKE_TAG;   /* the M7 publishes it after the Region's zeroing (m7_polyat.c) */
#elif defined(BE_REGION_UNTAKEN)
    int taken = 0;   /* P0 (1.7.1, BASE_SETTINGS m4_flags): no poly cap, nothing takes or zeroes the Region. A per-base
                      * switch, not BE_NO_POLY_CAP: a 1.6.1 BE_DISABLE=poly_cap bisect keeps its v3.70 bytes */
#else
    int taken = 1;                                   /* 1.6.1: the v3.70 reservation, no take word */
#endif
    if (CFG->magic == DIAG_MAGIC && rg == M1_REGION_ADDR && taken) {
        volatile u32 *cs = (volatile u32 *)(rg + REGION_CURVE_STATS);
        puts_(o, " | curves started="); dec(o, cs[0]); puts_(o, " sent="); dec(o, cs[1]);
        puts_(o, " late="); dec(o, cs[2]); puts_(o, " skipped="); dec(o, cs[3]);
        volatile u32 *cp = (volatile u32 *)(rg + REGION_CURVE_PEAK);
        puts_(o, " peak players="); dec(o, cp[0]); puts_(o, " thinned="); dec(o, cp[1]);
        puts_(o, " last dest="); hex(o, cp[2], 8);   /* [31:24] 1 + matched track, 0 = none */
        volatile u32 *ci = (volatile u32 *)(rg + REGION_INTERNAL);
        puts_(o, " | internal dest="); hex(o, ci[0], 8);   /* key | 0x86D4 idx << 16 | mode << 24 */
        puts_(o, " live="); hex(o, ci[1], 8);              /* router idx | key << 8 | mode << 24 */
        puts_(o, " posts="); dec(o, ci[2]);
#ifndef BE_OMIT_NOTE0
        /* BE4.22: stock's note-0 senders (m7_note0.c): sent as 0 (no key / a stale key), stock's drum note kept */
        volatile u32 *n0 = (volatile u32 *)(rg + REGION_NOTE0);
        puts_(o, " | note0 zero="); dec(o, n0[0]); puts_(o, " stale="); dec(o, n0[1]);
        puts_(o, " drum="); dec(o, n0[2]);
        puts_(o, " last="); hex(o, n0[3], 8); puts_(o, " key="); hex(o, n0[4], 8);   /* site | sound<<4 | slot<<8 | pad<<16 */
        puts_(o, " held="); dec(o, n0[5]);                 /* Offs that kept their On's note (the rule changed since) */
#endif
        if (AT_DEST->magic == AT_DEST_MAGIC) {
            puts_(o, " | AT tracks port/ch/mode:");
            for (u32 i = 0; i < 8; i++) {
                if (!AT_DEST->d[i].valid) continue;
                puts_(o, " "); dec(o, i); puts_(o, "="); dec(o, AT_DEST->d[i].port); puts_(o, "/");
                dec(o, AT_DEST->d[i].ch); puts_(o, "/"); dec(o, AT_DEST->d[i].mode);
            }
        }
    }
    ram(o);
    if (STRIKE_SET->magic == STRIKE_SET_MAGIC) {   /* Strike Vel header button (m4_step.c) */
        puts_(o, " | strike btn calls="); dec(o, STRIKE_SET->r[0]);
        puts_(o, " drum="); dec(o, STRIKE_SET->r[1] & 1u);
        puts_(o, " slot="); hex(o, (STRIKE_SET->r[1] >> 4) & 0xFu, 1);
        puts_(o, " ins="); dec(o, (STRIKE_SET->r[1] >> 8) & 1u);
        puts_(o, " off="); dec(o, STRIKE_SET->off);
    }
    puts_(o, " | audio dma seen running: S5="); dec(o, AMON->seen & 1u);
    puts_(o, " S7="); dec(o, (AMON->seen >> 1) & 1u);
}

/* The last DIAG_RECORDS trace records, oldest first, regardless of whether they
 * were already logged (after a crash these are the final moments). */
static void ring_tail(Out *o, u32 ms) {
#ifdef BE_TRACE_STATS_ONLY
    /* P1 (1.7.1, BASE_SETTINGS m4_flags): the M7 keeps no per-event records on this base (m7_diag.c put()); an empty tail
     * here would read as "nothing happened before the alarm" */
    (void)ms;
    puts_(o, "(no per-event trace on this firmware: M7 statistics only, above)\r\n");
    return;
#endif
    if (M7H->magic != DIAG_MAGIC) { puts_(o, "(no M7 trace in RAM)\r\n"); return; }
    u32 wr = M7H->wr;
    for (u32 i = DIAG_RECORDS; i > 0; i--) {
        u32 s = wr - i;
        volatile Rec *r = &RECS[s % DIAG_RECORDS];
        if ((r->kind >> 16) != (s & 0xFFFFu)) continue; /* slot not written in this sequence */
        puts_(o, "  T "); rec_line(o, ms, r);
    }
}

/* (BE4.47: the M7 stall record and profile (m7_stall.c) and the M4 main-task profile below were printed by the next
 * boot from RAM; our RAM is zeroed at every reset now, so those printers are gone. The M7 still captures; the worst
 * main-task gaps still reach every save's counters.) */
/* M4 main-task watchdog profile (v3.18). Stock feeds the M4 watchdog (WWDG2,
 * ~0.28 s) from a timer interrupt (IRQ30, FUN_081082F8) only while two
 * heartbeats are fresh: "Main" (wd[1], stale after 3333 ticks) and
 * "PcmThread" (wd[0], 6249); wd[2] is the tick counter. Stock kicks them from
 * 21 places inside its long operations. Our stub before that check (build.py)
 * calls main_prof: it keeps this boot's worst gaps and, once Main is >= 1000
 * ticks stale, samples the interrupted task's PC/LR every 100 ticks plus one
 * stack copy, so a reset names what kept the UI task from checking in. */

__attribute__((used, retain)) void main_prof(const u32 *msp, const u32 *psp) {
    volatile MProf *p = MPROF;
    if (!(WD[3] & 0xFFu)) return;                      /* supervisor not enabled yet */
    u32 now = WD[2], gap = now - WD[1], pgap = now - WD[0];
    if (gap > p->max_main) p->max_main = gap;
    if (pgap > p->max_pcm) p->max_pcm = pgap;
    if (gap < MP_START) return;
    int task = (msp[1] & 4u) != 0;                     /* EXC_RETURN saved by the handler's push {r3, lr} */
    const u32 *frame = task ? psp : msp + 2;
    if (gap == MP_START || p->magic != MPROF_MAGIC || gap < p->gap) {   /* a new stale stretch */
        p->magic = MPROF_MAGIC; p->gen = CFG->r[0]; p->events++;
        p->n = 0; p->stack_gap = 0;
    }
    p->gap = gap;
    u32 i = p->n;
    if (i < 40 && gap >= MP_START + MP_EVERY * i) {
        p->pc[i] = frame[6]; p->lr[i] = frame[5]; p->at[i] = (u16)gap; p->n = i + 1;
    }
    if (!p->stack_gap && gap >= MP_STACK) {
        for (u32 k = 0; k < 64; k++) p->stack[k] = frame[k];
        p->stack_gap = gap; p->frame = (u32)frame; p->from_psp = (u32)task;
    }
}

static void init(u32 now) {
#ifdef S_RAMCHK_D2A                                /* 1.6.1: its slice survives a reset (not zeroed), so boots are counted */
    u32 gen = (M4H->magic == DIAG_MAGIC) ? M4H->r[0] + 1u : 1u;
#else
    u32 gen = BOOT_GEN();                          /* BE4.47: 1 on every boot, as every hook stamps it (diag_shared.h) */
#endif
    u32 cur = BUMP_CUR, end = BUMP_END, buf = 0, capb = 0;
    CAPCFG->magic = 0;                              /* M7 stops capturing until republished */
    for (u32 i = 0; i < CURVELOG_N; i++) CURVELOG[i].seq = 0;   /* curve log starts empty each boot */
    CLOG_DONE = 0;
    /* Preflight exactly like Lab: the native allocator crashes on overflow.
     * One check covers all allocations (each is rounded up to 32 bytes). */
    if (end > cur && end - cur >= BUF_BYTES + sizeof(CapBlock) + 64u) {
#ifdef BE_ALLOC_ATOMIC
        /* 1.7.1 (P0 review): stock's bump allocator is an unlocked load/store of its cursor, and 1.7.1's plugin manager
         * also allocates from it around boot. With interrupts masked no other task can run inside our two calls (the
         * allocator never blocks, and the preflight above rules out its overflow fault). Our own got == cur checks
         * still catch an allocation that completed between the preflight and here. */
        u32 primask;
        __asm volatile ("mrs %0, primask\n cpsid i" : "=r" (primask) :: "memory");
#endif
        u32 got = FN(S_UI_BUMP_ALLOC, u32 (*)(u32))(BUF_BYTES);
        if (got == cur) buf = got;
        cur = BUMP_CUR;
        got = FN(S_UI_BUMP_ALLOC, u32 (*)(u32))(sizeof(CapBlock));   /* M2 pressure capture */
        if (got == cur) capb = got;
#ifdef BE_ALLOC_ATOMIC
        __asm volatile ("msr primask, %0" :: "r" (primask) : "memory");
#endif
    }
    if (capb) {
        for (u32 i = 0; i < sizeof(CapBlock); i += 4) *(volatile u32 *)(capb + i) = 0;
        CAPCFG->block = capb; CAPCFG->check = ~capb; CAPCFG->gen = gen;
        CAPCFG->magic = CAPCFG_MAGIC;               /* publish last */
    }
    u32 len = 0;
    if (buf) {
        Out o = {(char *)buf, 0};
        puts_(&o, "BENTO black box, firmware "); version(&o);
        puts_(&o, ", boot gen "); dec(&o, gen);
        puts_(&o, ", rtc "); rtc_now(&o);
        /* BE4.47 (docs/plan-v4.47-clean-start.md): no "previous boot" lines (last UI pass, its RTC, its counters and
         * trace tail, the audio stall snapshot, the M7 stall record and profile, the M4 main-task profile, the RAM as
         * found): our RAM was zeroed at this reset, so there is nothing of the last run to print. The canary and RAMCHK
         * patterns are armed here for this boot. Stock's crash record (RTC backup registers) is printed as it reads. */
        puts_(&o, "\r\nclean start (BE4.47): our RAM zeroed at reset, nothing of the last run kept");
        canary_arm();
        ramchk_arm();
        puts_(&o, "\r\nat boot (after the black box's own buffers):"); ram(&o);   /* this boot's allocator, canary just armed */
        puts_(&o, "\r\n");
        crash_record(&o);
        MPROF->max_main = MPROF->max_pcm = 0;   /* this boot's worst gaps start here */
        puts_(&o, "fields: ms cyc kind seq lr obj ev0..ev5 extra (hex except ms)\r\n"
                  "VOIC records: lr 1 = retrigger, 2 = steal, 3 = swallowed native note-off; obj = track; x = note\r\n");
        len = o.len;
    }
    M4H->magic = 0; /* M7 stops logging while we rebuild */
    CFG->magic = 0; /* ...and stops using the M1 region */
    /* Tell the M7 it may use the region; it reserves, initialises and owns it (v3.70: not ours to allocate). */
    CFG->region = M1_REGION_ADDR;
    CFG->region_bytes = M1_REGION_BYTES;
    CFG->r[0] = gen;
    CFG->r[1] = 0;                /* BE4.47 R2: was the crash count at boot (a backup register), compared every poll */
    CFG->r[2] = RINGSTAT->heartbeat;
    CFG->r[3] = now;
    CFG->r[4] = 0;
    CFG->magic = DIAG_MAGIC;
    M4H->r[0] = gen;
    M4H->r[1] = buf ? buf : 1u;   /* 1 = allocation refused; stay disabled this boot */
    LOADREQ->hdr_len = len; LOADREQ->hdr_gen = 0;
    M4H->r[2] = len;
    M4H->r[3] = now;
    M4H->r[4] = 0;
    M4H->r[5] = now;
    M4H->rd = (M7H->magic == DIAG_MAGIC) ? M7H->wr : 0u;
    M4H->magic = DIAG_MAGIC;      /* publish last */
}

static void alarm(Out *o, u32 now, const char *why) {
    puts_(o, "!!! "); puts_(o, why); puts_(o, " at ms "); dec(o, now); puts_(o, "\r\n");
    crash_record(o);
    counters(o);
    puts_(o, "\r\nlast trace records:\r\n");
    ring_tail(o, now);
}

static void curve_lines(Out *o);
static void poll(void) {
    u32 now = TICK_MS;
    /* A new boot: our RAM is zeroed at every reset (BE4.47 clean start), so the header's magic is missing exactly on
     * this boot's first pass. v4.46 also took "the tick went backwards" (now < r[3]) as a new boot and otherwise trusted
     * the header as the last run left it: a run that died before this boot's first-pass tick (a reset loop) kept its
     * buffer, its capture block and its generation, and the black box wrote where this boot's allocator had not given
     * it anything (test_clean_start). */
#ifdef S_RAMCHK_D2A                                /* 1.6.1: its slice is in D2, not zeroed at reset (build.py clean_ranges) */
    if (M4H->magic != DIAG_MAGIC || now < M4H->r[3] || M4H->r[1] == 0) init(now);
#else
    if (M4H->magic != DIAG_MAGIC || M4H->r[1] == 0) init(now);
#endif
    M4H->r[3] = now;
    if (M4H->r[1] <= 1u) return;
    Out o = {(char *)M4H->r[1], M4H->r[2]};
    int urgent = 0;

    /* (Watch 1, a new stock crash record in the backup registers, is gone since BE4.47 R2: their values decide
     * nothing of ours. The record is printed in this boot's header and with every save.) */
    /* Watch 2: the M7 heartbeat (bumped every audio block) stops. */
    u32 hb = RINGSTAT->heartbeat;
    if (hb != CFG->r[2]) {
        CFG->r[2] = hb; CFG->r[3] = now; CFG->r[4] |= 1u;
    } else if ((CFG->r[4] & 3u) == 1u && now - CFG->r[3] >= STALL_MS) {
        CFG->r[4] |= 2u;
        alarm(&o, now, "M7 HEARTBEAT STOPPED (audio core not running)");
        urgent = 1;
    }
    /* Watch 3: the audio DMA stops (the M7 watchdog follows ~0.28 s later). */
    int stalled = audio_watch(&o, now);
    if (stalled) urgent = 1;

    u32 n = 0;
    while (M4H->rd != M7H->wr && n < DIAG_RECORDS) {
        u32 rd = M4H->rd;
        volatile Rec *r = &RECS[rd % DIAG_RECORDS];
        /* v3.58: the trace leaves TRACE_RESERVE for save summaries and alarms. A long
         * session filled the buffer by ~10 min and BE3.57's 18.6-min save lost them all. */
        if (o.len < TRACE_LIMIT) {
            if ((r->kind >> 16) != (rd & 0xFFFFu)) puts_(&o, "!SEQ ");
            rec_line(&o, now, r);
            if (o.len >= TRACE_LIMIT) {
                puts_(&o, "# trace stopped at ms "); dec(&o, now);
                puts_(&o, ": the rest of the log is kept for save summaries\r\n");
            }
        }
        M4H->rd = rd + 1u;
        M4H->r[5] = now;
        n++;
    }
    curve_lines(&o);                              /* RAM only; written by dump_after_save */
    M4H->r[2] = o.len;
    /* v3.19: stock's FatFS and SD driver take no locks, and stock does its own
     * disk work from several places (PROJ scan, project load, sample streaming).
     * Writing whenever the pads were idle collided with that (suspected cause of
     * SD command time-outs -> M4 watchdog resets, and of empty project lists).
     * So the card is written once per boot, BOOT_WRITE_MS after boot with pads
     * idle: the previous boot's post-mortem from RAM (crash record, profiles,
     * counters, last records). Live alarms and runtime status stay in RAM only. */
    if (LOG_LIVE == LOG_LIVE_MAGIC) {             /* live writing (pre-v3.19), opt-in only */
        if (urgent || (o.len > M4H->r[4] && now - M4H->r[5] >= IDLE_MS)) {
            puts_(&o, "# "); counters(&o);
            puts_(&o, " at ms "); dec(&o, now); puts_(&o, "\r\n");
            M4H->r[2] = o.len;
            flush();
            if (stalled) history("stall");
        }
        return;
    }
    /* v3.21: no card access at all by default. v3.19's boot write kept retrying
     * when f_open failed (flush() returned without recording progress) and each
     * FatFS call can re-mount the volume under stock's open files: suspected
     * cause of PROJ crashes, empty project lists and "insert microSD card".
     * Everything stays in RAM until stock's own project write (dump_after_save). */
    (void)now;
}

/* M2-1: curve attaches logged by m4_step.c (CURVELOG ring), formatted here. */
static void curve_lines(Out *o) {
    u32 newest = 0;
    for (u32 i = 0; i < CURVELOG_N; i++) if (CURVELOG[i].seq > newest) newest = CURVELOG[i].seq;
    if (CLOG_DONE > newest) CLOG_DONE = 0;           /* stale from an earlier boot */
    u32 from = CLOG_DONE + 1u;
    if (newest >= CURVELOG_N && from < newest - CURVELOG_N + 1u) from = newest - CURVELOG_N + 1u;
    for (u32 q = from; q <= newest; q++) {
        volatile CurveLogEntry *e = &CURVELOG[q % CURVELOG_N];
        if (e->seq != q) continue;
        puts_(o, "CURVE #"); dec(o, q); puts_(o, " h="); dec(o, e->handle);
        puts_(o, " pad="); dec(o, e->pad); puts_(o, " rec_pad="); dec(o, e->rec_pad);
        puts_(o, " pitch="); dec(o, e->pitch); puts_(o, " len="); dec(o, e->len_ticks);
        puts_(o, " ticks in="); dec(o, e->n_in); puts_(o, "<<"); dec(o, e->shift);
        puts_(o, " dur="); dec(o, e->dur_ms); puts_(o, "ms out="); dec(o, e->n_out); puts_(o, ":");
        u32 k = e->n_out < 32u ? e->n_out : 32u;
        for (u32 j = 0; j < k; j++) { puts_(o, " "); hex(o, e->first[j], 2); }
        puts_(o, "\r\n");
    }
    CLOG_DONE = newest;
}

/* The only card access in default builds (v3.22): called by the stub around
 * stock's project-file write (FUN_0813032C -> FUN_08130958), right after stock
 * itself wrote the card from this same task. On failure it just returns; the
 * next save tries again (no retry loop). */
/* ---- M2-3: curve sidecar (format in diag_shared.h) ----------------------- */
typedef struct { u32 *file; volatile u8 *buf; u32 n, bytes, err; } SideOut;   /* buf: SDRAM (DMA-reachable) */
static void so_put(SideOut *so, u32 b) {
    so->buf[so->n++] = (u8)b; so->bytes++;
    if (so->n == SIDECAR_WBUF) {
        u32 done = 0;
        if (!so->err && (F_WRITE(so->file, (const void *)so->buf, so->n, &done) || done != so->n)) so->err = 1;
        so->n = 0;
    }
}
static void so_u16(SideOut *so, u32 v) { so_put(so, v & 0xFFu); so_put(so, (v >> 8) & 0xFFu); }
/* Encoded length of one curve (first pass) or the bytes themselves (so != 0). */
static u32 encode(const volatile u8 *s, u32 n, SideOut *so) {
    u32 len = 0, i = 0, prev = 0x100;
    while (i < n) {
        u32 v = s[i] & 0x7Fu, run = 0;
        while (prev <= 0x7Fu && i + run < n && (s[i + run] & 0x7Fu) == prev && run < 64u) run++;
        if (run) { if (so) so_put(so, 0x80u | (run - 1u)); len++; i += run; continue; }
        if (prev <= 0x7Fu && i + 1u < n) {
            int d1 = (int)v - (int)prev, d2 = (int)(s[i + 1] & 0x7Fu) - (int)v;
            if (d1 >= -4 && d1 <= 3 && d2 >= -4 && d2 <= 3) {
                if (so) so_put(so, 0xC0u | ((u32)(d1 + 4) << 3) | (u32)(d2 + 4));
                len++; prev = s[i + 1] & 0x7Fu; i += 2; continue;
            }
        }
        if (so) so_put(so, v);
        len++; prev = v; i++;
    }
    return len;
}
/* path = the file stock just wrote; only ...\project.xml gets a sidecar. */
static void write_sidecar(const char *path) {
    volatile CurveState *c = CURVES;
    if (c->magic != CURVES_MAGIC || c->gen != BOOT_GEN() || !c->pool || !c->table || !c->savelist || !c->wbuf || !path) return;   /* this boot's state only */
    char name[160];
    u32 n = 0, cut = 0;
    while (path[n] && n < sizeof(name) - 12u) { name[n] = path[n]; if (path[n] == '\\' || path[n] == '/') cut = n + 1u; n++; }
    static const char want[] = "project.xml", side[] = "curves.bnt";
    for (u32 i = 0; i < sizeof(want) - 1u; i++) {
        char ch = cut + i < n ? name[cut + i] : 0;
        if (ch >= 'A' && ch <= 'Z') ch = (char)(ch + 32);
        if (ch != want[i]) { c->nsave = 0; return; }
    }
    for (u32 i = 0; i < sizeof(side); i++) name[cut + i] = side[i];
    u32 file[22];
    zero(file, sizeof(file));
    c->sc_status = 1;
    if (F_OPEN(file, name, FA_CREATE_WRITE)) { c->nsave = 0; c->sc_status = 2; return; }
    SideOut so;
    so.file = file; so.buf = (volatile u8 *)c->wbuf; so.n = so.bytes = so.err = 0;
    u32 count = c->nsave;
    so_put(&so, 'B'); so_put(&so, 'N'); so_put(&so, 'T'); so_put(&so, 'C');
    so_u16(&so, 1); so_u16(&so, count);
    for (u32 k = 0; k < count; k++) {
        u32 h = ((volatile u16 *)c->savelist)[k], cn = 0;
        const volatile u8 *d = 0;
        if (h && h < c->next) {
            u32 off = ((volatile u32 *)c->table)[h];
            volatile u8 *e = (volatile u8 *)(c->pool + off);
            cn = e[0] | ((u32)e[1] << 8);
            d = e + 2;
        }
        u32 len = d ? encode(d, cn, 0) : 0;
        so_u16(&so, d ? cn : 0); so_u16(&so, len);
        if (d) encode(d, cn, &so);
    }
    /* M2-5 trailer: per-track AT settings (older loaders ignore it). */
    so_put(&so, 'T'); so_put(&so, 'R'); so_put(&so, 'K'); so_put(&so, 'S'); so_u16(&so, 16);
    int at_ok = AT_SET->magic == AT_SET_MAGIC;
    for (u32 i = 0; i < 16; i++) so_put(&so, at_ok ? AT_SET->rec_off[i] : 0u);
    for (u32 i = 0; i < 16; i++) so_put(&so, at_ok ? AT_SET->out_mode[i] : 0u);
    /* F2a: External modulation settings, raw ModTrack records (older loaders stop at TRKS). */
    so_put(&so, 'M'); so_put(&so, 'O'); so_put(&so, 'D'); so_put(&so, 'S');
    so_u16(&so, MOD_TRACKS); so_u16(&so, sizeof(ModTrack));
    volatile ModHead *mh = MODHEAD;
    u32 mc = mh->cfg;
    int mod_ok = mh->magic == MODHEAD_MAGIC && mh->check == ~mc && mc >= 0xC0000000u && mc < 0xC8000000u && !(mc & 31u);
    for (u32 t = 0; t < MOD_TRACKS; t++)
        for (u32 i = 0; i < sizeof(ModTrack); i++)
            so_put(&so, mod_ok ? ((volatile u8 *)&((volatile ModCfg *)mc)->t[t])[i] : 0u);
    /* F5: Note Mod settings, raw ModNote records (older loaders stop at MODS). */
    so_put(&so, 'N'); so_put(&so, 'M'); so_put(&so, 'O'); so_put(&so, 'D');
    so_u16(&so, MOD_TRACKS); so_u16(&so, sizeof(ModNote));
    for (u32 t = 0; t < MOD_TRACKS; t++)
        for (u32 i = 0; i < sizeof(ModNote); i++)
            so_put(&so, mod_ok ? ((volatile u8 *)&((volatile ModCfg *)mc)->nm[t])[i] : 0u);
    u32 done = 0;
    if (so.n && !so.err && (F_WRITE(file, (const void *)so.buf, so.n, &done) || done != so.n)) so.err = 1;
    F_CLOSE(file);
    c->sc_count = count; c->sc_bytes = so.bytes; c->sc_status = so.err ? 3 : 4;
    c->nsave = 0;
}

#define XHEAP_CUR (*(volatile u32 *)S_XHEAP_CUR)   /* stock "extended memory" heap: grows down */
#define XHEAP_FLOOR (*(volatile u32 *)S_XHEAP_FLOOR)
__attribute__((used, retain)) void dump_after_save(const char *path) {
    write_sidecar(path);                            /* first: it belongs to this save */
    if (M4H->magic != DIAG_MAGIC || M4H->r[1] <= 1u) return;
    Out o = {(char *)M4H->r[1], M4H->r[2]};
    u32 summary_from = o.len;
    curve_lines(&o);
    if (CURVES->magic == CURVES_MAGIC) {
        puts_(&o, "SAVE "); for (u32 i = 0; path && path[i] && i < 120u; i++) { char t[2] = {path[i], 0}; puts_(&o, t); }
        puts_(&o, " | sidecar status="); dec(&o, CURVES->sc_status);
        puts_(&o, " curves="); dec(&o, CURVES->sc_count); puts_(&o, " bytes="); dec(&o, CURVES->sc_bytes);
        puts_(&o, " | pool used="); dec(&o, CURVES->used); puts_(&o, " handles="); dec(&o, CURVES->next - 1u);
        puts_(&o, " | ext heap free="); dec(&o, XHEAP_CUR > XHEAP_FLOOR ? XHEAP_CUR - XHEAP_FLOOR : 0u);
        puts_(&o, " (cur="); hex(&o, XHEAP_CUR, 8); puts_(&o, " floor="); hex(&o, XHEAP_FLOOR, 8); puts_(&o, ")\r\n");
    }
    if (INSLOG->magic == INSLOG_MAGIC) {            /* who inserted notes this boot */
        puts_(&o, "INSERTS total="); dec(&o, INSLOG->total);
        puts_(&o, " last rec0="); hex(&o, INSLOG->last_kind, 8); puts_(&o, " by caller:");
        for (u32 i = 0; i < 8 && INSLOG->lr[i]; i++) {
            puts_(&o, " "); hex(&o, INSLOG->lr[i], 8); puts_(&o, "x"); dec(&o, INSLOG->count[i]);
        }
#ifdef BE_REC_WORD_LOG
        if (RECWORD->magic == RECWORD_MAGIC) {      /* recorded melodic notes: stock's +0x14 (expected: nonzero=0) */
            puts_(&o, " | recw n="); dec(&o, RECWORD->n); puts_(&o, " nonzero="); dec(&o, RECWORD->nonzero);
            puts_(&o, " last="); hex(&o, RECWORD->last, 8);
        }
#endif
        puts_(&o, "\r\n");
    }
    volatile u32 *pads = (volatile u32 *)STRIKE_SET->pads;
    if (pads && STRIKE_SET->r[2] == ~(u32)pads && pads[0] == BOOT_GEN()) {   /* Sequence-page late velocity */
        volatile LateStats *l = (volatile LateStats *)(pads + 1);
        puts_(&o, "STRIKE-LATE queued="); dec(&o, l->queued); puts_(&o, " applied="); dec(&o, l->applied);
        puts_(&o, " skip press="); dec(&o, l->s_press); puts_(&o, " vel0="); dec(&o, l->s_vel0);
        puts_(&o, " lookup="); dec(&o, l->s_lookup); puts_(&o, " notfound="); dec(&o, l->s_notfound);
        puts_(&o, " same="); dec(&o, l->s_same);
        puts_(&o, " | last pad="); dec(&o, l->last & 0xFFu); puts_(&o, " vel insert="); dec(&o, (l->last >> 8) & 0xFFu);
        puts_(&o, " settled="); dec(&o, l->last >> 16); puts_(&o, "\r\n");
        volatile ParamLog *pl = (volatile ParamLog *)(l + 1);   /* Step-page parameter edits */
        static const char *const F[3] = {"vel", "prob", "offs"};
        puts_(&o, "PARAM edits="); dec(&o, pl->n);
        for (u32 i = 0; i < 4 && i < pl->n; i++) {
            u32 k = (pl->n - 1u - i) & 3u, a = pl->a[k], b = pl->b[k];
            puts_(&o, " | "); puts_(&o, F[(a & 3u) < 3u ? (a & 3u) : 0]);
            puts_(&o, (a >> 2) & 1u ? " held/selected" : " default");
            puts_(&o, " old="); dec(&o, b >> 16); puts_(&o, " new="); dec(&o, b & 0xFFFFu);
            puts_(&o, " followed="); dec(&o, (a >> 8) & 0xFFu); puts_(&o, " locked="); dec(&o, (a >> 16) & 0xFFu);
            puts_(&o, " already-locked="); dec(&o, a >> 24);
        }
        puts_(&o, "\r\n");
        volatile ToggleLog *t = (volatile ToggleLog *)(pl + 1);  /* Step-page hits */
        volatile HdrLog *hl = (volatile HdrLog *)(t + 1);      /* header buttons (v3.63) */
        puts_(&o, "HDR pages:");
        for (u32 i = 0; i < 8 && i < hl->np; i++) { puts_(&o, " "); hex(&o, hl->pages[(hl->np - 1u - i) & 7u], 2); }
        for (u32 k = 0; k < 2; k++) {
            volatile HdrSnap *sn = &hl->s[k];
            puts_(&o, k ? " | drum" : " | melodic");
            if (!sn->valid) { puts_(&o, " -"); continue; }
            puts_(&o, " page="); hex(&o, sn->page, 2); puts_(&o, " cfg="); dec(&o, sn->cfg_ok);
            puts_(&o, " nm_slot="); hex(&o, sn->nm_slot, 1); puts_(&o, " out=");
            for (u32 i = 0; i < 6; i++) { char c[2] = {sn->out_c[i], 0}; puts_(&o, c); hex(&o, sn->out_id[i], 4); puts_(&o, i < 5 ? "," : ""); }
            puts_(&o, " applied=");
            for (u32 i = 0; i < 6; i++) { char c[2] = {sn->app_c[i], 0}; puts_(&o, c); hex(&o, sn->app_id[i], 4); puts_(&o, i < 5 ? "," : ""); }
        }
        puts_(&o, "\r\n");
        puts_(&o, "TOGGLE presses="); dec(&o, t->presses); puts_(&o, " toggles="); dec(&o, t->calls);
        puts_(&o, " adds="); dec(&o, t->add); puts_(&o, " made="); dec(&o, t->add_ok);
        puts_(&o, " not-made="); dec(&o, t->add_fail); puts_(&o, " removes="); dec(&o, t->removes);
        puts_(&o, " inserts="); dec(&o, t->inserts); puts_(&o, " defaults-filled="); dec(&o, t->filled);
        if (t->add_fail) {
            puts_(&o, " | last not-made: step "); dec(&o, t->last_fail & 0xFFu);
            puts_(&o, " drum "); dec(&o, (t->last_fail >> 8) & 0xFFu);
            puts_(&o, " inserts during it "); dec(&o, t->last_fail >> 16);
        }
        puts_(&o, "\r\n");
    }
    volatile ModHead *mh = MODHEAD;
    if (mh->magic == MODHEAD_MAGIC) {               /* F2b: what the Mod Matrix hooks saw */
        puts_(&o, "MX mx_ctx="); hex(&o, mh->mx_ctx, 8);
        puts_(&o, " build v="); hex(&o, mh->dbg_build_v, 8); puts_(&o, " ctx="); hex(&o, mh->dbg_build_ctx, 8);
        puts_(&o, " | last edit/event v="); hex(&o, mh->dbg_ev_v, 8); puts_(&o, " ctx="); hex(&o, mh->dbg_ev_ctx, 8);
        puts_(&o, " type|key<<16="); hex(&o, mh->dbg_ev_tk, 8);
        puts_(&o, " | builds="); dec(&o, mh->dbg_n & 0x3FFu); puts_(&o, " edits="); dec(&o, (mh->dbg_n >> 10) & 0x3FFu);
        puts_(&o, " events="); dec(&o, mh->dbg_n >> 20); puts_(&o, "\r\n");
    }
    d0_lines(&o);
#if defined(BE_SYNTH_UI) && !(defined(BE_NO_ANALOG) && defined(BE_NO_DRUMS))   /* S6c: either synth */
    {   /* S6a (X6): the synth UI's ANALOG line, from its entry table (slot 1); the block is full here */
        u32 len = o.len;
        ((void (*)(char *, u32 *, u32))((BE_SYNTH_UI + 4u) | 1u))(o.buf, &len, BUF_BYTES - SCRATCH_BYTES - 64u);
        o.len = len;
    }
#endif
    LOADREQ->req++; LOADREQ->magic = D0_MAGIC;      /* each save reports the stretch since the last one */
    puts_(&o, "# saved: "); counters(&o);
    puts_(&o, " at ms "); dec(&o, TICK_MS); puts_(&o, "\r\n");
    M4H->r[2] = o.len;
    if (LOADREQ->hdr_len <= summary_from) {
        /* BE4.47 R3: the first save of a boot writes the boot's line (BENTO_CRASHES.log) and header (BENTO_SAVES.log),
         * and so does any later save that finds one of them gone (deleted on the card since): append mode creates a
         * missing file (stock's f_open, FA_OPEN_APPEND on FR_NO_FILE: 0x08120776 -> 0x08120538), so a new file starts
         * with this boot's line or header, never with a bare summary. Still the one card access: right after stock's
         * own project write, from its task; nothing is written at boot. */
        int first = LOADREQ->hdr_gen != M4H->r[0];
        int hist = first || missing(HIST), head = first || missing(SAVES);
        LOADREQ->hdr_gen = M4H->r[0];
        if (hist) history(first ? "boot" : "fresh"); /* one short line per boot (and one for a new file) */
        if (head) saves_append(0, LOADREQ->hdr_len); /* this boot's header */
    }
    saves_append(summary_from, o.len);
    /* v3.68: nothing longer. Copying the old log and writing up to 256 KB from the UI task
     * left half-written files (BENTO_DIAG_prev.log dated 1969 on BE3.65 and on the features-off
     * build) and a save-time restart, and chkdsk found the card's bitmap damaged. BENTO_DIAG.log
     * is now only written with the opt-in LOG_LIVE word, which the tests use. P0 (1.7.1, entries2 review, M): there the
     * save path, and so this function, runs on the pcmStreamer task (stock's save, called from its dispatcher), poll() and init()
     * on defaultTask; the addresses in this file's older comments are 1.6.x's (the code takes every address from the table). */
    if (LOG_LIVE == LOG_LIVE_MAGIC) flush();
}

/* Replaces `bl 0x08101c78` at 0x08114b10 in the defaultTask loop. */
__attribute__((used, retain)) void m4_tick(u32 a, u32 b) {
    FN(S_M4_BL_TARGET, orig_fn)(a, b);
    poll();
#if defined(BE_SYNTH_UI) && !(defined(BE_NO_ANALOG) && defined(BE_NO_DRUMS))   /* S6c: either synth */
    ((void (*)(void))(BE_SYNTH_UI | 1u))();         /* S6a: synth UI tick (entry slot 0): keys, handshake, tables */
#endif
}
