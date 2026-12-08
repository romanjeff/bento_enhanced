/* P4 (1.7.1, docs/plan-171-port.md "P4 as built"): the DSP ELF in two regions. HOT = window A in flash bank 1 (M7_DSP +
 * build.DSP_TRAMP_BYTES .. M7_DSP_LIMIT, 30 KB): everything that runs per sample or every block on every voice. COLD = the
 * DSP_COLD block in the bank-2 append run: the event-rate and conditional per-block functions (P4 review: some run every
 * block while their condition holds, e.g. wt_frame_dc while Position moves; bank 2 has bank 1's latency), build.py's DSP_COLD_FUNCS, whose
 * input sections build.py writes in place of the placeholder below (exact names: a KEEP for the entry points the
 * trampolines call, the static functions by their mangled section names). Cold code executes through the default map
 * like M7_CODE (bank 2; nothing of it runs before MPU_SETUP: every entry is a vtable slot or a message handler). The same
 * rules as dsp.ld otherwise (1.6.x keeps dsp.ld: its link, and so its bytes, are unchanged). */
MEMORY {
  HOT (rx) : ORIGIN = 0x0, LENGTH = 0x0      /* set per build by build.py (compile_dsp) */
  COLD (rx) : ORIGIN = 0x0, LENGTH = 0x0     /* set per build by build.py (compile_dsp) */
}
SECTIONS {
  .text.cold : { COLD_SECTIONS } > COLD
  .text : { KEEP(*(.text.an_enter .text.an_osc .text.dr_render)) *(.text*) *(.rodata*) } > HOT
  .data : { *(.data*) } > HOT
  .bss  : { *(.bss*) *(COMMON) } > HOT
  .init_array : { KEEP(*(.init_array*)) KEEP(*(.ctors*)) } > HOT   /* kept, so a constructor is refused, not dropped */
  .ARM.extab : { *(.ARM.extab*) } > HOT
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.attributes) *(.comment) }
}
ASSERT(SIZEOF(.data) == 0 && SIZEOF(.bss) == 0, "RAM data not allowed in the DSP ELF")
ASSERT(SIZEOF(.init_array) == 0, "static constructors not allowed in the DSP ELF")
ASSERT(SIZEOF(.ARM.extab) == 0, "unwind tables not allowed in the DSP ELF (-fno-unwind-tables)")
