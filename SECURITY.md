# Security Policy

## Reporting a vulnerability

Please report security problems **privately** through GitHub:
**Security → Advisories → Report a vulnerability** on the repository
(for the main project: https://github.com/KenJoto2/ViceDeck/security/advisories/new).

Do not open a public issue, pull request or discussion for a vulnerability. Include what you found, how to
reproduce it, the ViceDeck version (`launcher_version`, shown in Settings) and your OS. We aim to acknowledge
reports within a few days and will credit you in the changelog unless you prefer otherwise.

Forks: if you run your own edition, enable private vulnerability reporting on your fork
(Settings → Code security → Private vulnerability reporting) so this link works for your users.

## Supported versions

Only the latest release and the `main` branch receive fixes. Restart to Update (or a fresh release ZIP)
gets you the current version.

## Scope

In scope, for code in this repository:

- The local backend (`app/server.py`): session-token auth on `/api/*`, Host/Origin checks, request
  parsing, path handling (workspace, mods, saves, archives), config import/export and secret redaction.
- The P2P mesh: HMAC signing, trusted-peer relay, abuse limits, handling of messages from peers.
- The self-updater and window watchdog (`app/updater.py`, `app/vicedeck_window.py`): ZIP/git update
  verification, protected paths, rollback.
- The license firewall and MegaFork/combine flows where they could be tricked into merging blocked code.
- The GitHub Pages preview (`ui/`) and community lists: injection through `community/*.json`,
  repo descriptions, News items or other remote data rendered in the UI.
- GitHub workflows in `.github/` (for example untrusted issue text reaching a shell).

Out of scope:

- Third-party runtimes, forks and tools listed in the catalog or community list (report to their authors).
- The game itself, emulators, drivers, and anything you choose to run through custom launch arguments.
- Attacks that need someone already on your machine with your user rights, or a modified local install.
- Exposing the backend to the internet on purpose (it is designed to listen on localhost / your LAN).
- Missing hardening headers or best-practice suggestions without a concrete impact.

## Secrets

ViceDeck keeps tokens and the mesh secret in `.vicedeck.local.json` and the session token in
`.vicedeck.session`, both git-ignored and never shipped in release ZIPs. If you accidentally published one,
rotate it (new GitHub token; new mesh secret in Settings) — deleting the commit is not enough.
