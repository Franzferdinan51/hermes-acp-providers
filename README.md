# hermes-acp-providers

Use CLI coding agents that speak the **Agent Client Protocol (ACP)** as Hermes model providers — powered by the CLI's own subscription/login, not API-key credits.

This repository contains:

- **`plugin/`** — the `acp-providers` Hermes plugin: a Desktop page + sidebar button for managing ACP providers, testing the ACP handshake, and generating/installing model-provider plugins.
- **`examples/muse-acp-provider/`** — an example generated provider plugin for **Meta Muse Code** (`muse acp`, model `muse-ember-1.1`).
- **`tests/`** — unit tests for the config/generation core.

## Why ACP?

Some agent CLIs authenticate against a subscription or device login (`muse login`, `grok login`, `gemini`, etc.) and never expose that subscription as an API key. ACP is a JSON-RPC protocol over stdio (`initialize` → `session/new` → `session/prompt`) that lets Hermes drive the CLI directly, so usage bills against the CLI's own login/allowance.

Hermes already supports external-process providers; each generated plugin registers a `ProviderProfile` with `auth_type="external_process"` and points it at the CLI's ACP entry point.

## Features

- Presets for:
  - Muse Code — `muse acp`
  - Gemini CLI — `gemini --acp`
  - OpenCode — `opencode acp`
  - Grok Build — `grok agent stdio`
  - GitHub Copilot CLI — `copilot --acp --stdio`
  - Claude Code ACP adapter — `claude-code-acp`
  - Custom ACP CLI
- Edit provider id, display name, aliases, command, arguments, models, default model, login/auth hints.
- **Test handshake** runs `initialize` + `session/new` against the CLI and reports agent version, protocol version, advertised models and modes.
- **Install in Hermes** generates `~/.hermes/plugins/model-providers/<id>/` (`__init__.py`, `plugin.yaml`, marker file) and registers the provider.
- Transient `session/prompt` errors from an ACP backend (`... does not exist or you lack access`) get one automatic retry.
- Persists settings in `~/.hermes/acp-providers/providers.json` (mode 0600).

## Install

### Prerequisites

- A Hermes Agent install with Desktop (`~/.hermes/hermes-agent`).
- The ACP-capable CLI you want to use, already signed in with its own login command (e.g. `muse login`).

### 1. Install the plugin

```bash
mkdir -p ~/.hermes/plugins
cp -R plugin ~/.hermes/plugins/acp-providers
# Desktop half (the app loads from this directory):
mkdir -p ~/.hermes/desktop-plugins/acp-providers
cp plugin/desktop/plugin.js ~/.hermes/desktop-plugins/acp-providers/plugin.js
```

Enable it:

```bash
hermes plugins enable acp-providers
hermes plugins validate ~/.hermes/plugins/acp-providers
```

Restart or reload:

- **Desktop UI:** `⌘K` → **Reload desktop plugins** (or restart the app) to show the **ACP Providers** sidebar entry / page at `/acp-providers`.
- **Model providers:** after installing a provider from the page, restart the Hermes gateway once so the new model-provider plugin is discovered (`hermes gateway restart`).

### 2. Add a provider from the UI

1. Open **ACP Providers** in the sidebar.
2. Click **Add provider** and choose a preset (or **Add custom**).
3. Adjust command/arguments/models if needed.
4. Click **Test handshake** to confirm the CLI answers ACP and see its models.
5. Click **Install in Hermes** to generate the provider plugin.
6. Pick the provider in `hermes model` (or per-session via `/model`), e.g. `muse-acp` + `muse-ember-1.1`.

### 3. Use it

```bash
hermes -z "Explain this repo" --provider muse-acp --model muse-ember-1.1
```

Or select it in `hermes model` / the Desktop model picker.

## Manual setup (without the UI)

A provider is just a Hermes model-provider plugin under `~/.hermes/plugins/model-providers/<id>/`. Minimal shape:

```python
from agent.acp_client import ACPClient
from providers import register_provider
from providers.base import ProviderProfile

class AcpClient(ACPClient):
    default_command = "muse"
    default_args = ("acp",)
    placeholder_model = "muse-ember-1.1"
    label = "Muse ACP"

class AcpProfile(ProviderProfile):
    def create_client(self, **client_kwargs):
        return AcpClient(**client_kwargs)

profile = AcpProfile(
    name="muse-acp",
    display_name="Muse Code (ACP)",
    api_mode="chat_completions",
    env_vars=(),
    base_url="acp://muse",
    auth_type="external_process",
    process_command="muse",
    process_args=("acp",),
    fallback_models=("muse-ember-1.1",),
    static_models=("muse-ember-1.1",),
)
register_provider(profile)
```

See `examples/muse-acp-provider/__init__.py` for the full generated version (includes model discovery and retry).

### Adding a new ACP CLI

The CLI must accept an ACP mode over stdio. Common patterns:

| CLI | Command | Args |
| --- | --- | --- |
| Muse Code | `muse` | `acp` |
| Gemini CLI | `gemini` | `--acp` |
| OpenCode | `opencode` | `acp` |
| Grok Build | `grok` | `agent stdio` |
| Copilot CLI | `copilot` | `--acp --stdio` |
| Claude Code adapter | `claude-code-acp` | *(none)* |

Use **Test handshake** if unsure — a successful `initialize` + `session/new` response is the signal.

## Notes and limitations

- No streaming: ACP turns return final text (and optional reasoning) when the prompt completes.
- Model switching uses ACP's `session/set_config_option` (`configId: "model"`); if the CLI doesn't advertise a model option, the session default is used.
- Permission/approval behavior for the child CLI's own tools is governed by its ACP mode selector (e.g. Muse's `onRequest`, `allowAll`, etc.).
- The generated plugins do not store or handle API keys — authentication stays in the CLI's own credential store.
- `session/prompt` may occasionally return a misleading transient "model ... does not exist or you lack access" error; the generated client retries once after 1.5 seconds.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT — see [LICENSE](LICENSE).
