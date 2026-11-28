"""Upscaler / frame generation helpers and the VRAM tier (stdlib only, no GPU calls).

* ``find_ffx_dir(path)``: locate AMD's FidelityFX DLLs in a folder the user picked (the SDK root, its
  ``Kits/FidelityFX/signedbin`` folder, or a runtime's own ``fidelityfx`` folder) and say which are there.
  KLBF Lab needs ``VICTORY_FFX_DIR`` pointing at ``signedbin`` for its Series S + FSR settings (it crashes
  without it); VIctory-NVIDIA reads ``VICTORY_FIDELITYFX_DIR`` for FSR 3 frame generation.
* ``vram_tier(vram_mb)``: a texture budget suggestion from detected VRAM, for runtimes that read
  ``VICTORY_TEXTURE_BUDGET_MB``. Large cards get no limit (the runtime's own default).

ViceDeck never downloads the SDK itself: it links AMD's official release page.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

FFX_SDK_URL = "https://github.com/GPUOpen-LibrariesAndSDKs/FidelityFX-SDK/releases"
FFX_SDK_VERSION_HINT = "v2.4.0 or newer"
FFX_LOADER = "amd_fidelityfx_loader_dx12.dll"
FFX_FILES = (FFX_LOADER, "amd_fidelityfx_framegeneration_dx12.dll", "amd_fidelityfx_upscaler_dx12.dll")
_SUBDIRS = ("", "Kits/FidelityFX/signedbin", "signedbin", "bin", "FidelityFX/bin", "amd-sdk/FidelityFX/bin", "fidelityfx",
            "Kits/FidelityFX/bin")

# (max VRAM in MB, tier id, label, texture budget MB or None for "runtime default")
VRAM_TIERS = (
    (6800, "6gb", "6 GB or less", 2560),
    (9500, "8gb", "8 GB", 4096),
    (13500, "12gb", "10-12 GB", 6144),
    (1 << 30, "16gb", "16 GB or more", None),
)


def find_ffx_dir(raw: str | Path | None) -> dict[str, Any]:
    out: dict[str, Any] = {"ok": False, "dir": "", "files": {}, "framegen": False, "input": str(raw or "")}
    if not raw or not str(raw).strip():
        out["error"] = "No folder set."
        return out
    base = Path(str(raw).strip().strip('"')).expanduser()
    if base.is_file():
        base = base.parent
    if not base.is_dir():
        out["error"] = "Folder not found."
        return out
    for sub in _SUBDIRS:
        d = base / sub if sub else base
        if (d / FFX_LOADER).is_file():
            files = {f: (d / f).is_file() for f in FFX_FILES}
            out.update(ok=True, dir=str(d.resolve()), files=files, framegen=files[FFX_FILES[1]])
            return out
    out["error"] = f"{FFX_LOADER} was not found in that folder or its Kits/FidelityFX/signedbin folder."
    return out


def vram_tier(vram_mb: Any) -> dict[str, Any]:
    try:
        mb = int(vram_mb or 0)
    except (TypeError, ValueError):
        mb = 0
    if mb <= 0:
        return {"tier": "", "label": "unknown", "vram_mb": 0, "texture_budget_mb": None}
    for limit, tier, label, budget in VRAM_TIERS:
        if mb <= limit:
            return {"tier": tier, "label": label, "vram_mb": mb, "texture_budget_mb": budget}
    return {"tier": "16gb", "label": "16 GB or more", "vram_mb": mb, "texture_budget_mb": None}
