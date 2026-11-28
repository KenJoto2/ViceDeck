"""Crash-proof pipeline pre-build bookkeeping (app/shader_prebuild.py)."""
from __future__ import annotations

import shader_prebuild as sp


def test_progress_parsing():
    assert sp.parse_progress("translating pipelines 1200/4800") == (1200, 4800)
    assert sp.parse_progress("[pso] compiled 37%") == (37, 100)
    assert sp.parse_progress("loading textures 3/9") is None  # not about shaders
    assert sp.parse_progress("pipeline 9/3") is None


def test_suspect_is_last_pipeline_before_crash():
    lines = ["pipeline 0123456789abcdef ok", "compiling pipeline FEDCBA9876543210", "", "exception in amdxc64.dll"]
    assert sp.suspect_pipeline(lines) == "fedcba9876543210"
    assert "amdxc64" in sp.crash_hint(lines)
    assert sp.suspect_pipeline(["no ids here", "texture 0123456789abcdef"]) == ""


def test_skip_file_roundtrip_and_env(tmp_path):
    f = tmp_path / "c" / "skip-pipelines.txt"
    sp.save_skip(f, ["39f0e9aeb156a61c", "0123456789ABCDEF".lower(), "39f0e9aeb156a61c"], note="x")
    assert sp.load_skip(f) == ["39f0e9aeb156a61c", "0123456789abcdef"]
    klbf = tmp_path / "prebuild-crashed.txt"
    klbf.write_text("39f0e9aeb156a61c\naaaaaaaaaaaaaaaa, junk\n", encoding="utf-8")
    assert sp.merge_crash_files([f, klbf, tmp_path / "missing.txt"]) == ["39f0e9aeb156a61c", "0123456789abcdef", "aaaaaaaaaaaaaaaa"]
    assert sp.skip_env_value(["aaaaaaaaaaaaaaaa"], existing="bbbbbbbbbbbbbbbb, not-an-id") == "bbbbbbbbbbbbbbbb,aaaaaaaaaaaaaaaa"


def test_retry_policy_learns_and_stops():
    st = sp.new_state("rt")
    sp.record_attempt(st, 3221225477, ["pipelines 100/1000", "compiling pipeline 1111111111111111"])
    assert st["skipped"] == ["1111111111111111"] and sp.should_retry(st)[0]
    sp.record_attempt(st, 3221225477, ["pipelines 400/1000", "compiling pipeline 2222222222222222"])
    assert sp.should_retry(st)[0]
    # same point, nothing new learned -> stop with a reason
    sp.record_attempt(st, 1, ["pipelines 400/1000", "oops"])
    again, why = sp.should_retry(st)
    assert not again and "same point" in why
    done = sp.new_state("rt")
    sp.record_attempt(done, 0, ["pipelines 1000/1000"])
    assert done["status"] == "done" and not sp.should_retry(done)[0]


def test_cancel_and_max_attempts():
    st = sp.new_state("rt")
    sp.record_attempt(st, 1, ["compiling pipeline 1111111111111111"], cancelled=True)
    assert st["status"] == "cancelled" and st["skipped"] == [] and not sp.should_retry(st)[0]
    st = sp.new_state("rt")
    for i in range(3):
        sp.record_attempt(st, 1, [f"pipeline {i}00/900", f"compiling pipeline {str(i) * 16}"])
    assert not sp.should_retry(st, max_attempts=3)[0]
