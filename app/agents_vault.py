"""Custom AI agent registry (secret-separated) and local Git repo vault for ViceDeck.

Pure Python 3.10+ standard-library module with zero imports from ``server.py``.
Handles:
1. Secret-separated custom & friend agent CRUD, card export/import, ping, and execution
   (storing API keys exclusively in ``.vicedeck.local.json`` under ``agent_keys``).
2. Local repository vault under ``./workspace/repos/`` with validated Git operations
   (init, clone/pull, commit, push, remote management, and ZIP export) using
   ephemeral HTTP auth headers so tokens never touch ``.git/config``.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request
import zipfile

VALID_OWNER_TYPES: tuple[str, ...] = ("mine", "friend")
VALID_ROLES: tuple[str, ...] = ("tuner", "builder", "debugger", "coder", "reviewer", "custom")
VALID_TRANSPORTS: tuple[str, ...] = ("openai_compat", "vicedeck_peer", "heuristic")

SAFE_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
SAFE_GIT_REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,95}$")
SAFE_REMOTE_URL_RE = re.compile(
    r"^(?:"
    r"https://[A-Za-z0-9.-]+(?::\d{1,5})?/[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]+"
    r"|git@github\.com:[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:\.git)?"
    r"|[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+"
    r")$"
)

_BEARER_RE = re.compile(r"(?i)\b(Bearer\s+)[A-Za-z0-9._\-~+/=]+")
_BASIC_AUTH_RE = re.compile(r"(?i)(AUTHORIZATION:\s*basic\s+)[A-Za-z0-9+/=]+")
_GH_TOKEN_RE = re.compile(r"\b(?:ghp|gho|ghu|ghs|github_pat)_[A-Za-z0-9_]{8,}\b")
_URL_USERINFO_RE = re.compile(r"(?i)(https?://)([^/@\s]+)@")

_ZIP_EXCLUDED_DIRS: frozenset[str] = frozenset({".git", "node_modules", "__pycache__"})
_SECRETS_LOCK = threading.RLock()

_ROLE_SYSTEM_GUIDANCE: dict[str, str] = {
    "tuner": (
        "You are a Miami Simulator performance and configuration tuner. "
        "Diagnose frame-rate, frame-time, VRAM, shader cache, and CPU affinity bottlenecks."
    ),
    "builder": (
        "You are a workspace and release builder for Miami Simulator tooling. "
        "Recommend deterministic build steps, dependency checks, and clean packaging."
    ),
    "debugger": (
        "You are a crash and log debugger for Miami Simulator and local tools. "
        "Identify root causes from exit codes, tracebacks, and environment symptoms."
    ),
    "coder": (
        "You are a software engineer working on ViceDeck and Miami Simulator scripts. "
        "Provide concise, safe, stdlib-first implementation guidance."
    ),
    "reviewer": (
        "You are a strict code and security reviewer. "
        "Check diffs and configs for secret leaks, path traversal, shell injection, and missing tests."
    ),
    "custom": "You are a specialized ViceDeck assistant.",
}


def _no_win_flag() -> int:
    """Return CREATE_NO_WINDOW on Windows so subprocesses stay hidden."""
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


def _utc_iso_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _atomic_write_json(target: Path, payload: Any) -> None:
    """Serialize *payload* to JSON and write atomically via temp file + ``os.replace``."""
    target.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target.name}.",
        suffix=".tmp",
        dir=str(target.parent),
    )
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(raw)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _mesh_sig_headers(secret: str, raw_body: bytes) -> dict[str, str]:
    """Signed P2P headers (HMAC-SHA256 over ``ts + "." + body``); the secret itself is never sent."""
    if not secret:
        return {}
    ts_str = str(int(time.time()))
    mac = hmac.new(secret.encode("utf-8"), ts_str.encode("ascii") + b"." + (raw_body or b""), hashlib.sha256)
    return {"X-ViceDeck-Ts": ts_str, "X-ViceDeck-Sig": mac.hexdigest()}


def _load_secrets_dict(secrets_path: Path) -> dict[str, Any]:
    """Read ``.vicedeck.local.json`` safely, returning an empty dict if missing/invalid."""
    if not secrets_path.is_file():
        return {}
    try:
        data = json.loads(secrets_path.read_text(encoding="utf-8-sig"))
        return dict(data) if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_secrets_dict(secrets_path: Path, data: dict[str, Any]) -> None:
    """Atomically write secrets dictionary while preserving any pre-existing top-level keys."""
    with _SECRETS_LOCK:
        existing = _load_secrets_dict(secrets_path)
        merged = dict(existing)
        if isinstance(data, dict):
            for k, v in data.items():
                if k == "agent_keys" and isinstance(v, dict):
                    merged["agent_keys"] = {
                        str(ak): str(av)
                        for ak, av in v.items()
                        if str(ak).strip() and isinstance(av, str) and av
                    }
                else:
                    merged[k] = v
        _atomic_write_json(secrets_path, merged)


def _load_agent_secrets(secrets_path: Path) -> dict[str, str]:
    """Return mapping of ``{agent_id: api_key}`` from ``secrets_path``."""
    with _SECRETS_LOCK:
        data = _load_secrets_dict(secrets_path)
    raw_keys = data.get("agent_keys")
    if not isinstance(raw_keys, dict):
        return {}
    out: dict[str, str] = {}
    for k, v in raw_keys.items():
        agent_id = str(k or "").strip()
        if agent_id and isinstance(v, str) and v.strip():
            out[agent_id] = v.strip()
    return out


def _save_agent_secret(secrets_path: Path, agent_id: str, api_key: str) -> None:
    """Persist a single agent's API key under ``agent_keys`` while preserving all other keys."""
    clean_id = str(agent_id or "").strip()
    if not clean_id:
        raise ValueError("Agent ID is required to save secret")
    clean_key = str(api_key or "").strip()
    with _SECRETS_LOCK:
        data = _load_secrets_dict(secrets_path)
        agent_keys = data.get("agent_keys")
        if not isinstance(agent_keys, dict):
            agent_keys = {}
        else:
            agent_keys = dict(agent_keys)
        if clean_key:
            agent_keys[clean_id] = clean_key
        else:
            agent_keys.pop(clean_id, None)
        data["agent_keys"] = agent_keys
        _atomic_write_json(secrets_path, data)


def _delete_agent_secret(secrets_path: Path, agent_id: str) -> None:
    """Remove a single agent's API key from ``agent_keys`` while preserving all other keys."""
    clean_id = str(agent_id or "").strip()
    if not clean_id:
        return
    with _SECRETS_LOCK:
        if not secrets_path.is_file():
            return
        data = _load_secrets_dict(secrets_path)
        agent_keys = data.get("agent_keys")
        if not isinstance(agent_keys, dict) or clean_id not in agent_keys:
            return
        updated_keys = dict(agent_keys)
        updated_keys.pop(clean_id, None)
        data["agent_keys"] = updated_keys
        _atomic_write_json(secrets_path, data)


def _validate_http_endpoint(raw_endpoint: Any) -> str:
    """Validate an agent HTTP/HTTPS endpoint URL; allow empty string."""
    ep = str(raw_endpoint or "").strip()
    if not ep:
        return ""
    if any(ch.isspace() or ord(ch) < 32 for ch in ep):
        raise ValueError("Endpoint URL must not contain whitespace or control characters")
    parsed = urllib.parse.urlsplit(ep)
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        raise ValueError(f"Unsupported endpoint scheme '{parsed.scheme or 'none'}'; only http:// and https:// are allowed")
    if not parsed.netloc or not parsed.hostname:
        raise ValueError("Endpoint URL must include a valid host")
    return ep


def _normalize_allowed_tools(raw_tools: Any) -> list[str]:
    if raw_tools is None:
        return []
    if isinstance(raw_tools, str):
        items = [part.strip() for part in raw_tools.split(",")]
    elif isinstance(raw_tools, (list, tuple, set)):
        items = [str(part).strip() for part in raw_tools]
    else:
        return []
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _sanitize_agent_record(raw: dict[str, Any], secret_map: dict[str, str]) -> dict[str, Any]:
    """Return a clean agent dict with zero secret key fields and an accurate ``has_key`` flag."""
    agent_id = str(raw.get("id") or "").strip()
    name = str(raw.get("name") or "").strip()
    owner_type = str(raw.get("owner_type") or "mine").strip().lower()
    if owner_type not in VALID_OWNER_TYPES:
        owner_type = "mine"
    role = str(raw.get("role") or "custom").strip().lower()
    if role not in VALID_ROLES:
        role = "custom"
    endpoint = str(raw.get("endpoint") or "").strip()
    transport = str(raw.get("transport") or "").strip().lower()
    if transport not in VALID_TRANSPORTS:
        transport = "openai_compat" if endpoint else "heuristic"
    return {
        "id": agent_id,
        "name": name,
        "owner_type": owner_type,
        "owner_handle": str(raw.get("owner_handle") or "").strip(),
        "role": role,
        "transport": transport,
        "endpoint": endpoint,
        "model": str(raw.get("model") or "").strip(),
        "system_prompt": str(raw.get("system_prompt") or ""),
        "allowed_tools": _normalize_allowed_tools(raw.get("allowed_tools")),
        "enabled": bool(raw.get("enabled", True)),
        "shareable": bool(raw.get("shareable", False)),
        "created_at": str(raw.get("created_at") or "").strip(),
        "has_key": bool(agent_id and secret_map.get(agent_id)),
    }


def _slugify_agent_id(name: str, existing_ids: set[str]) -> str:
    base = re.sub(r"[^A-Za-z0-9_-]+", "-", name.strip().lower()).strip("-_.")
    if not base or not base[0].isalnum():
        base = f"agent-{base}" if base else "agent"
    base = base[:54].rstrip("-_.")
    if not base or not SAFE_SLUG_RE.match(base) or ".." in base:
        base = "agent"
    if base not in existing_ids:
        return base
    idx = 2
    while True:
        suffix = f"-{idx}"
        cand = f"{base[: 64 - len(suffix)]}{suffix}"
        if cand not in existing_ids:
            return cand
        idx += 1


def list_agents(config_agents: list[dict[str, Any]], secrets_path: Path) -> list[dict[str, Any]]:
    """Return sanitized list of agents with ``has_key`` populated from ``secrets_path``."""
    secret_map = _load_agent_secrets(secrets_path)
    items = config_agents if isinstance(config_agents, list) else []
    return [_sanitize_agent_record(item, secret_map) for item in items if isinstance(item, dict)]


def upsert_agent(
    config_agents: list[dict[str, Any]],
    payload: dict[str, Any],
    secrets_path: Path,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Validate, create or update an agent record, storing any API key only in ``secrets_path``."""
    if not isinstance(payload, dict):
        raise ValueError("Agent payload must be a JSON object")

    name = str(payload.get("name") or "").strip()
    if not name:
        raise ValueError("Agent name is required")

    raw_owner = payload.get("owner_type")
    owner_type = str(raw_owner).strip().lower() if raw_owner is not None and str(raw_owner).strip() else "mine"
    if owner_type not in VALID_OWNER_TYPES:
        raise ValueError(f"Invalid owner_type '{owner_type}'; expected one of {VALID_OWNER_TYPES}")

    raw_role = payload.get("role")
    role = str(raw_role).strip().lower() if raw_role is not None and str(raw_role).strip() else "custom"
    if role not in VALID_ROLES:
        raise ValueError(f"Invalid role '{role}'; expected one of {VALID_ROLES}")

    endpoint = _validate_http_endpoint(payload.get("endpoint"))

    raw_transport = payload.get("transport")
    if raw_transport is not None and str(raw_transport).strip():
        transport = str(raw_transport).strip().lower()
    else:
        transport = "openai_compat" if endpoint else "heuristic"
    if transport not in VALID_TRANSPORTS:
        raise ValueError(f"Invalid transport '{transport}'; expected one of {VALID_TRANSPORTS}")

    items = [dict(a) for a in (config_agents or []) if isinstance(a, dict)]
    existing_ids = {str(a.get("id") or "").strip() for a in items if str(a.get("id") or "").strip()}

    raw_id = str(payload.get("id") or "").strip()
    existing_idx: int | None = None
    if raw_id:
        if ".." in raw_id or raw_id.startswith("-") or not SAFE_SLUG_RE.match(raw_id):
            raise ValueError("Invalid agent id format")
        agent_id = raw_id
        for idx, item in enumerate(items):
            if str(item.get("id") or "").strip() == agent_id:
                existing_idx = idx
                break
    else:
        agent_id = _slugify_agent_id(name, existing_ids)

    existing_record = items[existing_idx] if existing_idx is not None else {}
    created_at = str(
        payload.get("created_at")
        or existing_record.get("created_at")
        or _utc_iso_now()
    ).strip()

    record: dict[str, Any] = {
        "id": agent_id,
        "name": name,
        "owner_type": owner_type,
        "owner_handle": str(payload.get("owner_handle") or "").strip(),
        "role": role,
        "transport": transport,
        "endpoint": endpoint,
        "model": str(payload.get("model") or "").strip(),
        "system_prompt": str(payload.get("system_prompt") or ""),
        "allowed_tools": _normalize_allowed_tools(payload.get("allowed_tools")),
        "enabled": bool(payload.get("enabled", existing_record.get("enabled", True))),
        "shareable": bool(payload.get("shareable", existing_record.get("shareable", False))),
        "created_at": created_at,
    }

    if existing_idx is not None:
        items[existing_idx] = record
    else:
        items.append(record)

    clear_key = bool(payload.get("clear_key", False))
    raw_api_key = str(payload.get("api_key") or "").strip()
    if clear_key:
        _delete_agent_secret(secrets_path, agent_id)
    elif raw_api_key:
        _save_agent_secret(secrets_path, agent_id, raw_api_key)

    secret_map = _load_agent_secrets(secrets_path)
    sanitized_list = [_sanitize_agent_record(item, secret_map) for item in items]
    saved_sanitized = _sanitize_agent_record(record, secret_map)
    return sanitized_list, saved_sanitized


def delete_agent(
    config_agents: list[dict[str, Any]],
    agent_id: str,
    secrets_path: Path,
) -> tuple[list[dict[str, Any]], bool]:
    """Remove *agent_id* from the agent list and delete its secret key from ``secrets_path``."""
    target_id = str(agent_id or "").strip()
    if not target_id:
        return list_agents(config_agents, secrets_path), False

    remaining: list[dict[str, Any]] = []
    removed = False
    for item in config_agents or []:
        if not isinstance(item, dict):
            continue
        if str(item.get("id") or "").strip() == target_id:
            removed = True
            continue
        remaining.append(item)

    if removed:
        _delete_agent_secret(secrets_path, target_id)

    secret_map = _load_agent_secrets(secrets_path)
    return [_sanitize_agent_record(item, secret_map) for item in remaining], removed


def export_agent_card(agent: dict[str, Any]) -> dict[str, Any]:
    """Return a portable, secret-free agent card suitable for sharing with friends."""
    if not isinstance(agent, dict):
        raise ValueError("Agent record must be a dict")
    clean = _sanitize_agent_record(agent, {})
    return {
        "vicedeck_agent_card": 1,
        "name": clean["name"],
        "owner_handle": clean["owner_handle"],
        "role": clean["role"],
        "transport": clean["transport"],
        "endpoint": clean["endpoint"],
        "model": clean["model"],
        "system_prompt": clean["system_prompt"],
        "allowed_tools": clean["allowed_tools"],
    }


def import_agent_card(
    config_agents: list[dict[str, Any]],
    card: dict[str, Any],
    secrets_path: Path,
    force_friend: bool = True,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Validate and import a shared agent card without ever accepting embedded secrets."""
    if not isinstance(card, dict):
        raise ValueError("Agent card must be a JSON object")

    if "vicedeck_agent_card" in card and card["vicedeck_agent_card"] is not None:
        try:
            version = int(card["vicedeck_agent_card"])
        except (TypeError, ValueError) as exc:
            raise ValueError("Invalid vicedeck_agent_card version") from exc
        if version != 1:
            raise ValueError(f"Unsupported vicedeck_agent_card version: {version}")

    name = str(card.get("name") or "").strip()
    if not name:
        raise ValueError("Agent card must include a non-empty 'name'")

    owner_type = "friend" if force_friend else str(card.get("owner_type") or "friend").strip().lower()
    if owner_type not in VALID_OWNER_TYPES:
        owner_type = "friend"

    clean_payload: dict[str, Any] = {
        "name": name,
        "owner_type": owner_type,
        "owner_handle": str(card.get("owner_handle") or "").strip(),
        "role": card.get("role"),
        "transport": card.get("transport"),
        "endpoint": card.get("endpoint") or "",
        "model": str(card.get("model") or "").strip(),
        "system_prompt": str(card.get("system_prompt") or ""),
        "allowed_tools": _normalize_allowed_tools(card.get("allowed_tools")),
        "enabled": True,
        "shareable": False,
    }
    return upsert_agent(config_agents, clean_payload, secrets_path)


def _redact_secret_text(text: str, secret: str = "") -> str:
    cleaned = str(text or "")
    if secret:
        cleaned = cleaned.replace(secret, "***")
        b64 = base64.b64encode(f"x-access-token:{secret}".encode("utf-8")).decode("ascii")
        cleaned = cleaned.replace(b64, "***")
    cleaned = _BEARER_RE.sub(r"\1***", cleaned)
    cleaned = _BASIC_AUTH_RE.sub(r"\1***", cleaned)
    cleaned = _GH_TOKEN_RE.sub("***", cleaned)
    cleaned = _URL_USERINFO_RE.sub(r"\1", cleaned)
    return cleaned


def ping_agent(agent: dict[str, Any], secrets_path: Path, timeout: float = 4.0) -> dict[str, Any]:
    """Check connectivity and readiness for an agent without crashing on network errors."""
    transport = str(agent.get("transport") or "heuristic").strip().lower()
    if transport == "heuristic":
        return {
            "ok": True,
            "status": 200,
            "latency_ms": 0,
            "detail": "Built-in offline heuristic ready",
        }

    try:
        endpoint = _validate_http_endpoint(agent.get("endpoint"))
    except ValueError as exc:
        return {"ok": False, "status": 0, "latency_ms": 0, "detail": str(exc)}

    if not endpoint:
        return {"ok": False, "status": 0, "latency_ms": 0, "detail": "Agent endpoint is not configured"}

    agent_id = str(agent.get("id") or "").strip()
    secret_key = _load_agent_secrets(secrets_path).get(agent_id, "")
    headers: dict[str, str] = {"User-Agent": "ViceDeck-Agent/1.0"}

    if transport == "vicedeck_peer":
        url = f"{endpoint.rstrip('/')}/api/chat/ping"
        headers.update(_mesh_sig_headers(secret_key, b""))
    elif transport == "openai_compat":
        url = f"{endpoint.rstrip('/')}/models"
        if secret_key:
            headers["Authorization"] = f"Bearer {secret_key}"
    else:
        return {"ok": False, "status": 0, "latency_ms": 0, "detail": f"Unknown transport '{transport}'"}

    t0 = time.monotonic()
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=max(0.5, float(timeout))) as resp:
            latency_ms = round((time.monotonic() - t0) * 1000)
            status = int(getattr(resp, "status", 200) or 200)
            return {
                "ok": 200 <= status < 300,
                "status": status,
                "latency_ms": latency_ms,
                "detail": f"Connected ({status})",
            }
    except urllib.error.HTTPError as exc:
        latency_ms = round((time.monotonic() - t0) * 1000)
        return {
            "ok": False,
            "status": int(exc.code),
            "latency_ms": latency_ms,
            "detail": _redact_secret_text(f"HTTP {exc.code}: {exc.reason}", secret_key),
        }
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        latency_ms = round((time.monotonic() - t0) * 1000)
        reason = getattr(exc, "reason", exc)
        return {
            "ok": False,
            "status": 0,
            "latency_ms": latency_ms,
            "detail": _redact_secret_text(f"Connection failed: {reason}", secret_key),
        }


def _heuristic_agent_reply(
    role: str,
    agent_name: str,
    system_prompt: str,
    prompt: str,
    context_text: str,
    fallback_note: str = "",
) -> str:
    """Produce a deterministic offline analysis tailored to the agent's role and context."""
    combined = f"{prompt}\n{context_text}".strip()
    lower = combined.lower()
    lines = [ln.strip() for ln in combined.splitlines() if ln.strip()]

    findings: list[str] = []
    if role == "tuner":
        if any(k in lower for k in ("fps", "frame", "stutter", "lag", "latency")):
            findings.append("Frame-time check: inspect P-core CPU affinity, cap background overlays, and verify High/Ultimate power plan.")
        if any(k in lower for k in ("vram", "gpu", "shader", "dx", "vulkan")):
            findings.append("GPU/Shader check: ensure shader cache is stamped to the current driver and lower texture/shadow tiers if VRAM > 85%.")
        if not findings:
            findings.append("Tuning baseline: benchmark frame-time percentiles before changing Miami Simulator graphics presets one setting at a time.")
    elif role == "builder":
        if any(k in lower for k in ("git", "repo", "commit", "push", "branch")):
            findings.append("Repository check: verify clean working tree, run compile/test checks, and confirm remote URL has no embedded credentials.")
        if any(k in lower for k in ("zip", "build", "package", "release")):
            findings.append("Packaging check: exclude `.git`, `node_modules`, `__pycache__`, and `.update_*` artifacts from release archives.")
        if not findings:
            findings.append("Build plan: validate inputs, run syntax/unit verification, and stage artifacts atomically.")
    elif role == "debugger":
        error_lines = [
            ln for ln in lines
            if any(tok in ln.lower() for tok in ("error", "exception", "traceback", "failed", "crash", "exit", "0x"))
        ][:4]
        if error_lines:
            findings.append("Detected error signals:\n  - " + "\n  - ".join(error_lines))
        else:
            findings.append("No explicit stack trace or exit code found in context; capture stdout/stderr and preflight diagnostics next.")
        findings.append("Isolation step: disable non-essential mod overlays and re-test in an isolated profile.")
    elif role == "coder":
        findings.append("Implementation checklist: prefer Python stdlib modules, validate path/URL inputs early, and keep atomic file writes.")
        if any(k in lower for k in ("api", "endpoint", "route", "json")):
            findings.append("API contract: enforce explicit status codes, strip secret fields from responses, and bound request timeouts.")
    elif role == "reviewer":
        risks: list[str] = []
        if any(k in lower for k in ("api_key", "token", "password", "secret")):
            risks.append("Verify secrets remain isolated in `.vicedeck.local.json` and never leak into config, cards, or logs.")
        if any(k in lower for k in ("subprocess", "git", "path", "url")):
            risks.append("Verify subprocess arguments use list form (no shell=True), hidden Windows flags, and strict path/ref validation.")
        if not risks:
            risks.append("Review checklist: verify edge-case validation, error redaction, and regression coverage.")
        findings.extend(risks)
    else:
        findings.append(f"Processed {len(lines)} non-empty input line(s) for '{prompt.strip()[:120] or 'task'}'.")

    header = f"[{agent_name or 'Agent'} | role={role} | offline heuristic]"
    parts = [header]
    if fallback_note:
        parts.append(f"Note: {fallback_note}")
    if system_prompt.strip():
        parts.append(f"Directive: {system_prompt.strip()[:220]}")
    parts.extend(f"- {item}" for item in findings)
    if context_text.strip():
        preview = context_text.strip().splitlines()[0][:160]
        parts.append(f"- Context preview: {preview}")
    return "\n".join(parts)


def run_custom_agent(
    agent: dict[str, Any],
    prompt: str,
    context_text: str,
    secrets_path: Path,
    timeout: float = 25.0,
) -> dict[str, Any]:
    """Execute a custom or friend agent via OpenAI-compatible API, ViceDeck peer, or offline heuristic."""
    agent_id = str(agent.get("id") or "").strip()
    agent_name = str(agent.get("name") or agent_id or "Custom Agent").strip()
    owner_type = str(agent.get("owner_type") or "mine").strip().lower()
    if owner_type not in VALID_OWNER_TYPES:
        owner_type = "mine"
    role = str(agent.get("role") or "custom").strip().lower()
    if role not in VALID_ROLES:
        role = "custom"
    transport = str(agent.get("transport") or "heuristic").strip().lower()
    if transport not in VALID_TRANSPORTS:
        transport = "heuristic"

    model = str(agent.get("model") or "").strip()
    custom_sys = str(agent.get("system_prompt") or "").strip()
    role_guide = _ROLE_SYSTEM_GUIDANCE.get(role, _ROLE_SYSTEM_GUIDANCE["custom"])
    sys_msg = f"{role_guide}\n\n{custom_sys}".strip() if custom_sys else role_guide

    clean_prompt = str(prompt or "").strip()
    clean_context = str(context_text or "").strip()
    user_msg = clean_prompt if not clean_context else f"{clean_prompt}\n\nContext:\n{clean_context}"

    t0 = time.monotonic()

    if transport == "heuristic":
        reply = _heuristic_agent_reply(role, agent_name, custom_sys, clean_prompt, clean_context)
        return {
            "ok": True,
            "agent_id": agent_id,
            "agent_name": agent_name,
            "owner_type": owner_type,
            "role": role,
            "reply": reply,
            "mode": "heuristic",
            "latency_ms": round((time.monotonic() - t0) * 1000),
        }

    try:
        endpoint = _validate_http_endpoint(agent.get("endpoint"))
    except ValueError as exc:
        reply = _heuristic_agent_reply(
            role,
            agent_name,
            custom_sys,
            clean_prompt,
            clean_context,
            fallback_note=f"Invalid endpoint ({exc}); used offline heuristic.",
        )
        return {
            "ok": True,
            "agent_id": agent_id,
            "agent_name": agent_name,
            "owner_type": owner_type,
            "role": role,
            "reply": reply,
            "mode": "heuristic-fallback",
            "latency_ms": round((time.monotonic() - t0) * 1000),
        }

    if not endpoint:
        reply = _heuristic_agent_reply(
            role,
            agent_name,
            custom_sys,
            clean_prompt,
            clean_context,
            fallback_note="Endpoint not configured; used offline heuristic.",
        )
        return {
            "ok": True,
            "agent_id": agent_id,
            "agent_name": agent_name,
            "owner_type": owner_type,
            "role": role,
            "reply": reply,
            "mode": "heuristic-fallback",
            "latency_ms": round((time.monotonic() - t0) * 1000),
        }

    secret_key = _load_agent_secrets(secrets_path).get(agent_id, "")
    base_url = endpoint.rstrip("/")

    if transport == "openai_compat":
        req_body = {
            "model": model or "default",
            "messages": [
                {"role": "system", "content": sys_msg},
                {"role": "user", "content": user_msg},
            ],
            "temperature": 0.25,
        }
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "ViceDeck-Agent/1.0",
        }
        if secret_key:
            headers["Authorization"] = f"Bearer {secret_key}"

        req = urllib.request.Request(
            f"{base_url}/chat/completions",
            data=json.dumps(req_body).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=max(1.0, float(timeout))) as resp:
                raw_resp = resp.read().decode("utf-8", errors="replace")
            parsed = json.loads(raw_resp)
            reply_text = ""
            if isinstance(parsed, dict):
                choices = parsed.get("choices")
                if isinstance(choices, list) and choices:
                    first = choices[0] if isinstance(choices[0], dict) else {}
                    msg = first.get("message")
                    if isinstance(msg, dict) and msg.get("content"):
                        reply_text = str(msg["content"]).strip()
                    elif first.get("text"):
                        reply_text = str(first["text"]).strip()
                elif isinstance(parsed.get("message"), dict):
                    reply_text = str(parsed["message"].get("content") or "").strip()
            if reply_text:
                return {
                    "ok": True,
                    "agent_id": agent_id,
                    "agent_name": agent_name,
                    "owner_type": owner_type,
                    "role": role,
                    "reply": reply_text,
                    "mode": "openai_compat",
                    "latency_ms": round((time.monotonic() - t0) * 1000),
                }
            raise ValueError("Empty completion response from endpoint")
        except Exception as exc:
            err_msg = _redact_secret_text(str(exc), secret_key)
            reply = _heuristic_agent_reply(
                role,
                agent_name,
                custom_sys,
                clean_prompt,
                clean_context,
                fallback_note=f"Remote endpoint error ({err_msg}); returned offline heuristic analysis.",
            )
            return {
                "ok": True,
                "agent_id": agent_id,
                "agent_name": agent_name,
                "owner_type": owner_type,
                "role": role,
                "reply": reply,
                "mode": "heuristic-fallback",
                "latency_ms": round((time.monotonic() - t0) * 1000),
            }

    # transport == "vicedeck_peer"
    try:
        ping_req = urllib.request.Request(
            f"{base_url}/api/chat/ping",
            headers={"User-Agent": "ViceDeck-P2P-Agent", **_mesh_sig_headers(secret_key, b"")},
            method="GET",
        )
        with urllib.request.urlopen(ping_req, timeout=min(4.0, max(1.0, float(timeout)))) as ping_resp:
            if not (200 <= int(getattr(ping_resp, "status", 200) or 200) < 300):
                raise ValueError("Peer ping returned non-2xx status")

        relay_payload = {
            "sender": f"ViceDeck Agent Relay ({agent_name})",
            "text": f"[{role}] {clean_prompt}" + (f"\n\n{clean_context[:1200]}" if clean_context else ""),
            "agent_id": agent_id,
            "agent_role": role,
            "ts": _utc_iso_now(),
        }
        relay_data = json.dumps(relay_payload).encode("utf-8")
        peer_headers = {
            "Content-Type": "application/json",
            "User-Agent": "ViceDeck-P2P-Agent",
            **_mesh_sig_headers(secret_key, relay_data),
        }
        relay_req = urllib.request.Request(
            f"{base_url}/api/chat/p2p-receive",
            data=relay_data,
            headers=peer_headers,
            method="POST",
        )
        with urllib.request.urlopen(relay_req, timeout=max(1.0, float(timeout))) as relay_resp:
            body_txt = relay_resp.read().decode("utf-8", errors="replace")
            peer_reply = ""
            try:
                body_json = json.loads(body_txt)
                if isinstance(body_json, dict) and body_json.get("reply"):
                    peer_reply = str(body_json["reply"]).strip()
            except Exception:
                pass
        summary_reply = peer_reply or (
            f"Relayed task to ViceDeck peer '{agent_name}' at {base_url}. "
            "Peer acknowledged receipt over P2P chat channel."
        )
        return {
            "ok": True,
            "agent_id": agent_id,
            "agent_name": agent_name,
            "owner_type": owner_type,
            "role": role,
            "reply": summary_reply,
            "mode": "vicedeck_peer",
            "latency_ms": round((time.monotonic() - t0) * 1000),
        }
    except Exception as exc:
        err_msg = _redact_secret_text(str(exc), secret_key)
        reply = _heuristic_agent_reply(
            role,
            agent_name,
            custom_sys,
            clean_prompt,
            clean_context,
            fallback_note=f"Peer relay unavailable ({err_msg}); returned offline heuristic analysis.",
        )
        return {
            "ok": True,
            "agent_id": agent_id,
            "agent_name": agent_name,
            "owner_type": owner_type,
            "role": role,
            "reply": reply,
            "mode": "heuristic-fallback",
            "latency_ms": round((time.monotonic() - t0) * 1000),
        }


# ---------------------------------------------------------------------------
# Local Repo Vault & Git Operations (./workspace/repos/)
# ---------------------------------------------------------------------------

def _validate_slug(slug: str, label: str = "slug") -> str:
    clean = str(slug or "").strip()
    if not clean or clean.startswith("-") or ".." in clean or not SAFE_SLUG_RE.match(clean):
        raise ValueError(f"Invalid {label}: '{clean}'")
    return clean


def _validate_git_ref(ref: str, label: str = "branch") -> str:
    clean = str(ref or "").strip()
    if (
        not clean
        or clean.startswith("-")
        or ".." in clean
        or "@{" in clean
        or "//" in clean
        or clean.endswith("/")
        or clean.endswith(".lock")
        or not SAFE_GIT_REF_RE.match(clean)
    ):
        raise ValueError(f"Invalid git {label}: '{clean}'")
    return clean


def _sanitize_remote_url_display(url: str) -> str:
    """Strip any embedded userinfo from a URL before returning it to callers/UI."""
    return _URL_USERINFO_RE.sub(r"\1", str(url or "").strip())


def _validate_and_normalize_remote_url(raw_url: str) -> str:
    """Validate remote URL or ``owner/repo`` slug, rejecting embedded credentials and unsafe protocols."""
    raw = str(raw_url or "").strip()
    if not raw:
        raise ValueError("Remote URL is required")
    if raw.startswith("-") or any(ch.isspace() or ord(ch) < 32 for ch in raw):
        raise ValueError("Invalid characters in remote URL")
    lower = raw.lower()
    if lower.startswith(("file://", "ext::", "http://", "ftp://", "javascript:", "ssh://", "git://")):
        raise ValueError("Unsafe or unsupported remote protocol; use https://, git@github.com:..., or owner/repo")
    if not SAFE_REMOTE_URL_RE.match(raw):
        raise ValueError("Remote URL must be a clean https:// URL, git@github.com:owner/repo.git, or owner/repo")

    if raw.startswith("https://"):
        parsed = urllib.parse.urlsplit(raw)
        if (
            parsed.scheme.lower() != "https"
            or not parsed.netloc
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or "@" in parsed.netloc
            or ".." in parsed.path
        ):
            raise ValueError("HTTPS remote URL must not embed credentials or invalid path segments")
        return raw

    if raw.startswith("git@github.com:"):
        if ".." in raw:
            raise ValueError("Invalid path traversal in git@github.com remote")
        return raw

    # owner/repo slug
    owner, repo = raw.split("/", 1)
    if not owner or not repo or owner.startswith(("-", ".")) or repo.startswith(("-", ".")) or ".." in raw:
        raise ValueError("Invalid GitHub owner/repo slug")
    repo_clean = repo[:-4] if repo.endswith(".git") else repo
    return f"https://github.com/{owner}/{repo_clean}.git"


def _is_github_https_url(url: str) -> bool:
    if not url.lower().startswith("https://"):
        return False
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    return host == "github.com" or host.endswith(".github.com")


def _run_git(
    args: list[str],
    *,
    repo_dir: Path | None = None,
    cwd: Path | None = None,
    github_token: str = "",
    remote_url_for_auth: str = "",
    timeout: float = 60.0,
) -> tuple[int, str, str]:
    """Execute git with hidden Windows console, no interactive prompts, and optional ephemeral token."""
    cmd: list[str] = ["git"]
    clean_token = str(github_token or "").strip()
    if clean_token and remote_url_for_auth and _is_github_https_url(remote_url_for_auth):
        b64 = base64.b64encode(f"x-access-token:{clean_token}".encode("utf-8")).decode("ascii")
        cmd.extend(["-c", f"http.extraheader=AUTHORIZATION: basic {b64}"])
    if repo_dir is not None:
        cmd.extend(["-C", str(repo_dir)])
    cmd.extend(args)

    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"

    proc = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd is not None else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=env,
        creationflags=_no_win_flag(),
    )
    stdout = _redact_secret_text(proc.stdout or "", clean_token)
    stderr = _redact_secret_text(proc.stderr or "", clean_token)
    return proc.returncode, stdout.strip(), stderr.strip()


def _detect_current_branch(repo_dir: Path) -> str:
    rc, out, _ = _run_git(["rev-parse", "--abbrev-ref", "HEAD"], repo_dir=repo_dir, timeout=10.0)
    if rc == 0 and out and out != "HEAD":
        return out
    return ""


def _read_repo_summary(repo_dir: Path, slug: str) -> dict[str, Any]:
    branch = _detect_current_branch(repo_dir)
    rc_st, st_out, _ = _run_git(["status", "--porcelain"], repo_dir=repo_dir, timeout=10.0)
    dirty_count = len([ln for ln in st_out.splitlines() if ln.strip()]) if rc_st == 0 and st_out else 0

    rc_log, log_out, _ = _run_git(["log", "-1", "--format=%h %s (%cr)"], repo_dir=repo_dir, timeout=10.0)
    last_commit = log_out if rc_log == 0 else ""

    rc_rem, rem_out, _ = _run_git(["remote", "-v"], repo_dir=repo_dir, timeout=10.0)
    remotes: list[dict[str, str]] = []
    seen_remotes: set[str] = set()
    origin_url = ""
    if rc_rem == 0 and rem_out:
        for line in rem_out.splitlines():
            parts = line.split()
            if len(parts) >= 2:
                rname, rurl = parts[0].strip(), _sanitize_remote_url_display(parts[1].strip())
                if rname and rname not in seen_remotes:
                    seen_remotes.add(rname)
                    remotes.append({"name": rname, "url": rurl})
                    if rname == "origin":
                        origin_url = rurl

    total_bytes = 0
    try:
        for dirpath, dirnames, filenames in os.walk(repo_dir, followlinks=False):
            dirnames[:] = [d for d in dirnames if d != ".git"]
            for fn in filenames:
                fp = Path(dirpath) / fn
                if not fp.is_symlink():
                    try:
                        total_bytes += fp.stat().st_size
                    except OSError:
                        pass
    except OSError:
        pass

    return {
        "slug": slug,
        "repo_key": f"local:{slug}",
        "name": slug,
        "path": str(repo_dir),
        "branch": branch,
        "dirty_count": dirty_count,
        "last_commit": last_commit,
        "remotes": remotes,
        "origin_url": origin_url,
        "size_mb": round(total_bytes / (1024 * 1024), 2),
    }


def list_local_repos(repos_root: Path) -> list[dict[str, Any]]:
    """Scan ``repos_root`` for Git repositories and return sanitized metadata sorted newest/name."""
    root = Path(repos_root)
    if root.is_file():
        return []
    if not root.exists():
        root.mkdir(parents=True, exist_ok=True)
        return []

    found: list[tuple[float, str, dict[str, Any]]] = []
    for child in root.iterdir():
        if not child.is_dir() or child.is_symlink():
            continue
        if ".." in child.name or child.name.startswith("-") or not SAFE_SLUG_RE.match(child.name):
            continue
        if not (child / ".git").exists():
            continue
        try:
            mtime = child.stat().st_mtime
        except OSError:
            mtime = 0.0
        summary = _read_repo_summary(child, child.name)
        found.append((mtime, child.name.lower(), summary))

    found.sort(key=lambda item: (-item[0], item[1]))
    return [item[2] for item in found]


def resolve_repo_path(
    repo_key: str,
    root: Path,
    repos_root: Path,
    active_runtime_path: Path | None,
    active_runtime_name: str,
    active_runtime_isolated: bool = False,
) -> tuple[Path, str]:
    """Resolve a ViceDeck ``repo_key`` (``launcher``, ``runtime``, or ``local:<slug>``) to a directory."""
    key = str(repo_key or "").strip()
    if key == "launcher":
        return Path(root), "ViceDeck"
    if key == "runtime":
        if active_runtime_isolated:
            raise ValueError("Active runtime repository access is disabled in isolated mode")
        if active_runtime_path is None:
            raise ValueError("No active runtime path is configured")
        rt_path = Path(active_runtime_path)
        return rt_path, str(active_runtime_name or rt_path.name)
    if key.startswith("local:"):
        slug = _validate_slug(key[len("local:"):], label="local repo slug")
        resolved_root = Path(repos_root).resolve()
        candidate = (resolved_root / slug).resolve()
        if candidate.parent != resolved_root:
            raise ValueError("Repository path traversal rejected")
        if not candidate.is_dir() or not (candidate / ".git").exists():
            raise ValueError(f"Local repository '{slug}' not found")
        return candidate, slug
    raise ValueError(f"Unknown repository key: '{key}'")


def _derive_slug_from_url(url: str) -> str:
    tail = url.rstrip("/").rsplit("/", 1)[-1]
    if ":" in tail and url.startswith("git@"):
        tail = tail.rsplit(":", 1)[-1]
    if tail.endswith(".git"):
        tail = tail[:-4]
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", tail).strip("-.")
    return _validate_slug(cleaned or "repo", label="repository name")


def save_repo_locally(
    repo_slug_or_url: str,
    repos_root: Path,
    branch: str = "",
    github_token: str = "",
    custom_name: str = "",
) -> dict[str, Any]:
    """Clone a repository into ``repos_root/<slug>`` or pull updates if already present."""
    clean_url = _validate_and_normalize_remote_url(repo_slug_or_url)
    clean_branch = _validate_git_ref(branch, label="branch") if str(branch or "").strip() else ""
    slug = (
        _validate_slug(custom_name, label="custom_name")
        if str(custom_name or "").strip()
        else _derive_slug_from_url(clean_url)
    )

    root = Path(repos_root)
    root.mkdir(parents=True, exist_ok=True)
    resolved_root = root.resolve()
    repo_dir = (resolved_root / slug).resolve()
    if repo_dir.parent != resolved_root:
        raise ValueError("Repository path traversal rejected")

    if (repo_dir / ".git").exists():
        if clean_branch:
            rc_co, out_co, err_co = _run_git(
                ["checkout", clean_branch],
                repo_dir=repo_dir,
                timeout=30.0,
            )
            if rc_co != 0:
                _run_git(
                    ["fetch", "origin", clean_branch],
                    repo_dir=repo_dir,
                    github_token=github_token,
                    remote_url_for_auth=clean_url,
                    timeout=60.0,
                )
                rc_co, out_co, err_co = _run_git(
                    ["checkout", "-B", clean_branch, f"origin/{clean_branch}"],
                    repo_dir=repo_dir,
                    timeout=30.0,
                )
                if rc_co != 0:
                    return {
                        "ok": False,
                        "action": "updated",
                        "slug": slug,
                        "repo_key": f"local:{slug}",
                        "path": str(repo_dir),
                        "message": err_co or out_co or f"Failed to switch to branch '{clean_branch}'",
                    }

        pull_args = ["pull", "--ff-only"]
        rc, out, err = _run_git(
            pull_args,
            repo_dir=repo_dir,
            github_token=github_token,
            remote_url_for_auth=clean_url,
            timeout=90.0,
        )
        if rc != 0:
            return {
                "ok": False,
                "action": "updated",
                "slug": slug,
                "repo_key": f"local:{slug}",
                "path": str(repo_dir),
                "message": err or out or "git pull failed",
            }
        summary = _read_repo_summary(repo_dir, slug)
        return {
            "ok": True,
            "action": "updated",
            "slug": slug,
            "repo_key": f"local:{slug}",
            "path": str(repo_dir),
            "repo": summary,
            "message": out or f"Updated local repository '{slug}'",
        }

    if repo_dir.exists() and any(repo_dir.iterdir()):
        raise ValueError(f"Target directory '{slug}' already exists and is not a git repository")

    clone_args = ["clone"]
    if clean_branch:
        clone_args.extend(["--branch", clean_branch])
    clone_args.extend([clean_url, str(repo_dir)])

    rc, out, err = _run_git(
        clone_args,
        cwd=resolved_root,
        github_token=github_token,
        remote_url_for_auth=clean_url,
        timeout=180.0,
    )
    if rc != 0:
        return {
            "ok": False,
            "action": "cloned",
            "slug": slug,
            "repo_key": f"local:{slug}",
            "path": str(repo_dir),
            "message": err or out or "git clone failed",
        }

    summary = _read_repo_summary(repo_dir, slug)
    return {
        "ok": True,
        "action": "cloned",
        "slug": slug,
        "repo_key": f"local:{slug}",
        "path": str(repo_dir),
        "repo": summary,
        "message": f"Cloned '{slug}' into local repo vault",
    }


def _name_to_safe_slug(name: str) -> str:
    raw = str(name or "").strip()
    if not raw or raw.startswith("-") or ".." in raw or "/" in raw or "\\" in raw:
        raise ValueError("Invalid repository name")
    if SAFE_SLUG_RE.match(raw):
        return raw
    converted = re.sub(r"\s+", "-", raw)
    converted = re.sub(r"[^A-Za-z0-9._-]+", "-", converted).strip("-.")
    return _validate_slug(converted, label="repository name")


def init_local_repo(
    name: str,
    repos_root: Path,
    description: str = "",
    default_branch: str = "main",
    remote_url: str = "",
) -> dict[str, Any]:
    """Create and initialize a new local Git repository inside ``repos_root`` with an initial commit."""
    slug = _name_to_safe_slug(name)
    branch = _validate_git_ref(default_branch or "main", label="default_branch")
    clean_remote = _validate_and_normalize_remote_url(remote_url) if str(remote_url or "").strip() else ""

    root = Path(repos_root)
    root.mkdir(parents=True, exist_ok=True)
    resolved_root = root.resolve()
    repo_dir = (resolved_root / slug).resolve()
    if repo_dir.parent != resolved_root:
        raise ValueError("Repository path traversal rejected")
    if repo_dir.exists():
        raise ValueError(f"Repository '{slug}' already exists")

    repo_dir.mkdir(parents=True, exist_ok=False)

    rc_init, _, err_init = _run_git(["init", "-b", branch], repo_dir=repo_dir, timeout=20.0)
    if rc_init != 0:
        rc_fallback, _, err_fallback = _run_git(["init"], repo_dir=repo_dir, timeout=20.0)
        if rc_fallback != 0:
            raise RuntimeError(err_fallback or err_init or "git init failed")
        _run_git(["checkout", "-B", branch], repo_dir=repo_dir, timeout=20.0)

    readme_lines = [f"# {name.strip()}", ""]
    if str(description or "").strip():
        readme_lines.extend([str(description).strip(), ""])
    readme_lines.append("Initialized with ViceDeck Local Repo Vault.\n")
    (repo_dir / "README.md").write_text("\n".join(readme_lines), encoding="utf-8")

    (repo_dir / ".gitignore").write_text(
        "\n".join([
            "__pycache__/",
            "*.py[cod]",
            ".vicedeck.local.json",
            ".env",
            "node_modules/",
            ".DS_Store",
            "Thumbs.db",
            "",
        ]),
        encoding="utf-8",
    )

    _run_git(["config", "user.name", "ViceDeck User"], repo_dir=repo_dir, timeout=10.0)
    _run_git(["config", "user.email", "vicedeck@users.noreply.github.com"], repo_dir=repo_dir, timeout=10.0)
    _run_git(["add", "-A"], repo_dir=repo_dir, timeout=20.0)
    rc_ci, _, err_ci = _run_git(
        ["commit", "-m", "Initial repository setup"],
        repo_dir=repo_dir,
        timeout=30.0,
    )
    if rc_ci != 0:
        raise RuntimeError(err_ci or "Failed to create initial commit")

    if clean_remote:
        _run_git(["remote", "add", "origin", clean_remote], repo_dir=repo_dir, timeout=15.0)

    summary = _read_repo_summary(repo_dir, slug)
    return {
        "ok": True,
        "slug": slug,
        "repo_key": f"local:{slug}",
        "path": str(repo_dir),
        "repo": summary,
        "message": f"Initialized local repository '{slug}' on branch '{branch}'",
    }


def _ensure_git_repo(repo_dir: Path) -> Path:
    path = Path(repo_dir)
    if not path.is_dir() or not (path / ".git").exists():
        raise ValueError(f"Not a git repository: {path}")
    return path


def _get_remote_url(repo_dir: Path, remote: str) -> str:
    rc, out, _ = _run_git(["remote", "get-url", remote], repo_dir=repo_dir, timeout=10.0)
    return out.strip() if rc == 0 else ""


def git_set_remote(repo_dir: Path, remote_name: str, remote_url: str) -> dict[str, Any]:
    """Validate and add or update a Git remote without embedding credentials."""
    path = _ensure_git_repo(repo_dir)
    rname = _validate_slug(remote_name or "origin", label="remote_name")
    clean_url = _validate_and_normalize_remote_url(remote_url)

    existing = _get_remote_url(path, rname)
    action = "set-url" if existing else "add"
    rc, out, err = _run_git(["remote", action, rname, clean_url], repo_dir=path, timeout=15.0)
    if rc != 0:
        return {"ok": False, "remote": rname, "url": clean_url, "message": err or out or "Failed to set remote"}
    return {
        "ok": True,
        "remote": rname,
        "url": clean_url,
        "message": f"Remote '{rname}' set to {clean_url}",
    }


def git_pull_repo(
    repo_dir: Path,
    remote: str = "origin",
    branch: str = "",
    github_token: str = "",
) -> dict[str, Any]:
    """Pull changes from ``remote``/``branch`` using an ephemeral token header when supplied."""
    path = _ensure_git_repo(repo_dir)
    rname = _validate_slug(remote or "origin", label="remote")
    target_branch = (
        _validate_git_ref(branch, label="branch")
        if str(branch or "").strip()
        else _detect_current_branch(path)
    )
    remote_url = _get_remote_url(path, rname)

    args = ["pull", rname]
    if target_branch:
        args.append(target_branch)

    rc, out, err = _run_git(
        args,
        repo_dir=path,
        github_token=github_token,
        remote_url_for_auth=remote_url,
        timeout=120.0,
    )
    return {
        "ok": rc == 0,
        "remote": rname,
        "branch": target_branch,
        "stdout": out,
        "stderr": err,
        "message": (out or err or ("Pull succeeded" if rc == 0 else "Pull failed")),
    }


def git_commit_repo(
    repo_dir: Path,
    message: str,
    author_name: str = "",
    author_email: str = "",
) -> dict[str, Any]:
    """Stage all changes and create a Git commit with safe fallback author identity."""
    path = _ensure_git_repo(repo_dir)
    clean_msg = str(message or "").strip()
    if not clean_msg:
        raise ValueError("Commit message is required")

    rc_add, out_add, err_add = _run_git(["add", "-A"], repo_dir=path, timeout=30.0)
    if rc_add != 0:
        return {"ok": False, "committed": False, "message": err_add or out_add or "git add failed"}

    rc_diff, _, _ = _run_git(["diff", "--cached", "--quiet"], repo_dir=path, timeout=15.0)
    if rc_diff == 0:
        return {"ok": True, "committed": False, "message": "Working tree clean; nothing to commit"}

    clean_author = str(author_name or "").strip()
    clean_email = str(author_email or "").strip()

    if not clean_author:
        rc_n, out_n, _ = _run_git(["config", "user.name"], repo_dir=path, timeout=10.0)
        clean_author = out_n if rc_n == 0 and out_n else "ViceDeck User"
    if not clean_email:
        rc_e, out_e, _ = _run_git(["config", "user.email"], repo_dir=path, timeout=10.0)
        clean_email = out_e if rc_e == 0 and out_e else "vicedeck@users.noreply.github.com"

    rc_ci, out_ci, err_ci = _run_git(
        ["-c", f"user.name={clean_author}", "-c", f"user.email={clean_email}", "commit", "-m", clean_msg],
        repo_dir=path,
        timeout=30.0,
    )
    return {
        "ok": rc_ci == 0,
        "committed": rc_ci == 0,
        "message": out_ci or err_ci or ("Commit created" if rc_ci == 0 else "Commit failed"),
    }


def git_push_repo(
    repo_dir: Path,
    remote: str = "origin",
    branch: str = "",
    github_token: str = "",
) -> dict[str, Any]:
    """Push branch to ``remote`` using an ephemeral token header when supplied."""
    path = _ensure_git_repo(repo_dir)
    rname = _validate_slug(remote or "origin", label="remote")
    target_branch = (
        _validate_git_ref(branch, label="branch")
        if str(branch or "").strip()
        else _detect_current_branch(path)
    )
    if not target_branch:
        raise ValueError("Cannot push detached HEAD without an explicit branch")

    remote_url = _get_remote_url(path, rname)
    rc, out, err = _run_git(
        ["push", "-u", rname, target_branch],
        repo_dir=path,
        github_token=github_token,
        remote_url_for_auth=remote_url,
        timeout=120.0,
    )
    return {
        "ok": rc == 0,
        "remote": rname,
        "branch": target_branch,
        "stdout": out,
        "stderr": err,
        "message": (out or err or ("Push succeeded" if rc == 0 else "Push failed")),
    }


def build_local_repo_zip(repo_dir: Path, max_bytes: int = 100 * 1024 * 1024) -> bytes:
    """Archive ``repo_dir`` into an in-memory ZIP excluding ``.git``, ``node_modules``, ``__pycache__``, and ``.update_*``."""
    root = Path(repo_dir).resolve()
    if not root.is_dir():
        raise ValueError(f"Repository directory does not exist: {repo_dir}")

    cap = max(1, int(max_bytes))
    buf = io.BytesIO()
    total_raw = 0

    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            dirnames[:] = sorted(
                d for d in dirnames
                if d not in _ZIP_EXCLUDED_DIRS and not d.startswith(".update_")
            )
            for fn in sorted(filenames):
                fp = Path(dirpath) / fn
                if fp.is_symlink():
                    continue
                try:
                    size = fp.stat().st_size
                except OSError:
                    continue
                total_raw += size
                if total_raw > cap or buf.tell() > cap:
                    raise ValueError(f"Repository archive exceeds max_bytes limit ({cap} bytes)")
                arcname = fp.relative_to(root).as_posix()
                zf.write(fp, arcname=arcname)

    data = buf.getvalue()
    if len(data) > cap:
        raise ValueError(f"Repository archive exceeds max_bytes limit ({cap} bytes)")
    return data
