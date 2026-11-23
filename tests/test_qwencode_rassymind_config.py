from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "configure-qwencode-rassymind.py"


def load_module():
    spec = importlib.util.spec_from_file_location("configure_qwencode_rassymind", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_reconcile_registers_role_models_and_keeps_other_settings() -> None:
    configure = load_module()
    catalog = json.loads((ROOT / "config/qwencode/rassymind-models.json").read_text())
    initial = {
        "$version": 1,
        "theme": "dark",
        "modelProviders": {
            "openai": [
                {"id": "rassy-code", "name": "stale duplicate"},
                {"id": "rassy-quick", "name": "retired route"},
                {"id": "custom-local", "name": "Keep me"},
            ],
            "anthropic": [{"id": "preserve-provider"}],
        },
        "tools": {
            "sandboxImage": "local/qwen-sandbox",
            "executionSandbox": {
                "backend": "auto",
                "filesystem": "read-only",
                "network": "open",
            },
        },
    }

    result = configure.reconcile(initial, catalog)
    openai_models = result["modelProviders"]["openai"]
    by_id = {row["id"]: row for row in openai_models}

    assert set(by_id) == {"rassy-code", "rassy-mind", "rassy-fast", "rassy-utility"}
    assert set(result["modelProviders"]) == {"openai"}
    assert by_id["rassy-code"]["generationConfig"]["contextWindowSize"] == 65536
    assert by_id["rassy-code"]["generationConfig"]["samplingParams"]["max_tokens"] == 8192
    assert by_id["rassy-code"]["generationConfig"]["samplingParams"]["reasoning_effort"] == "low"
    assert by_id["rassy-code"]["generationConfig"]["samplingParams"]["reasoning_budget"] == 1024
    assert by_id["rassy-code"]["envKey"] == "OPENAI_API_KEY"
    for lane in ("rassy-mind", "rassy-fast", "rassy-utility"):
        assert by_id[lane]["envKey"] == "QWENCODE_PARALLEL_API_KEY"
    assert by_id["rassy-fast"]["generationConfig"]["contextWindowSize"] == 32768
    assert by_id["rassy-utility"]["generationConfig"]["contextWindowSize"] == 32768
    assert result["model"]["name"] == "rassy-code"
    assert result["general"]["chatRecording"] is False
    assert result["general"]["enableAutoUpdate"] is False
    assert result["telemetry"]["enabled"] is False
    assert result["telemetry"]["logPrompts"] is False
    assert result["telemetry"]["includeSensitiveSpanAttributes"] is False
    assert result["privacy"]["usageStatisticsEnabled"] is False
    assert "rassy-parallel" not in result.get("mcpServers", {})
    assert result["tools"]["sandboxImage"] == "local/qwen-sandbox"
    assert result["tools"]["executionSandbox"] == {
        "backend": "bwrap",
        "filesystem": "workspace-write",
        "network": "closed",
    }


def test_runtime_reconciler_installs_models_skill_and_preserves_private_config(tmp_path: Path) -> None:
    home = tmp_path / "qwen-home"
    home.mkdir()
    settings = home / "settings.json"
    settings.write_text(json.dumps({"$version": 1, "mcpServers": {"private": {"url": "http://127.0.0.1"}}}))

    result = subprocess.run([sys.executable, str(SCRIPT), "--home", str(home)], capture_output=True, text=True, check=False)

    assert result.returncode == 0, result.stderr
    live = json.loads(settings.read_text())
    assert live["mcpServers"]["private"]["url"] == "http://127.0.0.1"
    assert "rassy-parallel" not in live["mcpServers"]
    assert live["general"]["chatRecording"] is False
    assert live["general"]["enableAutoUpdate"] is False
    assert live["telemetry"]["enabled"] is False
    assert live["telemetry"]["logPrompts"] is False
    assert live["telemetry"]["includeSensitiveSpanAttributes"] is False
    assert live["privacy"]["usageStatisticsEnabled"] is False
    assert live["tools"]["executionSandbox"] == {
        "backend": "bwrap",
        "filesystem": "workspace-write",
        "network": "closed",
    }
    assert (home / "skills/openfang-handoff/SKILL.md").is_file()
    assert (home / "skills/project-implementation/SKILL.md").is_file()

    check = subprocess.run([sys.executable, str(SCRIPT), "--home", str(home), "--check"], capture_output=True, text=True, check=False)
    assert check.returncode == 0, check.stdout + check.stderr


def test_parallel_mcp_is_removed_without_replacing_other_servers(tmp_path: Path) -> None:
    home = tmp_path / "qwen-home"
    home.mkdir()
    settings = home / "settings.json"
    settings.write_text(json.dumps({"$version": 1, "mcpServers": {
        "other": {"command": "keep"}, "rassy-parallel": {"command": "old sandbox-incompatible setting"}
    }}))
    result = subprocess.run([sys.executable, str(SCRIPT), "--home", str(home)], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    live = json.loads(settings.read_text())
    assert live["mcpServers"]["other"]["command"] == "keep"
    assert "rassy-parallel" not in live["mcpServers"]
