# Decoration d1 in the game (2026-11-30)

| | |
|---|---|
| Date | 2026-11-30 |
| Game | the developer's installed Geometry Dash (Steam, Windows), editor view |
| Level | `artifacts\generated\raizhell_d1_s0\raizhell_d1.gdlvl` (RAIZHELL d1, design "Phantom Circuit", kit neon, by the language model), sha256 `62b8745e…cd0b` |
| Result | **Rejected: "idk theres no colour and the deco isnt really pleasing to the eye"** |

## What the developer sent

One screenshot from the editor, at about blocks 255 to 275 of the level (the stretch of irregular blocks after the first wave part).

## What the screenshot shows

- **It is the level as built.** Fills, edge lines and the glow above the blocks are where `look.png` shows them, in the same colours. So gd-levelgen's renderer is a fair guide for those three `[VERIFIED: screenshot against look.png, same place]`.
- **Everything large is near black.** Background `#080b19`, fill `#090d1c`: the only colour is in thin purple lines and dim rings. The task given to the language model asked for exactly that ("fill: very dark", background "dark to medium"), and `design.clean` capped both.
- **Some blocks are flat cyan.** Those are irregular blocks that `merge_rectangles` cuts into many narrow columns. d1 asked each rectangle whether it was thinner than 8 units and painted every such column as a "thin bar" in the outline's colour. A bug, not a design choice.
- **Vertical cyan lines over the whole screen** are the editor's guide lines of our colour and pulse triggers. They do not show in play.

## What the screenshot does not show

- Play: the editor draws the starting colours only. Whether colours change at the song's sections, and whether glow and outlines flash on the beat, is still unknown.
- Whether the level plays like the bare version.

## What changed (decoration d2, same day)

- **Measured first** (RESEARCH §2.27): in 400 rated, popular levels the background is often dark too (55% near black at the start), but the blocks are bright or vivid (56% above a luminance of 0.2; 27% near black). Colour sits in the blocks, or the blocks are dark on a vivid background.
- **New rule in `design.clean`:** blocks and background must reach a contrast of 3, and one of the two must be a vivid colour. d1's palette is now a unit test that must be repaired.
- **Blocks:** a gradient (the block colour at the top, its deep tone below), faint seams at every block, edge line, glow. Thinness is judged on the whole shape.
- **Background:** a band of light along the horizon, rows of silhouettes on the ground, large shapes on the bars of the music (not scattered), all lower on the screen.
- **The language model's task** now says the level must be colourful and gives the two ways to get there.

## Decoration d2 in the game (2026-11-30, later the same day)

| | |
|---|---|
| Game | the developer's installed Geometry Dash (Steam, Windows), **played** |
| Level | one of the four d2 levels in `artifacts\generated\raizhell_d1_s0\` (which one was not said; the checklist asked for `raizhell_d1_d2.gdlvl`, design "Voltage Mirage") |
| Result | **Failed: "played it, is it supposed to be all black instead of red, orange, yellow the other bright colors etc.?"** |

- **No, it is not supposed to be black.** The design and every picture (`look_d2*.png`) have vivid blocks on a deep blue background. What the game showed is not what was built, so this is a fault in what d2 writes into the level, not a matter of taste.
- **The picture misled.** `look_d2.png` is drawn by gd-levelgen's renderer, which resolved our colour channels and colour triggers to the designed colours. The game did not. For d1 the renderer matched the game's *editor* (starting colours); nothing of ours had been compared with the game *in play* before.
- **Cause: not known.** Not investigated yet: the developer set decoration aside for now ("We can modify the latter later") and asked for the site's copied-decoration option first.
  - `[ASSUMPTION]` The fault is in something that only acts in play: the colour triggers (899) that switch all channels at section starts, the first of them near x = 0, or the pulse triggers (1006). The editor showed d1's starting colours correctly, and d1 was never played. To test: (1) ask whether the d2 level is also black in the editor; (2) export the same level once without colour triggers and once without pulse triggers and have each played; (3) compare our 899/1006 keys with those of a rated level's triggers, key by key (RESEARCH §2.26 looked them up, but only the renderer ever read ours).
  - Not yet asked: whether the background, the ground or only the blocks were black, and which of the four files was played.
- **Consequence:** the designed decoration is marked experimental on the site, and its result card says the picture cannot be trusted. Nothing of d2 counts as seen until a level looks in play like its picture.

## Open

- Find why d2 is black in play (the three tests above), when the developer comes back to the designed decoration.
- The d2 checklist in `docs/ROADMAP.md` ("Web tab and decoration d2: checklist") stays open below that first fault: none of its points could be judged on a black level.
