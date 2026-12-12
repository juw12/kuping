# Earshot (working name)

A tag for a bag strap or a belt loop, 36.6 x 86.8 x 15.6 mm, that shows how loud it is and how much of your
week's safe sound you have used. Built on Clink's parts plus one microphone and one light. For concerts,
festivals, clubs, sound horeg, and anyone who stands near speakers.

A design only: it has never been built. A shell drawn for the Formlabs Form 3+ resin printer, firmware, parts list.

![The shell: front, closed, open with the front layer of parts, open with all parts, the lid's inside](cad/out/views.png)

What it does, as designed:

- **A big number**: the sound level now, in dB(A), once a second.
- **"24 MIN LEFT"**: how long you can stay at this level before the week's allowance is gone.
- **A bar that fills**: how much of the week is used. It is kept when the tag sleeps.
- **A light on the front**: off when quiet, green from 70, amber from 85, red from 100, blinking red when the
  microphone is at its ceiling, blinking violet when the week is used up. The LED stands in a small window, so
  it shows in any resin.
- **A buzz you feel in a crowd** at 50 %, 80 % and 100 % of the week, and when the last 15 minutes averaged 100 dB.
- One touch pad: tap for the next screen, hold 3 s to sleep, hold 8 s on the WEEK screen for a new week.

Earshot is a working name: the tag keeps count of what comes within earshot. A search on 11 Dec 2026 (through a
search tool) found no sound-level wearable or hearing product called Earshot; there is a phone service of that
name that listens for alarms and doorbells at home. That was a look, not a clearance. It was called Kuping
until that day.

## Read this first: what is not proven

- **Never built.** No part has been bought for it, nothing is soldered, nothing is printed.
- **Through PreForm, not printed.** On 12 Dec 2026 PreForm 3.66 took the two form3 files for the Form 3+ in
  Rigid 10K V1 at 0.1 mm with automatic supports: its four checks pass (supports, minima, cups, overlap),
  3 h 41 min, 38.59 mL with supports and rafts (`cad/out/resin_job.json`). That is PreForm's estimate with the
  printer offline. Nothing was sent to the printer, and where the 188 touchpoints land was not tidied by hand.
- **The sketch compiles, and has never run.** `firmware/earshot/earshot.ino` went through arduino-cli 1.6.0
  on 12 Dec 2026 (ESP32 core 3.3.13, esp32c3, USB CDC On Boot on) with no error and no line changed: 1,063,039
  bytes, 81 % of the program space. No board has been flashed. What is tested is the arithmetic it calls
  (`EarshotCore.h`), on a computer, with made-up sound.
- **One unit can read 3 dB off.** The microphone's datasheet gives its sensitivity as -26 dBFS with a minimum
  of -29 and a maximum of -23. Three dB is a factor of two in dose. Each tag needs one comparison with a real
  sound level meter (`cal` over USB) before its numbers mean much.
- **The sound port is untested.** A 1.6 mm hole through a 1.6 mm wall in front of the microphone changes what
  it hears at high frequencies. Nobody has measured by how much.
- **It tops out at 120 dB.** A full-scale signal from this microphone is 120 dB. Sound horeg is reported at 120
  to 135 dB. Above the ceiling the tag shows "120+" and counts 120, which is too little. At that level the week
  is gone in 14 seconds anyway.
- **It is not a measuring instrument.** No class of IEC 61672 is claimed. A class covers the whole instrument,
  microphone included.
- **It measures where the tag hangs**, not at your ear. In a bag or under a jacket it reads low.
- **Battery life is an estimate** (about 16 h awake). No current has been measured.
- **Not for sale.** The ESP32 board is a radio device even with its radio switched off, and may not be sold
  in Indonesia without a certificate (SDPPI). This one has none.

## Why this

- Between 0.67 and 1.35 billion people aged 12 to 34 are at risk of hearing loss from unsafe listening
  (Dillard et al., BMJ Global Health 2022; read through a search tool on 11 Dec 2026). The loss is permanent,
  and it is preventable.
- WHO and ITU give a weekly allowance: 80 dB(A) for 40 hours, 1.6 Pa2h (H.870, mode 1). By equal energy that is:

| Level | The week's allowance lasts |
|---|---|
| 85 dB(A) | 12.6 hours |
| 90 dB(A) | 4 hours |
| 95 dB(A) | 76 minutes |
| 100 dB(A) | 24 minutes |
| 105 dB(A) | 7.6 minutes |
| 110 dB(A) | 2.4 minutes |
| 120 dB(A) | 14 seconds |

- WHO's standard for venues and events (2022) puts the limit at 100 dB LAeq over 15 minutes. The tag keeps
  that average too.
- Concerts and festivals run at 90 to 120 dB(A). Sound horeg trucks in East Java are reported at 120 to 135 dB;
  the province's rule of 6 Aug 2025 caps a standing system at 120 dB(A) (Channel News Asia, 21 Sep 2025,
  through a search tool).

Nobody can feel "24 minutes left". The number on the screen is the part people show each other. The minutes
left are the part that helps.

## How this differs

| | What it is | Shows the dose | How this was read |
|---|---|---|---|
| Apple Watch, Noise | A watch app | Yes, with alerts | General knowledge, not checked today |
| NIOSH Sound Level Meter | Free app, iPhone only | Yes | A search tool, 11 Dec 2026 |
| A handheld dB meter | A tool with a number | No | General knowledge, not checked today |
| [esp32-i2s-slm](https://github.com/ikostoski/esp32-i2s-slm) | Open firmware for an ESP32 and the same microphone, GPL-3 | No: levels only | A search tool; its code was not read and none of it is used here |
| **This design** | A tag you clip on, about Rp 192,300 in parts plus resin | Yes, and the minutes left | |

The search found no open hardware tag that shows a dose. That is one search, not proof that none exists.
An Apple Watch does more and is proven. This is for people who do not have one.

## What was checked

**The firmware's arithmetic** (`python3 firmware/host_test/run_host_test.py`, 11 Dec 2026): 27 of 27 checks, 0
compiler warnings, Apple clang 17.

- A-weighting against the formula of IEC 61672-1: within 0.23 dB from 20 Hz to 10 kHz. Above that the filter
  falls away faster than the standard (-1.3 dB at 12.5 kHz, -4.7 dB at 16 kHz); the microphone is specified to 15 kHz.
- A 1 kHz tone at the datasheet's -26 dBFS reads 94.0 dB; full scale reads 120.0 and is flagged.
- 24 minutes at 100 dB make 100 % of the week; 80 dB lasts 40 hours.
- Alerts come at 50 %, 80 %, 100 %, and at minute 15 of a stretch over 100 dB.
- Microphone samples through to the dose: 10 s of a 100 dB tone is 0.694 % of the week.

The filters use whole numbers only, because the ESP32-C3 has no floating-point unit.

**The shell** (`python cad/build_shell.py`, 11 Dec 2026): 79 of 79 checks.

- Both printed parts are valid solids. No bought part cuts into the shell, and no two parts overlap.
- Gaps: battery to lid 0.3 mm, battery to screen board 1.3 mm, ESP32 board to charger 0.5 mm, USB socket 0.33 mm each side.
- Screws: each M2 x 8 screw passes its nut by 1.8 mm; 2.4 mm of resin between a nut slot and the rim.
- Changed one size at a time and rebuilt (thinner cell, shorter screws, bars cut through): the model rebuilds,
  and the check that should object does.

**For the Form 3+** (the last 11 of those checks). Formlabs' numbers were read through a search tool on
11 Dec 2026 from its page "Design specifications for 3D models (Form 3/Form 3B)".

| | This shell | Formlabs' limit |
|---|---|---|
| Size as it prints, tub / lid | 36.6 x 78.3 x 60.4 mm / 36.6 x 72.8 x 51.0 mm | 145 x 145 x 185 mm |
| Thinnest wall | 0.8 mm (under a screw head, outside a nose slot) | 0.2 mm |
| Smallest hole | 1.6 mm (microphone port) | 0.5 mm |
| Shallowest engraving | 0.3 mm | 0.15 mm |
| Thinnest standing pin | 1.6 mm, 2.2 mm tall | 0.2 mm at 7 mm tall |
| Closed hollows | none: each part is one solid with one skin | drain holes of 2.5 mm if there were |
| Tightest fit to a part | 0.1 mm a side (nut in its slot); nothing moves | 0.5 mm between parts that move |

What was changed for resin, which snaps where filament bends:

- **No screw cuts its own thread.** Two M2 machine screws run into steel M2 nuts. Each nut slides into a slot
  from inside the cavity and cannot turn. Each screw hole opens into its slot, so both wash out.
- **The light sits in a window**, 5.4 mm square, cut through the front. Its round board closes the window
  from inside. Nothing depends on a clear resin.
- **The lid's two noses are 1.6 mm thick** with 1.4 mm of wall over them, and they hook in without bending.
- The project's own floor for walls is 0.8 mm, four times what the printer can print.

Six part sizes are assumed, not measured, and are marked so in `PARAMS`: the microphone board, the touch pad,
the light, the battery, the back of the screen and the USB socket's overhang.

Shell: 19.4 mL of resin for the two parts before supports. Built with OpenCascade from a script, the way
Clink's shell is. No CAD program is installed on this computer, so nobody has opened the STEP files in one.

## Build notes

Wiring is at the top of `firmware/earshot/earshot.ino`. Power is Clink's circuit without the slide switch: the
tag sleeps instead (hold 3 s), and wakes on a touch. Clink is the pocket pet this tag takes its parts from; its
build guide is at https://github.com/juw12/pocket-pet/blob/main/clink/docs/BUILD.md.

Power wiring, taken from section 4 of that guide with the switch left out. It is a paper design: bench-check it
before the shell is closed.

    ESP32 5V pin   -> TP4056 IN+           ESP32 GND -> TP4056 IN- and TP4056 OUT-
    TP4056 B+, B-  -> battery red, black
    TP4056 OUT+    -> 1N5817 -> ESP32 5V pin    (diode stripe towards the 5V pin)
    Motor: 3V3 -> motor (+);  motor (-) -> S8050 collector;  S8050 emitter -> GND
           second 1N5817 across the motor, stripe to 3V3

- **The screen's pins.** There is 1.3 mm between the back of the screen board and the battery. A screen that
  comes with its pin strip soldered on does not fit: buy one with loose pins, or cut the pins flush and solder
  the wires to the stubs.

- **Change the charger's resistor before a battery goes on.** The TP4056 module ships set to 1 A. Fit 4.7 k
  for about 255 mA, which suits an 800 mAh cell. With Clink's 250 mAh cell use 10 k (130 mA). Section 3 of
  [Clink's build guide](https://github.com/juw12/pocket-pet/blob/main/clink/docs/BUILD.md) has the steps.
- The microphone's bare side faces the front wall, its hole over the port, with a ring of foam tape around
  the hole as a seal.
- The light's board is glued face-down over its window, the LED standing in the window.
- The motor, the charger and the touch pad lie on the front wall on foam tape.
- **Print (Form 3+).** Load `cad/out/earshot_tub_form3.stl` and `cad/out/earshot_lid_form3.stl`. They are already
  turned the way Clink's job passed PreForm's four checks on this printer: inside to the platform, tilted
  35 degrees (X = 145 on the files as drawn). Automatic supports, then "layout all". That turn is copied from
  Clink's job; it has not been tried on these two parts. Loaded open side up, a tub is a suction cup.
- Resin: any. Rigid 10K is what Clink's job used; it is stiff and breaks at about 1 % stretch, which is what
  the nuts and the thick noses are for. Wash the nut slots and the screw holes through with a syringe.
- Slide a nut into each slot before the battery goes in; the battery then keeps them there.
- Hook the lid's two noses under the bottom wall, swing it shut, fasten two M2 x 8 machine screws by the strap hole.
- Calibrate once: beside a sound level meter in steady noise, read both, and type `cal` with the difference.

Battery (estimates): about 40 mA awake, so about 16 h on 640 usable mAh; about 0.3 mA asleep.

## Files

| File | What it is |
|---|---|
| `cad/build_shell.py` | The shell, from one table of sizes; writes `cad/out/` and the check report |
| `cad/out/earshot_tub.step`, `cad/out/earshot_lid.step` | The two printed parts |
| `cad/out/earshot_assembly.step` | Both, with blocks the size of the bought parts |
| `cad/out/earshot_tub_form3.stl`, `cad/out/earshot_lid_form3.stl` | The same two parts, turned for the Form 3+ |
| `cad/out/earshot_tub_print.stl`, `cad/out/earshot_lid_print.stl` | The same two parts lying flat |
| `cad/out/resin_job.json` | What PreForm said about the two form3 files: settings, checks, time, volume |
| `cad/render_views.py` | Draws `cad/out/views.png` from the STL files |
| `firmware/earshot/EarshotCore.h` | A-weighting, level, dose, alerts; no Arduino in it |
| `firmware/earshot/earshot.ino` | Pins, screen, light, touch, sleep. Compiles; never run on a board |
| `firmware/host_test/` | The checks of `EarshotCore.h` and their report |
| `docs/parts.csv` | Parts and prices; which prices are estimates |

## Licence

MIT.
