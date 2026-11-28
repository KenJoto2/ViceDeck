# Home background

`default.jpg` is the image Home shows by default (Settings → Customize → Home background → "Default art").

- To change it for everyone who uses your copy or fork, replace `default.jpg` with another JPEG of the same name.
- To remove it, delete `default.jpg`. Home then falls back to ViceDeck's own skyline (`../hero-simple.jpg`) automatically.
- A user's own image (Settings → "Choose image…") is stored in `workspace/user/home-bg.*`, not here, so updates never overwrite it.

Keep it around 1920 px wide or less and under ~300 KB; the motion is done in CSS, so no video or GIF is needed.
