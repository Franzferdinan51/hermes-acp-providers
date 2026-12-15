import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORE_PATH = ROOT / "plugin" / "core.py"

spec = importlib.util.spec_from_file_location("acp_providers_core", CORE_PATH)
core = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(core)


class CoreTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        core.STATE_DIR = base / "acp-providers"
        core.STATE_FILE = core.STATE_DIR / "providers.json"
        core.MODEL_PROVIDERS_DIR = base / "model-providers"

    def tearDown(self):
        self.tmp.cleanup()

    def test_default_state_has_muse(self):
        state = core.load_state()
        ids = [p["id"] for p in state["providers"]]
        self.assertIn("muse-acp", ids)
        muse = state["providers"][0]
        self.assertEqual(muse["command"], "muse")
        self.assertEqual(muse["args"], "acp")
        self.assertIn("muse-ember-1.1", muse["models"])

    def test_normalize_rejects_bad_id(self):
        with self.assertRaises(ValueError):
            core.normalize_provider({"id": "Bad ID!", "command": "muse"})

    def test_normalize_requires_command(self):
        with self.assertRaises(ValueError):
            core.normalize_provider({"id": "foo-acp", "command": " "})

    def test_normalize_splits_models_and_aliases(self):
        cfg = core.normalize_provider({
            "id": "demo-acp",
            "name": "Demo",
            "command": "demo",
            "args": "--acp",
            "models": "one\n two, three",
            "aliases": "demo-cli, demo-code",
            "default_model": "zero",
        })
        self.assertEqual(cfg["models"], ["zero", "one", "two", "three"])
        self.assertEqual(cfg["aliases"], ["demo-cli", "demo-code"])

    def test_upsert_and_delete(self):
        core.upsert_provider({"id": "demo-acp", "name": "Demo", "command": "demo", "args": "acp", "models": ["m1"]})
        self.assertIn("demo-acp", [p["id"] for p in core.load_state()["providers"]])
        self.assertTrue(core.delete_provider("demo-acp"))
        self.assertNotIn("demo-acp", [p["id"] for p in core.load_state()["providers"]])
        self.assertFalse(core.delete_provider("demo-acp"))

    def test_sync_generates_loadable_plugin_and_uninstall(self):
        core.upsert_provider({
            "id": "demo-acp",
            "name": "Demo CLI",
            "command": "demo",
            "args": "acp --stdio",
            "models": ["demo-1"],
            "default_model": "demo-1",
            "aliases": ["demo-code"],
        })
        result = core.sync_provider("demo-acp")
        dest = Path(result["path"])
        self.assertTrue((dest / "__init__.py").is_file())
        self.assertTrue((dest / "plugin.yaml").is_file())
        self.assertTrue((dest / core.MARKER_FILE).is_file())
        source = (dest / "__init__.py").read_text()
        compile(source, str(dest / "__init__.py"), "exec")
        self.assertIn("name='demo-acp'", source)
        self.assertIn("process_command='demo'", source)
        self.assertIn("static_models=('demo-1',)", source)
        self.assertIn("_create_chat_completion", source)

        status = core.install_status("demo-acp")
        self.assertTrue(status["installed"])
        self.assertTrue(status["managed"])

        removed = core.uninstall_provider("demo-acp")
        self.assertTrue(removed["removed"])
        self.assertFalse(dest.exists())

    def test_sync_refuses_to_clobber_foreign_plugin(self):
        dest = core.MODEL_PROVIDERS_DIR / "foreign-acp"
        dest.mkdir(parents=True)
        (dest / "__init__.py").write_text("# hand written\n")
        core.upsert_provider({"id": "foreign-acp", "name": "Foreign", "command": "foreign", "args": "acp"})
        with self.assertRaises(ValueError):
            core.sync_provider("foreign-acp")

    def test_probe_missing_command_reports_error(self):
        result = core.probe_provider({"command": "definitely-not-a-real-cli-xyz", "args": "acp"})
        self.assertFalse(result["ok"])
        self.assertIn("not found", result["error"])

    def test_state_payload_shape(self):
        payload = core.state_payload()
        self.assertIn("providers", payload)
        self.assertIn("presets", payload)
        self.assertTrue(len(payload["presets"]) >= 5)
        self.assertIn("status", payload["providers"][0])


if __name__ == "__main__":
    unittest.main()
