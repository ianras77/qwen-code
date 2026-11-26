#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MODEL_CATALOG = ROOT / "config" / "qwencode" / "rassyintelligence-models.json"
DEFAULT_HOME = ROOT / "state" / "qwen-home"
SKILL_SOURCES = sorted((ROOT / "config" / "qwencode" / "skills").glob("*/SKILL.md"))


def desired_model(row: dict, base_url: str) -> dict:
    sampling_params = {
        "temperature": 0.2,
        "max_tokens": row["max_output_tokens"],
    }
    if row.get("reasoning_effort"):
        sampling_params["reasoning_effort"] = row["reasoning_effort"]
    if row.get("reasoning_budget"):
        sampling_params["reasoning_budget"] = row["reasoning_budget"]
    return {
        "id": row["id"],
        "name": row["name"],
        "description": row["description"],
        "wireApi": "chat-completions",
        "baseUrl": base_url,
        "envKey": row.get("env_key", "OPENAI_API_KEY"),
        "generationConfig": {
            "timeout": row["timeout_ms"],
            "maxRetries": row["max_retries"],
            "contextWindowSize": row["context_window_size"],
            "samplingParams": sampling_params,
        },
    }


def reconcile(existing: dict, catalog: dict) -> dict:
    result = dict(existing)

    # Keep conversation content out of local history and telemetry even when
    # upstream defaults change. The wrapper also enforces these telemetry
    # switches in the process environment so inherited settings cannot enable
    # content export.
    general = dict(result.get("general") or {})
    general.update({"chatRecording": False, "enableAutoUpdate": False})
    result["general"] = general
    telemetry = dict(result.get("telemetry") or {})
    telemetry.update({
        "enabled": False,
        "logPrompts": False,
        "includeSensitiveSpanAttributes": False,
    })
    result["telemetry"] = telemetry
    privacy = dict(result.get("privacy") or {})
    privacy["usageStatisticsEnabled"] = False
    result["privacy"] = privacy

    # Hermes owns orchestration. The sandboxed Qwen worker receives one bounded
    # coding task and does not connect to other MCP services.
    servers = dict(result.get("mcpServers") or {})
    servers.clear()
    if servers:
        result["mcpServers"] = servers
    else:
        result.pop("mcpServers", None)

    # Keep model-issued tools inside the active workspace and prevent shell
    # tools from reaching the host network. This is an operator-level setting;
    # Qwen Code intentionally ignores workspace overrides for this policy.
    tools = dict(result.get("tools") or {})
    tools["executionSandbox"] = {
        "backend": "bwrap",
        "filesystem": "workspace-write",
        "network": "closed",
    }
    result["tools"] = tools

    auth_type = catalog["provider"]
    # This managed profile sends inference only to RassyIntelligence. Remove
    # stale providers and ad-hoc local models instead of preserving alternate
    # backends that could silently escape the locked server lanes.
    providers = {auth_type: [
        desired_model(row, catalog["base_url"]) for row in catalog["models"]
    ]}
    result["modelProviders"] = providers

    default_row = next(row for row in catalog["models"] if row["id"] == catalog["default_model"])
    result["model"] = {
        **(result.get("model") if isinstance(result.get("model"), dict) else {}),
        "name": default_row["id"],
        "baseUrl": catalog["base_url"],
        "skipStartupContext": False,
        "generationConfig": desired_model(default_row, catalog["base_url"])["generationConfig"],
    }
    return result


def write_atomic(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, raw = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temp = Path(raw)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def sync_skill(home: Path, check: bool) -> bool:
    changed = False
    for source in SKILL_SOURCES:
        destination = home / "skills" / source.parent.name / "SKILL.md"
        content = source.read_text(encoding="utf-8")
        skill_changed = not destination.exists() or destination.read_text(encoding="utf-8") != content
        changed = changed or skill_changed
        if skill_changed and not check:
            destination.parent.mkdir(parents=True, exist_ok=True)
            fd, raw = tempfile.mkstemp(prefix=".SKILL.", suffix=".tmp", dir=destination.parent)
            temp = Path(raw)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as stream:
                    stream.write(content)
                    stream.flush()
                    os.fsync(stream.fileno())
                temp.replace(destination)
            finally:
                temp.unlink(missing_ok=True)
    return changed


def main() -> int:
    parser = argparse.ArgumentParser(description="Reconcile Qwen Code's RassyIntelligence model route.")
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("QWEN_HOME", DEFAULT_HOME)))
    parser.add_argument("--base-url", default=os.environ.get("QWENCODE_OPENAI_BASE_URL", ""))
    parser.add_argument("--check", action="store_true", help="Report drift without writing settings.")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    settings_path = args.home.expanduser() / "settings.json"
    existing = json.loads(settings_path.read_text(encoding="utf-8")) if settings_path.exists() else {"$version": 1}
    catalog = json.loads(MODEL_CATALOG.read_text(encoding="utf-8"))
    if args.base_url:
        catalog["base_url"] = args.base_url.rstrip("/")
    updated = reconcile(existing, catalog)
    changed = updated != existing
    skill_changed = sync_skill(args.home.expanduser(), args.check)

    if changed and not args.check:
        write_atomic(settings_path, updated)
    if not args.quiet:
        any_changed = changed or skill_changed
        state = "drift" if any_changed and args.check else "updated" if any_changed else "aligned"
        print(f"qwencode_rassyintelligence_models={state} count={len(catalog['models'])} default={catalog['default_model']}")
        print(f"qwencode_hermes_skill={'drift' if skill_changed and args.check else 'updated' if skill_changed else 'aligned'}")
    return 1 if (changed or skill_changed) and args.check else 0


if __name__ == "__main__":
    raise SystemExit(main())
