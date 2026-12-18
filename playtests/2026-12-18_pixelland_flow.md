# Pixelland Hybrid feedback and Flow revision

[REPORTED developer playtest, 18 December] Hybrid held the player's attention throughout and felt
connected to the song. The jumping obstacles still repeated a little. Flat horizontal ship surfaces
could use spikes. Ship entrances should sometimes follow elevated obstacles instead of returning to ground.

[VERIFIED 18 December by exported-file replay] Flow uses the original Hybrid run as input. It adds
11 ship spikes across the five flights (3, 1, 1, 3, 3), changes four ground-spike groups into short
steps and continues two elevated approaches. Portal centers in level units are now 45, 45, 135,
105, 45. All five mode changes occurred on exactly the original replay ticks. The raised entries
occur at 99.333 and 151.496 seconds. Both recordings use custom song 1600005.

The 240 Hz search passed the sm band. The independent Python replay reached x = 72495.60 without
dying. Strict sync failed, with 131/223 taps on hit and a median 50.2 ms offset compared with
131/222 and 49.6 ms for Hybrid. Human feedback above applies only to Hybrid.

Run from gd-maker with the original manifest, audio and analysis available.

```powershell
.venv/Scripts/python.exe -I scripts/refine_design.py artifacts/generated/pixelland_hybrid_s0 artifacts/generated/pixelland_flow --name "Pixelland Flow"
```

The optional refinement operates on saved, verified, undecorated design runs. It leaves the original
intact. For the next playtest, check how the two raised entries feel and whether the horizontal flights
still need stronger variation.
