#!/usr/bin/env python3
"""Create a GitHub "Download ZIP"-style archive of the repo (stdlib + git).

Equivalent to what GitHub serves for ``<repo>/archive/refs/heads/main.zip``:
every tracked file under a single ``ViceDeck-main/`` top folder. Used by
``tools/fresh_install_check.py`` to exercise the repo-ZIP install path.

Usage:
    python tools/make_repo_zip.py [--ref HEAD] [--prefix ViceDeck-main] [--out dist/ViceDeck-main.zip]
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def make_repo_zip(out: Path, ref: str = "HEAD", prefix: str = "ViceDeck-main", root: Path = REPO_ROOT) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["git", "-C", str(root), "archive", "--format=zip", f"--prefix={prefix.strip('/')}/", "-o", str(out), ref]
    subprocess.run(cmd, check=True)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Make a GitHub-style repo ZIP via git archive.")
    parser.add_argument("--ref", default="HEAD", help="commit-ish to archive (default: HEAD; uncommitted changes are NOT included)")
    parser.add_argument("--prefix", default="ViceDeck-main", help="top folder name inside the zip")
    parser.add_argument("--out", default=str(REPO_ROOT / "dist" / "ViceDeck-main.zip"))
    args = parser.parse_args(argv)
    try:
        path = make_repo_zip(Path(args.out).resolve(), args.ref, args.prefix)
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"git archive failed: {exc}", file=sys.stderr)
        return 1
    print(f"Built {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
