# bento_enhanced v5.05 (stock 1.7.1): the standard build

<!-- release-status -->
**Status: tested on hardware:** 5.05 has been in use on the author's Bento since 2026-12-08 and plays well. 5.04,
identical apart from the synth's smaller memory reservation, passed a 4-hour session with the Analog synth, poly AT and
conditions. A heavy Analog patch together with several plugins on one track has not been stress-tested yet. The web
patcher offers 5.05 as the default for stock 1.7.1.
<!-- /release-status -->

5.05 is bento_enhanced on **stock Bento 1.7.1**, 1010music's current firmware. It is now the standard
bento_enhanced build: update your Bento to stock 1.7.1 the official way, then patch it to 5.05 (web patcher, or
`BUILDING.md`). v4.47 on stock 1.6.8 stays available as the previous line.

Plan, measurements and reviews: `docs/plan-171-port.md`. Device checklist: `docs/checklist-v5.05.txt`.
Image: `bento1.bin` sha256 `9c75f51bfbca4315628403605e0a1255c1f94ef3f1dbfd11efdb13319ec8d694`, built from commit
`04763e6` (the boot screen shows `BE5.05`).

## Read this first: what 5.x does not have (yet) that v4.47 has

5.x is not a superset of v4.47. These v4.47 features are **not** in 5.05:

1. **Hold shortcuts** (hold TRACKS / LAUNCH / MIXER / INST and a pad).
2. **Note Mod.** Its button is hidden on 5.05.
3. **Aftertouch curves on Bento's own instruments.** Recording and playing back pad pressure works on External tracks
   only. On internal instruments, pressure behaves as on stock.
4. **AT Out on live pad pressure for internal instruments.** Internal instruments behave as on stock.
5. **MIDI note 0 out of External tracks.** A step stored as note 0 goes out as stock's drum-map note.

Not on either line: the Drum Synth track, the per-track compressor / clipper (it is becoming a plugin, BE Strip, not
released yet), and External INST rows / Mod Matrix.

If you rely on any of the five, stay on v4.47 (stock 1.6.8) for now.

## What 5.x is

**From stock 1.7.1 (1010music's work, not ours):**

- The **plugin SDK**: audio effects as Live FX on the X/Y pads, or one insert per track, with stock's own CPU meters
  on the Plugins page.
- **USB audio**, as stock 1.7.1 provides it. (MIDI Out Port = USB now means the computer port.)

**Ported from v4.4x (bento_enhanced):**

- **Live poly aftertouch** out of External tracks, with a polyphony cap of 6. **AT Rec** and **AT Out** (Off / Poly /
  Channel) per track on the Sequence view; aftertouch curves record and play back on External tracks.
- **Trigger conditions** (`A:B`, `1ST`, `PRE` and their inverses) and **per-step retriggers** with velocity ramps,
  MIDI retriggers included. Conditioned and retriggered notes reach plugins too (see Known limits for retriggers).
- **Step editing:** pad defaults with per-step locks, **Strike Vel**, hold-to-inspect, and the step encoders on the
  drum and piano-roll pages.
- **The Analog / Wavetable / FM synth engine** of BE4.21-4.46 on Wavetable tracks: the Analog oscillator type (Type,
  Shape, Sync, Glide), **Sub FM** and **FM 1>2** (linear, through-zero), the FM envelope (FM Atk / FM Dec), FM Env 1 /
  FM Env 2 as Mod Matrix sources, Sub FM / FM 1>2 as Mod Matrix destinations and piano-roll lanes.
- The **black box** (crash records and the save log on the card) and a clean start on every boot. On 1.7.1 its trace
  keeps statistics only.

**New in 5.05 over 5.04:** the synth's memory reservation shrinks from 48 KB to 20 KB (the drum-synth and Track FX
space are gone: Track FX are plugins now), which gives 28 KB back to stock's memory pool for plugins. Sound and
controls are the same as 5.04 (identical renders and instruction counts in the emulator).

## Known limits

- **CPU with plugins.** The synth engine and plugins share the audio core. A big chord with Analog FM on both
  oscillators plus several plugin inserts can run out of time. Stock times each plugin, and a plugin that runs over
  its budget for several blocks in a row is turned off. The emulator runs no plugins, so this is measured on hardware
  only (checklist step 9).
- **Retriggered hits send plugins no note-off.** Each retrigger hit reaches a track's plugin insert as a new note, but
  no matching note-off follows. An effect that only listens to audio is not affected. A plugin that opens a gate or
  starts an envelope on a note can stay open (hang) on a track that uses retriggers: avoid that combination for now,
  or remove the retriggers from that track. (Checklist step 9f tries one.)
- **The polyphony cap and plugins on External tracks.** When the cap of 6 steals a note on an External track, the
  note-off it sends goes to the MIDI output only, so a plugin on that same External track may treat the stolen note
  as still held (not traced; External tracks rarely carry plugins).
- **USB audio** is stock's feature. We have not tested every USB setup with 5.05.

## Projects

- **A v4.4x project (stock 1.6.8) on 5.05:** it opens. Analog and FM settings come through and survive a save
  (tested in the emulator with a v4.46 project; checklist step 7 checks it on hardware). Settings of the features 5.05
  leaves out (Note Mod, aftertouch curves on internal instruments, note-0 External notes) do not play as on v4.47, and
  a save on 5.05 may drop them. **Keep a copy of every project from before the update.**
- **A 5.05 project on stock 1.7.1:** it opens as plain Wavetable oscillators (the Analog settings are dropped; tested
  in the emulator). Projects that use the mod's features are not supported on stock firmware.
- **A 5.05 (or any stock 1.7.1) project on stock 1.6.8 or v4.47:** not supported. Stock 1.7.1 saves projects in a
  newer format (project XML version 3). Whether 1.6.8 opens it has not been tested. Use the copies you kept.

## How to install

Web patcher: <https://romanjeff.github.io/bento_enhanced/>. Or build it yourself: `BUILDING.md`.

1. Back up your SD card.
2. Update the Bento to **stock 1.7.1** from 1010music's downloads page, the official way. Check that it boots.
3. Make the 5.05 kit from your stock 1.7.1 files (web patcher, or `make_kit.py`).
4. Copy both files from the kit's `01_TEST_FIRMWARE` to the card root, long-press power, press REC. The boot screen
   shows `BE5.05`.

## How to go back

- **To stock 1.7.1:** install the kit's `03_RESTORE_STOCK` the same way. The bootloader is never touched.
- **To v4.47 (stock 1.6.8):** download stock 1.6.8 from 1010music, make the v4.47 kit from it (web patcher or
  `make_kit.py`: the same tools, they recognise the base by your `bento1.bin`), and install its `01_TEST_FIRMWARE`.
  `bento2.bin` is the same file on 1.6.8 and 1.7.1. Going from 1.7.1 straight to a 1.6.8 image uses the same
  bootloader install as any update, but we have not tried it here: if anything looks wrong, install stock 1.6.8 first,
  then v4.47. Use your pre-update project copies on v4.47.
- **If the Bento keeps resetting before the boot screen:** unplug USB, hold power past the bootloader screen until it
  switches off, leave it off a while, then power on and install `03_RESTORE_STOCK`.

## Version history on 1.7.1

5.00-5.02 were development builds. 5.03 (step editing, image `bb308980...`) and 5.04 (the synth engine,
`191eaad5...`) were tested on hardware. 5.05 is the first 1.7.1 build on the web patcher.
