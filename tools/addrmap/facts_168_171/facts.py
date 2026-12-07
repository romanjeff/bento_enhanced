# SPDX-License-Identifier: GPL-3.0-or-later
"""Verified facts for 1.6.8 -> 1.7.1 (docs/plan-171-port.md). Only measured values; decisions are marked as such.

FACTS / REVIEWED / HINTS work as in facts_161_168 (tools/addrmap/README.md). In addition:
NEW: entries that do not exist in stock_168 (gen_table.py adds them to the drafted table with status "new"; it checks
`orig` against the image, a NAME_SHA const against sha256(NAME .. NAME_END), and writes their fingerprints like any other).
    "NAME": dict(kind="code" | "data" | "ram" | "const" | "ours" | ..., value=..., evidence="...", note="...", orig="hex")
STRIP_OLD_EVIDENCE: a REVIEWED entry without its own note keeps stock_168's note text but not its bracketed
"[reviewed: ...]" / "[verified: ...]" parts, which name 1.6.8 addresses.

P0 (2026-12-05, Claude for Jeff): the black box (core + bbox) on 1.7.1. Evidence: the reviews in scratch
evidence/171/p0 (diag-probes, events, memory, bbox-sites, layout-build), each re-measured by a skeptic. Labels: M =
measured on stock 1.7.1 (sha 565ae126...), decision = a P0 decision (D1 .. D6 in docs/plan-171-port.md, P0 section).
"""

FACTS = {
    "REG_KEYS": (538, "fact", "M: REG_BUILD 0x0816CA24 movw r0,#0x4340 = 538 x 32 (1.6.8 498); emulated builder: 391 entries, keys 0x002..0x1F1 unchanged, new 0x1F2..0x219"),
}

STRIP_OLD_EVIDENCE = True

# D1: the M7 stack and heap end move down 0xF40 (stock's stack moved up into 1.6.8's slice).
_SHIFT = ("decision D1: stock's M7 stack top 0x2404EA88 and heap end 0x2404AA88 move down 0xF40 together (build.py "
          "m7_stack_move: all 12 literals or none); 0xF40 keeps the heap size 0 mod 16 as stock (0x290A0) and the stack bottom's "
          "32 B line phase (memory review + skeptic, M: unicorn reset with all 12 words patched reaches main with sp = the new top, "
          "no write at or above it)")

REVIEWED = {
    # ======== P0 layout (layout-build review; placement per decision D2) ========
    "APPEND_FROM": dict(value=0x081C5A00,
                        note="first appended block (1.7.1: the M7 C code, then the hold input hook, COND_UI and the M4 blocks), "
                             "after stock's image end (SIZE)",
                        evidence="M: stock 1.7.1 ends 0x081C59B4 (SIZE 0x1859B4); next 0x100 boundary; the only image word valued in "
                                 "0x081C59B4..0x081C5A00 is 0x08100568 = 0x081C59B4 (the M4 image's flash end); words valued in "
                                 "[0x081C5A00, 0x081E0000): APPEND_WINDOW_WORDS (14, instruction encodings / packed data), no movt "
                                 "#0x081C/#0x081D (layout-build scan171.py, appwords.py, movt.py; skeptic re-measured)"),
    "M7_TRAMP": dict(value=0x080D8400,
                     note="M7 trampolines (1 KB) in stock's M7 zero gap (bank 1, window A's start: decision D2)",
                     evidence="M: M7 .data LMA ends 0x080D82D4 (M7_DATA_END), 0x080D82D4..0x080E0000 all zero, no image word valued "
                              "in 0x080D8400..0x080D8900 except 0x081BC488 (packed data, not read by a PC-relative load); decision "
                              "D2: in bank 1 so poly_at's bcond_w (T3, +-1 MB) reaches it from POLY_SITE 0x08064706 (P1); MPU R4 "
                              "0x08000000 1 MB write-through executable"),
    "M7_CODE": dict(value=0x081C5A00,
                    note="M7 C code (0x4400 slot), first block of the append run in flash bank 2 (decision D2)",
                    evidence="= APPEND_FROM (build.py layout_packed checks it); M: unicorn MPU_SETUP 0x08050B20: MPU_CTRL 0x5 "
                             "(PRIVDEFENA), nothing covers 0x08100000..0x081DFFFF (default map: Code, executable while privileged; "
                             "skeptic: no CONTROL write sets nPRIV); keystone b.w/bl from 0x0804xxxx..0x080Dxxxx to 0x081Cxxxx decode "
                             "back exact (T4 +-16 MB); 1.6.8 full m7.elf 15,224 B"),
    "M7_LIMIT": dict(value=0x081C9E00, note="end of our M7 C code slot (0x4400 = 17,408 B)",
                     evidence="M7_CODE + 0x4400 (2,184 B over 1.6.8's full 15,224 B)"),
    "CTRL_INPUT": dict(value=0x081C9E00,
                       note="hold shortcuts: M7 pad input hook (0x200 slot, after M7_LIMIT in the bank-2 run)",
                       evidence="M7_LIMIT; 1.6.8 m7_controls_input 296 B; the hook runs in the main loop after MPU_SETUP (bank 2 "
                                "executes through the default map); check_ctrl_placement / check_layout bound it"),
    "CTRL_STARTUP": dict(value=0x080D8800,
                         note="clean-start stub (BE4.47, core) + hold state init: 0x100 slot in bank 1 (decision D2)",
                         evidence="M7_TRAMP + 0x400; decision D2: the stub runs in the reset handler before stock's MPU_SETUP, so "
                                  "it stays in bank 1 (the bootloader's MPU / cache state is unmeasured; 1.6.8 ran it from bank 1 "
                                  "0x080DF800); M: zero in the base (window check above); CTRL_STARTUP_SITE 0x080404B6 b.w reaches it"),
    "M7_DSP": dict(value=0x080D8900,
                   note="DSP window A (hot DSP, P4) in the M7 zero gap above our bank-1 slots (1.7.1)",
                   evidence="CTRL_STARTUP + 0x100 (decision D2: 30,464 B to M7_DSP_LIMIT); M: 0x080D82D4..0x080E0000 all zero; "
                            "P4 must give check_dsp_assumptions a per-base alignment / guard (0x080D8900 is not 4 KB aligned)"),
    "M7_DSP_LIMIT": dict(value=0x080E0000, note="end of DSP window A (the disk-mode image starts here)",
                         evidence="M: the disk-mode image starts at 0x080E0000 (match.py segments: 0x080E0000..0x080F8E7C)"),
    "DSP_WINDOW_WORDS": dict(value=(0x080885EC, 0x080F6F3C, 0x081BA138, 0x081BDA0C),
                             note="image words whose value falls in DSP window A, none of them a literal",
                             evidence="M (P0 implementer, aligned scan of [0x080D8900, 0x080E0000)): 0x080885EC = mov.w r8,#0xd "
                                      "(as 1.6.8's 0x0808586C); 0x080F6F3C / 0x081BA138 / 0x081BDA0C: packed data (layout-build "
                                      "appwords.py: none read by a PC-relative load); 0x081BC488 (layout-build's fifth word) is "
                                      "valued below 0x080D8900, in our bank-1 slots"),
    "M7_DATA_END": dict(value=0x08040568, orig="d4820d08",
                        evidence="M: M7 startup copy table: ldr r0,[0x08040568] at 0x08040488 = 0x080D82D4 = LMA 0x080D8104 + 0x1D0 "
                                 "(.data 0x24000000..0x240001D0, copy at 0x0804044C); 0x080D82D4..0x080E0000 all zero"),
    # ======== P0 RAM: our slice above the moved M7 stack (memory + layout-build reviews; D1) ========
    "D2_SLICE": dict(value=0x2404DB80,
                     note="our reset-surviving shared RAM (1.7.1: AXI 0x2404DB80..0x24050000, 0x2480 B, above the moved M7 stack; "
                          "0x80 aligned: build.py slice_align; the name is 1.6.1's). M7: MPU R1 write-back no-write-allocate; "
                          "M4: MPU R0 Device (-mstrict-align)",
                     evidence="M: unicorn MPU_SETUP: R1 0x24000000 512 KB WB noWA, R2 0x24050000 Device; the two top-down AXI "
                              "allocators (M7 0x0804AFC0, M4 0x08104F6C) start at 0x24080000 and cap at used 0x30000 (floor "
                              "0x24050000); image words valued in [0x2404DB48, 0x24050000): the 6 M7_SP_LITS (patched) + "
                              "OUR_RAM_WORDS; no movt #0x2404; " + _SHIFT),
    "D2_SLICE_END": dict(value=0x24050000, note="end of our slice (M7 MPU R2, Device, starts here; stock's boot check limit)",
                         evidence="M: MPU R2 base 0x24050000 (emulated); BOOT_CHECK_SP_LIMIT 0x080A5AB4 = 0x24050000; the AXI "
                                  "allocators' floor; diag_shared.h uses +0..+0x2000"),
    "RAMCHK_AXI": dict(value=0x2404DB48,
                       note="RAMCHK guard band: AXI from the moved M7 stack top to our slice (56 B)",
                       evidence="= OUR_M7_STACK_TOP (decision D1; full-descending stack: no push writes at or above the initial "
                                "SP; M: emulated reset writes nothing at or above it until our zeroing)"),
    "RAMCHK_AXI_END": dict(value=0x2404DB80, note="end of the guard band (= D2_SLICE)",
                           evidence="D2_SLICE (m4_diag.c static assert RAMCHK_AXI_END == D2_SLICE)"),
    "RAMCHK_D2A": dict(absent=True, value=None, note="1.6.1's RAMCHK block above the M4 stack in D2: none on 1.7.1",
                       evidence="M: M4 vector SP 0x3003B9D8, linker table 0x08100510..1C: 0x3003B9D8, 0x3003A5D8 (bottom); "
                                "0x3003B9D8..0x3003C000 is the M4 reset code's temporary stack; our slice is in AXI"),
    "RAMCHK_D2B": dict(value=0x2404FB80,
                       note="RAMCHK block above the used part of our slice (slice + 0x2000 .. D2_SLICE_END, 0x480 B; printed as 'top')",
                       evidence="D2_SLICE + 0x2000 (check_slice_assumptions and m4_diag.c's static assert require it)"),
    "OUR_RAM_WORDS": dict(value=(0x0805B910, 0x080A3FC8, 0x080AC580, 0x080AC5A0, 0x080AC5C0, 0x080E86B0, 0x0810D028, 0x0811CDB8),
                          note="image words whose value falls in our RAM ranges, M7_SP_LITS excluded (the build patches those): "
                               "instruction encodings, not literals",
                          evidence="M: every aligned word in [0x2404DB48, 0x24050000) but the 6 SP literals: ldr.w/str.w rX,[rY,#0x404] "
                                   "(0x0805B910, 0x080A3FC8, 0x080AC580/5A0/5C0, 0x080E86B0, 0x0810D028) and orr.w (0x0811CDB8); the "
                                   "every-halfword decode's one hit (0x080AC52C -> 0x080AC580) is a literal-pool word after pop "
                                   "{r4-r6,pc} 0x080AC522 (memory + layout-build, skeptic re-measured)"),
    "M7_HEAP_END_LITS": dict(value=(0x08040588, 0x080AB63C, 0x080AB9B0),
                             note="the heap-role literals of M7_HEAP_END (the whole-image set is these + M7_STACK_BOTTOM_LITS)",
                             evidence="M: each holds 0x2404AA88; readers 0x080404A8 reset heap init, 0x080AB618 free() upper bound, "
                                      "0x080AB91A malloc() (every-halfword PC-relative decode; memory skeptic: 1.6.8 schema kept)"),
    "M7_STACK_BOTTOM_LITS": dict(value=(0x08040514, 0x080920F4, 0x080AD458),
                                 note="the stack-bottom literals of M7_HEAP_END (reset MSP bottom, audio-loop canary / DMA lower "
                                      "bound, main's 0xDEADBEEF sentinel)",
                                 evidence="M: each holds 0x2404AA88; readers 0x0804042A reset handler, 0x08091E5A audio loop "
                                          "(STACK_CANARY), 0x080AD132 main (STACK_SENTINEL); with M7_HEAP_END_LITS the value occurs "
                                          "exactly 6 times aligned and 6 times in the raw bytes"),
    "M7_HEAP_END": dict(value=0x2404AA88, note="stock M7 heap end = stack bottom (build.py m7_stack_move moves it: OUR_M7_HEAP_END)",
                        evidence="M: literal count 6 / 6, no movw #0xAA88 / movt #0x2404; reset handler: .bss 0x240001D0..0x24020AA8, "
                                 "heap 0x24020AA8..0x2404AA88 (one free block 0x29FE0), stack 0x2404AA88..0x2404EA88 (16 KB)"),
    "M7_STACK_TOP": dict(value=0x2404EA88, note="stock initial M7 MSP (build.py m7_stack_move moves it: OUR_M7_STACK_TOP)",
                         evidence="M: the vector word 0x08040000; literal count 6 / 6 (M7_SP_LITS), no movw #0xEA88 / movt #0x2404; "
                                  "unicorn reset to main 0x080AD120 arrives with sp = 0x2404EA88"),
    "M7_HEAP_START": dict(value=0x24020AA8, note="M7 heap start (end of .bss)",
                          evidence="M: literal count 8 / 8; reset handler .bss zero 0x240001D0..0x24020AA8 and free-block init at "
                                   "0x24020AA8 (0x080404A6..B4); free() lower bound literal 0x080AB638 (memory, bbox-sites)"),
    # ======== P0 core: MPU, pool, Region (memory + bbox-sites reviews) ========
    "MPU_SETUP": dict(value=0x08050B20,
                      evidence="M: called from main 0x080AD1A0; unicorn run with the HAL stubbed: 15 regions identical to 1.6.8's "
                               "(R1 AXI 0x24000000 512K WB noWA, R2 0x24050000 64K Device, R4 0x08000000 1M WT exec, R8 0xC4000000 "
                               "32M WB noWA, R12 0x081E0000 128K XN, R14 0x3003C000 16K Device), Enable(4) = PRIVDEFENA, R15 free; "
                               "skeptic: byte compare, only the 17 bl offsets differ, HAL functions identical"),
    "MPU_SETUP_END": dict(value=0x08050CF0, evidence="M: end of the literal pool (last literal 0x0300000D at 0x08050CEC)"),
    "MPU_SETUP_SHA": dict(value="2a0fb13f761910b1e671d8b0fb8e15067936457501e6e0f8cda8db88bafc74fe",
                          evidence="M: sha256 of 0x08050B20..0x08050CF0; differs from 1.6.8's only by the 17 bl encodings"),
    "POOL_INIT_FLASH": dict(value=0x080D8264,
                            evidence="M: .data image 0x080D8104 -> 0x24000000 puts 0x080D8264 at POOL_LEFT_RAM 0x24000160: words "
                                     "0x05000000, 0xC1000000 (the only such pair in the image)"),
    "POOL_LEFT_INIT": dict(value=0x05000000, evidence="M: read at POOL_INIT_FLASH"),
    "POOL_CUR_INIT": dict(value=0xC1000000, evidence="M: read at POOL_INIT_FLASH + 4"),
    "POOL_LEFT_RAM": dict(value=0x24000160, evidence="M: literal count 3 / 3 (POOL_LEFT_LITS)"),
    "POOL_CUR_RAM": dict(value=0x24000164, evidence="M: literal count 1 / 1 (POOL_CUR_LITS)"),
    "POOL_LEFT_LITS": dict(value=(0x080A5AD0, 0x080A5B48, 0x080A5DF8),
                           evidence="M: every literal of POOL_LEFT_RAM (read at 0x080A592C boot check, 0x080A5B40, 0x080A5D00 bump)"),
    "POOL_CUR_LITS": dict(value=(0x080A5DFC,), evidence="M: every literal of POOL_CUR_RAM (read at 0x080A5D0E)"),
    "ALLOC_BUMP": dict(value=0x080A5D00,
                       evidence="M: the ext pool bump, 24 B byte-identical to 1.6.8's (same sha); the allocator 0x080A5C00.. matches "
                                "1.6.8's for 120 instructions (masked)"),
    "ALLOC_BUMP_LEN": dict(value=24, evidence="M: ALLOC_BUMP_SHA covers 0x080A5D00..0x080A5D18"),
    "ALLOC_BUMP_SHA": dict(value="47ab21ca7e946522a97a537bc9d3fdccbdb6106b5075451942aeaf786b7d8fdb",
                           evidence="M: sha256 of 0x080A5D00..0x080A5D18 (= 1.6.8's)"),
    "EXT_POOL_END": dict(value=0xC6000000,
                         evidence="M: POOL_LEFT_INIT + POOL_CUR_INIT; literal count 1 / 1 (0x081C58B8, M4 .data next to "
                                  "0xC8000000 / 0x24080000; 1.6.8 0x081B6D7C)"),
    "REGION": dict(value=0xC5FFC000, note="M1 state Region: top 16 KB of the M7 ext pool (v3.70)",
                   evidence="EXT_POOL_END - M1_REGION_RESERVE 0x4000; M: no image word in [0xC5FF0000, 0xC6000000), no movt "
                            "#0xC5xx; under M7 MPU R8 (WB) and M4 R3 (WB)"),
    "PROBE_SCRATCH": dict(value=0xC5FF0000, note="M7 memory price check scratch, 8 x 32 B below the Region",
                          evidence="M: as REGION (no image word or movt into [0xC5FF0000, 0xC6000000))"),
    "M4_STACK_BOTTOM": dict(value=0x3003A5D8,
                            note="M4 main stack bottom (the M4 linker table at 0x08100514: vector SP 0x3003B9D8 - 0x1400); "
                                 "check_slice_assumptions keeps our RAM out of it",
                            evidence="M: 0x08100510..1C = 0x3003B9D8, 0x3003A5D8, 0x3003B9D8, 0x3003B9D8; 0x3003A5D8 also at "
                                     "0x08100588 / 0x0810169C / 0x08117070 / 0x0819551C (bbox-sites; layout skeptic)"),
    "VERSION_STR": dict(value=0x0819AA48, orig="312e372e31000000",
                        note="version string slot (boot label copies 6 bytes; also %s-cont-%d)",
                        evidence="M: '1.7.1' + 3 NULs, the only '1.7.1' in the image; '%s-cont-%d' follows at 0x0819AA50; two "
                                 "literals (0x0813442C, 0x0816B8AC): snprintf at 0x08134414 and the boot label 0x0816B86C"),
    # ---- core: clean-start stub site in the M7 reset handler ----
    "CTRL_STARTUP_SITE": dict(value=0x080404B6, orig="24482449", note="M7 startup: two literal loads (init array bounds)",
                              evidence="M: reset handler 0x080403CC..0x08040500 byte-identical to 1.6.8 except the bl to SystemInit; "
                                       "the site follows .data copy, .bss zero and heap init; stub_emu.py: the clean-start stub with "
                                       "the stack move applied zeroes its range, pushes below it, 20 constructors run (bbox-sites)"),
    "CTRL_STARTUP_LITS": dict(value=(0x080ADFBC, 0x080AE00C),
                              evidence="M: the words the two site loads read (pool 0x08040548 / 0x0804054C): the init array, 20 "
                                       "entries (1.6.8: 19)"),
    # ======== P0 bbox: the black box's M4 hooks (bbox-sites review) ========
    "SAVE_WRITE_SITE": dict(value=0x08133604, note="project writer PROJECT_WRITE 0x081334E0: bl FILE_WRITER (diagnostics dump hook)",
                            evidence="M: bl FILE_WRITER (00f0dafa) with r0 = [sp,#8] = the path (no other store to [sp,#8]), r1 = "
                                     "sp+0x14, r2 = r5 = the writer's r1, r3 = [sp,#0xc]; returns to mov r5,r0. The function changed "
                                     "(path in [sp,#8] not r8, bl 0x0817F30C added) but the call FILE_WRITER(path, obj, r2, r3) is "
                                     "the same, so the dump stub holds; build.py re-checks the bl target. New FILE_WRITER callers "
                                     "(/Plugins/loaded.xml 0x0817D632, index.xml 0x0817E7D4) are not hooked"),
    "FILE_WRITER": dict(value=0x08133BBC, note="stock file writer (path, obj, buf, chunk)",
                        evidence="M: = 1.6.8 0x0813184C for its whole body (64 instructions masked: 0 diffs); FIL still 0x58 B "
                                 "(memset 0x58 before f_open 0x081223AC), reads no stack argument"),
    "M4_BL_TARGET": dict(value=0x08101D20, note="the defaultTask loop's per-tick function (m4_tick calls it first)",
                         evidence="M: moved from 1.6.8 0x08101C78; 96 instructions identical (masked); takes (r0, r1) only"),
    "M4_BL_SITE": dict(value=0x08116AB4, orig="ebf734f9", note="defaultTask loop: bl to the per-tick function",
                       evidence="M: byte context identical to 1.6.8 0x08114E7C apart from bl offsets and literals: mov r1,r5; mov "
                                "r0,r6; bl 0x08101D20; then r0-r3 are set again before use and the result is not read"),
    # ======== P0 diag probes: stock state the black box reads (diag-probes review) ========
    "AUDIO_DMA_EVENTS": dict(value=0x2401F01C,
                             evidence="M: main audio loop object 0x2401F000 (ldr r0 at 0x080AD4F6, bl 0x08091E40) + 0x1C: ldr r5,[r0,#0x1c] "
                                      "at 0x08091E68; writer DMA callback 0x08092280 (bic #1; adds #2; [orr #1]) = 1.6.8 0x0808EE20, so "
                                      ">> 1 = events"),
    "PANEL_BOOTED": dict(value=0x2401ED82, note="Controller word: nonzero right after it boots (panel frame + 0x42)",
                         evidence="M: frame = pad receiver object 0x2401C940 (ldr r0 at 0x08091F80, bl PAD_RECEIVER 0x08090DA0) + 0x2400 "
                                  "(add.w r5,r0,#0x2400 at 0x08090DA4; 1.6.8 +0x1328); +0x42 read by 0x080A8B60 (ldrh.w [r0,#0x42]); "
                                  "frame class unchanged (reset 0x080903E0 / ctor 0x08090400 clear 0x48 B from +8; 1.7.1 copy "
                                  "0x080A3320 = 1.6.8 0x0809EA20). The draft's 0x2401DCAA was wrong"),
    "PANEL_CRC": dict(value=0x2401ED8C, note="panel frame + 0x4C",
                      evidence="M: frame 0x2401ED40 + 0x4C, the last word of the 0x48-byte packet copy (1.7.1 0x080A3320); no direct "
                               "accessor in either image, layout carried from 1.6.8"),
    "PANEL_TYPE": dict(value=0x2401ED48, note="frame type: 3 = panel data (panel frame + 8)",
                       evidence="M: PACKET_VALID 0x080A8E60 ldrb r0,[r0,#8] (= 1.6.8 0x080A35A0); receiver 0x08090DC2 ldrb.w "
                                "r2,[obj+0x2000,#0x408]; cmp r2,#3"),
    "PANEL_BUTTONS": dict(value=0x2401ED50, note="panel frame + 0x10",
                          evidence="M: button test 0x080A8BAA ldrh r2,[r0,#0x10] (= 1.6.8 0x080A334A); frame as PANEL_BOOTED"),
    "LOAD_RING": dict(value=0x100451BC, note="stock's audio load ring object, through the alias the M7 writes it by",
                      evidence="M: *PRODUCER_GLOBAL + 0x51BC: render scope 0x08090440 ldr.w r8,=0x2401C92C; ldr r0,[r8]; bl "
                               "0x08085A20 (movw r0,#0x51bc; adds; bl 0x080588A0); the object comes from 0x08085CA0 (ldr "
                               "r0,=0x10040000), stored to 0x2401C92C at 0x080AD390; ring code 0x080588A0 = 1.6.8 0x08056EC0. "
                               "I: no other writer of PRODUCER_GLOBAL (not checked, as on 1.6.8)"),
    "CTRL_LINK": dict(value=0x2401F510, evidence="M: literal count 7 / 7; ldr r0,=0x2401F510 at 0x0804A460 -> b.w 0x08084260 (rx); "
                                                 "link code 0x08084260..0x08084700 = 1.6.8 0x08081520.. except the SPI1_HANDLE literal"),
    "SPI1_HANDLE": dict(value=0x2401FEA0, evidence="M: literal count 7 / 7; 0x08049B92 ldr r0,=0x2401FEA0 -> b.w 0x0804A480 "
                                                   "(HAL_SPI_TransmitReceive_DMA: [ip,#0x80] Lock, [ip,#0x81] State)"),
    "PASS_TIMER": dict(value=0x2401F358, evidence="M: literal count 1 / 1 (0x08059D38); its user 0x08059CE0 = 1.6.8 0x080582E0 "
                                                  "instruction for instruction (+4 last)"),
    "AUDIO_BLOCK_STATS": dict(value=0x2401F6B8, evidence="M: literal count 1 / 1; ldr.w sb,=0x2401F6B8 at 0x08091E72, sb not reassigned "
                                                         "in the loop; same fields and order as 1.6.8"),
    "AUDIO_GAP_STATS": dict(value=0x2401F6D8, evidence="M: literal count 2 / 2 (0x08092118, 0x08092274); same loop, same fields"),
    "LOAD_RING_VALUES": dict(value=0x8, evidence="M: ring code 0x080588A0: uxtb r2,idx; add.w r2,lr,r2,lsl #2; vstr s13,[r2,#8] 0x08058914"),
    "LOAD_RING_IDX": dict(value=0x408, evidence="M: same code: ldr.w r3,[lr,#0x408] 0x080588FC; adds #1; str.w 0x08058918 (unmasked)"),
    "LOAD_RING_START": dict(value=0x414, evidence="M: same code: ldr.w r1,[r0,#0x414] 0x080588A2, str.w CYCCNT [lr,#0x414] 0x080588B8"),
    "LINK_TX": dict(value=0x190, evidence="M: CTRL_LINK tx 0x080844E0: ldr/str [r4,#0x190] 0x0808451E/26"),
    "LINK_RX": dict(value=0x194, evidence="M: rx 0x08084260 (r5 = 0x2401F510): ldr/str [r5,#0x194] 0x08084288/92"),
    "LINK_BAD": dict(value=0x19C, evidence="M: rx: ldr/str [r5,#0x19c] 0x080842A8/B4 when PACKET_VALID 0x080A8E60 fails"),
    "LINK_VERSION": dict(value=0x1A2, evidence="M: rx: ldrh r3,[r4,#0xc]; strh.w r3,[r5,#0x1a2] 0x0808429C"),
    "SPI_STATE": dict(value=0x81, evidence="M: HAL_SPI_TransmitReceive_DMA 0x0804A480: ldrb.w [ip,#0x81] 0x0804A48E, strb.w #5 0x0804A4C4"),
    "PASS_TIMER_LAST": dict(value=0x4, evidence="M: 0x08059CEA str r3,[r2,#4], r2 = PASS_TIMER (= 1.6.8 0x080582EA)"),
    "AUDIO_BLOCK_WRONG_HALF": dict(value=0x4, evidence="M: main audio loop 0x08091E40: ldr/str [sb,#4] 0x080921EA/F0"),
    "AUDIO_BLOCK_HEAD": dict(value=0xC, evidence="M: same loop: ldr.w [sb,#0xc] 0x0809205A/64, str.w 0x080921A4"),
    "AUDIO_BLOCK_HEAD_WRONG": dict(value=0x18, evidence="M: same loop: ldr/str [sb,#0x18] 0x080921F8/0x08092202"),
    "AUDIO_GAP_MAX": dict(value=0x8, evidence="M: same loop, gap stats: ldr/str [r1,#8] 0x08092024/2A"),
    "AUDIO_GAP_UNDER": dict(value=0xC, evidence="M: same loop: [r2,#0xc] 0x08092036/3A"),
    "AUDIO_GAP_OVER": dict(value=0x10, evidence="M: same loop: [r2,#0x10] 0x08092212/16"),
    "AUDIO_GAP_TIMEOUTS": dict(value=0x14, evidence="M: same loop: [r2,#0x14] 0x08092246/4A"),
    "AUDIO_GAP_POLLS": dict(value=0x18, evidence="M: same loop: [r3,#0x18] 0x080921C0/C8"),
    "AUDIO_GAP_WAITS": dict(value=0x1C, evidence="M: same loop: [r3,#0x1c] 0x080921BA/BE"),
    # ======== P0 events: the event ids the black box reads (events review). Only the M4 UI ids (UI_POST) shifted +2
    # in 0xB9..; the M7 / link ids did not ========
    "EV_PAD_PRESS": dict(value=0xAC, evidence="M: pad receiver 0x08090DA0 movs r3,#0xac at 0x080910FA; 0x0809A6C0 cmp r3,#0xac; "
                                              "pad router tbh case 0xAC -> 0x08088FC0"),
    "EV_PAD_RELEASE": dict(value=0xAD, evidence="M: pad receiver movs r3,#0xad at 0x08090F3E; 0x0809A6C4 cmp r3,#0xad; router case 0xAD"),
    "EV_PAD_PRESSURE": dict(value=0xAE, evidence="M: pad receiver mvn r3,#0x51 at 0x08090EEE; pad router 0x08088D60 subs r3,#2; cmp "
                                                 "r3,#0xae (0x08088D7A); case 0xAE -> 0x0808930E, the post at LIVE_SITE 0x0808936A"),
    "EV_VOICE_PRESSURE": dict(value=0x0E, evidence="M: pad router case 0xAE: movs r2,#0xe 0x0808933C, BUS_POST at LIVE_SITE 0x0808936A; "
                                                   "External handler cmp #2 / #3 0x08064700/04, bne.w POLY_SITE 0x08064706"),
    "EV_TRACK_NOTE_ON": dict(value=0x02, evidence="M: External handler cmp r3,#2 at 0x08064700; BUS_POST producers e.g. 0x080875C4"),
    "EV_TRACK_NOTE_OFF": dict(value=0x03, evidence="M: External handler cmp r3,#3 at 0x08064704; BUS_POST producers e.g. 0x08087902"),
    "EV_OBJ_NOTE_ON": dict(value=0xB9, evidence="M: M4 producer movs r1,#0xb9 at 0x08130084 -> post 0x0810D608; M7 consumer cmp r3,#0xb9 "
                                                "at 0x0805F1E0, case 0x0805F2E0 posts MIDI 0x5B"),
    "EV_OBJ_NOTE_OFF": dict(value=0xBA, evidence="M: M4 producer movs r1,#0xba at 0x0813004E; M7 cmp r3,#0xba at 0x0805F1E4, case "
                                                 "0x0805F2A0 posts MIDI 0x5C"),
    "EV_MIDI_NOTE_ON": dict(value=0x5B, evidence="M: M4 MIDI task cmp r5,#0x5b at 0x08105480; subs r5,#0x5b 0x08105488; cmp #8; MIDI_JT "
                                                 "0x08105494[0] (status 0x90); M7 producer movs r3,#0x5b 0x0805F2FA"),
    "EV_MIDI_NOTE_OFF": dict(value=0x5C, evidence="M: cmp r5,#0x5c at 0x08105484; MIDI_JT[1] (status 0x80); M7 movs r3,#0x5c 0x0805F2B6"),
    "EV_MIDI_BEND": dict(value=0x5D, evidence="M: MIDI_JT[2] = 0x08105351 (status 0xE0); M7 forwarder tbh case 0x5D 0x0809091E"),
    "EV_MIDI_CC": dict(value=0x5E, evidence="M: MIDI_JT[3] (status 0xB0); M7 producer movs r2,#0x5e 0x08086D2E"),
    "EV_MIDI_POLY_AT": dict(value=0x5F, note="MIDI-out poly pressure: ours, in an unused MIDI_JT slot",
                            evidence="M: MIDI_JT[4] = 0x081054BF = M4_LOOP (unused in stock); M7 forwarder 0x080905B4 sends it to "
                                     "the default path 0x08090806 -> ring post"),
    "EV_MIDI_CHAN_AT": dict(value=0x60, note="MIDI-out channel pressure: ours, in an unused MIDI_JT slot",
                            evidence="M: MIDI_JT[5] = M4_LOOP (unused in stock); forwarder default as 0x5F"),
    "EV_MIDI_RT_FIRST": dict(value=0x61, evidence="M: MIDI_JT[6] (status 0xF8); M7 producer movs r3,#0x61 0x0806FC2A"),
    "EV_MIDI_RT_LAST": dict(value=0x63, evidence="M: MIDI_JT[8] (status 0xFC); bound cmp r5,#8 at 0x0810548A; M7 movs r3,#0x63 0x0806FAE8"),
    "MIDI_RING_RD": dict(value=0x2340,
                         note="M7 -> M4 MIDI ring object (h_ring's obj): read index, M4-written (alone in its cache line: I, the "
                              "object is allocated at runtime; its 32 B alignment is inferred from the ctor layout)",
                         evidence="M: M4 reader add.w r4,sl,#0x2000; ldr.w r3,[r4,#0x340] 0x08105428/2C; advance add.w r0,sl,#0x2340 "
                                  "0x08105478; M7 ctor add.w r7,r4,#0x2340 at 0x08085D36; entries +0x21C0 + 24 x (i & 0xF) end at "
                                  "+0x2340; next field +0x2380; the only two add.w #0x2340 in 1.7.1"),
    "MIDI_RING_WR": dict(value=0x2360, note="M7 -> M4 MIDI ring object: write index (M7)",
                         evidence="M: H_RING_SITE 0x08085C60: add.w ip,r0,#0x2000; ldr.w r3,[ip,#0x360]; movw r0,#0x2360 at 0x08085C8E; "
                                  "M4 reader ldr.w r2,[r3,#0x360] at 0x081054C6"),
    # ======== P0 trace (2026-12-05): the four M7 entry trampolines (build.py M7_HOOKS, m7_diag.c h_*), each
    # replaying the 4 bytes it replaces and resuming at site + 4. Measured on stock 1.7.1 against 1.6.8
    # (scratch p0/trace: tdis.py, xref.py, fdiff.py masked compare, lc.py literal counts). No branch in the
    # image targets site + 2 or site + 4 of any of the four (xref.py brute-force bl / b.w scan), so the
    # 4-byte b.w and the replayed instruction are safe.
    "H_INPUT_SITE": dict(
        value=0x0805B420, orig="2de9f043",
        note="MIDI input handler entry (h_input trampoline)",
        evidence="engine input handler entry (1.6.8 0x08059960): push.w {r4-r9,lr} (the replayed prologue), "
                 "ldr r3,[r1,#8]; sub sp,#0x24; mov r4,r1; mov r7,r0; adds r5,r3,#2; ldrb r2,[r1] identical; "
                 "r0 = engine, r1 = event: the queue drain 0x08059C88..0x08059CCC (= 1.6.8 0x08058288, same "
                 "code) copies entry engine+0x2C80+24*(rd&0x3F) to sp+0x20, mov r0,r8; add r1,sp,#0x20; bl at "
                 "0x08059CBA; the other caller is the b.w thunk 0x0805A000 (9 bl, all in the pad receiver, "
                 "events 0x8F/0x90/0x91, as 1.6.8 0x080585E0). Pad events reach it through the engine queue "
                 "post 0x0805B080 (= 1.6.8 0x080595C0, same code: 64 x 24 B at +0x2C80, wr +0x32A0) from "
                 "PAD_RECEIVER 0x08090DA0 with r0 = [fp,#0x8d0] (1.6.8 +0x8c8): event zeroed by 0x080A6680, "
                 "ev[0] byte = 0xAC (0x080910FA) / 0xAD (0x08090F3E) / 0xAE (mvn #0x51, 0x08090EEE), ev[2] = -2, "
                 "ev[3] = pad r7, ev[4] = new pressure (press: r4, pressure: ldrh [r6], release: 0), the "
                 "layout h_input reads (type ev[0]&0xFF, pad ev[3] < 16, raw ev[4]&0xFFFF). Body vs 1.6.8 "
                 "(masked, 0x0805B420..0x0805B7F0 vs 0x08059960..0x08059D10): the same dispatch (ev[2] == -2 "
                 "-> 0x8F/0x90/0x91/0x0A/0x3E cases, else 0x3E key case, else BUS_POST 0x080A41A0 with "
                 "engine+0x7190); diffs are engine field offsets (0x8000+0xBEA -> 0x9000+0x462, key table "
                 "0x8CB2 -> 0x952B), key bound 0x1F2 -> 0x21A (movw #0x219; bls) and new cases (0x214/0x215) "
                 "past the old end: none read by h_input"),
    "H_SEND_SITE": dict(
        value=0x080678A8, orig="8c4630b5",
        note="msg_send body (h_send trampoline)",
        evidence="msg_send 0x080678A0 (1.6.8 0x08065B20): ldr.w r3,[r0,#0x600]; cmp r3,#0x3f; bhi 0x080678E0 "
                 "(bx lr); then the site mov ip,r1; push {r4,r5,lr} (replayed, lr still the caller's: the "
                 "trampoline's mov r2,lr gives h_send the caller), returns to 0x080678AC; 0x080678A0..0x080678E2 "
                 "identical to 1.6.8 apart from the bhi target (queue count +0x600, 64 x 24-byte entries); "
                 "147 callers, 144 bl + 3 b.w tail calls (1.6.8 143 + 3; through a tail call h_send logs the outer "
                 "caller), r0 = queue, r1 = event"),
    "H_RING_SITE": dict(
        value=0x08085C60, orig="00f5005c",
        note="M7->M4 ring post entry (h_ring trampoline)",
        evidence="ring post entry (1.6.8 0x08082F20): add.w ip,r0,#0x2000 (replayed); ldr.w r3,[ip,#0x360]; "
                 "and #0xf; entry +0x21C0 + 24 x (wr & 0xF); movw r0,#0x2360 at 0x08085C8E; b.w 0x080A6660 "
                 "(dsb; [r0] += 1, = 1.6.8 0x080A10A0); identical to 1.6.8 apart from that b.w target; returns "
                 "to 0x08085C64; one caller, bl at 0x08090816 (MIDI forwarder default path, add r1,sp,#0x10; "
                 "ldr.w r0,[r8]), as 1.6.8 0x0808D676: r0 = ring object, r1 = event"),
    "H_CONSUME_SITE": dict(
        value=0x08067840, orig="d0f80036",
        note="queue read entry (h_consume trampoline)",
        evidence="queue read entry (1.6.8 0x08065AC0): ldr.w r3,[r0,#0x600] (replayed); cmp r3,r1; push {r4,lr}; "
                 "bhi: copies entry r1 (24 B) to r2 and returns 1, else returns 0; 0x08067840..0x08067886 "
                 "identical to 1.6.8 apart from the bhi target; returns to 0x08067844 (the replayed ldr sets no "
                 "flags; the trampoline restores APSR anyway); 71 bl callers (1.6.8 69); r0 = queue, r1 = index "
                 "(h_consume acts on index 0 only), r2 = destination, which the trampoline saves before its "
                 "mov r2,lr and restores before the replay"),
    # ======== P0 entries2 review (2026-12-06): core / bbox entries the generator had accepted (exact / moved) ========
    # Each measured on stock 1.7.1 (sha 565ae126...) from the code with scratch p0/entries2/rx.py (capstone, every-halfword
    # PC-relative decode, bl index). M = measured, I = inferred. Every value re-measured by an independent skeptic (own scripts,
    # scratch sk/): all 19 CONFIRMED; the parts it did not re-measure are marked 'I (not re-measured)' below. Fixer 2026-12-06:
    # AXI_USED's base 0x24001200 (0x080A5CEE) and M4_POOL_CUR's .data init 0x24080000 measured (M).
    # ---- FatFS (bbox card writer: m4_diag.c F_OPEN / F_READ / F_WRITE / F_CLOSE) ----
    "FS_OPEN": dict(value=0x081223AC,
                    evidence="M: 0x081223AA..0x08122DCC (2,594 B: f_open, f_read, f_write, f_close and their local helpers) is "
                             "byte-identical to 1.6.8 0x081204B2..0x08120ED4 (delta 0x1EF8, no PC-relative literal in the run); its "
                             "28 out-of-run callees: 24 with the first 48 bytes identical at the same delta, 4 differ only in bl "
                             "targets / a RAM literal (the diskio driver table 0x30020898, get_fattime's HAL calls, clmt_clust's "
                             "__aeabi_uldivmod). So the FIL layout (I: highest field cltbl +0x50, so 0x54 used; FILE_WRITER memsets 0x58 = m4_diag.c's u32[22]) and the mode "
                             "bits (FA_OPEN_APPEND 0x30) are 1.6.8's; validate 0x081202EE takes no lock (FF_FS_REENTRANT 0, no "
                             "FF_FS_LOCK in f_close). 21 bl callers (I (not re-measured): all rooted in the pcmStreamer task (0x08116AD9, osThreadDef "
                             "0x081A692C) except BitmapFile::SaveToFile 0x0816C750 (defaultTask, also on 1.6.8): the skeptic confirmed only the BitmapFile caller and the pcmStreamer osThreadDef)"),
    "FS_READ": dict(value=0x081226C8, evidence="M: f_read (fp, buf, n, &done) inside FS_OPEN's identical run (1.6.8 0x081207D0 + "
                                               "0x1EF8); 37 callers (I (not re-measured): all pcmStreamer-rooted)"),
    "FS_WRITE": dict(value=0x08122868, evidence="M: f_write (fp, buf, n, &done) inside FS_OPEN's identical run (1.6.8 0x08120970 + "
                                                "0x1EF8): validate, *done = 0 (str r3,[r8]), fp->err +0x31, flag +0x30, fptr +0x38"),
    "FS_CLOSE": dict(value=0x08122BD8, evidence="M: f_close (fp) inside FS_OPEN's identical run (1.6.8 0x08120CE0 + 0x1EF8): "
                                                "f_sync 0x08122A8A, validate, fp->obj.fs = 0"),
    # ---- M4 allocators (m4_diag.c: BUMP_CUR / BUMP_END / the buffer allocation, XHEAP_*, the M7MEM line's m4 pool) ----
    "UI_BUMP_ALLOC": dict(value=0x08104E70,
                          evidence="M: its 19 instructions = 1.6.8 0x08104DB4 but for the error bl target: n rounded up to 32, r0 = old [0x30000050], "
                                   "[0x30000050] = old + n stored BEFORE the compare with [0x3000004C], over -> 'ERROR: No more "
                                   "extended memory: crash' (bl 0x08104E68, 0x081262B0): m4_diag.c's preflight stays required. Free "
                                   "getter 0x08104EAC = [0x3000004C] - [0x30000050] ('CM4 heap remaining'). M4 .data (LMA 0x081C5868 -> "
                                   "0x30000000): cur 0xC6000000, end 0xC8000000 (32 MB SDRAM, as 1.6.8). 48 bl callers (1.6.8: 35); the "
                                   "new ones include the plugin manager's one-shot buffers (0x0817D50A.., 0x0817DADA..: 0x2600, 0x900, "
                                   "0x43800, 0x10000, 0xFF00) and an image buffer checked against the free getter first (0x08170C2E)"),
    "UI_BUMP_CUR": dict(value=0x30000050, evidence="M: literal count 2 / 2, both in UI_BUMP_ALLOC and its free getter (cursor, "
                                                   "advance-only: no other writer); init 0xC6000000; 1.6.8 0x3000004C (+4: the M4 .data "
                                                   "words 0x30000040.. all moved +4)"),
    "UI_BUMP_END": dict(value=0x3000004C, evidence="M: literal count 2 / 2 (UI_BUMP_ALLOC's limit, the free getter); init 0xC8000000"),
    "XHEAP_CUR": dict(value=0x30000048,
                      evidence="M: literal count 2 / 2: allocator 0x08104EC0 (= 1.6.8 0x08104E04, 36 instructions, but for the error bl) new = cur - (round32(n) + "
                               "0x10), fails if [XHEAP_FLOOR] > new; free 0x08104F2C resets it to 0xC1000000 when the list "
                               "(0x30001164) empties; init 0xC1000000"),
    "XHEAP_FLOOR": dict(value=0x30000044, evidence="M: literal count 1 / 1 (the allocator's floor compare); init 0xC0200000"),
    "M4_POOL_CUR": dict(value=0x30000054,
                        evidence="M: literal count 1 / 1: the M4 top-down AXI allocator 0x08104F6C (= 1.6.8 0x08104EB0, 23 instructions identical): "
                                 "used = [M4_POOL_USED] + round32(n), cap 0x30000, cur -= n; init 0x24080000 (floor 0x24050000)"),
    "M4_POOL_USED": dict(value=0x30001168, evidence="M: literal count 1 / 1 (2 readers), the same allocator's used counter"),
    # ---- ticks ----
    "M4_TICK_MS": dict(value=0x3002042C,
                       evidence="M: literal count 2 / 2: HAL_IncTick 0x0811724C ([tick] += byte [0x300000C0], init 1) called "
                                "by the M4 SysTick handler 0x08108052 (vector 0x0810003C, after its bl 0x08123B54) and 0x08116C58 "
                                "(if [r0] == TIM2 0x40000000; names I) (2 callers, as 1.6.8); HAL_GetTick 0x08117264 returns it (61 callers)"),
    "UWTICK": dict(value=0x24020AA0,
                   evidence="M: literal count 2 / 2: HAL_GetTick 0x080441E0 (96 callers, as 1.6.8) and HAL_IncTick 0x08044280 "
                            "([uwTick] += byte [0x240001C8], .data init 1), reached by b.w from the SysTick vector 0x0804BDC1; "
                            "same flash addresses and code as 1.6.8 (1.6.8 literal 0x2401EDB8), only the literal moved (I (not re-measured): .data init 1, end of .bss below M7_HEAP_START)"),
    # ---- M7 memory counters (m7_diag.c d0_publish -> the M7MEM line) ----
    "M7_HEAP_FREELIST": dict(value=0x24000178,
                             evidence="M: literal count 2 / 2 (5 readers): free 0x080AB640 (behind HEAP_FREE 0x080AB60C) and "
                                      "malloc 0x080AB918 (HEAP_MALLOC): the head holds a node address, node +0 next, +4 size, "
                                      "address-ordered best fit with coalescing: d0_publish's walk (G(p) next, G(p + 4) size) holds"),
    "DTCM_USED": dict(value=0x2401B238,
                      evidence="M: literal count 2 / 2: pool allocator 0x080A5BA0 bumps it from 0x20000000 under 0x20000; "
                               "BOOT_CHECK 0x080A58E0 prints it as '  DTCM   %u used, %u free' (0x20000 - it)"),
    "AXI_USED": dict(value=0x24000550,
                     evidence="M: literal count 2 / 2: the same allocator bumps it from 0x24001200 (ldr at 0x080A5CEE) under 0x1A000; BOOT_CHECK "
                              "prints '  AXI    %u used, %u free' (0x1A000 - it) and checks its 0x1000 floor"),
    "SHARED_POOL_LEFT": dict(value=0x2400016C,
                             evidence="M: literal count 2 / 2: the same allocator subtracts from it (cursor 0x24000168 advances); "
                                      "BOOT_CHECK prints '  shared %u used, %u free' (0x200000 - it, it): bytes left"),
    "LINK_REBOOTS": dict(value=0x24000558,
                         evidence="M: literal count 1 / 1 (2 readers): 0x08056A92..0x08056BCC is 1.6.8 0x080550B2.. "
                                  "instruction for instruction ('Controller is in its bootloader; rebooting it' increments it, "
                                  "'... still in its bootloader after %d reboots; leaving it.' when it is 2 (prints 2), then 3), CTRL_LINK 0x2401F510 in the same code"),
    # ---- irq30 profile counters (main_prof: compiled in core, called only by the irq30 stub, off in P0) ----
    "M4_WD_COUNTERS": dict(value=0x3000FC24,
                           evidence="M: literal count 26 / 26 (1.6.8: 23; new kick sites incl. BitmapFile::SaveToFile "
                                    "0x0816C7E8); M4_WD_SUPERVISOR 0x0810A1EC loads it for the check 0x0810A190, = 1.6.8 "
                                    "0x081085C8 but for bl targets: +0xC enable byte, +8 tick++, PcmThread [+0] > 0x1869 (6249), "
                                    "Main [+4] > 0xD04 (3332) time out (main_prof's /6249 and /3333)"),

    # ======== P1 (2026-12-06): poly_cap + poly_at (live External poly AT). Each value measured by a first reviewer and
    # re-measured by a skeptic (scratch wf: P1 reviews; capstone 5.0.7 over stock 1.7.1 565ae126 / 1.6.8 41b30cad); they agreed
    # on every value. Where the skeptic corrected the evidence (POLY_SITE prologue order, the M4 builders' compare) its text is
    # used; the poly cap track registers were re-measured once more by the P1 implementer (build.py note_site_witness, all
    # three bases). The track register per site is not a table field: build.py BASE_SETTINGS note_regs (1.7.1 only).
    "MSG_SEND": dict(value=0x080678A0,
                     note="msg_send(queue, ev): posts an event (MIDI-out queue at engine + 0x7C8)",
                     evidence="M: ldr.w r3,[r0,#0x600]; cmp r3,#0x3f; bhi -> bx lr (silent drop when 64 are queued); mov ip,r1; "
                              "push {r4,r5,lr}; 24-byte copy to r0 + 24 x count; str.w count+1; pop {r4,r5,pc}: 97/97 instructions "
                              "of 0x08067840..+0x100 = 1.6.8 0x08065AC0 but one bl outside the function (0x08067924); clobbers "
                              "r0-r3/ip/lr only; 144 bl callers (1.6.8 143); msg-init 0x080A6680 zeroes 6 words as 1.6.8"),
    "POLY_SITE": dict(value=0x08064706, orig="7ff40bae",
                      note="External track handler: bne.w for event types other than note on/off (poly AT's bcond_w to its "
                           "bank-1 trampoline)",
                      evidence="M: 0x08064700 cmp r3,#2; beq 0x08064760; cmp r3,#3; bne.w 0x08064320 (site); mov r2,r8; add r1,"
                               "sp,#0x20; mov r0,r6; bl PAD_NOTE_OFF 0x08062120; b 0x08064320 (= 1.6.8 0x08062980 but the bl). "
                               "Handler 0x080642C6: push.w {r4-fp,lr}; cmp r3,r2; mov r8,r1; ldr r1,[r1]; mov r6,r0; vpush {d8,d9}; "
                               "sub sp,#0x54 (skeptic's order). One entry, bls.w 0x08064700 at 0x0806434A (type <= 0x35, r3 = the "
                               "raw ldrb of the event at sp+0x20). r6 = track, r8 = engine in the loop (only the init block "
                               "0x080643E4..28 writes them, saved strd 0x080643C2 / restored ldrd 0x0806442A). Masked compare "
                               "with 1.6.8 0x080624A0: bl targets, both jump tables (+0x1D80) and one unread literal-pool word "
                               "0x08064568 differ. Reach: the bank-1 trampolines (<= 0x080D87FE) are 0x740F4 away, T3 +-1 MB"),
    "POLY_RESUME": dict(value=0x08064320, note="its target (stock's other-events path: the track message loop head)",
                        evidence="M: add r2,sp,#0x20; mov r1,sl; ldr r0,[sp,#4]; bl 0x08067840 (queue read, H_CONSUME_SITE); "
                                 "cmp r0,#0; beq.w 0x08064480; ldrb.w r3,[sp,#0x20]: 17 instructions identical to 1.6.8 "
                                 "0x080625A0; POLY_SITE's bne.w target"),
    "POLY_DISPATCH": dict(value=0x08064704, note="the cmp right before POLY_SITE (tests start there)",
                          evidence="M: 032b cmp r3,#3 at 0x08064704 (1.6.8 0x08062984); the trampoline re-tests cmp r3,#0xe"),
    "POLYCAP_SEQ_ON_SITE": dict(value=0x0806196C, orig="05f098ff",
                                note="bl msg_send: sequencer Note On (note_route); track in r5 on 1.7.1 (BASE_SETTINGS note_regs)",
                                evidence="M: note_route 0x08061920: push.w {r4-sl,lr}; add.w r4,r0,#0x8000; sub sp,#0x38; mov r7,r3; "
                                         "mov r5,r0 (0x0806192C); ldrb.w r3,[r5,#0x31] / [r5,#0x32] (0x08061954 / 5C); ldr r3,"
                                         "[sp,#0x5c]; add r0,r3,#0x7c8; bl 0x080678A0. 1.6.8 had the roles swapped (mov r4,r0 "
                                         "0x0805FC8C, add.w r5,r0,#0x8000). r5's only other write (0x08061A26) is after the site "
                                         "on a path that never returns to it; the note-0 rejoin (0x08061A40..64) writes sl only. "
                                         "Event {0x5B, timing r7, port, ch, note @0x10, vel strh @0x14} as 1.6.8. After the site "
                                         "stock reloads r0-r3 before use; r4-r11 are callee-saved by h_note"),
    "POLYCAP_PAD_ON_SITE": dict(value=0x0806201C, orig="05f040fc", note="bl msg_send: pad Note On (PAD_NOTE_ON); track in r4",
                                evidence="M: PAD_NOTE_ON 0x08061FA0: mov r4,r0 at 0x08061FB8 (its only write before the pop); "
                                         "ldrb [r4,#0x31] / [r4,#0x32] (0x08062008 / 0E); add.w r0,r8,#0x7c8; bl 0x080678A0. The "
                                         "branches into the event block (0x08062052, 0x080620C8, 0x080620E4) keep r4. New in 1.7.1: "
                                         "bl 0x080A4220 (plugin note feed) at 0x08061FE0, before the MIDI path. 1.6.8 0x080602F0 "
                                         "(mov r4,r0 0x080602AA)"),
    "POLYCAP_SEQ_OFF_SITE": dict(value=0x08061EC4, orig="05f0ecfc", note="bl msg_send: sequencer Note Off (NM_NOTE_OFF); track in r4",
                                 evidence="M: NM_NOTE_OFF 0x08061E80: push.w {r4-sb,lr}; add.w r5,r0,#0x8000; mov r7,r3 (pad); sub "
                                          "sp,#0x2c; mov r4,r0 (0x08061E8C); ldrb [r4,#0x31] / [r4,#0x32] (0x08061EB0 / B8); router "
                                          "[sp,#0x48] + 0x7c8; bl 0x080678A0. r4's other write (0x08061F46) is after the site and "
                                          "does not return to it; the note-0 rejoin writes sb only. 1.6.8 0x080601E4 (mov r4,r0)"),
    "POLYCAP_PAD_OFF_SITE": dict(value=0x08062196, orig="05f083fb",
                                 note="bl msg_send: pad Note Off (PAD_NOTE_OFF); track in r5 on 1.7.1 (BASE_SETTINGS note_regs)",
                                 evidence="M: PAD_NOTE_OFF 0x08062120: mov r5,r0 (0x08062138, its only write before the site); "
                                          "movs r4,#0 (0x0806213A: r4 is the constant zero here, so 1.6.x's r4 would key every pad "
                                          "Note Off to track 0); ldrb.w [r5,#0x31] / [r5,#0x32] (0x0806217A / 8E); add.w r0,r8,"
                                          "#0x7c8; bl 0x080678A0. Branches into the event block (0x080621B2, 0x08062244: note-0 "
                                          "remaps of r6) keep r5. 1.6.8 0x08060428 (mov r4,r0 0x080603E8)"),
    "POLYCAP_ALL_OFF_SITE": dict(value=0x08063AE8, orig="03f0dafe",
                                 note="bl msg_send: Note Off on stop / all-off; track in sb (r9) on 1.7.1 (BASE_SETTINGS note_regs)",
                                 evidence="M: 0x08063A60: push.w {r4-fp,lr}; mov fp,r2 (router); mov sl,r0; mov r4,r0 (steps +0x10 "
                                          "per held note, 0x08063B60); add.w r6,r0,#0x8000 (r6 = track + 0x8000 here); mov sb,r0 "
                                          "(0x08063A80, sb's only write before the pop 0x08063BB0); ldrb.w [sb,#0x31] / [sb,#0x32] "
                                          "(0x08063ACA / DC); add.w r0,fp,#0x7c8; bl 0x080678A0. 1.6.8 0x08061D86: mov r6,r0 "
                                          "(track). Event {0x5C, timing, port, ch, note sl @0x10}"),
    "BUS_POST": dict(value=0x080A41A0, note="bus_post(bus, ev): post to every mailbox of the event's key",
                     evidence="M: 48/48 instructions = 1.6.8 0x0809F8A0 but the tail b.w MSG_SEND (+0x58); the pad router's "
                              "0x0E post calls it at 0x0808936A (LIVE_SITE); read by h_live (inta_live, off in P1)"),
    "NOTE_ROUTE": dict(value=0x08061920, note="note_route(track, note, vel, timing, [sp] pad, [sp+4] router): sequencer note on",
                       evidence="M: push.w {r4-sl,lr} (0x20) + sub sp,#0x38: pad at sp+0x58, router at sp+0x5c (read at the "
                                "POLYCAP_SEQ_ON_SITE block); r7 = timing, r8 / sb = note / velocity (1.6.8: sb / r8, swapped; "
                                "matters for note0, off in P1). Compiled in P1 (m7_retrig.c), called by no P1 hook"),
    "NM_NOTE_OFF": dict(value=0x08061E80, note="sequencer Note Off (track, note, timing, pad, [sp] router)",
                        evidence="M: push.w {r4-sb,lr} (0x1C) + sub sp,#0x2c: router at [sp,#0x48]; mov r4,r0 (track); mov r8,r1 "
                                 "(note); mov r6,r2 (timing); mov r7,r3 (pad, new 4th argument kept as on 1.6.8's signature); "
                                 "contains POLYCAP_SEQ_OFF_SITE. Compiled in P1 (m7_mod.c), called by no P1 hook"),
    "PAD_NOTE_ON": dict(value=0x08061FA0,
                        note="pad Note On (track, ev, router): ev +0xC note, +0x10 velocity, +0x14 pad; contains "
                             "POLYCAP_PAD_ON_SITE; test_s3_m7 runs it",
                        evidence="M: push.w {r4-sl,lr}; ldr r3,[r1,#4]; sub sp,#0x50; mov r8,r2; add.w r6,r0,#0x8000; ldrh.w sb,"
                                 "[r1,#0x14]; ldr r5,[r1,#0xc]; mov r4,r0; ldr.w sl,[r1,#0x10]; bl 0x080A4220 (new: plugin "
                                 "note feed, router + 0x1AC4 per-track list) before the MIDI path; the site at +0x7C"),
    "PAD_NOTE_OFF": dict(value=0x08062120,
                         note="pad Note Off (track, ev, router): ev +0xC note, +0x14 pad; contains POLYCAP_PAD_OFF_SITE; "
                              "test_s3_m7 runs it",
                         evidence="M: External handler type 3: mov r2,r8; add r1,sp,#0x20; mov r0,r6; bl 0x08062120 (0x08064710). "
                                  "push.w {r4-sl,lr}; ldr r3,[r1,#4]; sub sp,#0x50; mov r8,r2; add.w r7,r0,#0x8000; ldrh.w sb,"
                                  "[r1,#0x14]; bic.w r3,r3,r3,asr #31; ldr r6,[r1,#0xc] (note); mov r5,r0; movs r4,#0; bl "
                                  "0x080A4220 (plugin note feed); the site at +0x76"),
    "COND_LOOP_CALL_1": dict(value=0x0806248C, orig="01f018fa",
                             evidence="M: 0x08062480..93 = 1.6.8 0x08060720 (bne.w; ldr r3,[sp,#0x14]; mov r2,sb; ldr r1,[sp,#0x10];"
                                      " mov r0,r5; bl 0x080638C0); the target starts push.w {r4-sb,lr}; sub sp,#0x24; mov r7,r0 "
                                      "as 1.6.8 0x08061B60. Read only by m7_conditions.c (cond_engine, off in P1; P2 re-checks)"),
    "TICK_TO_OFFSET": dict(value=0x080A7F60,
                           evidence="M: push {r4,lr}; mov r4,r0; sub sp,#8; mov r2,r1; mov r0,sp; add.w r1,r4,#8; bl 0x080A8F60; "
                                    "ldr r0,[sp]; ldr r3,[r4]; subs; add sp,#8; pop: 44 instructions = 1.6.8 0x080A29A0 but 3 bl "
                                    "(+0x58C0). Used by the curve players only (not reached in P1)"),
    "PRODUCER_GLOBAL": dict(value=0x2401C92C,
                            evidence="M: writer 0x080AD384 bl 0x08085CA0 (ring ctor); ldr r3,[pc,#0xf0] -> literal 0x080AD47C = "
                                     "0x2401C92C; str r0,[r3] at 0x080AD390; 31 aligned literals (1.6.8 0x2401BD3C: 23). Read by "
                                     "m7_mod.c ring_busy (mod_block only: nmod / mx, not built in P1) and hold's input hook. I: no "
                                     "other writer (as on 1.6.8)"),
    "ROUTER_SEL_TRACK": dict(value=0x308,
                             evidence="M: pad router case 0xAE: ldr.w r3,[r5,#0x308] at 0x0808933E (r5 = router), bytes as 1.6.8 "
                                      "0x080865BE. Read by h_live only (inta_live, off in P1); the shared source needs it"),
    "ROUTER_PAD_KEYS": dict(value=0x30C,
                            evidence="M: add.w r2,r5,r3,lsl #2; ldr.w r2,[r2,#0x30c] at 0x08089350; cmn.w r2,#0x100; beq.w drum "
                                     "path 0x0808A118; as 1.6.8 0x080865D0"),
    "MIDI_JT": dict(value=0x08105494,
                    evidence="M: subs r5,#0x5b (0x08105488); cmp r5,#8; bhi M4_LOOP; adr r3,#4 (0x0810548E); ldr.w pc,[r3,r5,lsl "
                             "#2]. Words 0810530B 081054E3 08105351 0810538F 081054BF 081054BF 0810540D 081053D5 081053F1 (on, off, "
                             "bend, CC, -, -, clock, start, stop; 1.6.8 0x081053EC has the same shape); slots 4 / 5 = M4_LOOP | 1"),
    "MIDI_JT_FIRST": dict(value=0x5B,
                          evidence="M: subs r5,#0x5b at 0x08105488 and cmp r5,#8 at 0x0810548A bound the 9 words (1.6.8: "
                                   "0x081053E0 / E2)"),
    "M4_NOTE_ON_CASE": dict(value=0x0810530A,
                            evidence="M: MIDI_JT[0] = 0x0810530B; the 0x5B guard cmp r6,#0x7f; ble.w 0x0810530A (0x081054B8). "
                                     "add r5,sp,#4; bl BEGIN; movs r1,#0x90; bl STATUS; uxtb.w r1,sb; bl CHANNEL; uxtb r1,r6; bl "
                                     "DATA; uxtb r1,r4; bl DATA; ldr r4,[pc,#0x1f0] (0x08105528 = 0x30001180); uxtb r2,r7; mov r1,"
                                     "r5; mov r0,r4; bl SEND; mov r0,r5; bl RESULT; mov r1,r0; mov r0,r4; bl DONE; b M4_LOOP. Loop "
                                     "head 0x08105428..74: entry = sl + 0x21C0 + 24 (rd & 0xF): type r5 +0, port r7 +8, ch sb +0xC, "
                                     "note r6 +0x10, value r4 ldrh +0x14 (as 1.6.8: BASE_SETTINGS m4_note_on)"),
    "M4_NOTE_ON_END": dict(value=0x0810534E,
                           evidence="M: b6e0 = b 0x081054BE (M4_LOOP) at 0x0810534E, right after bl DONE at 0x0810534A"),
    "M4_LOOP": dict(value=0x081054BE,
                    evidence="M: ldr.w sl,[r8]; add.w r3,sl,#0x2000; ldr.w r2,[r3,#0x360]; ldr.w r3,[r3,#0x340]; cmp; bne "
                             "0x08105428; else ldr r0,[pc,#0x54] (sink) and bl FLUSH 0x08105CA0, pop; the prologue's b at "
                             "0x08105308, the jump table's bhi and slots 4 / 5 land here"),
    "M4MIDI_BEGIN": dict(value=0x08105F7E, evidence="M: called at 0x0810530E by the Note On case; 13 instructions = 1.6.8 at -0x60"),
    "M4MIDI_STATUS": dict(value=0x08105E6C, evidence="M: called at 0x08105316; 11 instructions = 1.6.8 at -0x60"),
    "M4MIDI_CHANNEL": dict(value=0x08105E86, evidence="M: called at 0x08105320; 12 instructions = 1.6.8 at -0x60"),
    "M4MIDI_DATA": dict(value=0x08105F26, evidence="M: called at 0x08105328 / 30; 27 instructions = 1.6.8 at -0x60"),
    "M4MIDI_SEND": dict(value=0x08105B2C, evidence="M: called at 0x0810533C; 36 instructions = 1.6.8 at -0x60"),
    "M4MIDI_RESULT": dict(value=0x08105E74, evidence="M: called at 0x08105342; 7 instructions = 1.6.8 at -0x60"),
    "M4MIDI_DONE": dict(value=0x08105D9C,
                        evidence="M: called at 0x0810534A; 32 instructions = 1.6.8 at -0x60 (skeptic, per function: a straight "
                                 "compare of the whole builder block goes out of sync on data, so the first review's whole-block "
                                 "claim stands only as these per-function compares; the helpers they call were not compared: I)"),
    "M4MIDI_SINK": dict(value=0x30001180,
                        evidence="M: the Note On case's literal 0x08105528 = 0x30001180 (ldr r4 at 0x08105334; also the bend, CC "
                                 "and real-time cases and FLUSH's argument at 0x081054D2); 1.6.8 0x30001120. The neighbouring "
                                 "literal 0x0810552C = 0x3000FC50 is M4MIDI_RING_PTR, not a sink"),
    "M4_MIDI_TASK": dict(value=0x081052DC,
                         evidence="M: ldrb r3,[r0,#1]; cbnz; bx lr; push.w {r4-sl,lr}; sub sp,#0x30; caller 0x08105530 passes "
                                  "M4_MIDI_TASK_ARG (test_polyat only)"),
    "M4_MIDI_TASK_ARG": dict(value=0x3000116C, evidence="M: literal 0x0810553C of the task's caller 0x08105530 (ldr r0,[pc,#8])"),
    "M4MIDI_RING_PTR": dict(value=0x3000FC50,
                            evidence="M: ldr.w r8,[pc,#0x224] at 0x08105304 -> literal 0x0810552C = 0x3000FC50; the loop reads "
                                     "[r8] + 0x2340 / 0x2360 (MIDI_RING_RD / _WR) (test_polyat only)"),
    "M4MIDI_FLUSH": dict(value=0x08105CA0,
                         evidence="M: called at 0x081054D4 with the sink; 30 instructions = 1.6.8 0x08105C40 but the bl "
                                  "0x081058F0 (test_polyat stubs it)"),
    # ======== P2 (2026-12-07): cond_engine + retrig (M7) and cond_ui (M4 probability-editor clamps). Each value measured
    # on stock 1.7.1 by a first reviewer and re-measured by an independent skeptic (capstone; scratch wf P2 batches A / B);
    # no value disagreement, the corrections were to note text (1.6.8 / 1.6.1 addresses) and COND_SKIP's missing orig.
    # The frames, registers and struct offsets the hooks assume are also witnessed from stock's code by every build
    # (build.py m7_engine_witness, all three bases); the note text below is 1.7.1's.
    "COND_GATE_SITE": dict(value=0x08062CE4, orig="9df82930",
                           note="timed-note processor: probability byte load ldrb.w r3,[sp,#0x29] (replayed by the gate)",
                           evidence="M: processor 0x080629A0..0x08062F22 (= 1.6.8 0x08060C40, 473/473 masked instructions; "
                                    "the rate-table literal 0x080C6914 holds 1.6.8's 15 floats). 0x08062CE0 ldrh.w fp,[sp,#0x3a]; "
                                    "site ldrb.w r3,[sp,#0x29]; cmp.w fp,#0; add.w r3,r3,#-1; it eq; moveq.w fp,#0x64; cmp r3,"
                                    "#0x62; bls.w 0x08062EA0 (roll: bl rand; %100; ldrb.w r3,[sp,#0x29] again; cmp r0,r3; ble.w "
                                    "0x08062CFC play; b 0x08062B62 = COND_SKIP). The gate's 'play' exit (r3 = 0: 0 - 1 > 0x62) "
                                    "skips the roll; SITE+4 cmp.w rewrites the flags. No branch targets SITE+2 / +4. Track = r8 "
                                    "(mov r8,r0 at 0x080629B2, its only write); record at sp+0x28 (bl 0x08099D40 at 0x08062AEC), "
                                    "word sp+0x3C; trampoline save 64 B: sp+105 / sp+124 (skeptic re-measured)"),
    "COND_SKIP": dict(value=0x08062B62, orig="d9f8c006",
                      note="the processor's next-note path: ldr.w r0,[sb,#0x6c0]; b index+1 (the gate's skip exit)",
                      evidence="M: 0x08062B62 ldr.w r0,[sb,#0x6c0]; b 0x08062AE2: ldr r3,[r0,#0x10]; adds r3,#1; str r3,"
                               "[r0,#0x10]; add r1,sp,#0x28; adds r0,#8; bl 0x08099D40 (next record). Reached by stock's own "
                               "0x08062E04 b, 0x08062E22 beq.w, 0x08062E40 b and 0x08062EC0 b (roll fail), all with the "
                               "processor's sp and sb = track+0x8000 (xref sweep, no pointer). The same-note cut-off "
                               "(bl 0x08061E80 at 0x08062BCC) precedes the gate as on 1.6.8"),
    "COND_LOOP_SITE": dict(value=0x080638C0, orig="2de9f043",
                           note="sequence loop boundary function entry push.w {r4-r9,lr} (replayed); r0 = track",
                           evidence="M: push.w {r4-r9,lr}; sub sp,#0x24; mov r7,r0; ... add.w r8,r7,#0x8000: 147/147 masked = "
                                    "1.6.8 0x08061B60. Exactly two bl callers, 0x0806248C (COND_LOOP_CALL_1) and 0x0806269A, each "
                                    "after mov r0,r5 (SEQ_PLAYER 0x08062260's track); no b.w or pointer. With the +0x30 flag the "
                                    "256-step wrap (0x08062840 cmp r3,#0xff) calls 0x08063C00 and then CALL_1 (0x08061E80 on "
                                    "1.7.1 is the sequencer Note Off, not the wrap callee). Trampoline: saved r0 at [sp,#8], "
                                    "caller lr at [sp,#0x3C]"),
    "RETRIG_ACCEPT_SITE": dict(value=0x08062D1A, orig="fef701fe",
                               note="bl note_route (0x08061920) in the timed-note processor: the accepted note",
                               evidence="M: 0x08062CFC add r1,sp,#0x20; mov r0,r6; bl TICK_TO_OFFSET 0x080A7F60; ldr r3,[sp,"
                                        "#0x80]; bic.w sl,r0,r0,asr #31; mov r2,fp; str r3,[sp,#4]; mov r1,r4; ldrh.w r3,[sp,"
                                        "#0x2a]; mov r0,r8; str r3,[sp]; mov r3,sl; site bl 0x08061920 (its only caller). Caller "
                                        "frame: tick64 sp+0x20/+0x24 (stored 0x08062ABC..CC), record sp+0x28 (length +8 = sp+0x30, "
                                        "read by stock at 0x08062D22), word sp+0x3C; push 0x24 + sub 0x5C = 0x80 = router. r6 = "
                                        "clock (mov r6,r1 at entry, never rewritten). After the call stock reads only sb/sp state"),
    "RETRIG_EMIT_SITE": dict(value=0x080629A0, orig="2de9f04f",
                             note="timed-note processor entry push.w {r4-r11,lr} (replayed); (track, clock, start, len, [sp] router)",
                             evidence="M: push.w {r4-r11,lr}; add.w sb,r0,#0x8000; sub sp,#0x5c; mov r7,r3; ... mov r8,r0; mov "
                                      "r6,r1. Single caller (bl only) 0x080622E8 in SEQ_PLAYER 0x08062260: ldrb.w r3,[r5,#0x20]; "
                                      "cbz; ldr r3,[sp,#0x14] (router); mov r2,sb; ldr r1,[sp,#0x10] (clock); mov r0,r5; str r3,"
                                      "[sp]; mov r3,r4. The trampoline's 32 B save puts the router at [sp,#32]"),
    "PROB_SHOW_PIANO_SITE": dict(value=0x0816282E, orig="013b3360",
                                 note="piano roll value display: stored probability -> list index (subs r3,#1; str r3,[r6])",
                                 evidence="M: 0x08162822 ldrb.w r3,[sp,#0x49]; cbnz r3,site; movs r3,#0x63; str r3,[r6]; b; site "
                                          "subs r3,#1; str r3,[r6]; b 0x081627C6 (adds r7,#2: sets flags). Identical bytes to "
                                          "1.6.8 0x0815B8E6..F6; the only inbound branch is that cbnz (scan 0x08160000..0x08168000, "
                                          "tbb table checked). r3 = the stored byte (> 0), r6 the store pointer"),
    "PROB_SHOW_DRUM_SITE": dict(value=0x0816509E, orig="013b0b60",
                                note="drum step editor: stored probability -> list index (subs r3,#1; str r3,[r1])",
                                evidence="M: 0x08165088 ldrb.w r3,[sp,#1]; cbnz r3,site; movs r3,#0x63; str r3,[r1]; b 0x0816501E; "
                                         "the default path ldrh.w r3,[view+0x11504] (1.6.8 0x114C4: the drum view's +0x40 shift) "
                                         "branches back to the cbnz; site subs r3,#1; str r3,[r1]; b 0x0816501E (adds r1,#4)"),
    "PROB_PIANO_REF_SITE": dict(value=0x08161B9C, orig="9df82530",
                                note="piano roll reference value: ldrb.w r3,[sp,#0x25] (replayed); the helper replaces SITE..BACK",
                                evidence="M: ref function 0x08161B70 = 1.6.8 0x0815AC34 (50/50 instructions; diffs only the piano "
                                         "view offsets +0xB0 and bl targets, outside the range); record from bl 0x081614CC at "
                                         "sp+0x24, so [sp,#0x25] is the probability byte; sha256 SITE..BACK = 1.6.8's"),
    "PROB_PIANO_REF_BACK": dict(value=0x08161BA6, note="resume after the replaced reference code (movs r2,#0: rewrites flags)",
                                evidence="M: as PROB_PIANO_REF_SITE (reviewer and skeptic)"),
    "PROB_PIANO_EDIT_SITE": dict(value=0x081616FC, orig="9df81930",
                                 note="piano roll value edit: ldrb.w r3,[sp,#0x19] (replayed); the helper replaces SITE..BACK",
                                 evidence="M: edit function 0x08161578 = 1.6.8 0x0815A63C (550/550; diffs only piano view offsets "
                                          "+0xB0 and bl targets); site +0x184 in both; inbound branches only to SITE (cbz r3 at "
                                          "0x081616FA) and BACK (0x081618A4, 0x081618C2); [sp,#0x84] delta and strb [sp,#0x31] "
                                          "inside the sha-checked bytes. The stock list is 100 entries ('1%'..'99%', 'Always'; key "
                                          "0x182 count 100 at 0x0816EE2A, emulated registry): the helpers' cmp #100 / movs #99 hold"),
    "PROB_PIANO_EDIT_BACK": dict(value=0x0816172C, note="resume after the replaced edit code (cmp.w sl,#0)",
                                 evidence="M: as PROB_PIANO_EDIT_SITE; after BACK r1/r2 are rewritten before use"),
    # Table corrections measured by the P2 reviews (not read by a P2 group; kept from being used with a wrong value):
    "XML_GET_U32": dict(value=0x0810B416, note="(attr, &v) -> 0 ok: parses '%d' (1.6.8 0x08109836)",
                        evidence="M: push{r4,lr}; mov r4,r1; adds r0,#0x10; bl 0x0810ADD0; bl 0x0810AF34 (sscanf, format literal "
                                 "0x0819C2CC '%d'); the note reader's bl at STEP_LOAD_SITE-0x0A (0x08132CEE) targets it (1.6.8 "
                                 "0x08130A9E -> 0x08109836). The draft's 0x0810B432 is a sibling parsing '%u' (format 0x0819B7C0); "
                                 "30 / 6 bl callers (reviewer and skeptic)"),
    "M4_DATA_INIT": dict(value=0x081C5868, note="flash source of the M4's first .data block (0x30000000.., M4_DATA_INIT_LEN B)",
                         evidence="M: M4 reset handler 0x0810044C: pool 0x08100520 = (0x081C5868, 0x30000000, 0x3000014C), copy "
                                  "0x081004D4. 1.7.1's block starts with an extra 0xFFFFFFFF word (the draft 0x081C586C matched "
                                  "1.6.x's first words 4 B late); 0x3000004C / 0x30000050 = 0xC8000000 / 0xC6000000"),
    "T2_LIST_SITE_1": dict(value=0x0816F018, note="literal: the probability label list (test_conditions checks our image leaves it stock)",
                           evidence="M: = 0x081B0B74 ('1%'..'99%', 'Always', then 'Default'), loaded by ldr r3,[pc,#0x1e8] at "
                                    "0x0816EE2E for the registration of key 0x182 (mov.w r1,#0x182; bl 0x0816C948); 1.6.8 0x08167E08 "
                                    "= 0x081A21D4 (P2 reviewer and skeptic; implementer re-read the word)"),
    "T2_LIST_SITE_2": dict(value=0x0816EE2C, note="str r0,[sp]: the list count (100) for that registration (test only)",
                           evidence="M: 0x0816EE2A movs r0,#0x64; str r0,[sp] (1.6.8 0x08167B94 str.w r8,[sp], r8 = #0x64)"),
    "T2_SET_DRUM_SITE": dict(value=0x08165580, note="the drum probability setter's cmp r1,#0x63 (test only: left stock)",
                             evidence="M (implementer): STEP_EDIT_PROB 0x08165578 + 8: push.w {r4-r11,lr}; sub sp,#0x1c; mov r5,r0; "
                                      "cmp r1,#0x63; itte ne; addne r1,#1 = 1.6.8 0x0815E62C + 8 (batch D: the entries are "
                                      "instruction-identical apart from view offsets)"),
    "M4_DATA_INIT_LEN": dict(value=0x14C, evidence="M: end 0x3000014C - 0x30000000 (the reset handler's pool, as M4_DATA_INIT)"),
}

# ======== P0 new names (D6): not in stock_168 (1.6.x never builds the stack move); gen_table.py adds them as status "new".
NEW = {
    "M7_SP_LITS": dict(kind="data", value=(0x08040000, 0x08040510, 0x08040518, 0x0804051C, 0x08092268, 0x080A5AB8),
                       note="every word holding stock's M7 stack top (build.py m7_stack_move patches all six to one value: "
                            "0x08040518 / 0x0804051C must stay equal or the reset handler switches to the PSP)",
                       evidence="M: every word == 0x2404EA88 (6, none unaligned, no movw/movt): vector; 0x08040428/36/38 reset "
                                "handler (MSP top / PSP top, bottom); 0x08092160/0x08092252 audio loop DMA bound; 0x080A59B2 / "
                                "0x080A5A00 BOOT_CHECK (memory, bbox-sites, skeptics)"),
    "M7_SP_LIT_READERS": dict(kind="data", value=(0x08040428, 0x08040436, 0x08040438, 0x08092160, 0x08092252, 0x080A59B2, 0x080A5A00),
                              note="every PC-relative load of an M7_SP_LITS word (tests)",
                              evidence="M: ldr / ldr.w / ldrd / vldr / adr decoded at every halfword (memory review, skeptic)"),
    "M7_HEAP_LIT_READERS": dict(kind="data", value=(0x0804042A, 0x080404A8, 0x08091E5A, 0x080AB618, 0x080AB91A, 0x080AD132),
                                note="every PC-relative load of an M7_HEAP_END_LITS / M7_STACK_BOTTOM_LITS word (tests)",
                                evidence="M: the same decode (memory review, skeptic)"),
    "OUR_M7_STACK_TOP": dict(kind="ours", value=0x2404DB48, note="P0: the M7 stack top after build.py moves it down 0xF40",
                             evidence=_SHIFT + "; 8 aligned (the reset handler bics #7); boot check passes (<= 0x24050000)"),
    "OUR_M7_HEAP_END": dict(kind="ours", value=0x24049B48,
                            note="P0: heap end / stack bottom after the move (stack stays 16 KB; heap 0x24020AA8.. = 0x290A0)",
                            evidence=_SHIFT + "; M: no image word valued in [0x24049B48, 0x2404AA88)"),
    "APPEND_WINDOW_WORDS": dict(kind="data", value=(0x0804E044, 0x0804E064, 0x080F7B30, 0x08109278, 0x0812ACE4, 0x0812AD48,
                                                    0x0813B304, 0x0814223C, 0x08144D38, 0x08144E48, 0x08153AF0, 0x08154434,
                                                    0x08158120, 0x081BAD2C),
                                note="image words valued in our append area [APPEND_FROM, 0x081E0000), none a literal",
                                evidence="M: every aligned word valued in [0x081C5A00, 0x081E0000): ldr.w r0,[r0,#0x81c] (0x0804E044/64), "
                                         "add.w r8,X,#0x1c (0x08109278 .. 0x08158120), packed data (0x080F7B30 / 0x081BAD2C); no "
                                         "PC-relative read except APPEND_WINDOW_DECODES (layout-build appwords.py, skeptic)"),
    "APPEND_WINDOW_DECODES": dict(kind="data", value=(0x0804DE42,),
                                  note="the conservative decode's false hits on APPEND_WINDOW_WORDS",
                                  evidence="M: the halfword at 0x0804DE42 (second half of orr ip,ip,#0x40000000 at 0x0804DE40, not a "
                                           "load) decodes as a read of 0x0804E044"),
    "OUR_RAM_DECODES": dict(kind="data", value=(0x080AC52C,),
                            note="the conservative every-halfword decode's false hits on OUR_RAM_WORDS (test_slice)",
                            evidence="M: the halfword at 0x080AC52C decodes as ldr.n reading 0x080AC580, but it lies in the literal "
                                     "pool after pop {r4-r6,pc} at 0x080AC522 (the word 0x080B4A14, loaded by ldr r0,[pc,#0x10] at "
                                     "0x080AC51A): not an instruction (memory + layout-build reviews, skeptic re-measured)"),
    "BOOT_CHECK": dict(kind="code", value=0x080A58E0, note="stock's boot margin check (prints pools, hangs on SP / pool margins)",
                       evidence="M: push.w {r4-r11,lr}; reached only by b.w from 0x0805AE14; fails into b . at 0x080A9520 (watchdog "
                                "boot loop) when the SP literal 0x080A5AB8 > [0x080A5AB4] 0x24050000, AXI pool < 0x1000 left, shared "
                                "pool < 0x4000, ext pool [0x24000160] < 0x100000; emu_bootcheck.py: stock and the moved SP pass, SP "
                                "0x24050008 hangs"),
    "BOOT_CHECK_END": dict(kind="code", value=0x080A5ADC, note="end of BOOT_CHECK's literal pool",
                           evidence="M: last literal 0x080AE5C8 at 0x080A5AD8; next function 0x080A5AE0"),
    "BOOT_CHECK_SHA": dict(kind="const", value="8e1631c8f68455a54b3bf8aa026237c58aabba3e45bf6cebe00a4f46c65b769b",
                           note="sha256 of BOOT_CHECK .. BOOT_CHECK_END in the base image (thresholds, limit and SP literal)",
                           evidence="M: memory + layout-build, both skeptics"),
    "BOOT_CHECK_SP_LIMIT": dict(kind="data", value=0x080A5AB4, orig="00000524",
                                note="the boot check's SP limit literal (0x24050000)",
                                evidence="M: ldr r3,[0x080A5AB4] at 0x080A59B0, cmp with the SP literal 0x080A5AB8; bhi -> hang"),
    "STACK_CANARY": dict(kind="code", value=0x08091E40, note="main audio loop entry: stack-bottom canary 0x57AC2674",
                         evidence="M: function entry after zero padding 0x08091E38..3F; ldr r1,=0x57AC2674 (0x080920F0) at 0x08091E46, "
                                  "ldr r7,=bottom 0x08091E5A, str r1,[r7] 0x08091E66, per-block ldr [r7] / cmp / trap str 0x08091EB8..C2 "
                                  "(memory skeptic's correction of 0x08091E56)"),
    "STACK_CANARY_END": dict(kind="code", value=0x08091EC6, note="end of the canary span", evidence="M: as STACK_CANARY"),
    "STACK_CANARY_SHA": dict(kind="const", value="955b737b5d5a06d6835e8494a36a3f16a07b5ee2512d5ef60157d7be4bb36d9c",
                             note="sha256 of STACK_CANARY .. STACK_CANARY_END", evidence="M: memory skeptic; P0 implementer"),
    "STACK_SENTINEL": dict(kind="code", value=0x080AD132, note="main: 4 x 0xDEADBEEF at the stack bottom (line read-back)",
                           evidence="M: r2 = bottom (0x080AD458), r1 = 0xDEADBEEF, r3 = r2 & ~0x1F; ends at dsb 0x080AD162; no code "
                                    "reads the sentinel"),
    "STACK_SENTINEL_END": dict(kind="code", value=0x080AD162, note="end of the sentinel span", evidence="M: as STACK_SENTINEL"),
    "STACK_SENTINEL_SHA": dict(kind="const", value="7f99e7a26a9fa5d342c6707805b4d02c8aebe0a2e118462eab878c2fe31eeda7",
                               note="sha256 of STACK_SENTINEL .. STACK_SENTINEL_END", evidence="M: memory review, skeptic"),
    "HEAP_FREE": dict(kind="code", value=0x080AB60C, note="stock M7 free(): ignores p < heap start or p > heap end",
                      evidence="M (P0 implementer, capstone): cbz r0 at 0x080AB60C (the entry, after the 0x7FC00000 literal at "
                               "0x080AB608), push {r3,lr}; p < [0x080AB638] 0x24020AA8 or p > [0x080AB63C] heap end -> return; "
                               "tests-design skeptic: free 0x080AB60C"),
    "HEAP_FREE_END": dict(kind="code", value=0x080AB640, note="end of free()'s literals", evidence="M: literals 0x080AB638 / 3C"),
    "HEAP_FREE_SHA": dict(kind="const", value="f241944b90bb71ce104ae6ed9528c3c4b38bdec187a2b43baa5c870a37c19bb7",
                          note="sha256 of HEAP_FREE .. HEAP_FREE_END", evidence="M: P0 implementer"),
    "HEAP_MALLOC": dict(kind="code", value=0x080AB918, note="stock M7 malloc(): best fit, carves from the block top",
                        evidence="M: push {r4,lr}; end - start <= 0x10 -> NULL; n = (size + 0x13) & ~0xF; free list 0x24000178; "
                                 "the smallest larger block shrinks and the chunk is its top"),
    "HEAP_MALLOC_END": dict(kind="code", value=0x080AB9BC, note="end of malloc()'s literals", evidence="M: literals 0x080AB9B0 / B4 / B8"),
    "HEAP_MALLOC_SHA": dict(kind="const", value="9151ad41aab975f2a5f50fe3f7c82a83127c5f00147a626324827cc3dbaba611",
                            note="sha256 of HEAP_MALLOC .. HEAP_MALLOC_END", evidence="M: memory review, skeptic"),
}

KEY_RANGES = ((0x002, 0x1F1, 0),)
FACT_NEEDS_REVIEW = {}
REVIEW_OURS = {}
HINTS = {}
