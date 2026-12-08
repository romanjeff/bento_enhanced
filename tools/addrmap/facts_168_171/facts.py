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
    # ======== P3 (2026-12-07): the step group (+ cond_ui), Jeff's decision (P2+P3 merged). Every value measured by a first
    # reviewer and re-measured by a skeptic (P3 review batches 1-4, scratch evidence; M = measured on stock 1.7.1); the view
    # fields, slot geometry, event ids, header structs and keys are also read back from stock's code at every build
    # (mods/m1/step_witness.py derive), on 1.6.1 / 1.6.8 / 1.7.1 alike ========
    'STEP_SAVE_SITE': dict(value=0x0813261C, orig='9df80830', evidence="M (batch 3, both): ldrb.w r3,[sp,#8]; subs r3,#1; cmp r3,#3 after bl XML_ADD 0x0810BBA8 (SITE-0xA) and bl XML_SET_U32 0x0810B45A (SITE-4); node r4 = mov r4,r0 at 0x081325CA after the add-child bl (no later r4 write); record = NOTE_GET's sp+8 (0x081325AA add r2,sp,#8); resume 0x08132620. The pad 0 path (cbz r3 0x08132602) reaches the site directly; step_witness.py derive reads it from stock's code at every build"),
    'STEP_LOAD_SITE': dict(value=0x08132CF8, orig='09a90f98', evidence="M (batch 3, both): the 0x14 B before it are mov r0,r4; bl XML_FIND 0x0810BB30; cbz r0; add r1,sp,#0x20; bl XML_GET_U32 0x0810B416; ldr r3,[sp,#0x20]; strb.w r3,[sp,#0x25] ('cond' into the record at sp+0x24, node r4); site add r1,sp,#0x24; ldr r0,[sp,#0x3c]; bl 0x081316D0 (the insert); same shape on 1.6.1 / 1.6.8; step_witness.py derive reads it from stock's code at every build"),
    'DRUM_HEADER': dict(value=0x08164F48, orig='2de9f043', evidence="M (batch 1, both): push.w {r4-r9,lr}; +0xC ldrb.w lr,[r3,#0x420] (tab); ldreq 0x300000F4 (Sequence keys) / ldrne 0x30000104 (DRUM_KEYS); +0x74 bar 0xEBF0; DRUM_SET_TAB+0x12 bl here; step_witness.py derive reads it from stock's code at every build"),
    'DRUM_ENCODER': dict(value=0x0816576C, orig='00f58833', evidence="M (batch 1, both): add.w r3,r0,#0x11000; ldr.w r3,[r3,#0x424] (sequence); Step keys subw r3,r1,#0x181; cmp #9; tbb; reached from DRUM_EVENT's 0xD1 case (view r0, ldrh key r1, value r2); step_witness.py derive reads it from stock's code at every build"),
    'PIANO_HEADER': dict(value=0x08162668, orig='2de9f04f', evidence="M (batch 2, both): push.w {r4-r11,lr}; sub sp,#0x64; masked compare to 1.6.8: only the +0xB0 view offsets and two encodings (+0xFE values add pair, +0x106 key end, tail ctx literal); step_witness.py derive reads it from stock's code at every build"),
    'PIANO_EVENT': dict(value=0x08163240, orig='f0b5ddb0', evidence='M (batch 2, both): push {r4-r7,lr}; sub sp,#0x174; ldrh r3,[r1]; tab range subs #0x4b; cmp #4; encoder range subs #0xcf; cmp #0x1b; tbh[2] -> ldr r2,[r1,#0xc]; ldrh r1,[r1,#8]; bl 0x08162D6C; VT+48 = 0x08163241'),
    'STEP_EDIT_VEL': dict(value=0x08165490, orig='2de9f04f', evidence='M (batch 1, both): push.w {r4-r11,lr}, view r0 (mov r5,r0), value r1; +0xAE/+0xB2 add.w r5,r5,#0x11000; str.w r7,[r5,#0x500] (f=0); bl ANY_SELECTED +0x16; PUBLISH +0xD2'),
    'STEP_EDIT_PROB': dict(value=0x08165578, orig='2de9f04f', evidence='M (batch 1, both): as STEP_EDIT_VEL; +0xAA/+0xAE str.w r6,[r5,#0x504] (f=1); +8 cmp r1,#0x63'),
    'STEP_EDIT_OFFSET': dict(value=0x0816565C, orig='2de9f04f', evidence='M (batch 1 / 3, both): as STEP_EDIT_VEL; +0xD2/+0xD6 str.w r7,[r5,#0x508] (f=2); clamp cmp.w r7,#0x1d6 / literal 0xFFFFFE2A (+-470, step 0 floored at 0); /960 via 0x88888889, lsrs #9; cmp.w #0x1e0 / subgt #0x3c0'),
    'STEP_PRESS': dict(value=0x08165EE4, orig='0f2921d8', evidence='M (batch 1, both): cmp r1,#0xf; bhi STEP_PRESS_SKIP; +0xA ldr [#0x444] adds (step = pad + offset); +0x16 count [#0x438]; +0x22 [#0x434] first; cmp r1,#0x1f; held index add.w r1,r1,#0x4500; adds r1,#0x18 (x4 = 0x11460); tick literal 0x08165F30 = UI_TICK_MS'),
    'STEP_PRESS_SKIP': dict(value=0x08165F2C, evidence="M (batch 1, both): bx lr (0x4770), STEP_PRESS's bhi target"),
    'STEP_TOGGLE': dict(value=0x08165E04, orig='38b51f29', evidence='M (batch 1, both): push {r3,r4,r5,lr}; cmp r1,#0x1f; +0xC bl STEP_HAS_NOTE 0x0816497C; +0x1A bl the add / remove function 0x08165B88 (+0xC mov r4,r0)'),
    'STEP_DEFAULTS_READ': dict(value=0x08165D66, evidence="M (batch 1, both): add.w r2,r4,#0x11000; +4 ldrb.w r1,[r2,#0x500]; +0xC ldr.w r2,[r2,#0x504] (the 4-byte check alone was a false green: the fields moved 0x4c0 -> 0x500); inside STEP_TOGGLE's add-step function 0x08165B88 whose +0xC is mov r4,r0 (r4 = view, the wrapper reads saved r4); step_witness.py derive reads it from stock's code at every build"),
    'HEADER_GEN': dict(value=0x08138F14, orig='2de9f043', evidence='M (batch 4, both): push.w {r4-r9,lr}; sub sp,#0xc; +8 ldrb.w r6,[r0,#0x14c]; +0x18 ldrb.w r3,[r0,#0x12c]; mov.w r2,#0x1dc +0xD2 / +0x1D2; returns r6 (mov r0,r6 +0x1E0); 3 bl callers incl. HEADER_TICK+0x20'),
    'DRUM_EVENT': dict(value=0x081662F4, orig='00b59bb0', evidence="M (batch 1, both): push {lr}; sub sp,#0x6c; tabs subs r3,#0x49; cmp #9; tbb[2/3] -> DRUM_SET_TAB(view, 0/1); +0x82 cmp r3,#0xd1 -> DRUM_ENCODER; +0x38 cmp #0xcf is 1.6.8's 0xCD case; action range 0x102F..0x1047; DRUM_VIEW_VT+48 = 0x081662F5"),
    'NOTE_INSERT': dict(value=0x081310C4, orig='70b588b0', evidence='M (batch 4, both): mov r5,r0; mov r6,r0; mov r4,r2 (model r0, seq r1, record r2); id counter [model+0x68]; 5 bl callers (0x0813B550, 0x0813BF62, 0x0813EA2C, 0x0813EE92, 0x0813EF52), as 1.6.8'),
    'NOTE_UPDATE': dict(value=0x08131122, orig='10b582b0', evidence='M (batch 4, both): push {r4,lr}; sub sp,#8; mov r4,r2 (record); ... bl NOTE_PUT 0x0810F0B2; 4 bl callers (0x0813AB96, 0x0813B6AE, 0x0813C08C, 0x0813C472)'),
    'DOC_READ': dict(value=0x08133C7C, orig='2de9f04f', evidence='M (batch 4, both): push.w {r4-r11,lr}; global FIL 0x30025900; +0x18 movs r2,#0x58 (FIL memset: our u32 file[22]); +0x22 movs r2,#1 (FA_READ); +0x28 bl FS_OPEN; 6 bl callers (1.6.8: 4): 0x08127D1C, 0x081336DE (PROJECT_READ), 0x081339D8, 0x08171742, 0x0817D3F8 (/Plugins/loaded.xml), 0x0817E14C (/Plugins/index.xml); build.py pins the count (BASE_SETTINGS doc_read_callers)'),
    'HOLD_TAP_PAD': dict(value=0x08165F7C, orig='b3f57a7f', evidence='M (batch 1, both): cmp.w r3,#1000; -0x14 ldr.w r2,[r3,#0x460] (r3 = view + 4 idx + 0x11000); -6 ldr r3,=UI_TICK_MS (0x08165F90); blo -> bl STEP_TOGGLE 0x08165E04 at 0x08165F88'),
    'HOLD_TAP_TOUCH': dict(value=0x0816617C, orig='b3f57a7f', evidence="M (batch 1, both): as HOLD_TAP_PAD (literal 0x081661A8; blo -> 0x081661A0 bl STEP_TOGGLE); stock's touch-hold flag at 0x114E0"),
    'DRUM_SET_TAB': dict(value=0x08165ECC, evidence='M (batch 1, both): add.w r3,r0,#0x11000; strb.w r1,[r3,#0x420]; +0x12 bl DRUM_HEADER'),
    'ANY_SELECTED': dict(value=0x08164770, evidence='M (batch 1, both): scans the 32 held stamps 0x11460..0x114DC (add.w r0,#0x11400; +0x5c / +0xdc); returns 1 if one is nonzero; STEP_EDIT_VEL+0x16 calls it'),
    'BAR_TEXT': dict(value=0x081799AE, evidence='M (batch 1, both): cmp r1,#7; bls; bx lr; mov.w r3,#0x470 (stride); text at slot+0x2C8 (add.w r0,r3,#0x300); its clear-slot helper +0x50'),
    'GRID': dict(value=0x08165184, evidence='M (batch 1, skeptic re-measured): every drum PUBLISH caller is followed by mov r0,rX; bl here (0x08165568, 0x0816564C, 0x08165758, 0x08165D9C)'),
    'SNAPSHOT': dict(value=0x081646C4, evidence='M (batch 1, both): +0xA ldr.w [#0x41c] container; NOTE_GET loop; +0x58 ldr.w r3,[r5,#0x440] vs ldrh [sp,#2] (pad); +0x84 bl STEP_MATCH'),
    'STEP_MATCH': dict(value=0x08164682, evidence='M (batch 1, both): SNAPSHOT+0x84 / STEP_EDIT_VEL+0x92 / OFFSET+0x9E call it (view, absolute step); +0x28 ldr.w [r0,#0x434]'),
    'STEP_HAS_NOTE': dict(value=0x0816497C, evidence='M (batch 1, both): STEP_TOGGLE+0xC bl (view, visible idx)'),
    'SLOT_SET': dict(value=0x0817AFE4, evidence="M (batch 1, both): BAR_SET's loop bl (slot, ldrh key, value, r3=1); add.w r4,r4,#0x470; +0x3E bl the refresh 0x0817A49C (+0xA8 add.w r0,r4,#0x3c8; bl SLOT_TITLE)"),
    'SLOT_TITLE': dict(value=0x0818C496, evidence="M (batch 1, both): the slot refresh's add.w r0,r4,#0x3c8; bl here (4 such pairs, all in the slot code)"),
    'PIANO_COMMIT': dict(value=0x081604E0, evidence='M (batch 2, both): masked compare 97/97 to 1.6.8 0x081595A4, diffs only view offsets +0xB0 (selection list 0xdd8)'),
    'PIANO_SELECTED': dict(value=0x081614CC, evidence="M (batch 2, both): 64/64 vs 1.6.8; PIANO_HEADER's first call (view, view + 0x122DD8, &n, rec); 8 bl callers"),
    'FIND_TRACK': dict(value=0x08137F6E, evidence='M (batch 2, both): body decoded (walks *model, GET_PROPERTY(obj,#0x73) == track, handle = [obj+0x10]); 32 bl callers on both bases; 0x08137FE8: RESOLVE_OBJECT(*model, handle) then vtable[0], as drum_track_selected'),
    'MEL_NOTE_ON': dict(value=0x0813BF66, evidence="M (batch 4, both): bl NOTE_INSERT at 0x0813BF62 (record sp+0x48 via mov r2,r4; ldr r1,[r4,#0x10]; ldr.w r0,[fp]); = 1.6.8's block"),
    'MEL_NOTE_OFF': dict(value=0x0813C090, evidence='M (batch 4, both): bl NOTE_UPDATE at 0x0813C08C (add r4,sp,#0x60; mov r2,r4; ...; ldr.w r0,[fp])'),
    'SEQ_PAGE_INSERT': dict(value=0x0813EA30, evidence='M (batch 4, both): bl NOTE_INSERT at 0x0813EA2C (add r4,sp,#0x10; mov r2,r4; ldr r1,[r7,#4]; ldr r0,[r5]); +0x58 dirty strb + bl PROJECT_TOUCH'),
    'HEADER_BUILD': dict(value=0x0818D734, evidence='M (batch 4, both): +0x3CE add.w r7,r6,#0x8c; addw r5,r4,#0xa44; addw sb,r4,#0xf24 ((0xF24-0xA44)/0xD0 = 6); +0x1B0 adds r7,#0x30; +0x1A2 ldrh r1,[r6,#0x2c]; +0x1BA ldrb.w r3,[r7,#0x22]; +0x1D2 ldrb.w r3,[sl,#0x194] (sl = r4+0x1000); +0x1E0/+0x1E8 [r6,#0x20/#0x21]'),
    'HEADER_TICK': dict(value=0x0818DB64, evidence='M (batch 4, both): +0xA mov.w r2,#0x1dc; +0x1E ldr r0,=MODEL; +0x20 bl HEADER_GEN; +0x26 add.w r1,r6,#0x34 (applied)'),
    'HEADER_ROOT_INIT': dict(value=0x0818DE8C, evidence='M (batch 4, both): +0xE ldr r3,=0x081C5088; +0x10 str r3,[r0],#0x34; one bl caller 0x081777CC after ldr r0,=0x30037248'),
    'SELECT_TRACK': dict(value=0x081413A4, evidence='M (batch 2, both): cmp r1,#7; bhi; ...; +0x1C movw r1,#0x131; adds r0,r5,#4; bl 0x08130E22 (set property)'),
    'BUTTON_EVENT': dict(value=0x08147A3C, evidence='M (batch 2 / 3, both): 0x08147C9C bl the type helper; cmp r0,#0xe; beq; ldrb.w r3,[r6,#0x12c]; cmp r3,#0x17; one-shot path cmp #0x27 / movs r1,#0x27 (0x08147CEE)'),
    'REG_BUILD': dict(value=0x0816CA24, evidence='M (batch 3, both): +8 movw r0,#0x4340 (538 x 32); bl UI_BUMP_ALLOC 0x08104E70; ldr r3,=0x300338FC; str r0,[r3]; emulated: 391 entries, keys 0x002..0x1F1 as 1.6.8, 0x1F2..0x219 new (LiveA/LiveB Plugin, Param 1..32, holes 0x214 / 0x215, Insert, Bypass, Insert Plugin, Creator)'),
    'HEADER_TPL_LOAD': dict(value=0x08146714, evidence='M (batch 4 skeptic): walks the templates add.w r2,#0x1dc, page byte +0x1DA, count cmp r3,#0x28; its template literal = HEADER_TEMPLATES 0x081A9B20'),
    'HEADER_TEMPLATES': dict(value=0x081A9B20, evidence="M (batch 1 / 4): HEADER_TPL_LOAD's literal (the loader the draft's REVIEW asked for); 0x28 x 0x1DC; template 8 page 0x17: Event 0x4B / Sequence 0x4C / Automation 0x4D / Clear 0x4F / Undo 0x1036; template 36 page 0x27: Step 0x4B / Sequence 0x4C / Undo"),
    'DRUM_VIEW_VT': dict(value=0x081AFFB4, evidence="M (batch 1, both): u32 +48 = 0x081662F5 (DRUM_EVENT|1); the drum view ctor's only literal 0x08164F38"),
    'PIANO_VIEW_VT': dict(value=0x081AFF10, evidence='M (batch 2, both): u32 +48 = 0x08163241 (PIANO_EVENT|1)'),
    'HEADER_ROOT_VTABLE': dict(value=0x081C5088, evidence="M (batch 4, both): HEADER_ROOT_INIT+0xE's literal, stored at root+0 (str r3,[r0],#0x34)"),
    'NOTE_GET': dict(value=0x0810F1C8, evidence="M (batch 3, both): add.w r3,r0,#0x3000 (count); 24 B records (add.w ip,r0,r1,lsl #3); the writer's bl at STEP_SAVE_SITE-0x6C"),
    'NOTE_PUT': dict(value=0x0810F0B2, evidence='M (batch 3, both): matches by id +0xC; its append helper 0x0810F07E caps at 512 (cmp.w r5,#0x200)'),
    'XML_ADD': dict(value=0x0810BBA8, evidence='M (batch 3, both): bl at STEP_SAVE_SITE-0xA'),
    'XML_FIND': dict(value=0x0810BB30, evidence='M (batch 3, both): bl at STEP_LOAD_SITE-0x12'),
    'XML_SET_U32': dict(value=0x0810B45A, evidence="M (batch 3, both): bl at STEP_SAVE_SITE-4; formatter 0x0810AF0C, '%d' (0x0819C2CC)"),
    'PUBLISH': dict(value=0x0813AB50, evidence='M (batch 1 / 3, both): 5 bl callers, each ldr r0,=MODEL; drum (view + 0x11424, [view + 0x1141C]), piano (view + 0x11CDB0)'),
    'SEQ_COPY': dict(value=0x08131744, evidence='M (batch 3, both): 9 bl callers, 7 with r2 = model + 0x4580 + 0x6c'),
    'PROJECT_TOUCH': dict(value=0x08134CF0, evidence='M (batch 2, both): SEQ_PAGE_INSERT+0x58: strb r6(1),[model+0x4010]; mov r0,r5; bl here'),
    'GET_PROPERTY': dict(value=0x08130CC8, evidence='M (batch 2, both): 0x081465C0 movw r1,#0x131; adds r0,r4,#4; bl here (model + 4 = properties); 0x08140A18/22 the MIDI out pair'),
    'RESOLVE_OBJECT': dict(value=0x08130862, evidence='M (batch 2, both): count [r0+0x30], entries [entry+0x10] == handle; 0x08137FF0 RESOLVE_OBJECT(*model, handle, &obj)'),
    'SCALE_CONTEXT': dict(value=0x08138508, evidence='M (batch 2, both): 0x08146800 bl here; movs r2,#0x8e; bl CONTEXT_GET; movs r2,#0x8d; bl CONTEXT_GET (the only such caller of 27)'),
    'STEP_SET': dict(value=0x08165B88, evidence='M (batch 1, both): decode_bl(STEP_TOGGLE+0x1A); cmp r1,#0x1f; bhi.w; push.w {r4-r8,lr}; sub sp,#0x40; +0xC mov r4,r0 (r4 = view through STEP_DEFAULTS_READ); tests stub it as stock add / remove (view, idx, on)'),
    'BAR_SET': dict(value=0x081796EE, evidence='M (batch 1 / 2, both): DRUM_HEADER+0x7A bl here (view + 0xEBF0, view + 0x113CC) and the PIANO_HEADER tail (bar, view + 0x11BD50); its loop: ldrh r1,[r6,#2]!; bl SLOT_SET; add.w r4,r4,#0x470'),
    'KEY_DRUM_STEP_PARAM': dict(value=0x182, evidence='M (P2 / P3 batch 3, both; test_keys emulation): REG_BUILD 0x0816EE2A movs r0,#0x64; mov.w r1,#0x182; bl the list helper (Prob, type 7, 100 choices, labels 0x081B0B74); keys 0x002..0x1F1 keep their 1.6.8 numbers. (0x184, DRUM_KEYS word 0, is Pad: a first draft of this entry took it and test_keys caught it)'),
    # P3 test-side entries (test_holdstep, test_step_xml): stock functions the emulated suites run or stub
    'STEP_RELEASE': dict(value=0x08165F34, evidence='M (P3 implementer, capstone vs 1.6.8 0x0815EFE8): STEP_PRESS+0x50, cmp r1,#0xf; bhi; the same step math (+0x444 / +0x438 / +0x434) and the held-stamp read; HOLD_TAP_PAD at +0x48; only view offsets +0x40 and branch targets differ (batch 1 named it)'),
    'STEP_TOUCH': dict(value=0x08165F94, evidence='M (P3 implementer, capstone vs 1.6.8 0x0815F048): bl STEP_TOUCH_INDEX; adds r3,#0x18 (1.6.8 #8, the held index); touch-hold fields 0x114E0 / E4 / E8 / EC / F4 (1.6.8 0x114A0..B4); otherwise identical'),
    'STEP_TOUCH_RELEASE': dict(value=0x0816613C, evidence='M (P3 implementer, capstone vs 1.6.8 0x0815F1F0): ldrb.w [#0x4e0] (touch held), ldr.w r1,[#0x4e4], HOLD_TAP_TOUCH at +0x40; view offsets +0x40 only'),
    'T2_HOLD_SITE_1': dict(value=0x08165F26, evidence='M (P3 implementer): STEP_PRESS+0x42 bl DRUM_HEADER (1.6.8 0x0815EFDA, the same instruction); test_holdstep checks it stays stock'),
    'T2_HOLD_SITE_2': dict(value=0x08165FE2, evidence='M (P3 implementer): STEP_TOUCH+0x4E bl DRUM_HEADER (1.6.8 0x0815F096); test_holdstep checks it stays stock'),
    'XML_DOC_INIT': dict(value=0x0810BF8C, evidence='M (P3 implementer): push {r4-r6,lr}; mov r4,r0; mov r6,r1; mov r5,r2; movs r1,#0; bl = 1.6.8 0x0810A390 (the XML library moved as a block: XML_FIND + 0x45C on both)'),
    'NOTE_SEQ_READER': dict(value=0x08132C60, evidence='M (batch 4, both): the note reader around STEP_LOAD_SITE (+0x98, as 1.6.8 0x08130A10); push {r4-r6,lr}; sub sp,#0x40; mov r4,r1 (node); PROJECT_READ calls it at 0x081338EA'),
    'CONTEXT_GET': dict(value=0x08137610, orig='f0b583b0', evidence='M (batch 2, both): PIANO_HEADER+0x3E bl here (MODEL, view + 0x11CDB0, key 0x61); the scale summary pair'),
    'HEADER_ROOT': dict(value=0x30037248, evidence="M (batch 4, both): HEADER_ROOT_INIT's only caller 0x081777CC: ldr r0,[pc,#0x18] = 0x30037248"),
    'MODEL': dict(value=0x30025AE0, evidence='M (batch 3, both): all 5 PUBLISH callers load r0 = 0x30025AE0; literal count 313 (1.6.8 296 of 0x30025300; 0 of the old value on 1.7.1)'),
    'REGISTRY': dict(value=0x300338FC, evidence="M (batch 3, both): REG_BUILD's ldr r3,=0x300338FC; str r0,[r3] after the 538 x 32 allocation"),
    'DRUM_KEYS': dict(value=0x30000104, evidence="M (batch 1, both): DRUM_HEADER+0x18 ldrne r0,=0x30000104 (pool 0x08165174); boot u16 [0x184,0x181,0x182,0x18A,0,0,0,0] (M4_DATA_INIT + 0x104): slots 5-8 empty; the only words: this literal and the ctor's 0x30000102 (DRUM_KEYS - 2), both read-only copies; no movw / movt writer (computed writers: I)"),
    'UI_TICK_MS': dict(value=0x30038458, evidence='M (batch 1, both): the literal of STEP_PRESS+0x34 (0x08165F30), HOLD_TAP_PAD-6 (0x08165F90), HOLD_TAP_TOUCH-6 (0x081661A8), each followed by ldr r3,[r3]; 43 words'),
    'EV_ENCODER': dict(value=0xd1, evidence="M (batch 1, both): DRUM_EVENT+0x82 cmp r3,#0xd1 -> DRUM_ENCODER(view, ldrh [ev+8], [ev+0xc]); PIANO_EVENT subs #0xcf; cmp #0x1b; tbh[2]. 0xCF still exists with another meaning (DRUM_EVENT+0x38 = 1.6.8's 0xCD case)"),
    'EV_TAB_EVENT': dict(value=0x4b, evidence='M (batch 1, both): DRUM_EVENT subs r3,#0x49; tbb[2] -> DRUM_SET_TAB(view, 0); PIANO_EVENT subs #0x4b; cmp #4; templates 8 / 36'),
    'EV_TAB_SEQUENCE': dict(value=0x4c, evidence='M (batch 1, both): DRUM_EVENT tbb[3] -> DRUM_SET_TAB(view, 1); templates 8 / 36'),
    'EV_TAB_AUTOMATION': dict(value=0x4d, evidence="M (batch 1): template 8's 'Automation' action id; inside PIANO_EVENT's tab range 0x4B..0x4F"),
    'MODEL_PAGE': dict(value=0x12c, evidence='M (batch 3 / 4, both): HEADER_GEN+0x18 ldrb.w r3,[r0,#0x12c]; BUTTON_EVENT 0x08147CA6 ldrb.w r3,[r6,#0x12c]'),
    'MODEL_HEADER_ON': dict(value=0x14c, evidence='M (batch 4, both): HEADER_GEN+8 ldrb.w r6,[r0,#0x14c]'),
    'MODEL_DIRTY': dict(value=0x4010, evidence='M (batch 2, both): SEQ_PAGE_INSERT+0x58 add.w r3,r5,#0x4000; strb r6,[r3,#0x10]; mov r0,r5; bl PROJECT_TOUCH (1.6.8: add.w #0x3000; strb.w [#0xff4])'),
    'MODEL_WORK': dict(value=0x45ec, evidence='M (batch 3, both): 7 SEQ_COPY callers build r2 = add.w rX,rY,#0x4580; adds rX,#0x6c (0x0813AFA6, 0x0813B46E, 0x0813B5F8, 0x0813E6B0, 0x0813E882, 0x0813EC6C, 0x08140396)'),
    'PAGE_SEQ': dict(value=0x17, evidence='M (batch 3 / 4, both): template 8 page byte; BUTTON_EVENT cmp r3,#0x17 / movs r1,#0x17'),
    'PAGE_SEQ_DRUM': dict(value=0x27, evidence='M (batch 3 / 4, both): template 36 page byte; BUTTON_EVENT cmp r3,#0x27 / movs r1,#0x27 (0x08147CEE)'),
    'TYPE_ONESHOT': dict(value=0xe, evidence="M (batch 2, both): BUTTON_EVENT 0x08147CA0 cmp r0,#0xe after the type helper 0x08138630 (vtable[0]); the machine-type table 0x081AEB18 names 0x0E 'OneShots'"),
    'HEADER_DESC_SIZE': dict(value=0x1dc, evidence='M (batch 4, both): HEADER_TICK+0xA mov.w r2,#0x1dc; HEADER_GEN +0xD2 / +0x1D2; HEADER_TPL_LOAD add.w r2,#0x1dc'),
    'HEADER_DESC_ACTIONS': dict(value=0x8c, evidence='M (batch 4, both): HEADER_BUILD+0x3CE add.w r7,r6,#0x8c'),
    'HEADER_ACTIONS': dict(value=0x6, evidence='M (batch 4, both): HEADER_BUILD (0xF24 - 0xA44) / 0xD0'),
    'HEADER_ACTION_SIZE': dict(value=0x30, evidence='M (batch 4, both): HEADER_BUILD+0x1B0 adds r7,#0x30'),
    'HEADER_ACTION_EMPTY': dict(value=0x20, evidence='M (batch 4, both): HEADER_BUILD+0x1E0 ldrb.w r1,[r6,#0x20]'),
    'HEADER_ACTION_LIT': dict(value=0x21, evidence='M (batch 4, both): HEADER_BUILD+0x1E8 ldrb.w r1,[r6,#0x21]'),
    'HEADER_ACTION_GROUP': dict(value=0x22, evidence='M (batch 4, both): HEADER_BUILD+0x1BA ldrb.w r3,[r7,#0x22]'),
    'HEADER_ACTION_ID': dict(value=0x2c, evidence='M (batch 4, both): HEADER_BUILD+0x1A2 ldrh r1,[r6,#0x2c]'),
    'HEADER_APPLIED': dict(value=0x34, evidence='M (batch 4, both): HEADER_TICK+0x26 add.w r1,r6,#0x34; HEADER_ROOT_INIT+0x10 str r3,[r0],#0x34'),
    'HEADER_ARMED': dict(value=0x1194, evidence='M (batch 4, both): HEADER_BUILD+0x3DA add.w sl,r4,#0x1000; +0x1D2 ldrb.w r3,[sl,#0x194]'),
    'KEY_SEL_TRACK': dict(value=0x131, evidence='M (batch 2, both): SELECT_TRACK+0x1C movw r1,#0x131; adds r0,r5,#4; 0x081465C0 GET_PROPERTY(model + 4, 0x131); no registry entry (a model property)'),
    'KEY_SCALE': dict(value=0x8d, evidence="M (batch 2, both): 0x08146812 movs r2,#0x8d; bl CONTEXT_GET after SCALE_CONTEXT; emulated registry 'Scale' type 7, 23 choices (m4_step.c nm_scale's sc < 23)"),
    'KEY_ROOT': dict(value=0x8e, evidence="M (batch 2, both): 0x08146806 movs r2,#0x8e; emulated registry 'Root Note' type 7, 12 choices"),
    'KEY_LFO_SHAPE': dict(value=0x4a, evidence="M (batch 2, both): emulated REG_BUILD: 'LFO Shape' type 7, 9 choices (the C's shape < 9)"),
    'KEY_LFO_RATE': dict(value=0x4b, evidence="M (batch 2, both): emulated REG_BUILD: 'LFO Rate' type 10, 0..1000"),
    'KEY_LFO_DEPTH': dict(value=0x4c, evidence="M (batch 2, both): emulated REG_BUILD: 'LFO Depth' type 10, 0..1000"),
    'KEY_LFO_SRATE': dict(value=0x4f, evidence="M (batch 2, both): emulated REG_BUILD: 'LFO Rate' type 7, 15 choices (srate < 15)"),
    'DRUM_V_CONTAINER': dict(value=0x1141c, evidence="M (P3 batches 1-3, both reviewers): SNAPSHOT's first view read; the drum PUBLISH callers' r2 (ldr [view + it]); step_witness.py derive reads it from stock's code at every build"),
    'DRUM_V_TAB': dict(value=0x11420, evidence="M (P3 batches 1-3, both reviewers): DRUM_SET_TAB's strb of r1 before bl DRUM_HEADER; DRUM_HEADER's tab test; step_witness.py derive reads it from stock's code at every build"),
    'DRUM_V_SEQ': dict(value=0x11424, evidence="M (P3 batches 1-3, both reviewers): DRUM_ENCODER's first read; the drum PUBLISH callers' r1 (sum of the split add); step_witness.py derive reads it from stock's code at every build"),
    'DRUM_V_FIRST': dict(value=0x11434, evidence="M (P3 batches 1-3, both reviewers): STEP_PRESS: idx = step - [view + it] (the ldr before subs r1, r1, r3); step_witness.py derive reads it from stock's code at every build"),
    'DRUM_V_PAD': dict(value=0x11440, evidence="M (P3 batches 1-3, both reviewers): SNAPSHOT: the read compared with ldrh.w r2, [sp, #2]; step_witness.py derive reads it from stock's code at every build"),
    'DRUM_V_STEP_OFFSET': dict(value=0x11444, evidence="M (P3 batches 1-3, both reviewers): STEP_PRESS: the ldr before adds r1, r1, r3; step_witness.py derive reads it from stock's code at every build"),
    'DRUM_V_HELD': dict(value=0x11460, evidence="M (P3 batches 1-3, both reviewers): STEP_PRESS: (add.w r1, r1, #a; adds r1, #b) x 4 with str.w [r0, r1, lsl #2]; HOLD_TAP_PAD / HOLD_TAP_TOUCH: ldr.w r2, [view + 4 idx + it]; step_witness.py derive reads it from stock's code at every build"),
    'DRUM_V_DEF_VEL': dict(value=0x11500, evidence="M (P3 batches 1-3, both reviewers): STEP_EDIT_VEL's add.w r5, r5, #0x11000; str; STEP_DEFAULTS_READ's ldrb; step_witness.py derive reads it from stock's code at every build"),
    'DRUM_V_DEF_PROB': dict(value=0x11504, evidence="M (P3 batches 1-3, both reviewers): STEP_EDIT_PROB's store; STEP_DEFAULTS_READ's second read; step_witness.py derive reads it from stock's code at every build"),
    'DRUM_V_DEF_OFFSET': dict(value=0x11508, evidence="M (P3 batches 1-3, both reviewers): STEP_EDIT_OFFSET's store; step_witness.py derive reads it from stock's code at every build"),
    'DRUM_BAR': dict(value=0xebf0, evidence="M (P3 batches 1-3, both reviewers): DRUM_HEADER's bar call (r0 = view + it, r1 = view + slot descriptor); step_witness.py derive reads it from stock's code at every build"),
    'BAR_SLOT0': dict(value=0x38, evidence="M (P3 batches 1-3, both reviewers): BAR_TEXT's clear-slot helper (mla r0, stride, slot, bar; adds r0, #it); step_witness.py derive reads it from stock's code at every build"),
    'SLOT_STRIDE': dict(value=0x470, evidence="M (P3 batches 1-3, both reviewers): BAR_TEXT's mov.w r3, #it and its clear-slot helper's; step_witness.py derive reads it from stock's code at every build"),
    'SLOT_TEXT_OVR': dict(value=0x2c8, evidence="M (P3 batches 1-3, both reviewers): the clear-slot helper's strb.w r3(0), [slot, #it]; step_witness.py derive reads it from stock's code at every build"),
    'SLOT_TITLE_OFF': dict(value=0x3c8, evidence="M (P3 batches 1-3, both reviewers): SLOT_SET's refresh: add.w r0, r4, #it; bl SLOT_TITLE; step_witness.py derive reads it from stock's code at every build"),
    'PIANO_BAR': dict(value=0x55f0, evidence="M (P3 batches 1-3, both reviewers): PIANO_HEADER's slot-clear loop (r0 = view + it); step_witness.py derive reads it from stock's code at every build"),
    'PIANO_V_NOTE_CTX': dict(value=0x11cdb0, evidence="M (P3 batches 1-3, both reviewers): PIANO_HEADER's first CONTEXT_GET(MODEL, view + it, ...); the Sequence branch reads it + 0x10; step_witness.py derive reads it from stock's code at every build"),
    'PIANO_SEL': dict(value=0x122dd8, evidence="M (P3 batches 1-3, both reviewers): PIANO_HEADER's first PIANO_SELECTED(view, view + it, ...); step_witness.py derive reads it from stock's code at every build"),
    'PIANO_V_SEQMODE': dict(value=0x125e5c, evidence="M (P3 batches 1-3, both reviewers): PIANO_HEADER's mode dispatch (ldrb; cmp #1; beq.w; cmp #2; beq.w; cmp #0; bne.w); step_witness.py derive reads it from stock's code at every build"),
    'PIANO_SLOT_CTX': dict(value=0x11bd50, evidence="M (P3 batches 1-3, both reviewers): PIANO_HEADER's Sequence loop: str [view + it - 4, #4]!; step_witness.py derive reads it from stock's code at every build"),
    'PIANO_SLOT_KEYS': dict(value=0x11bd70, evidence="M (P3 batches 1-3, both reviewers): the Sequence loop: strh [view + it - 2, #2]!; step_witness.py derive reads it from stock's code at every build"),
    'PIANO_SLOT_VALS': dict(value=0x11bd80, evidence="M (P3 batches 1-3, both reviewers): the Sequence loop's CONTEXT_GET output (ctx + 0x30); step_witness.py derive reads it from stock's code at every build"),
    'CLAIM_TOP': dict(value=0x1f2, evidence="M (P3 batches 1-3, both reviewers): 1.6.x: REG_KEYS; 1.7.1: keys 0x1F2..0x219 are stock's plugin block (LiveA/LiveB Plugin, Param 1..32, Insert..), holes 0x214 / 0x215 dispatched by the M7 (0x0805B6B2): our keys stay below 0x1F2, the same 11 as on 1.6.8; step_witness.py derive reads it from stock's code at every build"),
    'KEY_MIDI_PORT': dict(value=0xf, evidence="M (P3 batches 1-3, both reviewers): a paired GET_PROPERTY read of one object (movs r1, #0x10; ... movs r1, #0xf) in stock's MIDI-out reader; registry title; step_witness.py derive reads it from stock's code at every build"),
    'KEY_MIDI_CH': dict(value=0x10, evidence="M (P3 batches 1-3, both reviewers): as KEY_MIDI_PORT; step_witness.py derive reads it from stock's code at every build"),
    'ACT_STRIKE': dict(value=0x000010F0, evidence='ours; free on 1.7.1 (M, batch 4 both): no M4 instruction immediate in 0x10F0..0x10F8, no sub/cmp range reaching it; stock header actions end at 0x1047 (DRUM_EVENT movw #0x1047), template ids at 0x1036, code immediates at 0x104C; step_witness.py checks ACT_* > that bound at every build'),
    'ACT_ROWS': dict(value=0x000010F1, evidence='ours; free on 1.7.1 (M, batch 4 both): no M4 instruction immediate in 0x10F0..0x10F8, no sub/cmp range reaching it; stock header actions end at 0x1047 (DRUM_EVENT movw #0x1047), template ids at 0x1036, code immediates at 0x104C; step_witness.py checks ACT_* > that bound at every build'),
    'ACT_MOD': dict(value=0x000010F2, evidence='ours; free on 1.7.1 (M, batch 4 both): no M4 instruction immediate in 0x10F0..0x10F8, no sub/cmp range reaching it; stock header actions end at 0x1047 (DRUM_EVENT movw #0x1047), template ids at 0x1036, code immediates at 0x104C; step_witness.py checks ACT_* > that bound at every build'),
    'ACT_NM': dict(value=0x000010F3, evidence='ours; free on 1.7.1 (M, batch 4 both): no M4 instruction immediate in 0x10F0..0x10F8, no sub/cmp range reaching it; stock header actions end at 0x1047 (DRUM_EVENT movw #0x1047), template ids at 0x1036, code immediates at 0x104C; step_witness.py checks ACT_* > that bound at every build'),
    # ======== P4 (2026-12-07): the analog group (BE4.21-4.46 Wavetable synth engine) on 1.7.1. Every value measured
    # by a first reviewer and re-measured by a skeptic (P4 batches B1..B7, capstone over stock 1.7.1 565ae126 / 1.6.8);
    # no value disagreement; where the skeptic corrected wording or a witness position its text is used. Read back
    # from stock's code at every analog build by mods/m1/synth_witness.py (all three bases). B7 (drum-only) is recorded
    # for the drums port; drums stays left out on 1.7.1 ========
    'OSC_KERNEL': dict(value=0x10c, evidence='M (P4 B1, reviewer + skeptic): WT_OSC_RENDER 0x08084A92 add.w r0,r4,#0x10c; 0x08084A9E bl WT_KERNEL (its only bl caller); WT_NOTE_START 0x08084B0A add.w r0,r0,#0x10c; bl kernel reset 0x080A7580 (stores only K+0xC0..+0xD8); both masked-identical to 1.6.8 (100 / 14 insns, 0 diffs); synth_witness.py derives it at every build'),
    'VOICE_WT1': dict(value=0x7a4, evidence='M (P4 B1/B2, reviewer + skeptic): WT_ROOT_CTOR 0x080A03E0 (30 insns masked = 1.6.8): addw r7,r4,#0x7a4; addw r6,r4,#0x994; 2 x bl WT_OSC_CTOR 0x08084B40; add.w r3,r4,#0x4c; strd r7,r6,[r4,#0x178]; str.w r3,[r4,#0x180]; synth_witness.py derives it'),
    'VOICE_WT2': dict(value=0x994, evidence='M (P4 B1/B2, reviewer + skeptic): WT_ROOT_CTOR 0x080A0416 addw r6,r4,#0x994 (see VOICE_WT1); synth_witness.py derives it'),
    'VOICE_SUB': dict(value=0x4c, evidence='M (P4 B1/B2, reviewer + skeptic): WT_ROOT_CTOR 0x080A0426 add.w r3,r4,#0x4c; voice base ctor 0x08081B56 adds r0,#0x4c; bl 0x080A64E0 (the sub ctor, vtable 0x080B56EC); synth_witness.py derives it'),
    'ROOT_HANDLE': dict(value=0xc, evidence='M (P4 B1, reviewer + skeptic): root vtable 0x080B5458 slot 10 = 0x08055F21: str r1,[r0,#0xc]; bx lr (a shared base accessor, 47 vtables); H_INPUT 0x0805B7C6 ldr r0,[r0,#0xc]; cmn.w r0,#0x100; synth_witness.py derives it'),
    'BUF_CAPACITY': dict(value=0x0, evidence='M (P4 B1, reviewer + skeptic): SCRATCH_SIZE 0x08054980 (byte-identical to 1.6.8): ldr r3,[r0]; cmp r3,r1; it ge; strge r1,[r0,#4]; bx lr; synth_witness.py derives it'),
    'WT_VOICE_VT_SLOT': dict(value=0x080b54a0, orig='41030a08', evidence="M (P4 B1, reviewer + skeptic): root vtable 0x080B5458 (WT_ROOT_CTOR's literal 0x080A0440, its only occurrence) slot 18; the word 0x080A0341 occurs once"),
    'WT_VOICE_RENDER': dict(value=0x080a0340, evidence='M (P4 B1, reviewer + skeptic): 23 insns masked = 1.6.8 0x0809CA80 (only the b.w tail call to 0x080546A0 differs, itself 35/0); reads stack words 1 and 3 ([sp+0x20] / [sp+0x28] after an 8-register push); our trampoline is stack-neutral'),
    'WT_OSC_VT_SLOT': dict(value=0x080b50a4, orig='81490808', evidence='M (P4 B1, reviewer + skeptic): WT_OSC_CTOR 0x08084B4E ldr r2,=0x080B50A4 (literal 0x08084C0C, its only occurrence); slot 0 = 0x08084981 (unique)'),
    'WT_OSC_RENDER': dict(value=0x08084980, evidence='M (P4 B1, reviewer + skeptic): 100 insns / 320 B masked-identical to 1.6.8 0x08081C40 (immediates exact); render literals 1000.0 / 23.4375 / 255.0 exact'),
    'WT_OSC_PROP_SLOT': dict(value=0x080b50c4, orig='c1470808', evidence='M (P4 B1, reviewer + skeptic): osc vtable slot 8 (0x080847C1, unique)'),
    'WT_OSC_PROPERTY': dict(value=0x080847c0, evidence='M (P4 B1/B3, reviewer + skeptic): 0xC8 B byte-identical to 1.6.8 0x08081A80; switch: ldrh r3,[r1,#0xc]; cmp #3; subs #0xc4; cmp #8; tbb 26 0c 06 0c 0c 36 0c 0c 16: keys {3, 0xC4, 0xC6, 0xC9, 0xCC}, none of ours (synth_witness.py checks the whole range 0xC4..0xCC)'),
    'WT_OSC_NOTE_SLOT': dict(value=0x080b50ac, orig='014b0808', evidence='M (P4 B1, reviewer + skeptic): osc vtable slot 2 (0x08084B01, unique)'),
    'WT_NOTE_START': dict(value=0x08084b00, evidence='M (P4 B1, reviewer + skeptic): 14 insns masked = 1.6.8 0x08081DC0: ldrb.w r1,[r0,#0x1ed]; add.w r0,r0,#0x10c; bl kernel reset'),
    'WT_KERNEL': dict(value=0x080a75c0, evidence='M (P4 B1, reviewer + skeptic): 372 insns / 1256 B masked-identical to 1.6.8 0x080A2000 with exact immediates; only bl caller 0x08084A9E; callees identical (0x08051E40 111/0)'),
    'PARAM_VALUE': dict(value=0x080a5f60, evidence='M (P4 B1, reviewer + skeptic): 56 insns masked = 1.6.8 0x080A09A0; ldr r3,[r0,#0x30]; ldrb.w [r0,#0x28+i]; vstr s0,[r0,#0x3c] at 0x080A6012'),
    'LEVEL_CURVE': dict(value=0x08050180, evidence='M (P4 B1, reviewer + skeptic): 56 insns masked = 1.6.8 0x0804F360'),
    'SMOOTH_SET': dict(value=0x080739e0, evidence='M (P4 B1, reviewer + skeptic): 11 insns masked = 1.6.8 0x08071A20'),
    'SMOOTH_APPLY': dict(value=0x080737e0, evidence='M (P4 B1, reviewer + skeptic): 146 insns masked = 1.6.8 0x08071820 (2 tail-call targets differ: the same scale loop)'),
    'MIX_INTO': dict(value=0x08054140, evidence='M (P4 B1, reviewer + skeptic): 131 insns masked = 1.6.8 0x08052760 (tail calls only)'),
    'SCRATCH_PTR': dict(value=0x08053dc0, evidence='M (P4 B1, reviewer + skeptic): byte-identical to 1.6.8 0x080523E0 (14 B)'),
    'SCRATCH_SIZE': dict(value=0x08054980, evidence='M (P4 B1, reviewer + skeptic): byte-identical to 1.6.8 0x08052FA0 (10 B)'),
    'BUF_FRAMES': dict(value=0x080a7ac0, evidence='M (P4 B1, reviewer + skeptic): byte-identical to 1.6.8 0x080A2500 (10 B)'),
    'EXP2': dict(value=0x08052a00, evidence='M (P4 B1, reviewer + skeptic): 38 insns masked = 1.6.8 0x080518C0'),
    'OCT_RATIO': dict(value=0x08050400, evidence='M (P4 B1, reviewer + skeptic): 40 insns masked = 1.6.8 0x0804F5E0'),
    'NOTE_OCT': dict(value=0x080504a0, evidence='M (P4 B1, reviewer + skeptic): 7 insns masked = 1.6.8 0x0804F680'),
    'SUB_NOISE_TABLE': dict(value=0x080d3f58, evidence="M (P4 B1, reviewer + skeptic): 0x4000 B byte-identical to 1.6.8's 0x080CB9F8; only literal 0x08058758 = core render 0x08058100 + 0x658 (as 1.6.8)"),
    'OSC_DETUNE_MILLI': dict(value=0xc, evidence='M (P4 B1, reviewer + skeptic): WT_OSC_RENDER 0x080849CA vldr s15,[r4,#0xc]; /1000/12'),
    'OSC_OCTAVES': dict(value=0x4, evidence='M (P4 B1, reviewer + skeptic): WT_OSC_RENDER 0x080849DA vldr s14,[r4,#4]'),
    'OSC_PITCH_PARAM': dict(value=0x70, evidence='M (P4 B1, reviewer + skeptic): WT_OSC_RENDER 0x080849E0 add.w r0,r4,#0x70; bl PARAM_VALUE'),
    'OSC_NOTE': dict(value=0x10, evidence='M (P4 B1, reviewer + skeptic): WT_OSC_RENDER 0x080849FE ldr r3,[r4,#0x10]; NOTE_OCT'),
    'OSC_POSITION_PARAM': dict(value=0x30, evidence='M (P4 B1, reviewer + skeptic): WT_OSC_RENDER 0x08084A22 add.w r0,r4,#0x30; WT_OSC_CONNECT key 0xC9 arm adds r0,#0x30'),
    'OSC_LEVEL_PARAM': dict(value=0xb0, evidence='M (P4 B1, reviewer + skeptic): WT_OSC_RENDER 0x08084A36 add.w r0,r4,#0xb0; LEVEL_CURVE'),
    'OSC_SMOOTH': dict(value=0xf8, evidence='M (P4 B1, reviewer + skeptic): WT_OSC_RENDER 0x080849C2 add.w sl,r4,#0xf8 / 0x08084A4E #0xf8: SMOOTH_SET / SMOOTH_APPLY'),
    'OSC_MOVING': dict(value=0x104, evidence='M (P4 B1, reviewer + skeptic): WT_OSC_RENDER 0x08084A72 ldr.w r3,[r4,#0x104]'),
    'OSC_RATE_DIV': dict(value=0x108, evidence='M (P4 B1, reviewer + skeptic): WT_OSC_RENDER 0x08084A1E vldr s15,[r4,#0x108]'),
    'OSC_POSITION': dict(value=0x20, evidence='M (P4 B1, reviewer + skeptic): WT_OSC_RENDER 0x08084A6A str r5,[r4,#0x20]'),
    'OSC_RATE': dict(value=0x1e8, evidence='M (P4 B1, reviewer + skeptic): WT_OSC_RENDER 0x08084A66 vstr s16,[r4,#0x1e8]'),
    'OSC_RESET_FLAG': dict(value=0x1ed, evidence='M (P4 B1, reviewer + skeptic): WT_OSC_PROPERTY key 0xC6 -> 0x080847E8 strb.w r3,[r0,#0x1ed]; WT_NOTE_START ldrb.w r1,[r0,#0x1ed]'),
    'OSC_KFRAC': dict(value=0x1cc, evidence='M (P4 B1, reviewer + skeptic): kernel reset 0x080A7582 str.w [r0,#0xc0] with r0 = osc + 0x10C'),
    'OSC_KIDX': dict(value=0x1d0, evidence='M (P4 B1, reviewer + skeptic): kernel reset 0x080A758A str.w [r0,#0xc4] (behind cbz r1)'),
    'OSC_KLEN': dict(value=0x1e0, evidence='M (P4 B1, reviewer + skeptic): kernel reset 0x080A75A2 strd r3,r2,[r0,#0xd0]: +0x1DC = 1, +0x1E0 = 0x800'),
    'PARAM_ORDER': dict(value=0x28, evidence='M (P4 B1, reviewer + skeptic): PARAM_VALUE ldrb.w r2,[r0,#0x28]; PARAM_CONNECT 0x080A5EE0 (byte-identical) rebuilds +0x28'),
    'PARAM_COUNT': dict(value=0x30, evidence="M (P4 B1, reviewer + skeptic): PARAM_VALUE's first load ldr r3,[r0,#0x30]"),
    'PARAM_CACHE': dict(value=0x3c, evidence='M (P4 B1, reviewer + skeptic): PARAM_VALUE 0x080A6012 vstr s0,[r0,#0x3c]; bx lr'),
    'SUB_DETUNE': dict(value=0x4, evidence='M (P4 B1, reviewer + skeptic): SUB_RENDER 0x080A63FE vldr s15,[r4,#4]'),
    'SUB_FINE_MILLI': dict(value=0xc, evidence='M (P4 B1, reviewer + skeptic): SUB_RENDER 0x080A63D8 vldr s15,[r4,#0xc]; /1000/12'),
    'SUB_NOTE': dict(value=0x10, evidence='M (P4 B1, reviewer + skeptic): SUB_RENDER 0x080A6410 ldr r3,[r4,#0x10]; NOTE_OCT'),
    'SUB_PITCH_PARAM': dict(value=0x84, evidence='M (P4 B1, reviewer + skeptic): SUB_RENDER 0x080A63E8 add.w r0,r4,#0x84; bl PARAM_VALUE'),
    'SUB_OCT_DIV': dict(value=0xdc, evidence='M (P4 B1, reviewer + skeptic): SUB_RENDER 0x080A63F8 ldr.w r3,[r4,#0xdc]; subs #1'),
    'SUB_PW_PARAM': dict(value=0xe4, evidence='M (P4 B1, reviewer + skeptic): SUB_RENDER 0x080A642A add.w r0,r4,#0xe4; bl PARAM_VALUE; bl the PW setter 0x08057E20'),
    'SUB_CORE': dict(value=0x20, evidence='M (P4 B1, reviewer + skeptic): SUB_RENDER 0x080A63AC add.w r7,r4,#0x20 (the core: wave +0, phase +8, stride +0x10, width +0x18)'),
    'SUB_VT_SLOT': dict(value=0x080b56ec, evidence='M (P4 B1, reviewer + skeptic): the sub ctor 0x080A64E0 (56 insns masked = 1.6.8 0x080A0F20) stores the vtable 0x080B56EC (literal 0x080A6594, its only occurrence); slot 0 = 0x080A63A1'),
    'SUB_RENDER': dict(value=0x080a63a0, evidence='M (P4 B1, reviewer + skeptic): 64 insns masked = 1.6.8 0x080A0DE0 (only the b.w tail call to MIX_INTO differs)'),
    'VOICE_OSC1_PTR': dict(value=0x178, evidence='M (P4 B1/B2, reviewer + skeptic): WT_ROOT_CTOR 0x080A042A strd r7,r6,[r4,#0x178]; str.w r3,[r4,#0x180] (WT1, WT2, sub pointers); WT_VOICE_RENDER loops +0x178..+0x180'),
    'MSG_KEY': dict(value=0xc, evidence="M (P4 B1/B3, reviewer + skeptic): WT_OSC_PROPERTY's first insn ldrh r3,[r1,#0xc]; SET_PROPERTY (55 insns = 1.6.8) builds {+0 0x3E, +2 arg 3, +4 0, +8 handle, +0xC key, +0x10 value, +0x14 index}"),
    'MSG_VALUE': dict(value=0x10, evidence='M (P4 B1/B3, reviewer + skeptic): WT_OSC_PROPERTY ldr r3,[r1,#0x10] (0x080847E0 / 0x08084800)'),
    'WT_ROUTE': dict(value=0x0807e8a0, orig='2de9f04f', evidence='M (P4 B2, reviewer + skeptic): prologue push.w {r4-fp,lr}; vpush {d8}; ... mov r4,r0 at 0x0807E8B0 (the only r4 write besides the epilogue); single bl caller 0x0807D280 (message 0x3F); seq lanes ids 9..12 -> root+0xF8+8 id, slot 3'),
    'WT_ROUTE_LEN': dict(value=0x1c26, evidence='M (P4 B2, reviewer + skeptic): 0x0807E8A0..0x080804C6: last insn b.w 0x0807EBC0 at +0x1C22, then nop, zeros, next function push {r4-r7,lr} at 0x080804E0; 2692 insns in lockstep with 1.6.8'),
    'WT_ROUTE_SHA': dict(value='12b63066ecf64c076480139027b71b9761f3fce8f5a4bad4bca2650c1d45b813', evidence="M (P4 B2, reviewer + skeptic): sha256 of 0x0807E8A0..0x080804C6; differs from 1.6.8's only by 6 literal words: thumb pointers to two moved getters (adds r0,#0x2c / #0x38; bx lr, byte-identical)"),
    'WT_OSC_CLEAR_SLOT': dict(value=0x080b50c8, orig='61490808', evidence='M (P4 B2, reviewer + skeptic): osc vtable slot 9 (0x08084961, unique)'),
    'WT_OSC_CLEAR': dict(value=0x08084960, orig='10b50446', evidence='M (P4 B2, reviewer + skeptic): masked = 1.6.8 0x08081C20: PARAM_CLEAR 0x080A5E40 on +0x30 / +0x70 / +0xB0'),
    'WT_OSC_CONNECT_SLOT': dict(value=0x080b50cc, orig='a1480808', evidence='M (P4 B2, reviewer + skeptic): osc vtable slot 10 (0x080848A1, unique)'),
    'WT_OSC_CONNECT': dict(value=0x080848a0, orig='c42a1dd0', evidence='M (P4 B2, reviewer + skeptic): 0xC0 B masked = 1.6.8 0x08081B60 (4 b.w targets: the moved PARAM_CONNECT); key 0xC9 arm mov r2,r3; adds r0,#0x30; b.w PARAM_CONNECT'),
    'FMENV_IDX_TBH': dict(value=0x0807ea7e, orig='bb07240831008408e9083100', evidence='M (P4 B2, reviewer + skeptic): 33 entries (cmp r2,#0x20), ids 3/6/7 -> movs r1,#0 at 0x0807EAE0; voice r5 (ldr r5,[r3,#4]! at 0x0807EA68)'),
    'FMENV_IDX_PAD': dict(value=0x0807eac4, orig='aff30080aff30080aff30080aff30080aff30080aff30080aff30080', evidence='M (P4 B2, reviewer + skeptic): 7 x nop.w; no branch targets it (whole-image scan)'),
    'FMENV_IDX_NEXT': dict(value=0x0807eae2, evidence='M (P4 B2, reviewer + skeptic): rsb r3,r8,r8,lsl#6 after movs r1,#0 (r3 written before read)'),
    'FMENV_SUB_TBH': dict(value=0x0807e926, orig='84033d00b90184013d00', evidence='M (P4 B2, reviewer + skeptic): 32 entries (cmp.w sb,#0x1f), ids 3/6/7 -> movs r1,#0 at 0x0807E9A0; voice r3 (ldr.w r3,[fp,#4] at 0x0807E912)'),
    'FMENV_SUB_PAD': dict(value=0x0807e966, orig='00bfaff30080aff30080aff30080aff30080aff30080aff30080', evidence='M (P4 B2, reviewer + skeptic): nop + 6 x nop.w; no branch targets it'),
    'FMENV_SUB_NEXT': dict(value=0x0807e9a2, evidence='M (P4 B2, reviewer + skeptic): cmp r6,#2 after movs r1,#0'),
    'WT_VOICE_ALLOC': dict(value=0x080a0400, orig='40f68832', evidence='M (P4 B2, reviewer + skeptic): movw r2,#0xb88; movs r1,#2; bl NAMED_ALLOC 0x080A5B80 (thunk -> 0x080A5BA0: lsls r2,r2,#0x1b; bic r2,r5,#0x1f; adds r2,#0x20: 32 B rounding -> 0xBA0)'),
    'WT_VOICE_OSC1': dict(value=0x080a0412, orig='04f2a477', evidence='M (P4 B2, reviewer + skeptic): addw r7,r4,#0x7a4 ... strd r7,r6,[r4,#0x178] at +0x18'),
    'WT_ROOT_BLOCK': dict(value=0x080812a0, orig='2de9f041', evidence='M (P4 B2, reviewer + skeptic): 0x60 B byte-identical to 1.6.8 0x0807F2A0; root vtable +8; 3 vtables hold it (as 1.6.8)'),
    'WT_ROOT_LANES_END': dict(value=0x080812e0, orig='30464146', evidence='M (P4 B2, reviewer + skeptic): mov r0,r6; mov r1,r8; bl 0x0807CC60 (the message loop)'),
    'WT_ROOT_CLEAR_ALL': dict(value=0x0807d182, orig='ddf820a0', evidence='M (P4 B2, reviewer + skeptic): message switch table 0x0807CD0C entry 0x48 (all 78 entries +0x2000 from 1.6.8); slot-9 call at 0x0807D256'),
    'WT_ROOT_MSG_NEXT': dict(value=0x0807cce0, orig='14aa3146', evidence='M (P4 B2, reviewer + skeptic): the root message loop (masked = 1.6.8 0x0807ACE0)'),
    'PROP_TEMPLATE_CMP_A': dict(value=0x08130b7a, orig='40f2213e', note="the property template's default lookup: the instruction holding the entry count (1.6.x cmp.w r3, #n; 1.7.1 movw lr, #n)", evidence="M (P4 B3, reviewer + skeptic): 1.7.1 FORM CHANGED: the default lookup 0x08130B70 holds its bound in movw lr,#0x321 (here) and tests cmp r3,lr; beq (0x08130B82): this entry is the instruction that holds the count (BASE_SETTINGS prop_template form 'movw'; 1.6.x cmp.w r3,#n); the draft 0x08130B82 is the 2-byte cmp + beq (a 4-byte patch there would destroy the beq)"),
    'PROP_TEMPLATE_CMP_B': dict(value=0x08130bd4, orig='40f2213e', note="the property template's array builder: the instruction holding the entry count (1.6.x cmp.w r3, #n; 1.7.1 movw lr, #n)", evidence='M (P4 B3, reviewer + skeptic): the array builder 0x08130BAC: movw lr,#0x321 (here), tested by cmp r3,lr; beq at 0x08130BE6'),
    'PROP_TEMPLATE_LAST': dict(value=0x08130bce, orig='4ff44878', note="the array builder's last index (1.6.x movw r7, #n-1; 1.7.1 mov.w r8, #n-1)", evidence="M (P4 B3, reviewer + skeptic): the array builder: mov.w r8,#0x320 (here), the last index, used through moveq r4,r8 (0x08130BE0) as the final run's end; the last run is the new type 0x31 (insert plugin, entries 766..800): an unpatched 0x320 would truncate it by our 8 entries, so it is patched (movw r8, #n-1)"),
    'PROP_TEMPLATE_LIT_A': dict(value=0x08130ba8, orig='cc701a08', evidence='M (P4 B3, reviewer + skeptic): ldr r2,[pc,#0x30] at 0x08130B76 and ldr r2,[pc,#0x10] at 0x08130B96 resolve here; exactly two aligned words hold 0x081A70CC (this and LIT_B), no movt #0x081A'),
    'PROP_TEMPLATE': dict(value=0x081a70cc, evidence="M (P4 B3, reviewer + skeptic): 0x321 entries {u8 type, 0, u16 key, u32 default}: 41 runs, one per type; type-6 run 154..160 = 1.6.8's; entries 0..620 = 1.6.8's; new types 0x15 (+1), 0x2D (+1), 0x31 (35: keys 0x1F4..0x218 without 0x214/0x215); type 0xFF unused; none of our keys"),
    'PROP_TEMPLATE_LIT_B': dict(value=0x08130cac, orig='cc701a08', evidence='M (P4 B3, reviewer + skeptic): loaded at 0x08130BCC and 0x08130C2A (the array builder)'),
    'KEY_OSC_TYPE': dict(value=0x1c0, evidence='M (P4 B3, reviewer + skeptic): ours. Emulated REG_BUILD (391 entries): empty; not in the template; the one 1.7.1 immediate cmp.w r2,#0x1c0 at 0x08108C74 is a numeric threshold (r2 = r3 asr #4 of a smoothed counter), not a key use; key-range tests in parity with 1.6.8 (M7 0x0805F0B4 0x1B8..0x1D1 and M4 0x08135A34 send 0x1C0 to their default); claim() takes 0x1E3..0x1C1 (11 keys) and never reaches it'),
    'KEY_OSC_SHAPE': dict(value=0x1a7, evidence='M (P4 B3, reviewer + skeptic): ours. Empty in the emulated registry, no immediate in either core, only in the reverb-object range 0x0805B452 (object 0xFFFFFFF1, as 1.6.8 0x08059990)'),
    'KEY_OSC_SYNC': dict(value=0x1ab, evidence='M (P4 B3, reviewer + skeptic): ours. As KEY_OSC_SHAPE'),
    'KEY_OSC_GLIDE': dict(value=0x1b7, evidence='M (P4 B3, reviewer + skeptic): ours. Empty, no immediate, no range test'),
    'KEY_OSC_SUBFM': dict(value=0x18b, evidence='M (P4 B3, reviewer + skeptic): ours. Empty, no immediate, no range test'),
    'KEY_OSC_FM12': dict(value=0x132, evidence='M (P4 B3, reviewer + skeptic): ours. Empty, no immediate, no range test'),
    'KEY_OSC_FMATK': dict(value=0x1a4, evidence='M (P4 B3, reviewer + skeptic): ours. As KEY_OSC_SHAPE'),
    'KEY_OSC_FMDEC': dict(value=0x1a0, evidence='M (P4 B3, reviewer + skeptic): ours. As KEY_OSC_SHAPE'),
    'KEY_WT_OSC_RESET': dict(value=0xc6, evidence="M (P4 B3, reviewer + skeptic): registry 'WTOscReset' (type 6, 0..1, 'oscphasereset'); WT_OSC_PROPERTY tbb case 0xC6 -> strb.w [r0,#0x1ed]"),
    'KEY_FILENAME': dict(value=0x81, evidence="M (P4 B3, reviewer + skeptic): registry 'Filename' type 0x13 (string); the template's type-6 run ends (0x81, 0); 38 GET_STRING callers with key 0x81 on both bases"),
    'GET_STRING': dict(value=0x08137eb6, evidence='M (P4 B3, reviewer + skeptic): wrapper push {r3,lr}; ldr r1,[r1]; ldr r0,[r0]; bl 0x08130EF8; pop (as 1.6.8); inner masked = 1.6.8 0x0812ED98: movs r2,#0xff; bl strncpy x2; strb.w [sb,#0xff] (<= 255 chars + 0)'),
    'ENGINE_PTR': dict(value=0x3000fc50, evidence='M (P4 B3, reviewer + skeptic): all 38 literal-r0 callers of SET_PROPERTY load 0x3000FC50; MODEL_CHILD_EDIT ldr r0,=0x3000FC50; ldr r0,[r0]; bl ENGINE_PROPERTY 0x0810D4D4 (43 insns = 1.6.8)'),
    'TYPE_WAVETABLE': dict(value=0x12, evidence="M (P4 B3/B6, reviewer + skeptic): MX_BUILD 0x081559EE ldrb.w r2,[view+MXV_TYPE]; subs r3,r2,#1; cmp r3,#0x12; tbh: entry 17 (type 0x12) -> 0x08155DF8, the Wavetable case (bl MX_WT_ROWS); the template's type-0x12 run identical"),
    'NODE_CHILDREN': dict(value=0x18, evidence='M (P4 B3, reviewer + skeptic): NODE_CLONE 0x08131488 (78 insns masked = 1.6.8): add.w r1,r2,r3,lsl #2; str r0,[r1,#0x18]'),
    'NODE_CHILD_N': dict(value=0x928, evidence='M (P4 B3, reviewer + skeptic): NODE_CLONE: ldr.w r3,[r2,#0x928]; cmp.w r3,#0x244; ... str.w r3,[r2,#0x928]'),
    'STORE_COUNT': dict(value=0x30, evidence='M (P4 B3, reviewer + skeptic): RESOLVE_OBJECT 0x08130862 ldr.w ip,[r0,#0x30] (84 insns masked = 1.6.8); GET_STRING inner ldr r3,[r0,#0x30]'),
    'REG_BUILD_SITE': dict(value=0x081343ec, orig='38f01afb', evidence='M (P4 B3, reviewer + skeptic): the only bl REG_BUILD in the image (push {r3,lr}; ldr r0,[pc,#0xc]; bl 0x0816CA24; bl 0x08133B80); no literal REG_BUILD|1'),
    'SET_PROPERTY': dict(value=0x0810d55c, evidence='M (P4 B3, reviewer + skeptic): 276 insns masked = 1.6.8 0x0810B920; 105 bl callers'),
    'OBJ_TYPE': dict(value=0x08138630, evidence="M (P4 B3, reviewer + skeptic): 104 insns masked = 1.6.8 0x08135490; returns the object's vtable[0]() (0x08138696)"),
    'NODE_CLONE': dict(value=0x08131488, evidence='M (P4 B3, reviewer + skeptic): 78 insns masked = 1.6.8 0x0812F310 (the child append)'),
    'OBJ_HANDLE': dict(value=0x10, evidence='M (P4 B3, reviewer + skeptic): OBJ_CTOR 0x08130900 (14 insns masked = 1.6.8): str r2,[r0,#0x10] from the post-incremented OBJ_HANDLE_CTR'),
    'TYPE_WT_OSC': dict(value=0x6, evidence="M (P4 B3, reviewer + skeptic): the template's type-6 run holds the WT oscillator keys {3,0xC4,0xC7,0xC9,0x23,0x26,0x81} on both bases; 'blx; cmp r0,#6' 4 sites on each"),
    'NODE_CHILD_CAP': dict(value=0x244, evidence="M (P4 B3, reviewer + skeptic): NODE_CLONE 0x081314F4 cmp.w r3,#0x244; bhs (the child array's capacity)"),
    'PAGE_KEYS_COPY': dict(value=0x0816838e, orig='2df02dfb', evidence="M (P4 B4, reviewer + skeptic): movs r2,#0xb0; ldr r1,=0x081B0078 (11 x 8 u16, byte-identical to 1.6.8's 0x081A17E0, its only literal); add.w r0,r5,#0x11c00; adds r0,#0xec; bl M4_MEMCPY"),
    'PANE_TEXT_1': dict(value=0x0816665c, orig='25f01bff', evidence="M (P4 B4, reviewer + skeptic): mov.w r3,#0x2e0; mul; add.w r0,r5,#0x37c0; adds r0,#0x3c; ldr r1,='Double-tap to load Wavetable'; add r0,r4; bl SLOT_TITLE (view + 0x3590 + 0x26C)"),
    'PANE_TEXT_3': dict(value=0x08166902, orig='25f0c8fd', evidence='M (P4 B4, reviewer + skeptic): and r8,r6,#0x2e0; add.w r0,r8,#0x37c0; adds r0,#0x3c; ldr r1,=hint; add r0,sb; bl SLOT_TITLE'),
    'PANE_TEXT_5': dict(value=0x08166eb0, orig='25f0f1fa', evidence="M (P4 B4, reviewer + skeptic): r4 = view+0x37C0+0x3C, loop step add.w r4,#0x2e0; ldr r1,=hint (0x08166F14); mov r0,r4; bl SLOT_TITLE (the r6 sites are stock's 'No WAV' / 'Loading...', unhooked)"),
    'PANE_TEXT_6': dict(value=0x08166eda, orig='25f0dcfa', evidence='M (P4 B4, reviewer + skeptic): as PANE_TEXT_5 (the same literal 0x08166F14)'),
    'PANE_TITLE_SITE': dict(value=0x081668b4, orig='25f0effd', evidence="M (P4 B4, reviewer + skeptic): and r0,r6,#0x70; add.w r0,r0,#0x2a00; add r0,sb; bl SLOT_TITLE; then movs r2,#0xc9; add r1,sp,#0x32c; bl CONTEXT_GET with no sp write between (the shim's [sp,#0x32c], derived by synth_witness.py)"),
    'BROWSE_POST_SITE': dict(value=0x08167fd2, orig='10f0dbff', evidence='M (P4 B4, reviewer + skeptic): event 0x7D (1.6.8 0x7B): post 0xAA {osc handle at [sp,#0x20]} then movs r3,#0x41 (1.6.8 0x3F); strh [sp,#0x30]; ... bl UI_POST here; ids moved +2, the shim compares none (synth_witness.py derives the offset and ids)'),
    'VALUE_TEXT_1': dict(value=0x0817aa8c, orig='11f003fd', evidence='M (P4 B4, reviewer + skeptic): add.w r0,r4,#0xa8; bl SLOT_TITLE (ldrh.w r1,[r4,#0x9c]; ldr.w r2,[r4,#0xa0] before)'),
    'VALUE_TEXT_2': dict(value=0x0817ad4a, orig='11f0a4fb', evidence='M (P4 B4, reviewer + skeptic): add.w r0,r4,#0xa8; bl SLOT_TITLE'),
    'VALUE_TEXT_3': dict(value=0x0817af64, orig='11f097fa', evidence='M (P4 B4, reviewer + skeptic): add.w r0,r4,#0xa8; bl SLOT_TITLE (label +0x2C8 copied)'),
    'PREFIX_LIT_OSC1': dict(value=0x0816844c, orig='5cc31908', evidence='M (P4 B4, reviewer + skeptic): the only aligned word holding 0x0819C35C; ldr r2,[pc,#0xb4] at 0x08168396; str.w [r3,#0xd9c]'),
    'PREFIX_LIT_OSC2': dict(value=0x08168450, orig='64c31908', evidence='M (P4 B4, reviewer + skeptic): the only aligned word holding 0x0819C364; ldr r2,[pc,#0xb0] at 0x0816839C; str.w [r3,#0xda0]'),
    'DEST_FMT_LIT': dict(value=0x08160bc8, orig='e8c11908', evidence='M (P4 B4, reviewer + skeptic): the only aligned word holding 0x0819C1E8 (DEST_NAME 0x08160AC0 ldr r2)'),
    'STR_PREFIX_OSC1': dict(value=0x0819c35c, orig='5754313a20000000', evidence="M (P4 B4, reviewer + skeptic): 'WT1: ' in an 8 B zero-padded slot (= 1.6.8's bytes)"),
    'STR_PREFIX_OSC2': dict(value=0x0819c364, orig='5754323a20000000', evidence="M (P4 B4, reviewer + skeptic): 'WT2: ' in an 8 B slot"),
    'STR_DEST_OSC_FMT': dict(value=0x0819c1e8, orig='575425643a20257300000000', evidence="M (P4 B4, reviewer + skeptic): 'WT%d: %s' in a 12 B slot"),
    'VIEW_WT_PANE': dict(value=0x3590, evidence='M (P4 B4/B5, reviewer + skeptic): SYNTH_VIEW_CTOR 0x08166FFA add.w r0,r4,#0x3580; adds r0,#0x10; bl pane ctor 0x0819029C (its only two callers); the tick, page builder and row refresh agree (+0x40 from 1.6.8)'),
    'WT_PANE_STRIDE': dict(value=0x2e0, evidence='M (P4 B4, reviewer + skeptic): second pane 0x3870 = 0x3590 + 0x2E0; mov.w r3,#0x2e0 (0x0816661A); loop add.w r4,#0x2e0 (0x08166E5C)'),
    'VIEW_PANE_TITLE': dict(value=0x2a00, evidence='M (P4 B4, reviewer + skeptic): add.w r0,r0,#0x2a00 right before PANE_TITLE_SITE (1.6.8 #0x29c0)'),
    'PANE_TITLE_STRIDE': dict(value=0x70, evidence='M (P4 B4, reviewer + skeptic): and r0,r6,#0x70 (r6 = -row) before PANE_TITLE_SITE'),
    'WT_PANE_HINT': dict(value=0x26c, evidence='M (P4 B4, reviewer + skeptic): pane ctor 0x0819033E add.w r6,r4,#0x26c; bl label ctor (63 insns masked = 1.6.8)'),
    'WT_PANE_FLAGS': dict(value=0x2dc, evidence='M (P4 B4, reviewer + skeptic): WT_PANE_PAINT ldrb [r8,#0x2dc] / #0x2dd / #0x2de / #0x2df; ctor sets 0xF2 / 0xF1 / 0 / 0'),
    'WT_PANE_REDRAW': dict(value=0x31, evidence='M (P4 B4, reviewer + skeptic): pane class slot 0 0x0818FF98: ldrb.w r2,[r0,#0x31] and [r0,#0x32] ORed into the flags (= 1.6.8 0x081844E0)'),
    'WT_PANE_PAINT_SLOT': dict(value=0x081c543c, orig='09001908', evidence='M (P4 B4, reviewer + skeptic): pane class 0x081C5438 (its only literal: the pane ctor) slot 1 = 0x08190009 (unique)'),
    'WT_PANE_PAINT': dict(value=0x08190008, evidence="M (P4 B4, reviewer + skeptic): paint + press: 241 tokens masked = 1.6.8 0x08184550 except the press handler's event ids (+2)"),
    'WT_PANE_FRAMES_DIRTY': dict(value=0x08190432, evidence='M (P4 B4, reviewer + skeptic): 11 insns masked = 1.6.8'),
    'GFX_FILL': dict(value=0x0817004e, evidence='M (P4 B4, reviewer + skeptic): 19 insns masked = 1.6.8 0x08168D62'),
    'GFX_FRAME': dict(value=0x0816fff6, evidence='M (P4 B4, reviewer + skeptic): 13 insns masked = 1.6.8 0x08168D0A'),
    'WIDGET_PAINT_KIDS': dict(value=0x08178e44, evidence='M (P4 B4/B5, reviewer + skeptic): masked = 1.6.8 0x08171C4C: child [+0x1C], next [+0x24], parent [+0x2C], hidden ldrb [+0x30]'),
    'UI_POST': dict(value=0x08178f8c, evidence='M (P4 B4, reviewer + skeptic): 46 insns masked = 1.6.8 0x08171D94 (ldr r0,[r0,#0x2c] parent walk)'),
    'ENC_POS_SET': dict(value=0x0817b558, evidence='M (P4 B4, reviewer + skeptic): 23 insns masked = 1.6.8 0x08174298; str r1,[r0,#0xc] (0x0817B594)'),
    'M4_MEMCPY': dict(value=0x081959ec, evidence='M (P4 B4, reviewer + skeptic): masked = 1.6.8 0x08189466'),
    'STEP_INDEX': dict(value=0xc, evidence="M (P4 B4/B5, reviewer + skeptic): ENC_POS_SET's final store str r1,[r0,#0xc] (0x0817B594; 1.6.8 0x081742D4)"),
    'SYNTH_VIEW_TICK_SLOT': dict(value=0x081afff4, orig='c9641608', evidence='M (P4 B5, reviewer + skeptic): the synth view class (its only literal: SYNTH_VIEW_CTOR 0x08167258) slot 0 = 0x081664C9; slot 12 SYNTH_VIEW_EVENT, slot 13 SYNTH_VIEW_NOTIFY'),
    'SYNTH_VIEW_TICK': dict(value=0x081664c8, evidence='M (P4 B5, reviewer + skeptic): push {r4,r5,lr}; sub sp,#0x74; mov r4,r0; mov r5,r1 (as 1.6.8); masked diff: view offsets +0x40 only'),
    'SYNTH_VIEW_NOTIFY': dict(value=0x08168640, evidence='M (P4 B5, reviewer + skeptic): ldrh r3,[r1]; cmp r3,#0xc7; ... subs r3,#0xaa; cmp #0x1d; tbb: 0xAA page build, 0xC2 / 0xC5 row refresh, 0xC6 shown row, 0xC7 panes (1.6.8: 0xA8 / 0xC0,0xC3 / 0xC4 / 0xC5); 0xC3 is a return on 1.7.1'),
    'SYNTH_ROW_SHOW': dict(value=0x08167d94, evidence='M (P4 B5, reviewer + skeptic): 11 insns: add.w r3,r0,#0x2000; ldr.w r3,[r3,#0x474]; add.w r3,r3,#0x11c00; ldrb.w r1,[r3,#0x1c8]; bl row refresh; bl SYNTH_ROW_BIND'),
    'SYNTH_VIEW_KEYS': dict(value=0x11cec, evidence="M (P4 B5, reviewer + skeptic): PAGE_KEYS_COPY's add.w r0,r5,#0x11c00; adds r0,#0xec; SYNTH_ROW_BIND add.w r8,r7,#0x11c00; #0xea; fp,lsl #4"),
    'SYNTH_VIEW_SHOWN': dict(value=0x2474, evidence='M (P4 B5, reviewer + skeptic): SYNTH_ROW_SHOW / SYNTH_ROW_BIND add.w r3,r0,#0x2000; ldr.w r3,[r3,#0x474]'),
    'SYNTH_SHOWN_ROW': dict(value=0x11dc8, evidence='M (P4 B5, reviewer + skeptic): SYNTH_ROW_SHOW add.w r3,r3,#0x11c00; ldrb.w r1,[r3,#0x1c8]'),
    'SYNTH_VIEW_HANDLES': dict(value=0x247c, evidence='M (P4 B5, reviewer + skeptic): SYNTH_ROW_BIND addw r3,sb,#0x91f; add.w r3,r7,r3,lsl #2 (x3); notify refresh ldr.w [view+0x2000,#0x47c]'),
    'SYNTH_SLOT0': dict(value=0x70, evidence='M (P4 B5, reviewer + skeptic): SYNTH_ROW_BIND add.w r0,r7,#0x38 (the bar); bl 0x08179990: mov.w r3,#0x470; mla r0,r3,r1,r0; adds r0,#0x38 (BAR_SLOT0)'),
    'SYNTH_SLOT_STRIDE': dict(value=0x470, evidence='M (P4 B5, reviewer + skeptic): the bar slot helper 0x08179998 mov.w r3,#0x470 (= SLOT_STRIDE)'),
    'SLOT_HANDLE': dict(value=0x34, evidence='M (P4 B5, reviewer + skeptic): ENC_TURN 0x0817B220 (= 1.6.8 0x08173FA4 but #0xd1): movs r2,#0xd1; strh.w r2,[sp,#4]; ldr r2,[r4,#0x34]; bl UI_POST'),
    'SLOT_STEP': dict(value=0x80, evidence="M (P4 B5, reviewer + skeptic): ENC_TURN add.w r0,r4,#0x80; bl; the bind's ENC_POS_SET(r4+0x80)"),
    'SLOT_STEP_LAST': dict(value=0x98, evidence='M (P4 B5, reviewer + skeptic): ENC_TURN ldr.w r1,[r4,#0x8c]; ldr.w r3,[r4,#0x98]; cmp; beq'),
    'SLOT_KEY': dict(value=0x9c, evidence="M (P4 B5, reviewer + skeptic): ENC_TURN ldrh.w r3,[r0,#0x9c]; VALUE_TEXT_1's ldrh.w r1,[r4,#0x9c]"),
    'SLOT_CUR': dict(value=0xa0, evidence='M (P4 B5, reviewer + skeptic): ENC_TURN ldr.w r3,[r4,#0xa0]; cmp r3,r0; str.w r5,[r4,#0xa0]'),
    'SLOT_VALUE': dict(value=0xa8, evidence='M (P4 B5, reviewer + skeptic): add.w r0,r4,#0xa8 before each VALUE_TEXT_n'),
    'WIDGET_PARENT': dict(value=0x2c, evidence="M (P4 B5, reviewer + skeptic): WIDGET_PAINT_KIDS ldr r3,[r4,#0x2c]; cmp r3,r5; UI_POST's third insn ldr r0,[r0,#0x2c]"),
    'WIDGET_HIDDEN': dict(value=0x30, evidence='M (P4 B5, reviewer + skeptic): WIDGET_PAINT_KIDS ldrb.w r3,[r4,#0x30]; cmp r3,#0; bne'),
    'EV_ROW_REFRESH': dict(value=0xc5, evidence="M (P4 B5/B3, reviewer + skeptic): SYNTH_VIEW_NOTIFY's tbb sends 0xC2 / 0xC5 to the row refresh (0x081686CE), 0xC3 to a return (0x081686C4); stock's own post: MODEL_CHILD_EDIT movs r3,#0xc5 at 0x0813583E (1.6.8 0xC3 at 0x08132C8A); m4_synth.c page_tick posts it"),
    'EV_SYN_BUILD': dict(value=0xaa, evidence='M (P4 B5, reviewer + skeptic): SYNTH_VIEW_NOTIFY tbb 0xAA -> ldr r3,[r1,#4]; ... bl page build 0x0816822C; bl SYNTH_ROW_SHOW (1.6.8 0xA8)'),
    'EV_ROW_SHOW': dict(value=0xc6, evidence='M (P4 B5, reviewer + skeptic): SYNTH_VIEW_NOTIFY tbb 0xC6 -> bl SYNTH_ROW_SHOW (1.6.8 0xC4)'),
    'EV_PANE_TAP': dict(value=0x7d, evidence='M (P4 B4, reviewer + skeptic): SYNTH_VIEW_EVENT 0x08167F14 cmp r3,#0x7d (1.6.8 0x7B): a pane double-tap'),
    'EV_SEL_OSC': dict(value=0xaa, evidence="M (P4 B4, reviewer + skeptic): the double-tap's first post movs r2,#0xaa; strh.w [sp,#0x1c]; osc handle str [sp,#0x20] (1.6.8 0xA8)"),
    'EV_WT_BROWSE': dict(value=0x41, evidence="M (P4 B4, reviewer + skeptic): the double-tap's second post movs r3,#0x41 at BROWSE_POST_SITE - 0x1A (1.6.8 0x3F); that it opens the WAV browser is I (device)"),
    'MX_WT_DEST_TAB': dict(value=0x081af594, evidence='M (P4 B6, reviewer + skeptic): 23 x 24 B, (type, instance, key, CC) identical to 1.6.8 (the string pointers at +0xC / +0x10 moved); refs exactly LIT_1..LIT_4; no word points inside'),
    'MX_WT_DEST_COUNT': dict(value=0x081af58c, orig='17000000', evidence='M (P4 B6, reviewer + skeptic): u32 23; refs exactly N_LIT_1 / N_LIT_3 / N_LIT_4, each 4..8 B before its table literal'),
    'MX_WT_DEST_LIT_1': dict(value=0x08137388, orig='94f51a08', evidence='M (P4 B6, reviewer + skeptic): MX_TYPE_KEYS_POST 0x081372A8: ldr r4,[pc] at 0x0813733E (its only loader)'),
    'MX_WT_DEST_N_LIT_1': dict(value=0x08137384, orig='8cf51a08', evidence='M (P4 B6, reviewer + skeptic): ldr r3,[pc] at 0x08137338'),
    'MX_WT_DEST_LIT_2': dict(value=0x08154ed4, orig='94f51a08', evidence='M (P4 B6, reviewer + skeptic): MX_WT_ROWS+0x28 ldr r4,[pc,#0xf0] (its only loader); then add.w r7,r4,#0x228'),
    'MX_WT_DEST_LIT_3': dict(value=0x08160358, orig='94f51a08', evidence="M (P4 B6, reviewer + skeptic): PR_DEST_ENUM+0xC4 (loader PR_DEST_ENUM+0x90 ldr r2,[pc,#0x30]; the skeptic's correction: +0x74 loads Granular's +0xC0)"),
    'MX_WT_DEST_N_LIT_3': dict(value=0x08160350, orig='8cf51a08', evidence='M (P4 B6, reviewer + skeptic): PR_DEST_ENUM+0xBC (loader +0x5C)'),
    'MX_WT_DEST_LIT_4': dict(value=0x08160bc4, orig='94f51a08', evidence='M (P4 B6, reviewer + skeptic): DEST_NAME 0x08160998 loads it at 0x08160A74 / 0x08160A92'),
    'MX_WT_DEST_N_LIT_4': dict(value=0x08160bc0, orig='8cf51a08', evidence='M (P4 B6, reviewer + skeptic): DEST_NAME loads it at 0x08160A6E'),
    'MX_WT_ROWS': dict(value=0x08154db8, orig='2de9f047', evidence='M (P4 B6, reviewer + skeptic): 102 insns masked = 1.6.8 0x0814DA70 except the view field immediates (+0x58); only bl caller MX_WT_ROWS_SITE'),
    'MX_WT_ROWS_N': dict(value=0x08154dda, orig='1722', evidence='M (P4 B6, reviewer + skeptic): movs r2,#0x17; strb.w r2,[r3,#0xca5] (the row count, view + 0x8ACA5)'),
    'MX_WT_ROWS_END': dict(value=0x08154de6, orig='04f50a77', evidence='M (P4 B6, reviewer + skeptic): add.w r7,r4,#0x228 (23 x 24); r7 never written after'),
    'MX_WT_ROWS_SITE': dict(value=0x08155e0a, orig='fef7d5ff', evidence="M (P4 B6, reviewer + skeptic): MX_BUILD's Wavetable case 0x08155DF8: add.w r3,r4,#0x8a000; ldr r2,=list; str.w r2,[r3,#0xd20]; movs r2,#0x10; strb.w r2,[r3,#0xca6]; mov r0,r4; bl MX_WT_ROWS (the only one)"),
    'MX_WT_SRC_LIT': dict(value=0x08155f10, orig='9cfb1a08', evidence='M (P4 B6, reviewer + skeptic): loaded at 0x08155DBA (Granular) and 0x08155DFC (Wavetable)'),
    'MX_WT_SRC_LIST': dict(value=0x081afb9c, orig='00000d00200001000200040005000800', evidence="M (P4 B6, reviewer + skeptic): (0,13,32,1,2,4,5,8,14,26,30,31,9,10,11,12) = 1.6.8's; ids 3 / 6 absent; refs exactly MX_WT_SRC_LIT and MX_SRC_VALID_LIT"),
    'MX_SRC_VALID': dict(value=0x08154edc, orig='8c468988', evidence="M (P4 B6, reviewer + skeptic): 35 insns masked = 1.6.8 except ldrb.w r2,[r0,#0xca4]; r3 first written at 0x08154EEE (the stub's resume is safe)"),
    'MX_SRC_VALID_LIT': dict(value=0x08154f38, orig='9cfb1a08', evidence='M (P4 B6, reviewer + skeptic): MX_SRC_VALID+0x48 ldr r0,[pc,#0x10] (its only loader)'),
    'MX_SRC_NAME': dict(value=0x08154c38, orig='00b58646', evidence='M (P4 B6, reviewer + skeptic): 29 insns masked = 1.6.8 except ldrb.w r2,[r0,#0xca4] at +0x22; r2/r3 written before read'),
    'MXV_TYPE': dict(value=0x8aca4, evidence='M (P4 B6, reviewer + skeptic): MX_BUILD strb.w r0,[r6,#0xca4] (r6 = view + 0x8A000) after OBJ_TYPE; read by the switch, MX_SRC_VALID+0xA, MX_SRC_NAME+0x22'),
    'MXV_SRC_N': dict(value=0x8aca6, evidence="M (P4 B6, reviewer + skeptic): MX_BUILD's Wavetable case strb.w r2,[r3,#0xca6] after movs r2,#0x10"),
    'MXV_SRC_LIST': dict(value=0x8ad20, evidence="M (P4 B6, reviewer + skeptic): MX_BUILD's Wavetable case str.w r2,[r3,#0xd20]; MX_WT_ROWS's handle clear starts at +0x8AD24 (pre-increment)"),
    'PR_DEST_LIST': dict(value=0x08160be4, orig='2de9f04f', evidence='M (P4 B6, reviewer + skeptic): 171 insns masked = 1.6.8 0x08159CA8, frame sub sp,#0x5c; [sp+0x26] type, [sp+0x28] key (PR_DEST_ENUM(r4, sp+0x26, sp+0x28)), [sp+0x2C] child handle, r4 index, r8 child type, sb = view+0x11CDB8 (not written in the per-child loop)'),
    'PR_DEST_LIST_LEN': dict(value=0x1c8, evidence='M (P4 B6, reviewer + skeptic): pop.w at 0x08160DA2, nop, literal 0x30025AE0 at +0x1C4; 0x08160DAC starts a leaf function'),
    'PR_DEST_LIST_SHA': dict(value='21094975ff3cc5b7634588300b458b7fd451be455fb7276127373527209dfce6', evidence="M (P4 B6, reviewer + skeptic): sha256 of 0x08160BE4..0x08160DAC (1.6.8's recomputes to its stored value)"),
    'PR_DEST_MATCH': dict(value=0x08160ce0, orig='9df826304345', evidence='M (P4 B6, reviewer + skeptic): ldrb.w r3,[sp,#0x26]; cmp r3,r8; bne 0x08160CD0 (16 B back); neither path reads r3 or the flags after'),
    'PR_DEST_ENUM': dict(value=0x08160294, orig='30b50c46', evidence='M (P4 B6, reviewer + skeptic): bytes 0..0xAF identical to 1.6.8; pool +0xB0 = [Granular count, types, keys, WT count, Granular table, WT table]'),
    'PR_DEST_ENUM_LEN': dict(value=0xc8, evidence='M (P4 B6, reviewer + skeptic): code to +0xAF, 6 literals +0xB0..+0xC7; +0xC8 is the next push'),
    'PR_DEST_ENUM_SHA': dict(value='def8bf3ca8b6881a9ae383468af6ab857d3517430e13a2359d19fb61a9fd0106', evidence='M (P4 B6, reviewer + skeptic): sha256 of 0x08160294..0x0816035C'),
    'MX_GRAN_DEST_COUNT': dict(value=0x081af590, orig='25000000', evidence='M (P4 B6, reviewer + skeptic): u32 37; refs 0x0813737C, 0x08160344 (PR_DEST_ENUM+0xB0), 0x08160BB4'),
    'PR_LANE_TOGGLE': dict(value=0x081610f8, orig='2de9f043', evidence='M (P4 B6, reviewer + skeptic): 162 insns masked = 1.6.8 0x0815A1BC except the posted id movs r3,#0xd3 (1.6.8 0xD1) and view offsets; tests'),
    'EV_MX_ROUTE': dict(value=0xd3, evidence="M (P4 B6, reviewer + skeptic): MX_EDIT 0x08154FFC movs r3,#0xd3 (1.6.8 0xD1); PR_LANE_TOGGLE posts it; the model handler's tbh case 0xD2 -> bl MX_SET_ROUTE 0x0813738C; tests"),
    'INST_CELL': dict(value=0x887c, evidence='M (P4 B7, reviewer + skeptic): INST_REFRESH 0x0815ADA6 add.w r4,r5,#0x8800; adds r4,#0x7c; movs r2,#0x1e; bl CONTEXT_GET (+0xC0: the three bar widgets grew 0x40 each)'),
    'INST_FILE': dict(value=0x8884, evidence='M (P4 B7, reviewer + skeptic): set-file 0x0815AF78 str.w r1,[view+0x8000,#0x884]; INST_TICK add.w r1,r0,#0x8800; adds r1,#0x84'),
    'INST_KEYS': dict(value=0x70fc, evidence='M (P4 B7, reviewer + skeptic): INST_REFRESH add.w r6,r0,#0x7100; adds r6,#0xa; sub.w r8,r6,#0x10; ldrh r2,[r8,#2]!'),
    'INST_NATIVE_KEYS': dict(value=0x709c, evidence='M (P4 B7, reviewer + skeptic): cell set 0x0815B4CA: page table buffer view+0x7088, keys at buf + 0x14'),
    'INST_ROW_STRIDE': dict(value=0x50, evidence='M (P4 B7, reviewer + skeptic): INST_REFRESH row loop adds r6,#0x50'),
    'INST_TITLE': dict(value=0x8174, evidence='M (P4 B7, reviewer + skeptic): set-file 0x0815B01C add.w r0,r4,#0x8100; adds r0,#0x74; bl SLOT_TITLE'),
    'INST_TRACK_TYPE': dict(value=0x888c, evidence='M (P4 B7, reviewer + skeptic): cell set 0x0815B3BC bl OBJ_TYPE; add.w r3,r5,#0x8000; strb.w r0,[r3,#0x88c]'),
    'INST_REFRESH': dict(value=0x0815ad30, orig='2de9f04f', evidence='M (P4 B7, reviewer + skeptic): push.w {r4-fp,lr}; same body as 1.6.8 0x08153DF4 with +0xC0 offsets; 3 bl callers, no pointer'),
    'INST_EVENT': dict(value=0x0815b8ac, evidence='M (P4 B7, reviewer + skeptic): class slot 12 (0x081AFDB4 = 0x0815B8AD); encoder case cmp r3,#0xd1 (EV_ENCODER)'),
    'INST_TICK': dict(value=0x0815c5c4, evidence='M (P4 B7, reviewer + skeptic): class slot 0 (0x081AFD84 = 0x0815C5C5); add.w r1,r0,#0x8800; adds r1,#0x84 (INST_FILE)'),
    'KEY_DR_FIRST': dict(value=0x1ae, evidence='M (P4 B7, reviewer + skeptic): ours. 0x1AE..0x1B4 empty in the emulated registry, no immediates, only the reverb-object range 0x0805B452'),
    'KEY_DR_ENGINE': dict(value=0x1a8, evidence='M (P4 B7, reviewer + skeptic): ours. As KEY_DR_FIRST (runtime consumers not re-measured: drums port)'),
    'KEY_DR_TRACK': dict(value=0x1a2, evidence='M (P4 B7, reviewer + skeptic): ours. As KEY_DR_FIRST (runtime consumers not re-measured: drums port)'),
    'KEY_POLY_MODE': dict(value=0x2e, evidence="M (P4 B7, reviewer + skeptic): registry 'Poly Mode' type 7, 6 choices; One-Shot key table 0x081AEAD8 +0x16"),
    # P4 test-side entries (test_analog / test_synth_ui / test_native_props): stock functions the emulated suites run, stub or
    # check, measured by the P4 implementer (capstone vs 1.6.8: first 40-60 instructions, branch targets / PC literals masked)
    'GFX_CACHE_LDR': dict(value=0x08116FC2, evidence='M (P4 implementer): ldr r0,[pc,#0xf0]; bl GFX_CACHE_INIT 0x0818BFDC (as 1.6.8 0x0811538A)'),
    'MENU_COUNT': dict(value=0x08145FFC, orig='0823', evidence="M (P4 implementer): str r3,[sp]; movs r3,#8; add.w r2,r6,#0x190 (as 1.6.8 0x08142EB4; the next movs r1 colour is #0xf8, 1.6.8 #0xf6); test_synth_ui checks it stays stock"),
    'PANE_TEXT_4': dict(value=0x08166EA6, orig='25f0f6fa', evidence="M (P4 B4 skeptic, implementer): in PANE_TEXT_5 / 6's function: ldr r1,='No WAV'; mov r0,r6 (view + 0x3154, stride 0x360); bl SLOT_TITLE (as 1.6.8 0x0815FF5E: PANE_TEXT_5 - 0xA): stock's label, not hooked; tests"),
    'ENGINE_CTOR': dict(value=0x0805CF00, evidence="M (P4 B3, both): the M7 engine constructor, one caller 0x08091B8E on an allocation of 0x164E0 (literal at 0x08091B7E); its tail memset(engine + 0x952B, 0, 0x21A = REG_KEYS) (movw r0,#0x952b 0x0805D1FE, movw r2,#0x21a, bl 0x080ABAAC at 0x0805D236: the body's last bl) then strb 1 to +0x31 / +0x27 / +0x05 (r8 = engine + 0x9000); H_INPUT tests the same byte (movw r0,#0x952b; ldrb r2,[r2,r0] at 0x0805B502). The body changed (token similarity 0.741: new fields); test_analog OD7 runs it with every other call stubbed; tests only"),
    'KEY_MX_FIRST': dict(value=0x16F, evidence="M (P4 implementer): emulated REG_BUILD on both bases: 0x16F 'Source 1' type 4, 0x170 'Amount 1' type 11, 0x171 'Source 2' (the Mod Matrix row keys, unchanged); tests (test_native_props FmEnvMatrix)"),
    'PANE_TEXT_2': dict(value=0x08166816, orig='25f03efe', evidence="M (P4 B4 skeptic, implementer): add.w r0,r0,#0x3140; adds r0,#0x14; ldr r1,='No WAV'; add r0,sb; bl SLOT_TITLE (view + 0x3154, stride 0x360: stock's label, not hooked; tests)"),
    'SYNTH_VIEW_CTOR': dict(value=0x08166F20, evidence='M (P4 B5 / implementer): 40 insns masked = 1.6.8 0x0815FFD8 but the view offsets (+0x40); its literal 0x08167258 holds the class (SYNTH_VIEW_TICK_SLOT); the panes at +0x3590 / +0x3870'),
    'SYNTH_VIEW_EVENT': dict(value=0x08167E48, evidence='M (P4 B5 / implementer): the class slot 12 (0x081B0024 = 0x08167E49); masked = 1.6.8 0x08160F00 but the UI ids +2 (cmp #0xf1 / #0xce / #0x7b, movs #0xaa) and view offsets +0x40'),
    'SYNTH_VIEW_EV_SLOT': dict(value=0x081B0024, orig='497e1608', evidence='M (P4 B5): synth view class 0x081AFFF4 + 0x30 = SYNTH_VIEW_EVENT | 1'),
    'DEST_NAME': dict(value=0x08160998, evidence='M (P4 B6 / implementer): 60 insns masked = 1.6.8 0x08159A5C but ldr.w r2,[r2,#0xdb8] (the track handle, view + 0x11CDB8); loads MX_WT_DEST_N_LIT_4 / LIT_4 and DEST_FMT_LIT'),
    'MODEL_CHILD_EDIT': dict(value=0x0813572C, evidence='M (P4 B3, both; implementer: 60 insns masked = 1.6.8 0x08132B78): the only code change is its row-refresh post movs r3,#0xc5 (1.6.8 #0xc3) at 0x0813583E (EV_ROW_REFRESH)'),
    'MX_SET_ROUTE': dict(value=0x0813738C, orig='2de9f04f', evidence='M (P4 B6, both; implementer: 40 insns masked = 1.6.8 0x081347E4, 0 diffs): the model handler tbh case 0xD2 (EV_MX_ROUTE 0xD3) -> bl here, its only caller'),
    'PATCH_READ': dict(value=0x081339AC, evidence='M (P4 implementer): 40 insns masked = 1.6.8 0x0813163C, 0 diffs'),
    'PROJECT_WRITE': dict(value=0x081334E0, evidence='M (P4 implementer): masked = 1.6.8 0x08131220 but the path kept in [sp,#8] (not r8; P0 SAVE_WRITE_SITE)'),
    'PROJECT_READ': dict(value=0x081336B4, evidence='M (P4 implementer): masked = 1.6.8 0x081313EC up to an added null check (cmp r0,#0; beq.w) after its first call; tests run it'),
    'PROP_PUSH': dict(value=0x0813FAE8, evidence='M (P4 implementer): masked = 1.6.8 0x0813E4B8 but the frame 8 B larger (sub.w sp,#0x254; its slots +8) and the object in sl'),
    'LOAD_PUSH_ALL': dict(value=0x08141CEC, evidence='M (P4 implementer): masked = 1.6.8 0x0813FEC8 but two model offsets +0x1C (adds r0,#0x6c / #0x50)'),
    'CELL_TYPE_OF': dict(value=0x081333B8, evidence="M (P4 implementer): masked = 1.6.8 0x08131168 but the type-name table bound cmp r4,#0x32 (#0x30: type 0x31's name) and a plugin-name check before its default"),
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
