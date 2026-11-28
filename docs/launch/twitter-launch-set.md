# ViceDeck: X / Twitter launch set

One launch thread, six standalone posts for the weeks after, and a few reply templates. Media lives next to this file in `docs/launch/` and in `docs/screenshots/`.

Replace `[link]` with the GitHub repo URL (or the GitHub Pages demo URL where noted) before posting.

---

## How these are built (so you can write more in the same voice)

The posts copy the structure that works for solo dev-tool and open-source launches, not the wording:

1. **Post 1 does all the work.** Most people only see the first post. It says what the thing is in plain words, who it's for, and carries the GIF. No "🧵👇", no "I'm excited to announce".
2. **One idea per post, one image per post.** Each follow-up shows a single screen and says what you can do on it.
3. **Specific beats impressive.** Real numbers and real names (29 repos, port 18429, `./workspace/mods/overlay/`) read as human. Adjectives ("powerful", "seamless", "next-level") read as ads or AI.
4. **Say the limits out loud.** "It doesn't patch game files" and "the warehouse mods are config templates" build more trust than any feature list.
5. **End with the link and one ask.** Forks, feedback, or a repo suggestion. Just one.
6. **Voice rules:** short sentences, first person, lowercase is fine, no em dashes, no hashtag walls (one or two at most, at the end), max one emoji per post and usually zero. Read each one out loud; if it sounds like a press release, cut it.

Post the thread mid-morning on a weekday in your timezone. Put the link in post 1 *and* the last post (some people only see one of them). Pin the thread.

---

## Launch thread (8 posts)

**1/**
> I built a launcher for the Miami Simulator PC compatibility-layer scene.
>
> it tracks the ~29 community forks in one list, ranks which ones are actually moving, installs mod configs without touching game files, and has p2p chat built in so you don't need a discord.
>
> free, GPL-3, runs on stock python. [link]

Media: `docs/launch/vicedeck-demo.mp4` (or `vicedeck-demo.gif` if the mp4 won't upload)

**2/**
> the problem: every week there's a new fork. AMD fixes in one, NVIDIA 8GB fixes in another, a recomp branch somewhere else. keeping track meant 15 browser tabs and a notes file.
>
> so the repo list is the core of it. paste any github link and it's watched, classified and pinned.

Media: `docs/screenshots/03-repositories.png`

**3/**
> Discover ranks forks 0 to 100 on commit velocity, stars, how recent the activity is, and whether it touches your GPU vendor.
>
> it's mostly for answering "which fork should I actually try this week"

Media: `docs/screenshots/08-discovery-algo.png`

**4/**
> MegaFork Studio is the part I use most. pick a base, tick the donor forks you want, dry run it, and it builds onto a clean megafork/ branch. if a merge conflicts it rolls back instead of leaving you with a half-merged mess.
>
> GPL-2.0-only repos get flagged and kept out of GPL-3 builds automatically.

Media: `docs/screenshots/09-megafork-studio.png`

**5/**
> mods go into ./workspace/mods/overlay/ and never into the game folder. turn them off and your install is exactly how it was.
>
> to be clear about what they are: the warehouse packages are config templates. they only do something if your runtime reads them. no game patching, no online bypasses.

Media: `docs/screenshots/02-mods.png`

**6/**
> chat is peer to peer. LAN peers find each other over UDP 18429, remote friends connect over tailscale/zerotier by URL. you can push a fork commit into #fork-approvals and someone else approves it from inside the app.

Media: `docs/screenshots/04-messages.png`

**7/**
> first run is a 4 step setup: point it at the exe, it detects AMD or NVIDIA and picks a preset, grab a runtime, then a preflight check and you're on the play button.
>
> updates are one button too. when there's a new version it says "restart to update". it stages it, checks it compiles, and rolls back if it doesn't boot.

Media: `docs/screenshots/11-setup-wizard.png` + `docs/screenshots/01-home.png` (two images in one post)

**8/**
> it's all on github. fork it, rename it, ship your own edition. there's a fork button in the app that walks you through it, and restart to update will follow your fork instead of mine.
>
> if there's a repo I'm missing, hit share to community in the app or just reply with the link.
>
> [link]

Media: `docs/screenshots/01-home.png`

---

## Standalone posts (for the following days and weeks)

Space these out, one every 2 to 4 days. Each one stands on its own with one image.

**A. The "how I use it" post** (day 2)
> my actual weekly routine for the Miami Simulator forks now:
>
> open ViceDeck, check Discover for anything that jumped, dry run it into my megafork, play.
>
> used to be an hour of reading commit logs. [link]

Media: `docs/screenshots/08-discovery-algo.png`

**B. The single-feature post** (day 4)
> small thing I'm weirdly proud of: drop a .txt full of github links anywhere on the window and every repo in it gets watched and sorted by vendor.
>
> works with owner/repo lines, full urls, or git@ urls.

Media: `docs/screenshots/03-repositories.png`

**C. The honest-limits post** (day 7)
> things ViceDeck does not do:
>
> doesn't ship any game files
> doesn't patch the exe
> doesn't touch online checks
> doesn't need an account
>
> it's a launcher and a repo tracker. that's it. everything it writes lives in ./workspace next to it.

Media: none (text posts like this often do better without an image)

**D. The behind-the-build post** (day 10)
> ViceDeck is a stdlib python server and plain html/js for the UI. no electron, no npm install, no build step. double click the .bat and it runs.
>
> i did that on purpose so anyone can fork it and change it without setting up a toolchain.

Media: `docs/screenshots/05-dev-window.png`

**E. The before/after post** (day 14)
> before: 15 tabs, a notes file, and "wait which branch had the RDNA fix"
>
> after: [GIF]

Media: `docs/launch/vicedeck-demo.mp4`

**F2. The tour post** (day 16)
> added a short guided tour for first-timers. 8 stops, takes about a minute, and you can skip it.
>
> the guide tab also has 12 sections you can search if you'd rather read.

Media: `docs/screenshots/13-guided-tour.png`

**F. The ask post** (day 18)
> if you maintain a fork for the Miami Simulator compat layers and it's not in ViceDeck's list yet, reply with the link.
>
> or use share to community in the Repositories tab. it fills in the submission for you. once it's in the list it gets scored in Discover and people can pull it straight into their megafork.

Media: `docs/screenshots/09-megafork-studio.png`

---

## Reply templates

Short, specific, no thanks-spam. Adjust each one to the person.

- **"does it work on AMD?"** → yes, there are RDNA2/RDNA3 presets and it auto-picks one on first run. the Discover score also weighs AMD-relevant commits if you filter by vendor.
- **"is this safe / will I get banned?"** → it doesn't modify game files or touch anything online. mods are staged in its own ./workspace folder. the source is plain python and js, nothing compiled.
- **"why not just use github?"** → you still use github, it just watches the ~29 forks for you and tells you which ones moved.
- **"can I add my fork?"** → paste the link in the Repositories tab and it's watched locally. reply with it here and I'll add it to the default list.

---

## Media checklist

| File | Use | Notes |
|---|---|---|
| `docs/launch/vicedeck-demo.mp4` | Thread post 1, post E | 32 s, 1440x900. Best quality on X. |
| `docs/launch/vicedeck-demo.gif` | Fallback for post 1, README | 9.4 MB, under X's 15 MB limit. |
| `docs/hero/vicedeck-hero.png` | Profile header / link card | The launcher's own top-left header. |
| `docs/screenshots/*.png` | One per post as listed | 16:10 at 2160x1350, read fine in the X timeline crop. |
