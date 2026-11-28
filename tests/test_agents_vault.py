"""Tests for remote URL validation and display sanitizing in app/agents_vault.py."""
from __future__ import annotations

import pytest

import agents_vault as av


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("owner/repo", "https://github.com/owner/repo.git"),
        ("owner/repo.git", "https://github.com/owner/repo.git"),
        ("https://github.com/owner/repo.git", "https://github.com/owner/repo.git"),
        ("  https://gitlab.com/group/project  ", "https://gitlab.com/group/project"),
        ("git@github.com:owner/repo.git", "git@github.com:owner/repo.git"),
    ],
)
def test_remote_url_accepts(raw, expected):
    assert av._validate_and_normalize_remote_url(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "-uhoh",
        "--upload-pack=touch /tmp/x",
        "https://user:token@github.com/owner/repo.git",
        "https://ghp_secret@github.com/owner/repo.git",
        "http://github.com/owner/repo.git",
        "file:///etc/passwd",
        "ext::sh -c touch% /tmp/pwned",
        "ssh://git@github.com/owner/repo.git",
        "git://github.com/owner/repo.git",
        "javascript:alert(1)",
        "https://github.com/owner/../../etc",
        "git@github.com:owner/../x.git",
        "owner/re po",
        "../repo",
        "owner/.hidden",
        "a\nb/c",
    ],
)
def test_remote_url_rejects(raw):
    with pytest.raises(ValueError):
        av._validate_and_normalize_remote_url(raw)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("https://user:pass@github.com/o/r.git", "https://github.com/o/r.git"),
        ("https://x-access-token:ghp_abc@github.com/o/r", "https://github.com/o/r"),
        ("HTTP://tok@example.com/r", "HTTP://example.com/r"),
        ("https://github.com/o/r.git", "https://github.com/o/r.git"),
        ("git@github.com:o/r.git", "git@github.com:o/r.git"),
        (None, ""),
    ],
)
def test_sanitize_remote_url_display(raw, expected):
    assert av._sanitize_remote_url_display(raw) == expected
