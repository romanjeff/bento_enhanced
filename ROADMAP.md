# Roadmap

Status as of 2026-12-08. **Standard build: v5.05 on stock Bento 1.7.1** (1010music's current firmware, with its plugin
SDK and USB audio); release notes: [`docs/release-notes-v5.05.md`](docs/release-notes-v5.05.md).
<!-- release-status -->
5.05 is a test build until its device check (5.04, one memory reservation apart, was tested on hardware).
<!-- /release-status -->
**Previous line: v4.47 on stock 1.6.8** (tested on hardware), still offered; up to v3.40 the builds sat on stock 1.6.1.
Our builds patch your own copy of the official firmware; nothing here ever touches the bootloader.
Several features are ports of
[bento-community-lab](https://github.com/t4kbsv99sn-source/bento-community-lab)'s work.
Build it yourself with [`BUILDING.md`](BUILDING.md), or patch in the browser; details of everything below are in
[`mods/m1/`](mods/m1/) and [`docs/plan-171-port.md`](docs/plan-171-port.md).

## Done on stock 1.7.1 (5.x)

- **Port to stock 1.7.1** (5.00-5.05, December 2026): live poly aftertouch out of External tracks with the polyphony
  cap, trigger conditions and retriggers (they reach plugins too; retrig note-offs to plugins are still to add), the step page (pad defaults, locks, Strike Vel,
  hold-to-inspect), the Analog / Wavetable / FM synth engine, the black box (statistics only on 1.7.1). 5.03 and 5.04
  were tested on hardware.
- **Still on v4.47 only** (to port, or to replace): hold shortcuts, Note Mod, aftertouch curves and live AT Out on
  Bento's own instruments, literal MIDI note 0 out of External tracks.

## Done on stock 1.6.8 (v4.x, on hardware)

- **Port to stock 1.6.8** (BE4.0x-4.1x, November 2026): every v3.x feature rebuilt on the new official firmware.
- **Synth engine: feature complete in v4.46** (Analog / Wavetable / FM).
  - An **Analog** (virtual-analog) oscillator type on Wavetable tracks.
  - **FM** on Analog and Wavetable oscillators: **Sub FM** (the sub oscillator modulates its oscillator) and **FM 1>2**
    (OSC1 modulates OSC2). Linear, through-zero FM: a patch keeps its timbre across the keyboard.
  - A per-oscillator **FM envelope** (FM Atk / FM Dec) on the FM amount.
  - The FM amounts as **Mod Matrix destinations** (OSC1 Sub FM, OSC2 FM 1>2, OSC2 Sub FM), with **piano-roll automation
    lanes** on them, so pressure, LFOs, envelopes, velocity or a lane can drive FM.
  - **FM Env 1 / FM Env 2** as Mod Matrix sources.
- **Aftertouch:** live poly aftertouch out of External tracks (polyphony cap 6), and **aftertouch sequencing**: per-note
  pressure recorded in the piano roll and played back on External tracks (poly or channel pressure) and on internal
  instruments. **AT Rec** and **AT Out** (Off / Poly / Channel) per track.
- **Sequencer:** trigger conditions; per-step retriggers (hits, division, ramp); pad defaults with per-step locks; strike
  velocity; hold-to-inspect steps.
- **UI:** hold shortcuts (TRACKS / LAUNCH / MIXER / INST).
- **Diagnostics:** black box on the SD card (crash records, audio stall records). **Clean start** on every boot (v4.47):
  nothing of ours is carried over in RAM from an earlier run, which removes the cause of BE4.46's boot loop found in the
  emulator (no loop or reset seen on BE4.47 since; stock's crash counter rising 525 -> 532 before the first BE4.47 boot
  is still being decoded).
- **Build it yourself:** one command builds a kit from your own stock 1.6.8 and checks it is byte for byte the image
  tested on hardware.

## Now: plugins

Per-track effects are plugins on 1.7.1, through 1010music's official SDK, shipped as files rather than firmware
patches. First the **BE Strip** plugin: a **compressor** and a **clipper** (with Drive) as a track insert, our own
lean DSP, replacing the native per-track compressor that was built for 1.6.8 and never released. Then a filtered
wavefolder, FoldGate, a filtered sample-rate reducer and an LFO comb (prototypes exist), and a CV-machine
proof of concept.

## Next: drum synth plugin

Drums go plugin-first on 1.7.1 (decided 2026-12-06): a drum kit plugin with 8 synthesized sounds, where a pad in the
top row and the one below it are A / B variations of the same sound that choke each other (closed / open hat), and a
few knobs per sound. Our own lean engines, no third-party DSP. The native Drum Synth track built for 1.6.8 (native keys
and the audio-core Kick) is no longer the target; it stays possible later if the stock UI allows it cleanly. Melodic
synths are plugin-first too.

## Later

- **Generative sequencing:** Euclidean patterns and other generators built around the touchscreen. They need far more
  new interface than anything so far, so they start with a full planning pass. Generators should write ordinary notes,
  so their results save and load like anything else.
- **Settings UI** for the polyphony cap, and pressure / MIDI-out velocity response curves (linear / exp / log).
- **Aftertouch on drum (one-shot) tracks** (recording is piano-roll only for now).

## Further plans

**F — LFO + envelope + mod matrix with CC destinations for External tracks.**
Channel-level (per-track) modulation: **2 LFOs and 2 envelopes**.
- Each envelope can optionally retrigger per note, and optionally loop with a repeat count (1–32 or infinite).
- Each LFO can optionally retrigger per note.
- Routed through a mod matrix to outgoing MIDI CCs (later velocity, pitch bend, aftertouch), sharing the same DIN
  output budget as the aftertouch output.
- **The 4 native automation lanes (A–D) get CC targets** on External tracks.
- **Mod Wheel amount** as a CC1 destination inside F rather than a separate control.
- Open approach question: reuse the native per-voice modulation engine, or a small dedicated engine clocked by the native
  sequencer. External tracks have no voices, which may make the native route a poor fit.

**D — Master saturation.** Stock already has a sidechain ducker, and the per-track clipper (Now) covers per-track drive.
What remains is a **master saturator next to the compressor**, with character-setting parameters (drive and
tone/character controls, to be designed).

**B — MIDI note (Key) as a mod source for Multisample.** Only if cheap.

## Parked

**C — Project Settings values on PROJ/SEQ pages.** Research is complete enough to build, but it's deprioritized. Its
PROJ half conflicts with Lab's PROJ-as-Shift.
