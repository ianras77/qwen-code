from __future__ import annotations

import importlib.util
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "configure-qwencode-rassyintelligence.py"


def load_module():
    spec = importlib.util.spec_from_file_location("configure_qwencode_rassyintelligence", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class QwenConfigTests(unittest.TestCase):
    def test_worker_output_budget_stays_below_locked_lane_default(self) -> None:
        catalog = json.loads((ROOT / "config/qwencode/rassyintelligence-models.json").read_text())
        wrapper = (ROOT / "bin/qwencode").read_text()
        self.assertEqual(catalog["models"][0]["max_output_tokens"], 8192)
        self.assertIn("${QWEN_CODE_MAX_OUTPUT_TOKENS:-1024}", wrapper)

    def test_reconcile_pins_code_route_and_privacy_settings(self) -> None:
        configure = load_module()
        catalog = json.loads((ROOT / "config/qwencode/rassyintelligence-models.json").read_text())
        initial = {
            "$version": 1,
            "theme": "dark",
            "modelProviders": {
                "openai": [
                    {"id": "rassy-code", "name": "stale duplicate"},
                    {"id": "retired-model-fixture", "name": "retired route"},
                    {"id": "custom-local", "name": "retired alternate"},
                ],
                "anthropic": [{"id": "preserve-provider"}],
            },
            "tools": {
                "sandboxImage": "local/qwen-sandbox",
                "executionSandbox": {"backend": "auto", "filesystem": "read-only", "network": "open"},
            },
            "mcpServers": {"retired": {"command": "not approved for worker"}},
        }

        result = configure.reconcile(initial, catalog)
        by_id = {row["id"]: row for row in result["modelProviders"]["openai"]}

        self.assertEqual(set(by_id), {"rassy-code"})
        self.assertEqual(set(result["modelProviders"]), {"openai"})
        self.assertEqual(by_id["rassy-code"]["generationConfig"]["contextWindowSize"], 40960)
        self.assertEqual(by_id["rassy-code"]["generationConfig"]["samplingParams"]["max_tokens"], 8192)
        self.assertEqual(by_id["rassy-code"]["generationConfig"]["samplingParams"]["reasoning_effort"], "low")
        self.assertEqual(by_id["rassy-code"]["generationConfig"]["samplingParams"]["reasoning_budget"], 4096)
        self.assertEqual(by_id["rassy-code"]["envKey"], "QWENCODE_RASSYINTELLIGENCE_API_KEY")
        self.assertEqual(by_id["rassy-code"]["wireApi"], "chat-completions")
        self.assertEqual(result["model"]["name"], "rassy-code")
        self.assertFalse(result["general"]["chatRecording"])
        self.assertFalse(result["general"]["enableAutoUpdate"])
        self.assertFalse(result["telemetry"]["enabled"])
        self.assertFalse(result["telemetry"]["logPrompts"])
        self.assertFalse(result["telemetry"]["includeSensitiveSpanAttributes"])
        self.assertFalse(result["privacy"]["usageStatisticsEnabled"])
        self.assertNotIn("mcpServers", result)
        self.assertEqual(result["tools"]["sandboxImage"], "local/qwen-sandbox")
        self.assertEqual(result["tools"]["executionSandbox"], {
            "backend": "bwrap", "filesystem": "workspace-write", "network": "closed"
        })

    def test_runtime_reconciler_installs_managed_settings_and_skill(self) -> None:
        with tempfile.TemporaryDirectory(prefix="qwencode-tests-", dir="/tmp") as tmp:
            home = Path(tmp) / "qwen-home"
            home.mkdir()
            settings = home / "settings.json"
            settings.write_text(json.dumps({"$version": 1, "mcpServers": {"old": {"url": "http://127.0.0.1"}}}))
            result = subprocess.run([sys.executable, str(SCRIPT), "--home", str(home)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            live = json.loads(settings.read_text())
            self.assertNotIn("mcpServers", live)
            self.assertFalse(live["general"]["chatRecording"])
            self.assertFalse(live["general"]["enableAutoUpdate"])
            self.assertFalse(live["telemetry"]["enabled"])
            self.assertFalse(live["telemetry"]["logPrompts"])
            self.assertFalse(live["telemetry"]["includeSensitiveSpanAttributes"])
            self.assertFalse(live["privacy"]["usageStatisticsEnabled"])
            self.assertEqual(live["tools"]["executionSandbox"], {
                "backend": "bwrap", "filesystem": "workspace-write", "network": "closed"
            })
            self.assertTrue((home / "skills/hermes-handoff/SKILL.md").is_file())
            self.assertTrue((home / "skills/project-implementation/SKILL.md").is_file())
            check = subprocess.run(
                [sys.executable, str(SCRIPT), "--home", str(home), "--check"], capture_output=True, text=True
            )
            self.assertEqual(check.returncode, 0, check.stdout + check.stderr)

    def test_configured_base_url_is_used_for_model_and_provider(self) -> None:
        with tempfile.TemporaryDirectory(prefix="qwencode-tests-", dir="/tmp") as tmp:
            home = Path(tmp) / "qwen-home"
            result = subprocess.run(
                [sys.executable, str(SCRIPT), "--home", str(home), "--base-url", "http://127.0.0.1:9000/v1/"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            live = json.loads((home / "settings.json").read_text())
            self.assertEqual(live["model"]["baseUrl"], "http://127.0.0.1:9000/v1")
            self.assertEqual(live["modelProviders"]["openai"][0]["baseUrl"], "http://127.0.0.1:9000/v1")

    def test_environment_reader_does_not_evaluate_values(self) -> None:
        with tempfile.TemporaryDirectory(prefix="qwencode-tests-", dir="/tmp") as tmp:
            env_path = Path(tmp) / ".env"
            marker = Path(tmp) / "executed"
            env_path.write_text(f"QWENCODE_RASSYINTELLIGENCE_API_KEY=$(touch {marker})\n")
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts/read-env-value.py"), str(env_path), "QWENCODE_RASSYINTELLIGENCE_API_KEY"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout.strip(), f"$(touch {marker})")
            self.assertFalse(marker.exists())

    def test_wrapper_restricts_persistent_state_directories(self) -> None:
        with tempfile.TemporaryDirectory(prefix="qwencode-tests-", dir="/tmp") as tmp:
            root = Path(tmp)
            home = root / "qwen-home"
            runtime = root / "qwen-runtime"
            home.mkdir(mode=0o777)
            runtime.mkdir(mode=0o777)
            os.chmod(home, 0o777)
            os.chmod(runtime, 0o777)
            env = {
                **os.environ,
                "QWEN_HOME": str(home),
                "QWEN_RUNTIME_DIR": str(runtime),
                "QWENCODE_CONFIGURE_HOME": "0",
                "QWENCODE_RASSYINTELLIGENCE_API_KEY": "test-only-key",
                "RASSYINTELLIGENCE_ENV_FILE": str(root / "missing.env"),
            }
            result = subprocess.run(
                ["bash", str(ROOT / "bin/qwencode"), "--version"],
                capture_output=True,
                text=True,
                timeout=30,
                env=env,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(stat.S_IMODE(home.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE(runtime.stat().st_mode), 0o700)

    def test_wrapper_rejects_symbolic_link_state_roots(self) -> None:
        with tempfile.TemporaryDirectory(prefix="qwencode-tests-", dir="/tmp") as tmp:
            root = Path(tmp)
            target = root / "target-home"
            target.mkdir(mode=0o700)
            home = root / "qwen-home"
            home.symlink_to(target, target_is_directory=True)
            runtime = root / "qwen-runtime"
            env = {
                **os.environ,
                "QWEN_HOME": str(home),
                "QWEN_RUNTIME_DIR": str(runtime),
                "QWENCODE_CONFIGURE_HOME": "0",
                "QWENCODE_RASSYINTELLIGENCE_API_KEY": "test-only-key",
                "RASSYINTELLIGENCE_ENV_FILE": str(root / "missing.env"),
            }
            result = subprocess.run(
                ["bash", str(ROOT / "bin/qwencode"), "--version"],
                capture_output=True,
                text=True,
                timeout=10,
                env=env,
            )
            self.assertEqual(result.returncode, 2)
            self.assertIn("state paths must not be symbolic links", result.stderr)
            self.assertFalse(runtime.exists())


if __name__ == "__main__":
    unittest.main()
