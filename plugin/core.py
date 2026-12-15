"""Core logic for the acp-providers plugin: config storage, presets, ACP probe, plugin generation.

Stdlib only so the plugin works in the dashboard backend, the plugin host and tests.

A configured provider is written out as a Hermes model-provider plugin under
``~/.hermes/plugins/model-providers/<id>/`` that drives the CLI over ACP using its own
subscription/login (an ``external_process`` provider profile).
"""

from __future__ import annotations

import json
import os
import queue
import re
import shlex
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

HOME = Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")
STATE_DIR = HOME / "acp-providers"
STATE_FILE = STATE_DIR / "providers.json"
MODEL_PROVIDERS_DIR = HOME / "plugins" / "model-providers"
MARKER_FILE = ".acp-providers.json"

ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,48}$")

# Presets: verified CLIs first (help text checked on this Mac), then documented upstream ACP entry points.
PRESETS: list[dict[str, Any]] = [
    {
        "preset": "muse-acp",
        "name": "Muse Code",
        "command": "muse",
        "args": "acp",
        "models": ["muse-ember-1.1", "muse-wonder-1.0", "muse-spark-1.3", "muse-ember-1.0", "muse-spark-1.2"],
        "default_model": "muse-ember-1.1",
        "aliases": ["muse-code", "muse-cli"],
        "login_hint": "muse login",
        "auth_hint": "Run `muse login` to sign in to Muse Code.",
        "description": "Meta Muse Code CLI over ACP (subscription login, no API key).",
        "verified": True,
        "verified_note": "`muse acp` handshake verified on this Mac (protocol v1, models advertised).",
    },
    {
        "preset": "gemini-acp",
        "name": "Gemini CLI",
        "command": "gemini",
        "args": "--acp",
        "models": [],
        "default_model": "",
        "aliases": ["gemini-cli-acp"],
        "login_hint": "gemini",
        "auth_hint": "Sign in with the Gemini CLI (`gemini`) once before routing through Hermes.",
        "description": "Google Gemini CLI in ACP mode (`gemini --acp`).",
        "verified": True,
        "verified_note": "`gemini --help` lists --acp on this Mac.",
    },
    {
        "preset": "opencode-acp",
        "name": "OpenCode",
        "command": "opencode",
        "args": "acp",
        "models": [],
        "default_model": "",
        "aliases": ["opencode-agent"],
        "login_hint": "opencode auth login",
        "auth_hint": "Run `opencode auth login` on the OpenCode CLI first.",
        "description": "OpenCode CLI ACP server (`opencode acp`).",
        "verified": True,
        "verified_note": "`opencode --help` lists `acp` on this Mac.",
    },
    {
        "preset": "grok-acp",
        "name": "Grok Build",
        "command": "grok",
        "args": "agent stdio",
        "models": [],
        "default_model": "",
        "aliases": ["grok-build-acp"],
        "login_hint": "grok login",
        "auth_hint": "Run `grok login` (or set XAI_API_KEY) for Grok Build.",
        "description": "Grok Build CLI as an ACP agent over JSON-RPC stdio (`grok agent stdio`).",
        "verified": True,
        "verified_note": "`grok` installed here; ACP entry point `agent stdio` is from Hermes' grok-build-expert skill.",
    },
    {
        "preset": "copilot-cli-acp",
        "name": "GitHub Copilot CLI",
        "command": "copilot",
        "args": "--acp --stdio",
        "models": [],
        "default_model": "",
        "aliases": ["github-copilot-cli-acp"],
        "login_hint": "copilot login",
        "auth_hint": "Run `copilot login` to sign in to the GitHub Copilot CLI.",
        "description": "GitHub Copilot CLI over ACP (requires the @github/copilot CLI, not the gh extension).",
        "verified": False,
        "verified_note": "CLI not installed here; preset follows the hermes-labs-plugins github-copilot provider.",
    },
    {
        "preset": "claude-acp",
        "name": "Claude Code (ACP adapter)",
        "command": "claude-code-acp",
        "args": "",
        "models": [],
        "default_model": "",
        "aliases": ["claude-code-acp"],
        "login_hint": "claude",
        "auth_hint": "Sign in with Claude Code first; the ACP adapter uses its login.",
        "description": "Claude Code through the community claude-code-acp adapter (`npm i -g @zed-industries/claude-code-acp`).",
        "verified": False,
        "verified_note": "CLI not installed here; adapter install command is community-maintained.",
    },
]

FIELDS = (
    "id", "name", "command", "args", "models", "default_model", "aliases",
    "login_hint", "auth_hint", "description",
)


def _default_providers() -> list[dict[str, Any]]:
    muse = {k: v for k, v in next(p for p in PRESETS if p["preset"] == "muse-acp").items() if k != "preset"}
    muse = {k: muse[k] for k in FIELDS if k in muse}
    muse["id"] = "muse-acp"
    return [muse]


def _ensure_file() -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    if not STATE_FILE.exists():
        data = {"version": 1, "providers": _default_providers()}
        STATE_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
        try:
            os.chmod(STATE_FILE, 0o600)
        except OSError:
            pass


def normalize_provider(raw: dict[str, Any]) -> dict[str, Any]:
    """Coerce an incoming payload into a clean provider config; raise ValueError on bad id."""
    pid = str(raw.get("id") or "").strip().lower()
    if not ID_RE.match(pid):
        raise ValueError("id must be lowercase letters, digits and hyphens (e.g. muse-acp)")
    models_raw = raw.get("models") or []
    if isinstance(models_raw, str):
        models = [m.strip() for m in re.split(r"[\n,]", models_raw) if m.strip()]
    else:
        models = [str(m).strip() for m in models_raw if str(m).strip()]
    aliases_raw = raw.get("aliases") or []
    if isinstance(aliases_raw, str):
        aliases = [a.strip() for a in re.split(r"[\n,]", aliases_raw) if a.strip()]
    else:
        aliases = [str(a).strip() for a in aliases_raw if str(a).strip()]
    aliases = [a for a in aliases if ID_RE.match(a) and a != pid]
    args = str(raw.get("args") or "").strip()
    out = {
        "id": pid,
        "name": str(raw.get("name") or pid).strip(),
        "command": str(raw.get("command") or "").strip(),
        "args": args,
        "models": models,
        "default_model": str(raw.get("default_model") or "").strip(),
        "aliases": aliases,
        "login_hint": str(raw.get("login_hint") or "").strip(),
        "auth_hint": str(raw.get("auth_hint") or "").strip(),
        "description": str(raw.get("description") or "").strip(),
    }
    if not out["command"]:
        raise ValueError("command is required")
    if out["default_model"] and models and out["default_model"] not in models:
        models.insert(0, out["default_model"])
    return out


def load_state() -> dict[str, Any]:
    _ensure_file()
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("providers"), list):
            raise ValueError("bad state shape")
    except Exception:
        data = {"version": 1, "providers": _default_providers()}
    providers = []
    for raw in data["providers"]:
        try:
            providers.append(normalize_provider(raw))
        except ValueError:
            continue
    data["providers"] = providers
    return data


def save_state(data: dict[str, Any]) -> None:
    _ensure_file()
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(STATE_FILE)


def upsert_provider(raw: dict[str, Any]) -> dict[str, Any]:
    cfg = normalize_provider(raw)
    data = load_state()
    providers = [p for p in data["providers"] if p["id"] != cfg["id"]]
    providers.append(cfg)
    providers.sort(key=lambda p: p["id"])
    data["providers"] = providers
    save_state(data)
    return cfg


def delete_provider(pid: str) -> bool:
    data = load_state()
    before = len(data["providers"])
    data["providers"] = [p for p in data["providers"] if p["id"] != pid]
    if len(data["providers"]) == before:
        return False
    save_state(data)
    return True


def installed_dir(pid: str) -> Path:
    return MODEL_PROVIDERS_DIR / pid


def install_status(pid: str) -> dict[str, Any]:
    d = installed_dir(pid)
    has_init = (d / "__init__.py").is_file()
    managed = (d / MARKER_FILE).is_file()
    return {"installed": has_init, "managed": managed, "path": str(d)}


def _env_prefix(pid: str) -> str:
    if pid == "muse-acp":
        return "HERMES_MUSE_ACP"
    stem = pid[:-4] if pid.endswith("-acp") else pid
    return "HERMES_" + re.sub(r"[^A-Za-z0-9]+", "_", stem).upper() + "_ACP"


def _render_plugin(cfg: dict[str, Any]) -> str:
    pid = cfg["id"]
    prefix = _env_prefix(pid)
    args = tuple(shlex.split(cfg["args"] or ""))
    models = tuple(cfg.get("models") or ())
    aliases = tuple(cfg.get("aliases") or ())
    label = " ".join(w.capitalize() for w in re.split(r"[-_ ]+", pid) if w) or pid
    login_hint = cfg.get("login_hint") or ""
    auth_hint = cfg.get("auth_hint") or (
        f"The {cfg['name']} CLI is not signed in. Run `{login_hint}`." if login_hint else
        f"Sign in with the {cfg['name']} CLI and try again."
    )
    marker = f"acp://{re.sub(r'-acp$', '', pid)}"
    return f'''"""Generated by the acp-providers plugin — do not edit by hand.

{cfg['name']} driven over ACP (stdio) with the CLI's own login/subscription.
"""

from __future__ import annotations

from typing import Any

from agent.acp_client import ACPClient
from providers import register_provider
from providers.base import ProviderProfile

_LAUNCH_ENV = ("{prefix}_COMMAND",)
_ARGS_ENV = "{prefix}_ARGS"


class AcpClient(ACPClient):
    default_command = {cfg['command']!r}
    default_args = {args!r}
    command_env_vars = _LAUNCH_ENV
    args_env_var = _ARGS_ENV
    marker_base_url = {marker!r}
    placeholder_model = {pid!r}
    label = {label + " ACP"!r}
    missing_command_hint = (
        "Install {cfg['name']} ({cfg['command']}) or set {prefix}_COMMAND."
    )
    auth_required_hint = {auth_hint!r}
    unsupported_transport_hint = (
        "Set {prefix}_ARGS to a working ACP argv tail (currently {cfg['args']!r})."
    )

    def _create_chat_completion(self, **kwargs: Any) -> Any:
        # Some ACP backends occasionally answer session/prompt with a misleading
        # "model ... does not exist or you lack access" error. One short retry clears it.
        import time as _time

        try:
            return super()._create_chat_completion(**kwargs)
        except RuntimeError as exc:
            msg = str(exc)
            if "does not exist or you lack access" not in msg and "session/prompt failed" not in msg:
                raise
            _time.sleep(1.5)
            return super()._create_chat_completion(**kwargs)


class AcpProfile(ProviderProfile):
    def create_client(self, **client_kwargs: Any) -> Any:
        return AcpClient(**client_kwargs)

    def fetch_models(
        self, *, api_key: str | None = None, base_url: str | None = None, timeout: float = 20.0
    ) -> list[str] | None:
        from hermes_cli.auth import resolve_external_process_provider_credentials

        try:
            creds = resolve_external_process_provider_credentials(self.name)
            if not str(creds.get("base_url") or "").startswith("acp://"):
                return None
            client = self.create_client(
                api_key=creds.get("api_key"),
                base_url=creds.get("base_url"),
                command=creds.get("command"),
                args=creds.get("args"),
            )
            return client.list_models(timeout_seconds=timeout) or None
        except Exception:
            return None


profile = AcpProfile(
    name={pid!r},
    aliases={aliases!r},
    display_name={cfg['name'] + " (ACP)"!r},
    description={cfg.get("description") or cfg['name'] + " via ACP"!r},
    api_mode="chat_completions",
    env_vars=(),
    base_url={marker!r},
    auth_type="external_process",
    process_command={cfg['command']!r},
    process_args={args!r},
    process_command_env_vars=_LAUNCH_ENV,
    process_args_env_var=_ARGS_ENV,
    fallback_models={models!r},
    static_models={models!r},
)

register_provider(profile)
'''


def sync_provider(pid: str) -> dict[str, Any]:
    """Write the model-provider plugin for a configured provider."""
    data = load_state()
    cfg = next((p for p in data["providers"] if p["id"] == pid), None)
    if cfg is None:
        raise ValueError(f"unknown provider {pid!r}")
    pid = cfg["id"]
    dest = installed_dir(pid)
    # Refuse to overwrite a hand-written or bundled provider unless it is already marked ours.
    if dest.exists() and (dest / "__init__.py").exists() and not (dest / MARKER_FILE).exists():
        raise ValueError(
            f"{dest} already exists and is not managed by acp-providers; "
            "rename the provider id or remove that directory first."
        )
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "__init__.py").write_text(_render_plugin(cfg), encoding="utf-8")
    (dest / "plugin.yaml").write_text(
        "name: " + pid + "\n"
        "kind: model-provider\n"
        "version: 0.1.0\n"
        "description: " + json.dumps(cfg["name"] + " over ACP (managed by acp-providers)") + "\n"
        "author: acp-providers\n",
        encoding="utf-8",
    )
    (dest / MARKER_FILE).write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return {"ok": True, "id": pid, "path": str(dest)}


def uninstall_provider(pid: str) -> dict[str, Any]:
    if not ID_RE.match(pid):
        raise ValueError("bad id")
    dest = installed_dir(pid)
    if not dest.exists():
        return {"ok": True, "removed": False, "path": str(dest)}
    if not (dest / MARKER_FILE).is_file():
        raise ValueError(f"{dest} is not managed by acp-providers; refusing to delete")
    shutil.rmtree(dest)
    return {"ok": True, "removed": True, "path": str(dest)}


def _parse_models_from_session(session: dict[str, Any]) -> list[str]:
    models: list[str] = []
    for opt in session.get("configOptions") or []:
        if isinstance(opt, dict) and (opt.get("category") == "model" or opt.get("id") == "model"):
            for entry in opt.get("options") or []:
                if isinstance(entry, dict) and entry.get("value"):
                    models.append(str(entry["value"]))
    if not models:
        for entry in ((session.get("models") or {}).get("availableModels") or []):
            if isinstance(entry, dict) and entry.get("modelId"):
                models.append(str(entry["modelId"]))
    seen: set[str] = set()
    return [m for m in models if not (m in seen or seen.add(m))]


def probe_provider(cfg: dict[str, Any], timeout: float = 20.0) -> dict[str, Any]:
    """Spawn the CLI in ACP mode and run initialize + session/new. Returns models/agent info."""
    started = time.monotonic()
    argv = [cfg["command"]] + shlex.split(cfg.get("args") or "")
    try:
        proc = subprocess.Popen(
            argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            cwd=str(Path.cwd()),
        )
    except FileNotFoundError:
        return {"ok": False, "error": f"Command not found: {cfg['command']}", "argv": argv,
                "elapsed_ms": int((time.monotonic() - started) * 1000)}
    except OSError as exc:
        return {"ok": False, "error": f"Could not start {argv[0]}: {exc}", "argv": argv,
                "elapsed_ms": int((time.monotonic() - started) * 1000)}

    inbox: queue.Queue = queue.Queue()
    err_tail: list[str] = []

    def pump_out() -> None:
        assert proc.stdout is not None
        for line in proc.stdout:
            inbox.put(line)

    def pump_err() -> None:
        assert proc.stderr is not None
        for line in proc.stderr:
            err_tail.append(line.rstrip("\n"))
            del err_tail[:-20]

    threading.Thread(target=pump_out, daemon=True).start()
    threading.Thread(target=pump_err, daemon=True).start()

    def request(req_id: int, method: str, params: dict[str, Any], deadline: float) -> dict[str, Any]:
        assert proc.stdin is not None
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}) + "\n")
        proc.stdin.flush()
        while time.monotonic() < deadline:
            try:
                raw = inbox.get(timeout=0.15)
            except queue.Empty:
                if proc.poll() is not None:
                    time.sleep(0.15)
                    if inbox.empty():
                        break
                continue
            try:
                msg = json.loads(raw)
            except Exception:
                continue
            if msg.get("id") == req_id:
                return msg
        raise TimeoutError(f"Timed out waiting for {method}")

    try:
        deadline = time.monotonic() + timeout
        init = request(1, "initialize", {
            "protocolVersion": 1,
            "clientCapabilities": {"fs": {"readTextFile": True, "writeTextFile": True}},
            "clientInfo": {"name": "hermes-acp-providers-probe", "title": "Hermes ACP Providers", "version": "0.1.0"},
        }, deadline)
        if "error" in init:
            err = init["error"]
            return {"ok": False, "error": str(err.get("message") if isinstance(err, dict) else err),
                    "argv": argv, "elapsed_ms": int((time.monotonic() - started) * 1000)}
        result = init.get("result") or {}
        new = request(2, "session/new", {"cwd": str(Path.cwd()), "mcpServers": []}, deadline)
        if "error" in new:
            err = new["error"]
            return {"ok": False, "error": str(err.get("message") if isinstance(err, dict) else err),
                    "argv": argv, "elapsed_ms": int((time.monotonic() - started) * 1000)}
        session = new.get("result") or {}
        modes = []
        for mode in ((session.get("modes") or {}).get("availableModes") or []):
            if isinstance(mode, dict) and mode.get("id"):
                modes.append(str(mode["id"]))
        agent_info = result.get("agentInfo") or {}
        return {
            "ok": True,
            "argv": argv,
            "agent": agent_info.get("name") or "",
            "agent_version": agent_info.get("version") or "",
            "protocol_version": result.get("protocolVersion"),
            "models": _parse_models_from_session(session),
            "modes": modes,
            "elapsed_ms": int((time.monotonic() - started) * 1000),
        }
    except TimeoutError as exc:
        detail = " | ".join(err_tail[-3:]).strip()
        return {"ok": False, "error": str(exc) + (f" — stderr: {detail}" if detail else ""),
                "argv": argv, "elapsed_ms": int((time.monotonic() - started) * 1000)}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}", "argv": argv,
                "elapsed_ms": int((time.monotonic() - started) * 1000)}
    finally:
        try:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except Exception:
                proc.kill()
        except Exception:
            pass


def detect_presets() -> list[dict[str, Any]]:
    out = []
    for p in PRESETS:
        item = dict(p)
        item["installed_command"] = shutil.which(p["command"]) or ""
        out.append(item)
    return out


def state_payload() -> dict[str, Any]:
    data = load_state()
    providers = []
    for p in data["providers"]:
        item = dict(p)
        item["status"] = install_status(p["id"])
        item["command_path"] = shutil.which(p["command"]) or ""
        providers.append(item)
    return {
        "providers": providers,
        "presets": detect_presets(),
        "model_providers_dir": str(MODEL_PROVIDERS_DIR),
        "state_file": str(STATE_FILE),
        "gateway_reload_hint": "After Install/Sync, restart Hermes gateway (or the app) so the new model provider is discovered.",
    }
