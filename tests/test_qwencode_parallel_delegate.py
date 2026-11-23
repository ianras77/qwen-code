from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import importlib.util


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "rassy-parallel-delegate.py"
SPEC = importlib.util.spec_from_file_location("rassy_parallel_delegate", SCRIPT)
assert SPEC and SPEC.loader
delegate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(delegate)


def test_task_validation_is_bounded_and_one_request_per_lane() -> None:
    tasks = [
        {"lane": "rassy-mind", "prompt": "inspect only the supplied context"},
        {"lane": "rassy-fast", "prompt": "identify edge cases"},
    ]
    assert len(delegate.validate_tasks(tasks)) == 2
    for invalid in (
        [{"lane": "rassy-code", "prompt": "x"}, {"lane": "rassy-mind", "prompt": "y"}],
        [{"lane": "rassy-mind", "prompt": "x"}, {"lane": "rassy-mind", "prompt": "y"}],
        [{"lane": "rassy-mind", "prompt": "x", "extra": "y"}, {"lane": "rassy-fast", "prompt": "y"}],
        [{"lane": "rassy-fast", "prompt": "x", "max_output_tokens": 2049}, {"lane": "rassy-utility", "prompt": "y"}],
    ):
        try:
            delegate.validate_tasks(invalid)
        except delegate.DelegateError:
            pass
        else:
            raise AssertionError("invalid task batch was accepted")


def test_endpoint_is_loopback_only() -> None:
    assert delegate.validate_endpoint("http://127.0.0.1:8844/v1") == "http://127.0.0.1:8844/v1"
    for endpoint in ("https://api.example/v1", "http://192.0.2.1:8844/v1", "http://127.0.0.1:9999/v1"):
        try:
            delegate.validate_endpoint(endpoint)
        except delegate.DelegateError:
            pass
        else:
            raise AssertionError("non-loopback endpoint was accepted")


def test_parallel_calls_overlap_and_verify_actual_route() -> None:
    arrived = threading.Condition()
    state = {"active": 0, "peak": 0, "models": [], "tool_fields": []}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            model = payload["model"]
            with arrived:
                state["active"] += 1
                state["peak"] = max(state["peak"], state["active"])
                state["models"].append(model)
                state["tool_fields"].append(any(key in payload for key in ("tools", "tool_choice")))
                if len(state["models"]) >= 3:
                    arrived.notify_all()
                else:
                    arrived.wait_for(lambda: len(state["models"]) >= 3, timeout=2)
            time.sleep(0.02)
            body = json.dumps({"choices": [{"message": {"content": "bounded result"}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("X-Rassy-Route", model)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            with arrived:
                state["active"] -= 1

        def log_message(self, *_args) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    tasks = [
        {"lane": "rassy-mind", "prompt": "analysis a"},
        {"lane": "rassy-fast", "prompt": "analysis b"},
        {"lane": "rassy-utility", "prompt": "analysis c"},
    ]
    try:
        start = time.monotonic()
        results = delegate.run_parallel(tasks, f"http://127.0.0.1:{server.server_port}/v1", "test-key", timeout=5)
        elapsed = time.monotonic() - start
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=1)
    assert {row["lane"] for row in results} == {"rassy-mind", "rassy-fast", "rassy-utility"}
    assert all(row["status"] == "ok" for row in results)
    assert state["peak"] == 3
    assert not any(state["tool_fields"])
    assert elapsed < 1


def test_task_file_requires_private_permissions(tmp_path: Path) -> None:
    tasks_file = tmp_path / "tasks.json"
    tasks_file.write_text(json.dumps({"tasks": [
        {"lane": "rassy-mind", "prompt": "review excerpt A"},
        {"lane": "rassy-fast", "prompt": "review excerpt B"},
    ]}))
    tasks_file.chmod(0o644)
    try:
        delegate.read_tasks(tasks_file)
    except delegate.DelegateError as exc:
        assert exc.code == "task_file_permissions_too_open"
    else:
        raise AssertionError("world-readable task file was accepted")
    tasks_file.chmod(0o600)
    assert len(delegate.read_tasks(tasks_file)) == 2


def test_results_file_is_private_and_contains_lane_status(tmp_path: Path) -> None:
    results_path = tmp_path / "results.json"
    delegate.write_results(results_path, [
        {"lane": "rassy-mind", "status": "ok", "seconds": 0.1, "result": "bounded"},
        {"lane": "rassy-fast", "status": "failed", "error": "lane_http_503", "seconds": 0.2},
    ])
    assert results_path.stat().st_mode & 0o077 == 0
    assert [row["status"] for row in json.loads(results_path.read_text())["results"]] == ["ok", "failed"]
