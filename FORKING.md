# Forking ViceDeck

ViceDeck is meant to be forked. You can run your own edition with its own name, curated list, community submissions,
Pages site and releases, and **Restart to Update** will follow your fork instead of the original. Everything is stored
in your config (`launcher_upstream`, `launcher_branch`, `edition_name`). There is no hard-coded upstream and no extra
edition file.

The in-app version of this guide is the topbar **⑂ Fork** button.

## 1. Fork on GitHub

Open `https://github.com/<current-upstream>/fork`. In the app, **⑂ Fork → Open fork page ↗** builds this link from
the repo you currently follow. Keep the default branch (`main`).

## 2. Point Restart to Update at your fork

In **⑂ Fork**, paste your fork's URL (`https://github.com/you/vicedeck` or `you/vicedeck`) and click
**Follow my fork**. You can also do it in **Settings → App, Updates & Edition → Main ViceDeck Upstream Repo**.

- The value is validated as a GitHub `owner/repo` and saved as `launcher_upstream`. The optional branch is saved as
  `launcher_branch`.
- Settings then shows **Edition: <name> · following <owner/repo>**.
- From then on, **Restart to Update** pulls from your fork. That covers both the `branch` and the `release` channel,
  and both git checkouts and ZIP installs.
- If you leave it empty and run from a git clone, ViceDeck falls back to the `upstream` remote, then `origin`.

To keep receiving the original project's changes, sync your fork on GitHub with **Sync fork**, or locally with
`git fetch upstream && git merge upstream/main`. Your users then get them through your fork.

## 3. Rename your edition

Set **Edition Display Name** in the Fork dialog or in Settings. It is stored as `edition_name` and shown in the
topbar edition badge. If you want new installs of your fork to start with that name, change
`edition_name` in `app/config.example.json`. Copy it to `ui/config.example.json` too, because the two files must stay
byte-identical.

Other per-fork defaults that live in `app/config.example.json`:

- `launcher_upstream`: set it to `you/vicedeck` so fresh installs of your fork auto-update from it.
- `tracked_repos`: your curated catalog.
- `twitter_feed.handles`: the News area handles.

## 4. Enable GitHub Pages

Go to **Settings → Pages → Build and deployment → Source: GitHub Actions** on your fork. The `pages.yml` workflow
publishes `ui/` as an interactive preview with a downloadable standalone ZIP. It uses `${{ github.repository }}` for
every link, so the preview points at your fork automatically. That includes the **Suggest a repo** button, which opens
the issue form on your repo.

## 5. Tag releases

Bump `launcher_version` in `app/config.example.json` (and the `ui/` copy), commit, then run:

```bash
git tag v2.3.1 && git push origin v2.3.1
```

The `release.yml` workflow builds `ViceDeck-<version>.zip` plus a `.sha256`, smoke-tests it as a fresh install and
attaches both to a GitHub Release. Users on the **release** update channel receive it through Restart to Update.

## 6. Community submissions on your fork

The issue form (`.github/ISSUE_TEMPLATE/repo-submission.yml`) and the intake workflow (`.github/workflows/community.yml`)
come with the fork. To turn them on:

- Create a `repo-submission` label.
- Allow Actions to create PRs (**Settings → Actions → General**).

See [CONTRIBUTING.md](CONTRIBUTING.md) for how review works.

## Advanced: local git remotes

The **Advanced** section of the Fork dialog configures your local clone. It adds a remote for your fork, keeps the
original as `upstream` and creates a working branch. With a GitHub token stored in `.vicedeck.local.json`, it can also
create the fork through the API and push. You don't need this if you only edit on GitHub.
