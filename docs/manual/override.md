# Override

The **Override** page (called Busk before v4) is a panel of buttons and faders you lay out yourself, for playing the lights by hand on top of whatever show is running. Each show can have its own panel; `default` is used otherwise.

## Widgets

- **Colour**: turn lights a colour, on/off or only while held
- **Flash**: lights a colour while held
- **Solo**: only these lights while held, everything else dark
- **Effect**: add a scene's effect over the show, on/off
- **Go**: start a scene, or a show and set
- **Fader**: grand master, a sub-master, flash level or speed
- **Haze**: off, on/off, pulse or boost while held
- **Flash FX** (v12.1): colour hit, flash and decay, blinder hit (Hits: a press plays it through) or blinder, strobe, blackout, freeze (Holds: while held), in the look's colour. They moved here from the Autopilot page
- **MIDI** (v10): sends MIDI only

Every button and fader can also send **MIDI** (v10), so one press can do the lighting and, say, change the mixer's scene and fire a sample. In the editor add a **MIDI** part: **Note**, **CC** or **Program change**, the MIDI out port (from Setup > Plugged in; **0.05 MIDI Out** goes over the radio to the MIDI nodes' DIN OUT, v18), channel 1-16, number and value / velocity. Add several and they go in order. A button sends Note on / off as you press and let go, a CC's on value then its off value (or nothing), a Program change on press only; a latched button sends the on value when latched and the off value when released. A fader sends a CC scaled to its range (0-127 by default), no faster than other fader output. **Test** sends it now. If the port isn't plugged in the editor warns, and the button still does its lighting. Sent messages show in Monitor > MIDI out; our own messages coming back in on a looped port never trigger anything.

```yaml
- {id: intro, type: midi, label: Intro, midi: [{type: pc, port: Mixer, channel: 1, number: 12},
                                               {type: note, port: Sampler, channel: 10, number: 36, value: 100}]}
- {id: vol, type: fader, target: grand, midi: {type: cc, port: Mixer, channel: 1, number: 7, min: 0, max: 127}}
```

The rules still apply: under the 0.05 band profile Override buttons only change colour (MASTER still owns on/off), lights not lit stay fully off, and solo leaves the kick light alone unless it's in the solo.

When you let go, the lights fade back to the show (the panel's release fade, 0.5 s by default). Lights held by a Override button get a dashed outline on the layout. **Release all** lets go of everything.

## Making a panel

1. Tick **Edit panels**.
2. Type a panel name (use a show's name to tie it to that show) and a title, then **New panel**.
3. Pick a widget type and **Add**; fill in its label, lights or groups, colour, scene or target.
4. Use ↑ ↓ to reorder and ✕ to remove.
5. **Save panels**.

## MIDI and OSC

Any widget can be played from a pedal, pad or OSC control: map it on the MIDI page with the action `override` (`Override` still works), the panel name and the widget's id. A fader widget takes a fader or knob.
