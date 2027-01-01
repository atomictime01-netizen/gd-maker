# Approaches tried so far

What each level generator in this repository does, how it did, and what we learned from it. Newest first.

Full numbers and methods are in [LEARNED_DESIGN_PLAN.md](LEARNED_DESIGN_PLAN.md) and [M5_REDESIGN.md](M5_REDESIGN.md). "Passes" means the simulator found a fair route. It does not mean anyone enjoyed the level.

## Generators

| Generator | Code | Result | State |
|---|---|---|---|
| Structure model (`lm_100`) | `gdmaker/learned/cube_struct.py`, `cube_struct_lm.py` | Draws its own platforms, spikes, pads and orbs. 7 of 36 raw samples were good sections. One 33-second preview passes, with taps that ignore the music. No playtest recorded. | Current work |
| Whole-block builder (`wb_v3`) | `gdmaker/learned/whole_block_v3.py` | 97.1% of presses within 35 ms of a beat in the preview. Completed in the game, but the same few ideas repeat. | Kept as a baseline |
| Path and pixel grid (`s7`) | `gdmaker/learned/pathgrid.py`, `infer_v2.py`, `song_v2.py` | Draws ragged lumps in the air instead of platforms. | Archived |
| Design and Flow | `gdmaker/generate/design/` | Rule-based cube and ship levels for a whole song. Shapes repeat. | Working, `generate_level.py --flow` |
| Trajectory | `gdmaker/generate/trajectory/` | Plans the jumps on beats first, then builds terrain under them. | Working, `traj_slice0.py` |
| Copy mode | `gdmaker/generate/copy.py` | Joins sections of real rated levels to fit the song. Not original work, so its output must not be uploaded. | Frozen fallback, tag `copy-c1` |
| Object-by-object model (run R) | `kaggle/m5r_section_model.py` | 11.5% of samples were beatable and asked for a press, against a bar of 30%. | Stopped |

## The structure model in numbers

- The frozen word format keeps the original route in 97.2% of 457 held-out sections.
- 8,554 cube sections from rated levels were screened. The model was trained on 3,244 of them.
- It has 780,728 parameters and was trained on a CPU in about 39 minutes.
- In the preview, 69% of the ride is on bare ground and the player stands on 7 of 25 structures.

[OPEN_SOURCE_ROADMAP.md](OPEN_SOURCE_ROADMAP.md) describes the next steps: beat input, a larger model and training with simulator feedback.

## Lessons

### Predict structures, not coordinates or pixels

Both the object-by-object model and the pixel grid failed to learn terrain a player can stand on. Describing a section as platforms, pillars, spike beds, orbs and pads works much better.

### "Beatable" is too weak a test

A plain search accepts frame-perfect 17 ms jumps, routes that only work by holding the button, and empty floors. Check these as well:

- each jump works as a short tap, with a window of at least 70 ms
- no press has to be held
- the player uses the structures that were drawn

`scripts/s7_tap_windows.py` and `gdmaker/playability.py` do the first two.

### Do not snap real levels to the block grid

A plain 30-unit grid changed the route in 20 to 27% of the sections in the grid study. Writing small offsets next to the grid position fixed most of that. See LEARNED_DESIGN_PLAN, section 21.3.

### A level's star rating says little about one section

Easy, normal and hard levels all ask for 1.04 to 1.05 presses a second in the median section. Use the measured difficulty of the section instead.

### Keep local code free of PyTorch

Windows Smart App Control blocked PyTorch's files on the development PC. Local inference is therefore written in NumPy, and GPU training runs on Kaggle.
