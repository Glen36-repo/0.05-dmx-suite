# Intensity curves and the simulator

How bright a light looks depends on three things: what the software sends, what the fixture does with it, and how your eye sees it. v10 puts all of that in one place, so fades look even on the rig and the simulator shows what the lights really do.

The chain, once, everywhere:

`level (0-100 %)` → Darkness, effects, colour mixing → **output curve** → DMX (8 or 16-bit) → the **fixture's light curve** → light

## Output curve: what the software sends

Fixtures > **Rig** > **Intensity curves** lists every fixture type in the rig. **Output curve** picks what the software sends:

- **Linear** (the default): the level goes out as it is. Exactly what v9 sent.
- **Square law**: DMX = level². On an LED (which is close to linear) a fade then looks even to the eye, with no "dead travel" at the top where it looks bright for most of the fade.
- **Log**: even darker low down; equal steps of a fader are equal ratios of light.
- **S-curve**: gentle at both ends.
- **Custom**: points from the Match wizard or Claude.

The curve belongs to the fixture type, so it's the same in every rig: the dropdown in the Rig tab and the one in the Types tab set the same value. The small graph shows the output curve (solid) and the light curve (dashed).

- The curve is applied **once**, at output, after Darkness, fades, effects and colour mixing. A colour fade keeps its **hue** all the way to black.
- Drum flashes go through it too; a full hit is still full.
- **16-bit**: if the fixture has fine (16-bit) colour channels (`red_fine` …) or a fine dimmer, they're used, so a curved fade has plenty of steps near black. An 8-bit fixture with a curve is flagged: fades may step at the bottom.
- **Minimum on** (Types tab, %): a level below it is sent as 0, so a fade ends at true black instead of flickering at 1-2 DMX.

## Light curve: what the fixture does

Most LED fixtures put out light in a straight line with DMX (**Linear**). Some have their own dimmer-curve setting in their menu; note it in **Fixture's own curve setting** and set the **Light curve** to match. The light curve is never sent: the simulator uses it to draw real light, and Darkness uses it to work out how much light a look puts out.

### Match: fit the screen to the real lights

Rig tab > a fixture type > **Match** (show stopped, not under gig lock, MASTER on). One fixture of the type lights white at 10 %, then 25, 50 and 75 %; everything else is off. At each step move the slider until the swatch looks as bright as the real light (best in a dark room), then **Next**. **Save curve** fits the type's light curve; **Undo** on the row puts back the one before.

### Fade test

Rig tab > a fixture type > **Fade test**: a 0 → 100 → 0 % **Ramp** (default 8 s) or **Steps** at 10 / 25 / 50 / 75 / 100 % on one light or every light of the type. Each light's simulated swatch sits beside its name so you can compare the screen with the real light, and the graph shows where the fade is on the curves.

## The simulator

The stage view shows **light**, not raw DMX values (v9 painted 50 % DMX as about 22 % on screen). On the Live page:

- **Dark room** (on by default): a near-black stage, so a dim light reads as it does in a dark room.
- **Display gain**: brighten or darken the simulator up to one stop for your screen and room light.
- **Glow**: the soft glow round lit lights (stronger the brighter they are).

These are kept on each screen and never change the rig or what's sent.

## Darkness in perceived brightness

Autopilot **Darkness** now works the way it looks: at 50 % the rig looks half as bright (a quarter of the light, by the square law), 25 % looks about ¾ as bright, 75 % about ¼. It still puts black into the effects (never a dimmer). Shows saved before v10 are converted when they load, so they look the same. See [Auto show](auto-show.md#darkness).

Claude: `list_curves`, `set_curve`, `set_min_on`, `fade_test`, `match_start`, `match_set`, `match_save`.

## Saving (v12)

A curve or minimum on picked on Fixtures › Rig or in the fixture type editor is saved straight away (a toast says so); you don't need **Save rig** or **Save type** for it, and leaving the page keeps it. Curves belong to the fixture type (v15: a rig no longer has its own output curve; older show files are moved over when opened, and if two rigs disagreed the running rig's curve is kept and the other is noted in the log).

**Match**: a step you can't judge (a light too dim to see at 10 %) can be **skipped**; the curve is fitted from the other steps.
