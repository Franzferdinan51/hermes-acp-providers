"""Backend routes for the acp-providers desktop page, mounted at /api/plugins/acp-providers/."""

import importlib.util
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict


def _load_core():
    here = Path(__file__).resolve()
    candidates = [here.parent.parent / "core.py", here.parent / "core.py"]
    for path in candidates:
        if path.is_file():
            spec = importlib.util.spec_from_file_location("acp_providers_core", path)
            mod = importlib.util.module_from_spec(spec)
            assert spec.loader is not None
            spec.loader.exec_module(mod)
            return mod
    raise ImportError("acp-providers core.py not found")


core = _load_core()
router = APIRouter()


class ProviderIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = ""
    name: str = ""
    command: str = ""
    args: str = ""
    models: list[str] | str = []
    default_model: str = ""
    aliases: list[str] | str = []
    login_hint: str = ""
    auth_hint: str = ""
    description: str = ""


class IdIn(BaseModel):
    id: str


class PresetIn(BaseModel):
    preset: str
    id: str = ""


@router.get("/state")
def get_state() -> dict[str, Any]:
    return core.state_payload()


@router.post("/providers")
def save_provider(body: ProviderIn) -> dict[str, Any]:
    try:
        cfg = core.upsert_provider(body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    cfg = dict(cfg)
    cfg["status"] = core.install_status(cfg["id"])
    cfg["command_path"] = core.shutil.which(cfg["command"]) or ""
    return {"ok": True, "provider": cfg}


@router.delete("/providers/{pid}")
def remove_provider(pid: str) -> dict[str, Any]:
    try:
        removed = core.delete_provider(pid)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True, "removed": removed}


@router.post("/presets/apply")
def apply_preset(body: PresetIn) -> dict[str, Any]:
    preset = next((p for p in core.PRESETS if p["preset"] == body.preset), None)
    if preset is None:
        raise HTTPException(status_code=404, detail=f"unknown preset {body.preset!r}")
    raw = {k: v for k, v in preset.items() if k in core.FIELDS}
    raw["id"] = body.id.strip().lower() or preset["preset"]
    try:
        cfg = core.upsert_provider(raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    cfg = dict(cfg)
    cfg["status"] = core.install_status(cfg["id"])
    cfg["command_path"] = core.shutil.which(cfg["command"]) or ""
    return {"ok": True, "provider": cfg}


@router.post("/test")
def test_provider(body: ProviderIn) -> dict[str, Any]:
    try:
        cfg = core.normalize_provider(body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return core.probe_provider(cfg, timeout=20.0)


@router.post("/sync")
def sync_provider(body: IdIn) -> dict[str, Any]:
    try:
        result = core.sync_provider(body.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    result["status"] = core.install_status(body.id)
    return result


@router.post("/uninstall")
def uninstall_provider(body: IdIn) -> dict[str, Any]:
    try:
        result = core.uninstall_provider(body.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    result["status"] = core.install_status(body.id)
    return result
