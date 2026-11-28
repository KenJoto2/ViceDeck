"""A runtime that asks a [Y/n] question on its console must not hang the launch (no one can type into the pipe)."""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import launch_watch  # noqa: E402
import server  # noqa: E402

PROMPTER = (
    "import sys\n"
    "sys.stdout.write('Download them now? [Y/n] '); sys.stdout.flush()\n"
    "a = sys.stdin.readline().strip()\n"
    "sys.stdout.write('Turn MFG Unlocker on? [y/N] '); sys.stdout.flush()\n"
    "b = sys.stdin.readline().strip()\n"
    "print('answers', repr(a), repr(b)); print('game running')\n"
)


def test_prompts_are_answered_no_and_the_game_starts():
    proc = subprocess.Popen([sys.executable, "-c", PROMPTER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    server._answer_engine_prompts(proc)
    out = proc.stdout.read()
    proc.stdout.close()
    proc.wait(timeout=10)
    assert "answers 'n' 'n'" in out and "game running" in out


def test_answering_a_process_that_already_exited_is_harmless():
    proc = subprocess.Popen([sys.executable, "-c", "pass"], stdin=subprocess.PIPE, text=True)
    proc.wait(timeout=10)
    server._answer_engine_prompts(proc)


def test_frozen_verdict_is_not_logged_every_tick(tmp_path):
    logged = []
    w = launch_watch.LaunchWatch(1, tmp_path, log=logged.append, sampler=None, shooter=None)
    start = w.state["started_at"]
    for t in range(0, 300, 3):
        w.tick(start + t)
    frozen = [m for m in logged if "frozen" in m]
    assert 3 <= len(frozen) <= 6, logged
