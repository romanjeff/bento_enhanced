# SPDX-License-Identifier: GPL-3.0-or-later
"""Independent record of every stock struct offset, registry key and event id (and the registry's
size) bento_enhanced relies on, per base. Kept apart from the base tables on purpose.

The tables (bases/stock_*.py) feed the build, the C header and the tests alike, so a wrong value
there would pass every suite (a test that reads S.KEY_MUTE agrees with C that reads S_KEY_MUTE).
This file is the second record: build.py refuses a base whose table differs from it in any of
these (bases.verify_expected), and tools/addrmap/gen_table.py marks such a draft entry REVIEW.
Addresses are not repeated here: code / data / RAM entries are checked against the image itself
(fingerprints and literal counts, CHECKS in each table).

Write a value here only from your own check in that firmware (say how, in the comment). None
means "not independently measured yet"; a table entry with a value but None here is REVIEW.

stock_161: the literals of the pre-S1 sources (v3.72, whose rebuild is byte-identical) and of the
tests / display emulator of that snapshot.
"""

STOCK_161 = dict(
    REG_KEYS=499,
    # pad router, model fields
    ROUTER_SEL_TRACK=0x2C8, ROUTER_PAD_KEYS=0x2CC,
    MODEL_PAGE=0x12C, MODEL_PREV_PAGE=0x13A, MODEL_CTX=0x13C, MODEL_SEQ=0x144, MODEL_SCENE=0x148,
    MODEL_PAD_LEDS=0x19C4, MODEL_DIRTY=0x36C4, MODEL_MIXER_MODE=0x3C7C, MODEL_WORK=0x3C80,
    # header bar: root, button widgets, description and its action records
    HEADER_APPLIED=0x34, HEADER_BUTTONS=0x54C, HEADER_BUTTON_STRIDE=0xD0, HEADER_BUTTON_COUNT=12,
    HEADER_BUTTON_HIDDEN=0x30, HEADER_BUTTON_LABEL=0x6D, HEADER_ARMED=0x117C,
    HEADER_DESC_SIZE=0x1C4, HEADER_DESC_ACTIONS=0x74, HEADER_ACTIONS=6, HEADER_ACTION_SIZE=0x30,
    HEADER_ACTION_EMPTY=0x20, HEADER_ACTION_LIT=0x21, HEADER_ACTION_GROUP=0x22, HEADER_ACTION_ID=0x2C,
    # registry / parameter keys
    KEY_SEL_TRACK=0x131, KEY_SEL_CLIP=0x133, KEY_MUTE=0x13D, KEY_SOLO=0x13E,
    KEY_MX_FIRST=0x171, KEY_MX_LAST=0x176, KEY_DRUM_STEP_PARAM=0x184,
    KEY_LFO_SHAPE=0x4A, KEY_LFO_RATE=0x4B, KEY_LFO_DEPTH=0x4C, KEY_LFO_SRATE=0x4F,
    KEY_ENV_A=0x1E, KEY_ENV_D=0x1F, KEY_ENV_S=0x20, KEY_ENV_R=0x21,
    KEY_LOOP_ROW=0x6F, KEY_SEQ_ROW=0x73, KEY_SCALE=0x8D, KEY_ROOT=0x8E,
    # M4 UI events, pages, buttons, object types
    EV_ENCODER=0xCF, EV_MX_TAKE_TRACK=0xA8, EV_PAGE_CHANGE=0x0A,
    EV_TAB_EVENT=0x49, EV_TAB_SEQUENCE=0x4A, EV_TAB_AUTOMATION=0x4B,
    EV_MX_SELECT=0x02, EV_DASHBOARD=0x03, EV_DASHBOARD_ALT=0x16, EV_MX_REBUILD=0xC3,
    EV_BUTTON=0x73, EV_TRACK_PROPERTY=0xD3, EV_MIXER_PAD_MODE=0x10C,
    UI_CODE_ENCODER=0xAB, UI_CODE_PRESS=0xAF, UI_CODE_RELEASE=0xB0,
    BTN_TRACKS=2, BTN_LAUNCH=3, BTN_MIXER=5, BTN_INST=10, BTN_SEQ=11,
    PAGE_TRACKS=0x02, PAGE_INST=0x07, PAGE_INST_ALT1=0x09, PAGE_INST_ALT2=0x14, PAGE_SEQ=0x17,
    PAGE_SEQ_ALT=0x1A, PAGE_LAUNCH=0x1E, PAGE_MIXER=0x1F, PAGE_SEQ_DRUM=0x27,
    HEADER_TPL_SEQ_DRUM=36, HEADER_TPL_SEQ=8, HEADER_TPL_SEQ_ALT=20,
    TYPE_ONESHOT=0x0E, TYPE_LOOP=0x11, CHILD_LOOP_CLIPS=0x2E, CHILD_SEQUENCES=0x18,
    ENGINE_PROP_CLIP=0x63, ENGINE_PROP_RUN=0x64,
    MXSRC_NONE=0x00, MXSRC_LFO1=0x04, MXSRC_LFO2=0x05, MXSRC_ENV1=0x01, MXSRC_ENV2=0x02,
    MXSRC_VEL=0x0D, MXSRC_PRESS=0x20, MXSRC_KEY=0x0E,
    MIDI_JT_FIRST=0x5B,
    # M7 engine / track events
    EV_PAD_PRESS=0xAC, EV_PAD_RELEASE=0xAD, EV_PAD_PRESSURE=0xAE, EV_VOICE_PRESSURE=0x0E,
    EV_TRACK_NOTE_ON=0x02, EV_TRACK_NOTE_OFF=0x03, EV_OBJ_NOTE_ON=0xB9, EV_OBJ_NOTE_OFF=0xBA,
    EV_MIDI_NOTE_ON=0x5B, EV_MIDI_NOTE_OFF=0x5C, EV_MIDI_BEND=0x5D, EV_MIDI_CC=0x5E,
    EV_MIDI_POLY_AT=0x5F, EV_MIDI_CHAN_AT=0x60, EV_MIDI_RT_FIRST=0x61, EV_MIDI_RT_LAST=0x63,
    # fields of stock objects the black box reads (m7_diag.c literals of v3.72)
    MIDI_RING_RD=0x2340, MIDI_RING_WR=0x2360, LOAD_RING_VALUES=0x8, LOAD_RING_IDX=0x408, LOAD_RING_START=0x414,
    LINK_TX=0x190, LINK_RX=0x194, LINK_BAD=0x19C, LINK_VERSION=0x1A2, SPI_STATE=0x81, PASS_TIMER_LAST=0x4,
    AUDIO_BLOCK_WRONG_HALF=0x4, AUDIO_BLOCK_HEAD=0xC, AUDIO_BLOCK_HEAD_WRONG=0x18,
    AUDIO_GAP_MAX=0x8, AUDIO_GAP_UNDER=0xC, AUDIO_GAP_OVER=0x10, AUDIO_GAP_TIMEOUTS=0x14, AUDIO_GAP_POLLS=0x18,
    AUDIO_GAP_WAITS=0x1C,
    # UI page set (test_notemod_real; v3.65's literals)
    UI_PAGE_PIANO=0x2ED980, UI_PAGE_DRUM=0x675AF8,
    MODEL_HEADER_ON=0x14C,         # HEADER_GEN 0x08134808 ldrb.w r6,[r0,#0x14c]; beq.w out
    # S6a (Analog; the group is 1.6.8 only): Playground's 1.6.1 values, checked in this image (rc20/s6a)
    KEY_OSC_TYPE=None, KEY_OSC_SHAPE=None, KEY_OSC_SYNC=None, KEY_OSC_GLIDE=None,   # BE4.40 native keys: 1.6.8 only
    KEY_OSC_SUBFM=None, KEY_OSC_FM12=None, KEY_OSC_FMATK=None, KEY_OSC_FMDEC=None,  # P3, BE4.43 FM env: 1.6.8 only
    SYNTH_VIEW_KEYS=None, SYNTH_VIEW_HANDLES=None,
    KEY_WT_OSC_RESET=None, VIEW_WT_PANE=None, WT_PANE_STRIDE=None, WT_PANE_HINT=None, WT_PANE_FLAGS=None,   # BE4.40
    WT_PANE_REDRAW=None, VIEW_PANE_TITLE=None, PANE_TITLE_STRIDE=None, WIDGET_PARENT=None, WIDGET_HIDDEN=None,   # identity:
    SYNTH_SLOT0=None, SYNTH_SLOT_STRIDE=None, SLOT_KEY=None, SLOT_HANDLE=None, SLOT_VALUE=None,               # 1.6.8 only
    SLOT_STEP=None, SLOT_STEP_LAST=None, SLOT_CUR=None, SYNTH_VIEW_SHOWN=None, SYNTH_SHOWN_ROW=None,
    VOICE_DESC=None, VOICE_CURSOR=None, VOICE_RATIO=None, VOICE_PITCH_PARAM=None, VOICE_LFO1=None,   # S6c drums: 1.6.8 only
    ROOT_FINE=None, ROOT_LOOP=None, ROOT_VOICES=None, ROOT_VOICE_N=None, VOICE_SERIAL=None, VOICE_FORWARD=None, BUF_CAPACITY=None,
    MXV_TYPE=None, MXV_SRC_LIST=None, MXV_SRC_N=None,   # BE4.46 S2 (the Mod Matrix view's source list): 1.6.8 only
    INST_CELL=None, INST_FILE=None, INST_TRACK_TYPE=None, INST_KEYS=None, INST_NATIVE_KEYS=None, INST_ROW_STRIDE=None,   # S6c-2: 1.6.8 only
    INST_TITLE=None, NODE_CHILDREN=None, NODE_CHILD_N=None, STORE_COUNT=None, KEY_DR_FIRST=None, KEY_DR_ENGINE=None, KEY_DR_TRACK=None, KEY_FILENAME=None, KEY_POLY_MODE=None,
    ACT_WAVETABLE=0x102A,          # menu table 0x081981F8 cell 5 {0x102A, 'Wavetable'}
    TYPE_WAVETABLE=0x12,           # Playground's analog_pane / menu checks
    ROOT_HANDLE=0x0C, VOICE_WT1=0x7A4, VOICE_WT2=0x994, VOICE_SUB=0x4C, OSC_KERNEL=0x10C,   # WT root ctor 0x0809BF20
    ACT_INST_FIRST=0x1023,         # menu table 0x081981F8 cell 0 (cells 0..7 = 0x1023..0x102A)
    VIEW_NOWAV_LABEL=0x3114,       # page builder 0x0815E124: add.w r6,r0,#0x3100; adds r6,#0x14 -> "No WAV" (0x0815E1AE)
    # P3 (docs/plan-171-port.md): the step code's view fields / slot geometry / keys, from the v3.72 C literals; each also
    # read back from stock's code at every build (step_witness.py derive, which agrees on all three bases)
    DRUM_V_CONTAINER=0x113dc,
    DRUM_V_TAB=0x113e0,
    DRUM_V_SEQ=0x113e4,
    DRUM_V_FIRST=0x113f4,
    DRUM_V_PAD=0x11400,
    DRUM_V_STEP_OFFSET=0x11404,
    DRUM_V_HELD=0x11420,
    DRUM_V_DEF_VEL=0x114c0,
    DRUM_V_DEF_PROB=0x114c4,
    DRUM_V_DEF_OFFSET=0x114c8,
    DRUM_BAR=0xebf0,
    BAR_SLOT0=0x38,
    SLOT_STRIDE=0x468,
    SLOT_TEXT_OVR=0x2c8,
    SLOT_TITLE_OFF=0x3c8,
    PIANO_BAR=0x55f0,
    PIANO_V_NOTE_CTX=0x11cd00,
    PIANO_SEL=0x122d28,
    PIANO_V_SEQMODE=0x125dac,
    PIANO_SLOT_CTX=0x11bca0,
    PIANO_SLOT_KEYS=0x11bcc0,
    PIANO_SLOT_VALS=0x11bcd0,
    CLAIM_TOP=0x1f3,
    KEY_MIDI_PORT=0xf,
    KEY_MIDI_CH=0x10,
    # P4: analog's names (1.6.8 and later)
    OSC_DETUNE_MILLI=None, OSC_OCTAVES=None, OSC_PITCH_PARAM=None, OSC_NOTE=None, OSC_POSITION_PARAM=None, OSC_LEVEL_PARAM=None, OSC_SMOOTH=None, OSC_MOVING=None, OSC_RATE_DIV=None, OSC_POSITION=None, OSC_RATE=None, OSC_RESET_FLAG=None, OSC_KFRAC=None, OSC_KIDX=None, OSC_KLEN=None, PARAM_ORDER=None, PARAM_COUNT=None, PARAM_CACHE=None, SUB_DETUNE=None, SUB_FINE_MILLI=None, SUB_NOTE=None, SUB_PITCH_PARAM=None, SUB_OCT_DIV=None, SUB_PW_PARAM=None, SUB_CORE=None, VOICE_OSC1_PTR=None, MSG_KEY=None, MSG_VALUE=None, OBJ_HANDLE=None, STEP_INDEX=None, TYPE_WT_OSC=None, EV_ROW_REFRESH=None, EV_SYN_BUILD=None, EV_ROW_SHOW=None, EV_PANE_TAP=None, EV_SEL_OSC=None, EV_WT_BROWSE=None, EV_MX_ROUTE=None,
)

# 1.6.8: only what was measured in the 1.6.8 image by someone other than the generator's mapping.
STOCK_168 = {**dict.fromkeys(STOCK_161, None), **dict(
    REG_KEYS=498,                 # registry walk: 498 entries (rc14 layout; plan "What changed")
    ROUTER_SEL_TRACK=0x308,       # LIVE_SITE hand check: router +0x2C8 -> +0x308
    ROUTER_PAD_KEYS=0x30C,        # and +0x2CC -> +0x30C
    MODEL_DIRTY=0x3FF4,           # #0x6c4 uses 20 -> 6, #0xff4 uses 1 -> 24 (S1 draft review)
    HEADER_DESC_SIZE=0x1DC,       # template loop at 0x081435E4: add.w r2, r2, #0x1dc; HEADER_GEN copies 0x1DC
    KEY_SEL_TRACK=0x131,          # immediate counts (S1 draft review); DRUM_ENCODER / MX_EDIT hand checks
    KEY_MUTE=0x13B, KEY_SOLO=0x13C,         # immediate counts; TRACK_PROPERTY_EVENT keys move down 2
    KEY_MX_FIRST=0x16F, KEY_MX_LAST=0x174,  # MX_EDIT hand check: key range 0x171 -> 0x16F
    KEY_DRUM_STEP_PARAM=0x182,    # DRUM_ENCODER hand check: key base 0x183 -> 0x181 (same -2 shift)
    KEY_SCALE=0x8D, KEY_ROOT=0x8E,  # hand check 0x081419DE -> 0x081436A8: keys 0x8E / 0x8D unchanged
    # S2: the event ids the black box reads, each from the 1.6.8 code that posts or compares it
    EV_PAD_PRESS=0xAC,            # pad receiver movs r3,#0xac at 0x0808DEBA
    EV_PAD_RELEASE=0xAD,          # pad receiver movs r3,#0xad at 0x0808DCFE
    EV_PAD_PRESSURE=0xAE,         # pad router cmp r3,#0xae at 0x08085FFA
    EV_VOICE_PRESSURE=0x0E,       # External handler: not 2/3 -> bne.w at POLY_SITE 0x08062986 (0x0E path as 1.6.1)
    EV_TRACK_NOTE_ON=0x02,        # External handler cmp r3,#2 at 0x08062980
    EV_TRACK_NOTE_OFF=0x03,       # cmp r3,#3 at 0x08062984
    EV_OBJ_NOTE_ON=0xB9,          # cmp r3,#0xb9 at 0x0805D620
    EV_OBJ_NOTE_OFF=0xBA,         # cmp r3,#0xba at 0x0805D624
    EV_MIDI_NOTE_ON=0x5B,         # M4 MIDI task cmp r5,#0x5b at 0x081053D8; subs #0x5b, cmp #8 (MIDI_JT 0x081053EC)
    EV_MIDI_NOTE_OFF=0x5C,        # cmp r5,#0x5c at 0x081053DC; MIDI_JT[1]
    EV_MIDI_BEND=0x5D,            # MIDI_JT[2]
    EV_MIDI_CC=0x5E,              # MIDI_JT[3]
    EV_MIDI_POLY_AT=0x5F,         # MIDI_JT[4] = M4_LOOP (unused by stock)
    EV_MIDI_CHAN_AT=0x60,         # MIDI_JT[5] = M4_LOOP (unused by stock)
    EV_MIDI_RT_FIRST=0x61,        # MIDI_JT[6]
    EV_MIDI_RT_LAST=0x63,         # MIDI_JT[8], bound cmp r5,#8 at 0x081053E2
    MIDI_JT_FIRST=0x5B,           # subs r5,#0x5b at 0x081053E0; cmp r5,#8; ldr.w pc,[r3,r5,lsl #2] at 0x081053E8
    # S2 review: fields of stock objects the black box reads, from the 1.6.8 code that uses them (scratch rc17/s3)
    MIDI_RING_RD=0x2340,          # M4 reader add.w r0,sl,#0x2340 at 0x081053D0 (7 add.w #0x2340 on the M4, as 1.6.1); M7 ctor 0x08082FF6
    MIDI_RING_WR=0x2360,          # M7 writer: add.w ip,r0,#0x2000; ldr [ip,#0x360] at 0x08082F20/24; movw #0x2360 at 0x08082F4E
    LOAD_RING_VALUES=0x8,         # load ring code 0x08056EC0 = 1.6.1 0x08056F00 (masked): +8 + 4*idx
    LOAD_RING_IDX=0x408,          # same code: +0x408
    LOAD_RING_START=0x414,        # same code: +0x414
    LINK_TX=0x190,                # CTRL_LINK users: ldr/str [r,#0x190] 1/1 as 1.6.1 (literal-tracked scan offs3.py)
    LINK_RX=0x194,                # str [r,#0x194] 1/1
    LINK_BAD=0x19C,               # str [r,#0x19c] 1/1
    LINK_VERSION=0x1A2,           # ldrh [r,#0x1a2] 1/1
    SPI_STATE=0x81,               # HAL SPI State: M7 ldrb.w #0x81 11, strb.w 14 (both); SPI1_HANDLE users identical (masked)
    PASS_TIMER_LAST=0x4,          # pass timer 0x08057CA0 (1.6.1 0x08057CC0): 77 instructions identical (masked), str [r,#4]
    AUDIO_BLOCK_WRONG_HALF=0x4,   # main audio loop 0x0808E9F6 (1.6.1 0x0808DF12), block stats in sb: ldr/str [sb,#4] at 0x0808ED8A/90
    AUDIO_BLOCK_HEAD=0xC,         # ldr [sb,#0xc] 0x0808EBFA/0x0808EC04, str 0x0808ED44
    AUDIO_BLOCK_HEAD_WRONG=0x18,  # ldr/str [sb,#0x18] 0x0808ED98/0x0808EDA2
    AUDIO_GAP_MAX=0x8,            # gap stats, same loop: ldr/str [r1,#8] 0x0808EBC4/CA
    AUDIO_GAP_UNDER=0xC,          # [r2,#0xc] 0x0808EBD6/DA
    AUDIO_GAP_OVER=0x10,          # [r2,#0x10] 0x0808EDB2/B6
    AUDIO_GAP_TIMEOUTS=0x14,      # [r2,#0x14] 0x0808EDE6/EA
    AUDIO_GAP_POLLS=0x18,         # [r3,#0x18] 0x0808ED60/68
    AUDIO_GAP_WAITS=0x1C,         # [r3,#0x1c] 0x0808ED5A/5E
    # S4+S5 (step, hold): each typed from the 1.6.8 code the investigators cite (rc19/stepui, rc19/stepdata, rc19/hold)
    UI_PAGE_PIANO=0x2EF4D0,       # UI_PAGES_CTOR 0x08164F98: page-set member 14 (PIANO_VIEW_VT); test_notemod_real reads the vtable there (stepui g10.py)
    MODEL_HEADER_ON=0x14C,        # HEADER_GEN 0x08135D7C ldrb.w r6,[r0,#0x14c]; cmp; beq.w 0x08135F46 (implementer)
    UI_PAGE_DRUM=0x677738,        # page-set member 33 (DRUM_VIEW_VT), same check
    BTN_INST=0xa,                 # button press table 0x0814477C, cases jtb.py (hold)
    BTN_LAUNCH=0x3,               # button press table 0x0814477C, cases jtb.py (hold)
    BTN_MIXER=0x5,                # button press table 0x0814477C, cases jtb.py (hold)
    BTN_SEQ=0xb,                  # button press table 0x0814477C, cases jtb.py (hold)
    BTN_TRACKS=0x2,               # button press table 0x0814477C, cases jtb.py (hold)
    CHILD_LOOP_CLIPS=0x2e,        # vtable +0x1c (obj, 0x2e, 0, &child) 0x08133538..40 (hold)
    CHILD_SEQUENCES=0x18,         # vtable +0x1c (obj, 0x18, i, &child) 0x08136A68..70 (hold)
    ENGINE_PROP_CLIP=0x63,        # movs r2,#0x63; bl ENGINE_PROPERTY 0x0813804E / 56 (hold)
    ENGINE_PROP_RUN=0x64,         # movs r2,#0x64; bl ENGINE_PROPERTY 0x08138030 / 36 (hold)
    EV_BUTTON=0x73,               # consumer 0xAF case movs r1,#0x73 0x08141028; BUTTON_EVENT cmp #0x73 0x08144762 (hold)
    EV_ENCODER=0xcf,              # DRUM_EVENT cmp r3,#0xcf 0x0815F42E (stepui)
    EV_MIXER_PAD_MODE=0x10d,      # MIXER_EVENT case 0x10D: toggle pane+0x9A08, movw r2,#0x10d 0x0814D848 (1.6.1 0x10C) (hold)
    EV_TAB_AUTOMATION=0x4b,       # DRUM_EVENT tbb 0x47.., templates (stepui)
    EV_TAB_EVENT=0x49,            # DRUM_EVENT tbb 0x47.., templates (stepui)
    EV_TAB_SEQUENCE=0x4a,         # DRUM_EVENT tbb 0x47.., templates (stepui)
    EV_TRACK_PROPERTY=0xd3,       # MIXER_EVENT movs r0,#0xd3 0x0814D792 (hold)
    HEADER_ACTIONS=0x6,           # HEADER_BUILD record loop root+0xA44..+0xF24 step 0xD0 (stepui)
    HEADER_ACTION_EMPTY=0x20,     # ldrb [r6,#0x20] 0x08181E5C (stepui)
    HEADER_ACTION_GROUP=0x22,     # ldrb [r7,#0x22] 0x08181E36 (stepui)
    HEADER_ACTION_ID=0x2c,        # ldrh [r6,#0x2c] 0x08181E1E (stepui)
    HEADER_ACTION_LIT=0x21,       # ldrb [r6,#0x21] 0x08181E64 (stepui)
    HEADER_ACTION_SIZE=0x30,      # adds r7,#0x30 0x08181E2C (stepui)
    HEADER_APPLIED=0x34,          # memcpy(root+0x34, desc, 0x1DC) 0x08181F48 (stepui)
    HEADER_ARMED=0x1194,          # ldrb [sl,#0x194], sl = root+0x1000, 0x08181E4E (stepui)
    HEADER_BUTTONS=0x564,         # HEADER_ROOT_INIT addw r7,r4,#0x564 0x08182576 (stepui)
    HEADER_BUTTON_COUNT=0xc,      # 6 buttons (+0x564) + 6 tabs (+0xA44) (stepui)
    HEADER_BUTTON_HIDDEN=0x30,    # button ctor 0x0816C520 = 1.6.1's (stepui)
    HEADER_BUTTON_LABEL=0x6d,     # same widget code (stepui)
    HEADER_BUTTON_STRIDE=0xd0,    # adds r7,#0xd0 0x08182584 (stepui)
    HEADER_DESC_ACTIONS=0x8c,     # HEADER_BUILD add.w r7,r6,#0x8c 0x0818204A; templates +0x8C (stepui)
    HEADER_TPL_SEQ=0x8,           # template page bytes +0x1DA (stepui)
    HEADER_TPL_SEQ_ALT=0x14,      # template page bytes +0x1DA (stepui)
    HEADER_TPL_SEQ_DRUM=0x24,     # template page bytes +0x1DA (stepui)
    KEY_ENV_A=0x1e,               #  (stepui)
    KEY_ENV_D=0x1f,               #  (stepui)
    KEY_ENV_R=0x21,               #  (stepui)
    KEY_ENV_S=0x20,               #  (stepui)
    KEY_LFO_DEPTH=0x4c,           # registry init titles (stepui)
    KEY_LFO_RATE=0x4b,            # registry init titles (stepui)
    KEY_LFO_SHAPE=0x4a,           # registry init titles (stepui)
    KEY_LFO_SRATE=0x4f,           # registry init titles (stepui)
    KEY_LOOP_ROW=0x6f,            # registry 'Group Index' (both) (hold)
    KEY_SEL_CLIP=0x133,           # registry 'Selected Cell Pos' (both) (hold)
    KEY_SEQ_ROW=0x73,             # registry 'Disp Pos' (both); GET_PROPERTY(child,0x73) 0x08144846 (hold)
    MODEL_CTX=0x13c,              # NAVIGATE add.w r2,r4,#0x13c 0x08143FBA; button INST case ldr [r0,#0x13c] 0x081447DE (hold)
    MODEL_MIXER_MODE=0x45cc,      # MIXER_PAD_MODE strb.w [model+0x4000+0x5cc] 0x0813D426 (1.6.1 +0x3C7C) (hold)
    MODEL_PAD_LEDS=0x19d0,        # FLUSH_PAD_LIGHTS(r4 + 0x19c0 + 0x10) 0x08140ECA; 14/14 add.w #0x19c0 sites then +0x10 (1.6.1 +4) (hold)
    MODEL_PAGE=0x12c,             # NAVIGATE strb r5,[r4,#0x12c] 0x08143F1C (stepui)
    MODEL_PREV_PAGE=0x13a,        # NAVIGATE strb.w r3,[r4,#0x13a] 0x08143F18 (hold)
    MODEL_SCENE=0x148,            # NAVIGATE add.w r2,r4,#0x148 0x0814417A (1.6.1 0x08142522) (hold)
    MODEL_SEQ=0x144,              # NAVIGATE ldr.w r3,[r4,#0x144] 0x081442B2; SEQ case [r6,#0x144] 0x081449DA (hold)
    MODEL_WORK=0x45d0,            # SEQ_COPY dest add.w #0x4580 + #0x50 (7 callers) (stepui)
    PAGE_INST=0x7,                # INST case 0x081447D4 / D8, navigate(0x14) 0x08144830 (hold)
    PAGE_INST_ALT1=0x9,           # INST case 0x081447D4 / D8, navigate(0x14) 0x08144830 (hold)
    PAGE_INST_ALT2=0x14,          # INST case 0x081447D4 / D8, navigate(0x14) 0x08144830 (hold)
    PAGE_LAUNCH=0x1e,             # LAUNCH case movs r1,#0x1e 0x08144AF8 (hold)
    PAGE_MIXER=0x1f,              # MIXER case movs r1,#0x1f 0x08144AB4 (hold)
    PAGE_SEQ=0x17,                # template page bytes (stepui)
    PAGE_SEQ_ALT=0x1a,            # template page bytes (stepui)
    PAGE_SEQ_DRUM=0x27,           # template page bytes (stepui)
    PAGE_TRACKS=0x2,              # TRACKS case movs r1,#2 0x081447C8 (hold)
    TYPE_LOOP=0x11,               # SEQ case cmp r0,#0x11 0x0814498C (hold)
    TYPE_ONESHOT=0xe,             # cmp r0,#0xe after vtable[0] 0x08139C4C (5x) (stepui)
    UI_CODE_ENCODER=0xab,         # consumer table entry 0xAB -> 0x08140FCE (posts 0xAD) (hold)
    UI_CODE_PRESS=0xaf,           # 0xAF -> 0x08141024 (BUTTON_EVENT 0x73) (hold)
    UI_CODE_RELEASE=0xb0,         # 0xB0 -> 0x08141042 (BUTTON_EVENT 0x74) (hold)
    # S6a (rc20/s6a): the allow-list keys (regdump.py: empty after stock's builder), the menu, the type, the M7 layout
    KEY_OSC_TYPE=0x1C0, KEY_OSC_SHAPE=0x1A7, KEY_OSC_SYNC=0x1AB, KEY_OSC_GLIDE=0x1B7,   # BE4.40: registry empty, test_keys
    KEY_OSC_SUBFM=0x18B, KEY_OSC_FM12=0x132,   # P3 Q1: registry empty, no immediates (test_keys, FM_NEXT since BE4.40)
    KEY_OSC_FMATK=0x1A4, KEY_OSC_FMDEC=0x1A0,   # BE4.43 FM Atk (BE4.41's Bit Depth key), FM Dec (Track FX's clean 0x1A0): test_keys
    SYNTH_VIEW_KEYS=0x11CAC,       # page builder: add.w r0,r5,#0x11c00; adds r0,#0xac; bl memcpy (0x08161440..46)
    SYNTH_VIEW_HANDLES=0x243C,     # binder: addw r3,sb,#0x90f; add.w r3,r7,r3,lsl #2 (= view + 0x243C + 4 row) (0x08160A8E)
    # S6c drums (rc25/s6c re/d1_168.txt, the one-shot render entry 0x08092320 and its callers, read by hand):
    VOICE_DESC=0x0C,              # ldr r0,[r4,#0xc] (0x0809234C) then [r0,#0x14] / [r0,#0x18]: the sample's range
    VOICE_CURSOR=0x40,            # ldrd r2,r3,[r4,#0x40] into the sample read 0x0808F0E0; str r0/r1 back (0x080925C8)
    VOICE_RATIO=0x48,             # vldr s17,[r4,#0x48]; vmul s17,s17,s0 after bl 0x080518C0 (2^x)
    VOICE_PITCH_PARAM=0x300,      # add.w r0,r4,#0x300; bl 0x080A09A0 (the parameter evaluator)
    VOICE_LFO1=0x5D8,             # add.w r0,r4,#0x5d8; mov r1,r6 (frames); bl 0x08064FA0
    ROOT_FINE=0x104,              # vldr s15,[r8,#0x104]; vcvt.f32.s32; vdiv by 1000.0 then 12.0
    ROOT_LOOP=0xEC,               # ldr.w fp,[r7,#0xec]; cmp.w fp,#0 (the loop path)
    ROOT_VOICES=0x20, ROOT_VOICE_N=0x60,   # render case 0x08090772: add.w fp,r4,#0x1c; ldr r1,[fp,#4]! while < [r4,#0x60]
    VOICE_SERIAL=0x08,            # (rc25/s6cfix) both starts: str r1,[r4,#8] after the counter [[root+0x18]+0xC708] (0x08094876, 0x080956B6)
    VOICE_FORWARD=0x54,           # ldrb.w r3,[r4,#0x54]; cbz -> reverse (0x080923C8); starts store root+0xF0 ^ 1 (0x080948B2)
    BUF_CAPACITY=0x00,            # SCRATCH_SIZE 0x08052FA0: ldr r3,[r0]; cmp r3,r1; strge r1,[r0,#4]
    ACT_WAVETABLE=0x102C,         # menu table 0x0819AD30 cell 5 (menu3.py)
    TYPE_WAVETABLE=0x12,          # 'cmp r0,#0x12' after vtable[0]: 10 sites in both images (typ2.py)
    ROOT_HANDLE=0x0C,             # root vtable slot 10 0x08054540: str r1,[r0,#0xc] (q5.py)
    VOICE_WT1=0x7A4, VOICE_WT2=0x994, VOICE_SUB=0x4C,   # WT root ctor 0x0809CB20 (addw #0x7a4 / #0x994, add #0x4c)
    OSC_KERNEL=0x10C,             # osc render 0x08081D52 add.w r0,r4,#0x10c before the kernel read
    ACT_INST_FIRST=0x1025,        # menu table 0x0819AD30 cells 0..7 = 0x1025..0x102C (rc20/s6a2 words.py)
    VIEW_NOWAV_LABEL=0x3114,      # page builder 0x0815FED4: add.w r6,r0,#0x3100; adds r6,#0x14; "No WAV" at 0x0815FF5E
    # S6c-2 drum page (rc29/s6c2 re/: d5_168.txt, r2_168.txt, rows.py, desc.py, keyscan.py, read by hand):
    INST_CELL=0x87BC,             # cell set: str r2,[view+0x8000+0x7bc] (0x0815457A); D5 add.w r4,r5,#0x8700; adds #0xbc (0x08153E6A)
    INST_FILE=0x87C4,             # set file 0x0815403C: str.w r1,[r7,#0x7c4], r7 = view+0x8000
    INST_TRACK_TYPE=0x87CC,       # 0x08154488 strb.w r0,[r3,#0x7cc] after OBJ_TYPE(MODEL, view+0x87C8)
    INST_KEYS=0x703C,             # D5: r6 = view+0x704A, keys ldrh [r6-0x10+2]! (0x08153E16..24)
    INST_NATIVE_KEYS=0x6FDC,      # 0x081360D0(MODEL, &cell, view+0x6FC8): keys at buf+0x14 (copied out at 0x081545C2..D2)
    INST_ROW_STRIDE=0x50,         # adds r6,#0x50 per row (0x08153E48)
    INST_TITLE=0x80B4,            # add.w r0,r4,#0x8000; adds r0,#0xb4; bl SLOT_TITLE (0x081540E2)
    NODE_CHILDREN=0x18, NODE_CHILD_N=0x928,   # NODE_CLONE: str r0,[r1,#0x18] (r1 = node + 4 i); [r2,#0x928] the count (0x0812F376..8C)
    STORE_COUNT=0x30,             # RESOLVE_OBJECT ldr.w ip,[r0,#0x30] (0x0812E6FE)
    KEY_DR_FIRST=0x1AE,           # keyscan.py: 0x1AE..0x1B4 empty, no immediates; range 0x08059990 only for the 0xFFFFFFF1 object
    KEY_DR_ENGINE=0x1A8, KEY_DR_TRACK=0x1A2,   # P4-1 (plan-p4-drums 3.1): registry empty, no immediates (test_keys)
    KEY_FILENAME=0x81,            # desc.py: 'Filename' type 19; movs r2,#0x81 before GET_STRING (0x081540A8)
    KEY_POLY_MODE=0x2E,           # desc.py: 'Poly Mode' type 7 (6 choices); the One-Shot Config row (rows.py)
    # BE4.40 identity (scratch wf/impl_m4: st.py disassembly; test_synth_ui runs each on stock's page):
    KEY_WT_OSC_RESET=0xC6,        # registry 'WTOscReset'; the page's row 2 key table slot 7 (rows: c4,3,c3,c5,cb,d9,da,c6)
    VIEW_WT_PANE=0x3550,          # SYNTH_VIEW_CTOR: add.w r0,r4,#0x3540; adds r0,#0x10; bl 0x081847E4 (0x081600B2..B8)
    WT_PANE_STRIDE=0x2E0,         # the second pane: add.w r0,r4,#0x3800; adds r0,#0x30 (0x081600BC..C2) = 0x3830
    WT_PANE_HINT=0x26C,           # PANE_TEXT_1: add.w r0,r5,#0x3780; adds r0,#0x3c = 0x37BC = 0x3550 + 0x26C
    WT_PANE_FLAGS=0x2DC,          # pane paint: ldrb [r8,#0x2dc] / #0x2dd / #0x2de / #0x2df (0x08184762, 0x081845D6, 0x08184708, 0x0818470E)
    WT_PANE_REDRAW=0x31,          # pane tick 0x081844E0: ldrb.w r2,[r0,#0x31] / [r0,#0x32] ORed into the flags
    VIEW_PANE_TITLE=0x29C0,       # add.w r0,r0,#0x29c0 before bl SLOT_TITLE (0x0815F964)
    PANE_TITLE_STRIDE=0x70,       # and r0,r6,#0x70 with r6 = -row (0x0815F960)
    WIDGET_PARENT=0x2C,           # UI_POST: ldr r0,[r0,#0x2c] (0x08171D98)
    WIDGET_HIDDEN=0x30,           # paint children: ldrb.w r3,[r4,#0x30]; bne skip (0x08171C6E)
    SYNTH_SLOT0=0x70, SYNTH_SLOT_STRIDE=0x468,   # measured on stock's page (test_synth_ui since rc33 implA); str.w [r3,#0x468] 0x0816001E
    SLOT_KEY=0x9C, SLOT_HANDLE=0x34,   # ENC_TURN: key +0x9C, UI_POST {0xCF, [+0x34], key, value} (0x0817400C..26)
    SLOT_VALUE=0xA8,              # add.w r0,r4,#0xa8; bl SLOT_TITLE (0x08173820)
    SLOT_STEP=0x80,               # ENC_TURN: add.w r0,r4,#0x80; bl 0x081742EC (0x08173FD8); the bind's ENC_POS_SET (0x08173E18)
    SLOT_STEP_LAST=0x98,          # ENC_TURN: ldr [r4,#0x8c] vs [r4,#0x98], equal -> no post (0x08173FE0..EA)
    SLOT_CUR=0xA0,                # ENC_TURN: the entry's value vs ldr [r4,#0xa0], equal -> no post (0x08173FF4..FA)
    SYNTH_VIEW_SHOWN=0x2434, SYNTH_SHOWN_ROW=0x11D88,   # SYNTH_ROW_BIND: ldr.w [view+0x2434]; ldrb [+0x11c00+0x188] (0x08160A50..5E)
    # BE4.46 S2 (docs/feasibility-fm-env-sources.md): the Mod Matrix view's page type and source list (be446 s2, by hand)
    MXV_TYPE=0x8AC4C,             # MX_BUILD: strb.w r0,[r6,#0xc4c] (r6 = view + 0x8a000) after the context's type (0x0814E8D0)
    MXV_SRC_LIST=0x8ACC8,         # MX_BUILD's Wavetable case: str.w r2,[r3,#0xcc8] (0x0814ECFC); MX_EDIT ldr.w [r3,#0xcc8] (0x0814DC56)
    MXV_SRC_N=0x8AC4E,            # the same case: strb.w r2,[r3,#0xc4e] (0x0814ED02); MX_EDIT ldrb.w [r2,#0xc4e] (0x0814DC30)
    # P3: the step code's view fields etc. (the BE4.47 C literals; step_witness.py derive measures the same in 1.6.8's code)
    DRUM_V_CONTAINER=0x113dc,
    DRUM_V_TAB=0x113e0,
    DRUM_V_SEQ=0x113e4,
    DRUM_V_FIRST=0x113f4,
    DRUM_V_PAD=0x11400,
    DRUM_V_STEP_OFFSET=0x11404,
    DRUM_V_HELD=0x11420,
    DRUM_V_DEF_VEL=0x114c0,
    DRUM_V_DEF_PROB=0x114c4,
    DRUM_V_DEF_OFFSET=0x114c8,
    DRUM_BAR=0xebf0,
    BAR_SLOT0=0x38,
    SLOT_STRIDE=0x468,
    SLOT_TEXT_OVR=0x2c8,
    SLOT_TITLE_OFF=0x3c8,
    PIANO_BAR=0x55f0,
    PIANO_V_NOTE_CTX=0x11cd00,
    PIANO_SEL=0x122d28,
    PIANO_V_SEQMODE=0x125dac,
    PIANO_SLOT_CTX=0x11bca0,
    PIANO_SLOT_KEYS=0x11bcc0,
    PIANO_SLOT_VALS=0x11bcd0,
    CLAIM_TOP=0x1f2,
    KEY_MIDI_PORT=0xf,
    KEY_MIDI_CH=0x10,
    # P4: analog's stock field offsets / ids as names (BE4.46's literals; synth_witness.py measures the same in 1.6.8's code)
    OSC_DETUNE_MILLI=0xc, OSC_OCTAVES=0x4, OSC_PITCH_PARAM=0x70, OSC_NOTE=0x10, OSC_POSITION_PARAM=0x30, OSC_LEVEL_PARAM=0xb0, OSC_SMOOTH=0xf8, OSC_MOVING=0x104, OSC_RATE_DIV=0x108, OSC_POSITION=0x20, OSC_RATE=0x1e8, OSC_RESET_FLAG=0x1ed, OSC_KFRAC=0x1cc, OSC_KIDX=0x1d0, OSC_KLEN=0x1e0, PARAM_ORDER=0x28, PARAM_COUNT=0x30, PARAM_CACHE=0x3c, SUB_DETUNE=0x4, SUB_FINE_MILLI=0xc, SUB_NOTE=0x10, SUB_PITCH_PARAM=0x84, SUB_OCT_DIV=0xdc, SUB_PW_PARAM=0xe4, SUB_CORE=0x20, VOICE_OSC1_PTR=0x178, MSG_KEY=0xc, MSG_VALUE=0x10, OBJ_HANDLE=0x10, STEP_INDEX=0xc, TYPE_WT_OSC=0x6, EV_ROW_REFRESH=0xc3, EV_SYN_BUILD=0xa8, EV_ROW_SHOW=0xc4, EV_PANE_TAP=0x7b, EV_SEL_OSC=0xa8, EV_WT_BROWSE=0x3f, EV_MX_ROUTE=0xd1,
)}

# P0 (docs/plan-171-port.md, 2026-12-05): what the black box (core + bbox) reads on 1.7.1, each from the 1.7.1 code that uses it
# (scratch evidence/171/p0: diag-probes, events; each re-measured by a skeptic). Only measured entries: a name missing here
# is not reviewed for 1.7.1 (gen_table.py marks it REVIEW).
STOCK_171 = dict(
    LOAD_RING_VALUES=0x8,         # load ring code 0x080588A0 (= 1.6.8 0x08056EC0): vstr [lr + 4*(idx&0xFF), #8] 0x08058914
    LOAD_RING_IDX=0x408,          # same code: ldr/str.w [lr,#0x408] 0x080588FC/0x08058918
    LOAD_RING_START=0x414,        # same code: ldr.w [r0,#0x414] 0x080588A2, str.w 0x080588B8
    LINK_TX=0x190,                # CTRL_LINK 0x2401F510 tx 0x080844E0: ldr/str [r4,#0x190] 0x0808451E/26
    LINK_RX=0x194,                # rx 0x08084260: ldr/str [r5,#0x194] 0x08084288/92
    LINK_BAD=0x19C,               # rx: ldr/str [r5,#0x19c] 0x080842A8/B4
    LINK_VERSION=0x1A2,           # rx: strh.w [r5,#0x1a2] 0x0808429C
    SPI_STATE=0x81,               # HAL_SPI_TransmitReceive_DMA 0x0804A480 on SPI1_HANDLE 0x2401FEA0: ldrb.w/strb.w [ip,#0x81]
    PASS_TIMER_LAST=0x4,          # 0x08059CEA str r3,[r2,#4], r2 = PASS_TIMER 0x2401F358
    AUDIO_BLOCK_WRONG_HALF=0x4,   # main audio loop 0x08091E40, block stats in sb: ldr/str [sb,#4] 0x080921EA/F0
    AUDIO_BLOCK_HEAD=0xC,         # ldr.w [sb,#0xc] 0x0809205A/64, str.w 0x080921A4
    AUDIO_BLOCK_HEAD_WRONG=0x18,  # ldr/str [sb,#0x18] 0x080921F8/0x08092202
    AUDIO_GAP_MAX=0x8,            # gap stats 0x2401F6D8: ldr/str [r1,#8] 0x08092024/2A
    AUDIO_GAP_UNDER=0xC,          # [r2,#0xc] 0x08092036/3A
    AUDIO_GAP_OVER=0x10,          # [r2,#0x10] 0x08092212/16
    AUDIO_GAP_TIMEOUTS=0x14,      # [r2,#0x14] 0x08092246/4A
    AUDIO_GAP_POLLS=0x18,         # [r3,#0x18] 0x080921C0/C8
    AUDIO_GAP_WAITS=0x1C,         # [r3,#0x1c] 0x080921BA/BE
    EV_PAD_PRESS=0xAC,            # pad receiver movs r3,#0xac at 0x080910FA; cmp #0xac 0x0809A6C0; pad router tbh case
    EV_PAD_RELEASE=0xAD,          # pad receiver movs r3,#0xad at 0x08090F3E; cmp #0xad 0x0809A6C4
    EV_PAD_PRESSURE=0xAE,         # pad receiver mvn r3,#0x51 at 0x08090EEE; pad router subs #2 / cmp #0xae 0x08088D7A
    EV_VOICE_PRESSURE=0x0E,       # pad router movs r2,#0xe 0x0808933C -> BUS_POST at LIVE_SITE; External handler -> POLY_SITE
    EV_TRACK_NOTE_ON=0x02,        # External handler cmp r3,#2 at 0x08064700
    EV_TRACK_NOTE_OFF=0x03,       # cmp r3,#3 at 0x08064704
    EV_OBJ_NOTE_ON=0xB9,          # M7 cmp r3,#0xb9 at 0x0805F1E0; M4 producer movs r1,#0xb9 at 0x08130084 (M4 UI ids moved +2, these did not)
    EV_OBJ_NOTE_OFF=0xBA,         # M7 cmp r3,#0xba at 0x0805F1E4; M4 producer movs r1,#0xba at 0x0813004E
    EV_MIDI_NOTE_ON=0x5B,         # M4 MIDI task cmp r5,#0x5b at 0x08105480; subs #0x5b 0x08105488, cmp #8 (MIDI_JT 0x08105494)
    EV_MIDI_NOTE_OFF=0x5C,        # cmp r5,#0x5c at 0x08105484; MIDI_JT[1] (status 0x80)
    EV_MIDI_BEND=0x5D,            # MIDI_JT[2] (status 0xE0)
    EV_MIDI_CC=0x5E,              # MIDI_JT[3] (status 0xB0); M7 movs r2,#0x5e 0x08086D2E
    EV_MIDI_POLY_AT=0x5F,         # MIDI_JT[4] = M4_LOOP (unused by stock)
    EV_MIDI_CHAN_AT=0x60,         # MIDI_JT[5] = M4_LOOP (unused by stock)
    EV_MIDI_RT_FIRST=0x61,        # MIDI_JT[6] (status 0xF8); M7 movs r3,#0x61 0x0806FC2A
    EV_MIDI_RT_LAST=0x63,         # MIDI_JT[8] (status 0xFC), bound cmp r5,#8 at 0x0810548A
    MIDI_RING_RD=0x2340,          # M4 reader ldr [sl+0x2000,#0x340] 0x0810542C, add.w r0,sl,#0x2340 0x08105478; M7 ctor 0x08085D36
    MIDI_RING_WR=0x2360,          # M7 writer H_RING_SITE 0x08085C60: add.w ip,r0,#0x2000; ldr [ip,#0x360]; movw #0x2360 at 0x08085C8E
    # P1 (poly_cap + poly_at; scratch P1 reviews, skeptic re-measured):
    MIDI_JT_FIRST=0x5B,           # M4 MIDI task subs r5,#0x5b at 0x08105488; cmp r5,#8 at 0x0810548A
    ROUTER_SEL_TRACK=0x308,       # pad router case 0xAE: ldr.w r3,[r5,#0x308] at 0x0808933E
    ROUTER_PAD_KEYS=0x30C,        # pad router: ldr.w r2,[r2,#0x30c] (r2 = router + 4 x track) at 0x08089350
    # P3 (step + cond_ui; docs/plan-171-port.md "P3 as built"): measured by the P3 review batches 1-4 (reviewer + skeptic, M)
    # and read back from stock's code at every build (step_witness.py derive): view fields +0x40 (drum) / +0xB0 (piano)
    DRUM_V_CONTAINER=0x1141C,     # SNAPSHOT+0xA ldr.w r3,[r3,#0x41c] (0x081646CE); PUBLISH callers' r2
    DRUM_V_TAB=0x11420,           # DRUM_SET_TAB+8 strb.w r1,[r3,#0x420] (0x08165ED4)
    DRUM_V_SEQ=0x11424,           # DRUM_ENCODER+4 ldr.w [#0x424] (0x08165770); PUBLISH r1 add.w #0x11400 + adds #0x24
    DRUM_V_FIRST=0x11434,         # STEP_PRESS+0x22 ldr.w [#0x434]; subs r1,r1,r3 (0x08165F06)
    DRUM_V_PAD=0x11440,           # SNAPSHOT+0x58 ldr.w r3,[r5,#0x440] vs ldrh [sp,#2] (0x0816471C)
    DRUM_V_STEP_OFFSET=0x11444,   # STEP_PRESS+0xA ldr.w [#0x444]; adds r1,r1,r3 (0x08165EEE)
    DRUM_V_HELD=0x11460,          # STEP_PRESS+0x2E/+0x32 (0x4500 + 0x18) x 4; HOLD_TAP_* -0x14 ldr.w r2,[r3,#0x460]
    DRUM_V_DEF_VEL=0x11500,       # STEP_EDIT_VEL+0xB2 str.w [r5,#0x500]; STEP_DEFAULTS_READ+4 ldrb.w [#0x500]
    DRUM_V_DEF_PROB=0x11504,      # STEP_EDIT_PROB+0xAE str.w [r5,#0x504]; STEP_DEFAULTS_READ+0xC
    DRUM_V_DEF_OFFSET=0x11508,    # STEP_EDIT_OFFSET+0xD6 str.w r7,[r5,#0x508] (0x08165732)
    DRUM_BAR=0xEBF0,              # DRUM_HEADER+0x74 add.w r0,r6,#0xeb00; adds r0,#0xf0; bl BAR_SET
    BAR_SLOT0=0x38,               # clear-slot helper 0x081799FE: mla r0,r3,r1,r0; adds r0,#0x38
    SLOT_STRIDE=0x470,            # BAR_TEXT+0xE mov.w r3,#0x470 (1.6.8 0x468)
    SLOT_TEXT_OVR=0x2C8,          # clear-slot helper +0x14 strb.w r3,[r0,#0x2c8] (0x08179A12)
    SLOT_TITLE_OFF=0x3C8,         # SLOT_SET+0x3E's refresh 0x0817A49C +0xA8: add.w r0,r4,#0x3c8; bl SLOT_TITLE
    PIANO_BAR=0x55F0,             # PIANO_HEADER+0xA add.w r6,r0,#0x5580; adds r6,#0x70
    PIANO_V_NOTE_CTX=0x11CDB0,    # PIANO_HEADER+0x26/+0x2E add.w r5,r4,#0x11c000; add.w r7,r5,#0xdb0 -> CONTEXT_GET r1
    PIANO_SEL=0x122DD8,           # PIANO_HEADER+0xC4/+0xC8 add.w r1,r4,#0x122000; addw r1,r1,#0xdd8; bl PIANO_SELECTED
    PIANO_V_SEQMODE=0x125E5C,     # PIANO_HEADER+0xE2 ldrb.w r3,[r3,#0xe5c] (+0x125000); cmp #1 / #2 / #0
    PIANO_SLOT_CTX=0x11BD50,      # Sequence loop 0x08162992 ldr r5,=0x11BD4C; str r1,[r5,#4]!
    PIANO_SLOT_KEYS=0x11BD70,     # Sequence loop ldr r6,=0x11BD6E; strh r2,[r6,#2]!
    PIANO_SLOT_VALS=0x11BD80,     # Sequence loop adds r3,#0x34 (ctx - 4 + 0x34); mode 0 add.w #0x11a000 + #0x1d80
    CLAIM_TOP=0x1F2,              # emulated REG_BUILD: 0x1F2.. LiveA Plugin, LiveB, Param 1..32, holes 0x214/0x215 (M7 0x0805B6B2), Insert..0x219
    KEY_MIDI_PORT=0x0F,           # 0x08140A22 movs r1,#0xf; ldr r0,[sp,#0x244]; bl GET_PROPERTY; registry 'MIDIOutPrt' 4
    KEY_MIDI_CH=0x10,             # 0x08140A18 movs r1,#0x10; same object; registry 'MIDI OutCh' 17
    EV_ENCODER=0xD1,              # DRUM_EVENT+0x82 cmp r3,#0xd1; beq -> ldr r2,[r1,#0xc]; ldrh r1,[r1,#8]; bl DRUM_ENCODER; PIANO_EVENT subs #0xcf
    EV_TAB_EVENT=0x4B,            # DRUM_EVENT+0x1E subs r3,#0x49; cmp #9; tbb[2] -> DRUM_SET_TAB(view, 0); PIANO_EVENT subs #0x4b; cmp #4
    EV_TAB_SEQUENCE=0x4C,         # tbb[3] -> DRUM_SET_TAB(view, 1); template 8 / 36 'Sequence'
    EV_TAB_AUTOMATION=0x4D,       # template 8 'Automation' id; PIANO_EVENT tab range 0x4B..0x4F
    MODEL_PAGE=0x12C,             # HEADER_GEN+0x18 ldrb.w r3,[r0,#0x12c] (0x08138F2C); BUTTON_EVENT ldrb.w r3,[r6,#0x12c]
    MODEL_HEADER_ON=0x14C,        # HEADER_GEN+8 ldrb.w r6,[r0,#0x14c]
    MODEL_DIRTY=0x4010,           # SEQ_PAGE_INSERT+0x58 add.w r3,r5,#0x4000; strb r6,[r3,#0x10]; mov r0,r5; bl PROJECT_TOUCH
    MODEL_WORK=0x45EC,            # 7 SEQ_COPY callers: add.w rX,rY,#0x4580; adds rX,#0x6c; mov r2,rX
    PAGE_SEQ=0x17,                # template 8 page byte; BUTTON_EVENT cmp r3,#0x17 / movs r1,#0x17 (0x08147CB8)
    PAGE_SEQ_DRUM=0x27,           # template 36 page byte; BUTTON_EVENT cmp r3,#0x27 / movs r1,#0x27 (0x08147CEE)
    TYPE_ONESHOT=0x0E,            # BUTTON_EVENT 0x08147CA0 cmp r0,#0xe after the type helper; machine-type table 'OneShots'
    HEADER_DESC_SIZE=0x1DC,       # HEADER_TICK+0xA mov.w r2,#0x1dc; HEADER_GEN +0xD2; HEADER_TPL_LOAD add.w r2,#0x1dc
    HEADER_DESC_ACTIONS=0x8C,     # HEADER_BUILD+0x3CE add.w r7,r6,#0x8c
    HEADER_ACTIONS=6,             # HEADER_BUILD (0xF24 - 0xA44) / 0xD0
    HEADER_ACTION_SIZE=0x30,      # HEADER_BUILD+0x1B0 adds r7,#0x30
    HEADER_ACTION_EMPTY=0x20,     # HEADER_BUILD+0x1E0 ldrb.w r1,[r6,#0x20]
    HEADER_ACTION_LIT=0x21,       # HEADER_BUILD+0x1E8 ldrb.w r1,[r6,#0x21]
    HEADER_ACTION_GROUP=0x22,     # HEADER_BUILD+0x1BA ldrb.w r3,[r7,#0x22]
    HEADER_ACTION_ID=0x2C,        # HEADER_BUILD+0x1A2 ldrh r1,[r6,#0x2c]
    HEADER_APPLIED=0x34,          # HEADER_TICK+0x26 add.w r1,r6,#0x34; HEADER_ROOT_INIT+0x10 str r3,[r0],#0x34
    HEADER_ARMED=0x1194,          # HEADER_BUILD+0x3DA add.w sl,r4,#0x1000; +0x1D2 ldrb.w r3,[sl,#0x194]
    KEY_SEL_TRACK=0x131,          # SELECT_TRACK+0x1C movw r1,#0x131; adds r0,r5,#4 (0x081413C0)
    KEY_SCALE=0x8D,               # 0x08146812 movs r2,#0x8d after bl SCALE_CONTEXT; emulated registry 'Scale' 23
    KEY_ROOT=0x8E,                # 0x08146806 movs r2,#0x8e; emulated registry 'Root Note' 12
    KEY_LFO_SHAPE=0x4A,           # emulated REG_BUILD 0x0816CA24: 'LFO Shape' type 7, 9 choices
    KEY_LFO_RATE=0x4B,            # 'LFO Rate' type 10, 0..1000
    KEY_LFO_DEPTH=0x4C,           # 'LFO Depth' type 10, 0..1000
    KEY_LFO_SRATE=0x4F,           # 'LFO Rate' type 7, 15 choices
    KEY_DRUM_STEP_PARAM=0x182,    # REG_BUILD 0x0816EE2A mov.w r1,#0x182 with movs r0,#0x64 (Prob, 100 choices); emulated registry
    REG_KEYS=538,                 # REG_BUILD 0x0816CA2C movw r0,#0x4340 (538 x 32); store helper bound movw r3,#0x219
    # P4 (analog; docs/plan-171-port.md "P4 as built"): P4 batches B1..B7 (reviewer + skeptic, M); synth_witness.py reads
    # each back from stock's code at every analog build (the evidence per value is in facts_168_171 REVIEWED)
    OSC_KERNEL=0x10c,
    VOICE_WT1=0x7a4,
    VOICE_WT2=0x994,
    VOICE_SUB=0x4c,
    ROOT_HANDLE=0xc,
    BUF_CAPACITY=0x0,
    OSC_DETUNE_MILLI=0xc,
    OSC_OCTAVES=0x4,
    OSC_PITCH_PARAM=0x70,
    OSC_NOTE=0x10,
    OSC_POSITION_PARAM=0x30,
    OSC_LEVEL_PARAM=0xb0,
    OSC_SMOOTH=0xf8,
    OSC_MOVING=0x104,
    OSC_RATE_DIV=0x108,
    OSC_POSITION=0x20,
    OSC_RATE=0x1e8,
    OSC_RESET_FLAG=0x1ed,
    OSC_KFRAC=0x1cc,
    OSC_KIDX=0x1d0,
    OSC_KLEN=0x1e0,
    PARAM_ORDER=0x28,
    PARAM_COUNT=0x30,
    PARAM_CACHE=0x3c,
    SUB_DETUNE=0x4,
    SUB_FINE_MILLI=0xc,
    SUB_NOTE=0x10,
    SUB_PITCH_PARAM=0x84,
    SUB_OCT_DIV=0xdc,
    SUB_PW_PARAM=0xe4,
    SUB_CORE=0x20,
    VOICE_OSC1_PTR=0x178,
    MSG_KEY=0xc,
    MSG_VALUE=0x10,
    KEY_OSC_TYPE=0x1c0,
    KEY_OSC_SHAPE=0x1a7,
    KEY_OSC_SYNC=0x1ab,
    KEY_OSC_GLIDE=0x1b7,
    KEY_OSC_SUBFM=0x18b,
    KEY_OSC_FM12=0x132,
    KEY_OSC_FMATK=0x1a4,
    KEY_OSC_FMDEC=0x1a0,
    KEY_WT_OSC_RESET=0xc6,
    KEY_FILENAME=0x81,
    TYPE_WAVETABLE=0x12,
    NODE_CHILDREN=0x18,
    NODE_CHILD_N=0x928,
    STORE_COUNT=0x30,
    OBJ_HANDLE=0x10,
    TYPE_WT_OSC=0x6,
    VIEW_WT_PANE=0x3590,
    WT_PANE_STRIDE=0x2e0,
    VIEW_PANE_TITLE=0x2a00,
    PANE_TITLE_STRIDE=0x70,
    WT_PANE_HINT=0x26c,
    WT_PANE_FLAGS=0x2dc,
    WT_PANE_REDRAW=0x31,
    STEP_INDEX=0xc,
    SYNTH_VIEW_KEYS=0x11cec,
    SYNTH_VIEW_SHOWN=0x2474,
    SYNTH_SHOWN_ROW=0x11dc8,
    SYNTH_VIEW_HANDLES=0x247c,
    SYNTH_SLOT0=0x70,
    SYNTH_SLOT_STRIDE=0x470,
    SLOT_HANDLE=0x34,
    SLOT_STEP=0x80,
    SLOT_STEP_LAST=0x98,
    SLOT_KEY=0x9c,
    SLOT_CUR=0xa0,
    SLOT_VALUE=0xa8,
    WIDGET_PARENT=0x2c,
    WIDGET_HIDDEN=0x30,
    EV_ROW_REFRESH=0xc5,
    EV_SYN_BUILD=0xaa,
    EV_ROW_SHOW=0xc6,
    EV_PANE_TAP=0x7d,
    EV_SEL_OSC=0xaa,
    EV_WT_BROWSE=0x41,
    MXV_TYPE=0x8aca4,
    MXV_SRC_N=0x8aca6,
    MXV_SRC_LIST=0x8ad20,
    EV_MX_ROUTE=0xd3,
    KEY_MX_FIRST=0x16F,           # P4 (tests): emulated REG_BUILD 'Source 1' type 4 (= 1.6.8's 0x16F)
    INST_CELL=0x887c,
    INST_FILE=0x8884,
    INST_KEYS=0x70fc,
    INST_NATIVE_KEYS=0x709c,
    INST_ROW_STRIDE=0x50,
    INST_TITLE=0x8174,
    INST_TRACK_TYPE=0x888c,
    KEY_DR_FIRST=0x1ae,
    KEY_DR_ENGINE=0x1a8,
    KEY_DR_TRACK=0x1a2,
    KEY_POLY_MODE=0x2e,
)

EXPECTED = {"stock_161": STOCK_161, "stock_168": STOCK_168, "stock_171": STOCK_171}

# S3: stock behaviour that differs between the bases and that test_s3_m7.py checks by running each base's
# own code. Written from the disassembly, not from the tables or from a run (scratch rc18/impl).
BEHAVIOUR = {
    "stock_161": dict(
        # pending note-off pass: timing = (block start + samples per block) - off (mirrored in the block):
        # 0x080605C0 subs r2, r2, r1 with r2 = clock + ticks per block, r1 = the off time
        NOTE_OFF_TIMING="mirrored",
        PAD_NOTE_MAX=127,                 # note clamp 0x080A1E40: usat r0, #7, r0
        # loop-boundary calls in the player's count-on mode (track byte +0x30 set), 320 steps of 60 ticks
        # from a restart: only the restart's (no wrap of the step count)
        LOOP_CALLS_COUNT_MODE_320=1,
    ),
    "stock_168": dict(
        # 0x08060960 subs r2, r2, r0 (off - block start); 0x0806096A bic.w r2, r2, r2, asr #31 (>= 0)
        NOTE_OFF_TIMING="offset",
        PAD_NOTE_MAX=163,                 # 0x080A25E6 cmp r0, #0xa3; movge r0, #0xa3; bic.w r0, r0, r0, asr #31
        # the step count wraps after 256 steps (play count), with a loop-boundary call: restart + 1
        LOOP_CALLS_COUNT_MODE_320=2,
    ),
    # P1 (1.7.1): PAD_NOTE_MAX (test_polyat). P2 (retrig / cond_engine): NOTE_OFF_TIMING and LOOP_CALLS_COUNT_MODE_320,
    # measured on 1.7.1 by a reviewer and a skeptic (SEQ_PLAYER 0x08062260 = 1.6.8 0x08060500, 642/642 masked instructions).
    "stock_171": dict(
        PAD_NOTE_MAX=163,                 # 0x080A7BA6 cmp r0, #0xa3; movge r0, #0xa3 (9/9 instructions = 1.6.8 0x080A25E0)
        # 0x080626C0 subs r2, r2, r0 (off - block start); 0x080626CA bic.w r2, r2, r2, asr #31; bl 0x08061E80 at 0x080626D6
        NOTE_OFF_TIMING="offset",
        # 0x08062840 cmp r3, #0xff; ble.w; bl 0x08063C00; b 0x08062484 (back into COND_LOOP_CALL_1): restart + 1 wrap
        LOOP_CALLS_COUNT_MODE_320=2,
    ),
}
