#!/usr/bin/env python3
"""Bounded, content-free-logging parallel analysis for the Qwen handoff wrapper."""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import stat
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse


LANE_LIMITS = {"rassy-mind": 2048, "rassy-fast": 2048, "rassy-utility": 2048}
MAX_TASKS = 3
MAX_PROMPT_CHARS = 24000
MAX_TOTAL_PROMPT_CHARS = 60000
MAX_RESULT_CHARS = 12000
REQUEST_TIMEOUT_SECONDS = 300
MAX_RESPONSE_BYTES = 2 * 1024 * 1024


class DelegateError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def validate_endpoint(value: str) -> str:
    parsed = urlparse(value)
    if (parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost"}
            or parsed.port not in {8844, 8846} or parsed.path.rstrip("/") != "/v1"
            or parsed.query or parsed.fragment):
        raise DelegateError("endpoint_must_be_loopback_rassyintelligence")
    return value.rstrip("/")


def validate_tasks(raw: object) -> list[dict]:
    if not isinstance(raw, list) or not 2 <= len(raw) <= MAX_TASKS:
        raise DelegateError("provide_two_or_three_independent_tasks")
    tasks: list[dict] = []
    lanes: set[str] = set()
    total_chars = 0
    for item in raw:
        if not isinstance(item, dict) or set(item) - {"lane", "prompt", "max_output_tokens"}:
            raise DelegateError("invalid_task_fields")
        lane = item.get("lane")
        prompt = item.get("prompt")
        output = item.get("max_output_tokens", 768)
        if lane not in LANE_LIMITS:
            raise DelegateError("lane_not_allowed")
        if lane in lanes:
            raise DelegateError("one_task_per_lane")
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > MAX_PROMPT_CHARS:
            raise DelegateError("invalid_or_oversized_task")
        if isinstance(output, bool) or not isinstance(output, int) or not 64 <= output <= LANE_LIMITS[lane]:
            raise DelegateError("output_budget_out_of_range")
        lanes.add(lane)
        total_chars += len(prompt)
        tasks.append({"lane": lane, "prompt": prompt, "max_output_tokens": output})
    if total_chars > MAX_TOTAL_PROMPT_CHARS:
        raise DelegateError("combined_task_input_too_large")
    return tasks


def run_one(task: dict, base_url: str, api_key: str, timeout: int = REQUEST_TIMEOUT_SECONDS) -> dict:
    lane = task["lane"]
    payload = {
        "model": lane,
        "messages": [
            {"role": "system", "content": "You are a read-only analysis delegate. Use only supplied context. Do not claim to inspect files or run tools. Return concise findings and uncertainty."},
            {"role": "user", "content": task["prompt"]},
        ],
        "max_tokens": task["max_output_tokens"],
        "stream": False,
    }
    request = urllib.request.Request(
        base_url + "/chat/completions",
        data=json.dumps(payload, separators=(",", ":")).encode("utf-8"),
        headers={"Authorization": "Bearer " + api_key, "Content-Type": "application/json"},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    started = time.monotonic()
    try:
        with opener.open(request, timeout=timeout) as response:
            if response.status != 200:
                raise DelegateError("lane_http_error")
            raw = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise DelegateError("lane_response_too_large")
            data = json.loads(raw)
            observed_route = response.headers.get("X-Rassy-Route", "")
            if observed_route != lane:
                raise DelegateError("lane_identity_mismatch")
            choices = data.get("choices")
            if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
                raise DelegateError("invalid_lane_response")
            message = choices[0].get("message")
            content = message.get("content") if isinstance(message, dict) else None
            if not isinstance(content, str) or not content.strip():
                raise DelegateError("empty_lane_response")
            return {"lane": lane, "status": "ok", "seconds": round(time.monotonic() - started, 3),
                    "result": content[:MAX_RESULT_CHARS], "truncated": len(content) > MAX_RESULT_CHARS}
    except urllib.error.HTTPError as exc:
        return {"lane": lane, "status": "failed", "error": "lane_http_" + str(exc.code),
                "seconds": round(time.monotonic() - started, 3)}
    except (TimeoutError, urllib.error.URLError):
        return {"lane": lane, "status": "failed", "error": "lane_timeout_or_unavailable",
                "seconds": round(time.monotonic() - started, 3)}
    except DelegateError as exc:
        return {"lane": lane, "status": "failed", "error": exc.code,
                "seconds": round(time.monotonic() - started, 3)}
    except (ValueError, json.JSONDecodeError):
        return {"lane": lane, "status": "failed", "error": "invalid_lane_response",
                "seconds": round(time.monotonic() - started, 3)}
    except Exception:
        return {"lane": lane, "status": "failed", "error": "delegate_request_failed",
                "seconds": round(time.monotonic() - started, 3)}


def run_parallel(raw_tasks: object, base_url: str, api_key: str,
                 timeout: int = REQUEST_TIMEOUT_SECONDS) -> list[dict]:
    tasks = validate_tasks(raw_tasks)
    if not api_key:
        raise DelegateError("parallel_api_key_unavailable")
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(tasks)) as pool:
        futures = [pool.submit(run_one, task, base_url, api_key, timeout) for task in tasks]
        return [future.result() for future in futures]


def read_tasks(path: Path) -> object:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024 * 1024:
        raise DelegateError("task_file_unavailable_or_too_large")
    if stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise DelegateError("task_file_permissions_too_open")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        raise DelegateError("task_file_invalid") from None
    if isinstance(payload, dict):
        payload = payload.get("tasks")
    return validate_tasks(payload)


def write_results(path: Path, results: list[dict]) -> None:
    if path.is_symlink() or path.exists() and not path.is_file():
        raise DelegateError("result_file_unavailable")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, raw = tempfile.mkstemp(prefix=".rassy-parallel.", suffix=".tmp", dir=path.parent)
    temp = Path(raw)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump({"results": results}, stream, ensure_ascii=False, separators=(",", ":"))
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run bounded parallel analysis on RassyIntelligence.")
    parser.add_argument("--tasks-file", type=Path, required=True)
    parser.add_argument("--results-file", type=Path, required=True)
    args = parser.parse_args()
    try:
        base = validate_endpoint(os.environ.get("RASSYMIND_BASE_URL", "http://127.0.0.1:8844/v1"))
        tasks = read_tasks(args.tasks_file)
        started = time.monotonic()
        results = run_parallel(tasks, base, os.environ.get("QWENCODE_PARALLEL_API_KEY", ""))
        elapsed = time.monotonic() - started
        write_results(args.results_file, results)
    except DelegateError as exc:
        print("parallel_delegate=" + exc.code, file=sys.stderr)
        return 2
    failures = sum(row["status"] != "ok" for row in results)
    print(f"parallel_delegate_complete tasks={len(results)} failures={failures} elapsed_seconds={elapsed:.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
