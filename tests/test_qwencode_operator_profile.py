from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
INVOKE = ROOT / "scripts" / "invoke-qwencode-hand.sh"
PROFILE = ROOT / "config" / "qwencode" / "server-operator-profile.md"
QWEN_MEMORY = ROOT / "QWEN.md"


def make_fake_qwen(tmp_path: Path) -> Path:
    fake = tmp_path / "fake-qwen"
    fake.write_text(
        """#!/usr/bin/env bash
set -euo pipefail
prompt=""
system_prompt=""
session_id=""
all_args=("$@")
while [[ $# -gt 0 ]]; do
  case "$1" in
    --prompt)
      shift
      prompt="$1"
      ;;
    --append-system-prompt)
      shift
      system_prompt="$1"
      ;;
    --session-id)
      shift
      session_id="$1"
      ;;
  esac
  shift
done
if [[ -z "$prompt" ]]; then
  prompt="$(cat)"
fi
if [[ -n "${QWEN_FAKE_ARGS_FILE:-}" ]]; then
  printf '%s\\n' "${all_args[@]}" >"$QWEN_FAKE_ARGS_FILE"
fi
if [[ "${QWEN_FAKE_PRINT_SESSION_ID:-0}" == "1" ]]; then
  printf '%s\\n' "$session_id"
  exit 0
fi
if [[ -n "$prompt" ]]; then
  printf '<system>\\n%s\\n</system>\\n<prompt>\\n%s\\n</prompt>\\n' "$system_prompt" "$prompt"
  exit 0
fi
printf 'missing prompt\\n' >&2
exit 2
""",
        encoding="utf-8",
    )
    fake.chmod(0o755)
    return fake


def run_invoke(fake_qwen: Path, message: str, **env_overrides: str) -> subprocess.CompletedProcess[str]:
    env = {
        **os.environ,
        "QWENCODE_BIN": str(fake_qwen),
        "QWENCODE_USE_PROXY": "0",
        "QWENCODE_OPENAI_LOGGING": "0",
        "QWENCODE_HAND_ATTEMPTS": "1",
    }
    env.update(env_overrides)
    return subprocess.run(
        [str(INVOKE), "--workdir", str(ROOT), "--message", message],
        cwd=ROOT,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def test_wrapper_injects_operator_profile_as_system_context(tmp_path: Path) -> None:
    fake_qwen = make_fake_qwen(tmp_path)
    args_path = tmp_path / "args.txt"
    result = run_invoke(fake_qwen, "Inspect the web-bat app.", QWEN_FAKE_ARGS_FILE=str(args_path))

    assert result.returncode == 0, result.stderr
    assert "Hermes is the master assistant and director" in result.stdout
    assert "Never print credentials" in result.stdout
    assert "Inspect the web-bat app." in result.stdout
    args = args_path.read_text(encoding="utf-8")
    assert "--append-system-prompt" in args
    assert "--bare" not in args


def test_wrapper_can_omit_operator_profile(tmp_path: Path) -> None:
    fake_qwen = make_fake_qwen(tmp_path)
    result = run_invoke(fake_qwen, "Say only RAW_PROMPT.", QWENCODE_INCLUDE_OPERATOR_PROFILE="0")

    assert result.returncode == 0, result.stderr
    assert "Never print credentials" not in result.stdout
    assert "Say only RAW_PROMPT." in result.stdout


def test_wrapper_uses_coding_lane_without_cross_lane_fallback(tmp_path: Path) -> None:
    fake_qwen = make_fake_qwen(tmp_path)
    args_path = tmp_path / "args.txt"
    result = run_invoke(fake_qwen, "Review a bounded code change.", QWEN_FAKE_ARGS_FILE=str(args_path))

    assert result.returncode == 0, result.stderr
    args = args_path.read_text(encoding="utf-8").splitlines()
    assert args[args.index("--model") + 1] == "rassy-code"
    assert args[args.index("--approval-mode") + 1] == "plan"
    assert "--fallback-model" not in args
    assert "--bare" not in args


def test_wrapper_streams_prompt_on_stdin_and_keeps_it_out_of_argv(tmp_path: Path) -> None:
    fake_qwen = make_fake_qwen(tmp_path)
    args_path = tmp_path / "args.txt"
    secret_marker = "private-task-marker-7f9d"
    result = run_invoke(fake_qwen, secret_marker, QWEN_FAKE_ARGS_FILE=str(args_path), QWENCODE_INCLUDE_OPERATOR_PROFILE="0")

    assert result.returncode == 0, result.stderr
    assert secret_marker in result.stdout
    assert secret_marker not in args_path.read_text(encoding="utf-8")
    args = args_path.read_text(encoding="utf-8").splitlines()
    assert args[args.index("--prompt") + 1] == ""


def test_wrapper_requires_parallel_key_before_starting_qwen(tmp_path: Path) -> None:
    fake_qwen = make_fake_qwen(tmp_path)
    task_file = tmp_path / "tasks.json"
    task_file.write_text('{"tasks":[]}\n', encoding="utf-8")
    task_file.chmod(0o600)
    empty_env = tmp_path / "empty.env"
    empty_env.write_text("", encoding="utf-8")
    empty_env.chmod(0o600)
    env = {
        **os.environ,
        "QWENCODE_BIN": str(fake_qwen),
        "QWENCODE_USE_PROXY": "0",
        "QWENCODE_OPENAI_LOGGING": "0",
        "QWENCODE_HAND_ATTEMPTS": "1",
        "RASSYMIND_APP_ENV": str(empty_env),
        "QWENCODE_RASSYINTELLIGENCE_API_KEY": "synthetic-code-key",
        "QWENCODE_PARALLEL_API_KEY": "",
        "QWENCODE_INCLUDE_OPERATOR_PROFILE": "0",
    }
    result = subprocess.run(
        [str(INVOKE), "--workdir", str(ROOT), "--message", "synthetic coding task", "--parallel-tasks-file", str(task_file)],
        cwd=ROOT, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    assert result.returncode == 2
    assert "scoped credential is unavailable" in result.stderr


def test_wrapper_bare_mode_is_explicit_diagnostic_opt_in(tmp_path: Path) -> None:
    fake_qwen = make_fake_qwen(tmp_path)
    args_path = tmp_path / "args.txt"
    result = run_invoke(fake_qwen, "Say only OK.", QWENCODE_BARE="1", QWEN_FAKE_ARGS_FILE=str(args_path))

    assert result.returncode == 0, result.stderr
    assert "--bare" in args_path.read_text(encoding="utf-8")


def test_wrapper_maps_label_session_id_to_stable_uuid(tmp_path: Path) -> None:
    fake_qwen = make_fake_qwen(tmp_path)
    first = run_invoke(fake_qwen, "Inspect session handling.", QWENCODE_SESSION_ID="commit-push-verify", QWEN_FAKE_PRINT_SESSION_ID="1")
    second = run_invoke(fake_qwen, "Inspect session handling again.", QWENCODE_SESSION_ID="commit-push-verify", QWEN_FAKE_PRINT_SESSION_ID="1")

    assert first.returncode == second.returncode == 0
    assert first.stdout == second.stdout
    assert first.stdout.strip() != "commit-push-verify"
    assert re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-5[0-9a-f]{3}-8[0-9a-f]{3}-[0-9a-f]{12}", first.stdout.strip())


def test_qwen_memory_and_operator_profile_align_on_roles() -> None:
    profile = PROFILE.read_text(encoding="utf-8")
    memory = QWEN_MEMORY.read_text(encoding="utf-8")

    for phrase in ["Hermes", "RassyIntelligence", "Qwen Code", "Runtipi", "Never print credentials"]:
        assert phrase in profile
    for phrase in ["Hermes is the master assistant and director", "RassyIntelligence is the authenticated model"]:
        assert phrase in memory


def test_code_lane_uses_bounded_reasoning_and_long_task_window() -> None:
    import json

    catalog_path = ROOT / "config" / "qwencode" / "rassymind-models.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    code = next(model for model in catalog["models"] if model["id"] == "rassy-code")
    assert code["reasoning_effort"] == "low"
    assert code["reasoning_budget"] == 1024
    assert code["timeout_ms"] == 900000
    assert code["max_output_tokens"] == 8192
