"""acp-providers: manage ACP CLI model providers from Hermes."""

from __future__ import annotations

import json
from typing import Any

TOOLSET = "acp_providers"

_LIST_SCHEMA = {
    "name": "acp_providers_list",
    "description": (
        "List the ACP CLI providers configured in the acp-providers plugin (Muse Code, Gemini CLI, "
        "OpenCode, Grok Build, Copilot CLI, Claude adapter, custom): command/args, models, install "
        "status in ~/.hermes/plugins/model-providers, and available presets. Read-only."
    ),
    "parameters": {"type": "object", "properties": {}, "required": []},
}

_SYNC_SCHEMA = {
    "name": "acp_provider_sync",
    "description": (
        "Install (or re-generate) the Hermes model-provider plugin for a configured ACP provider id, "
        "e.g. 'muse-acp'. After syncing, restart the Hermes gateway so the provider is discovered."
    ),
    "parameters": {
        "type": "object",
        "properties": {"id": {"type": "string", "description": "Configured provider id, e.g. muse-acp"}},
        "required": ["id"],
    },
}


def _core():
    from . import core as _c

    return _c


def _list_handler(_args: Any = None) -> str:
    try:
        c = _core()
        payload = c.state_payload()
        summary = {
            "providers": [
                {
                    "id": p["id"],
                    "name": p["name"],
                    "command": p["command"],
                    "args": p["args"],
                    "models": p["models"],
                    "default_model": p["default_model"],
                    "installed": p["status"]["installed"],
                    "managed": p["status"]["managed"],
                    "command_path": p["command_path"],
                }
                for p in payload["providers"]
            ],
            "presets": [p["preset"] for p in payload["presets"]],
        }
        return json.dumps({"ok": True, **summary})
    except Exception as exc:
        return json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"})


def _sync_handler(args: Any = None) -> str:
    try:
        c = _core()
        pid = str((args or {}).get("id") or "").strip()
        if not pid:
            return json.dumps({"ok": False, "error": "id is required"})
        result = c.sync_provider(pid)
        result["status"] = c.install_status(pid)
        return json.dumps(result)
    except Exception as exc:
        return json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"})


def register(ctx) -> None:
    ctx.register_tool(
        name="acp_providers_list",
        toolset=TOOLSET,
        schema=_LIST_SCHEMA,
        handler=_list_handler,
        description=_LIST_SCHEMA["description"],
    )
    ctx.register_tool(
        name="acp_provider_sync",
        toolset=TOOLSET,
        schema=_SYNC_SCHEMA,
        handler=_sync_handler,
        description=_SYNC_SCHEMA["description"],
    )
