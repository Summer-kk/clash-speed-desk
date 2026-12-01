"""step02_server 与测速流式采样/中止功能的全离线单元测试。"""

import json
import os
import sys
import tempfile
import threading
import time
import unittest
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import requests

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SRC_DIR = os.path.join(ROOT_DIR, "02_src")
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from step02_server import SpeedtestSessionManager, create_server, shutdown_server
from utils.benchmark import test_download_speed
from utils.reporter import export_markdown_report


class _ChunkedPayloadHandler(BaseHTTPRequestHandler):
    """本地离线分块下发数据流的测试服务器。"""

    def log_message(self, format, *args):
        return

    def do_GET(self):
        # 每次下发 32KB，共 16 块（约 512KB），每块间隔 0.04s 以便触发采样与取消测试
        chunk = b"x" * 32768
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(chunk) * 16))
        self.end_headers()
        try:
            for _ in range(16):
                self.wfile.write(chunk)
                self.wfile.flush()
                time.sleep(0.04)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass


class _MockRunner:
    """模拟隔离 Mihomo 运行器，记录调用与停止状态。"""

    instances = []

    def __init__(self, core_path, config_dir, proxies, mixed_port=27897, controller_port=29097, secret="x"):
        self.core_path = core_path
        self.config_dir = config_dir
        self.proxies = proxies
        self.mixed_port = mixed_port
        self.controller_port = controller_port
        self.secret = secret
        self.proxy_url = f"http://127.0.0.1:{mixed_port}"
        self.started = False
        self.stopped = False
        self.selected = []
        _MockRunner.instances.append(self)

    def start(self, timeout_sec=8.0):
        self.started = True

    def query_delay(self, proxy_name, test_url="", timeout_ms=2500):
        delays = {"HK-Fast": 45, "JP-Mid": 90, "US-Dead": None}
        return delays.get(proxy_name, 120)

    def select_proxy(self, proxy_name):
        self.selected.append(proxy_name)
        return True

    def stop(self):
        self.stopped = True


def _local_session() -> requests.Session:
    """创建忽略系统代理的本地 HTTP 会话。"""
    s = requests.Session()
    s.trust_env = False
    return s


def _collect_sse_events(url: str, collected: list, stop_flag: threading.Event):
    """在后台线程中持续读取 SSE 事件直到遇到 stop_flag 或连接结束。"""
    try:
        with _local_session() as s:
            with s.get(url, stream=True, timeout=10) as resp:
                event_name = None
                for raw_line in resp.iter_lines(chunk_size=1, decode_unicode=True):
                    if stop_flag.is_set():
                        break
                    if raw_line is None:
                        continue
                    line = raw_line.strip()
                    if not line or line.startswith(":"):
                        continue
                    if line.startswith("event:"):
                        event_name = line[len("event:") :].strip()
                    elif line.startswith("data:"):
                        payload = json.loads(line[len("data:") :].strip())
                        collected.append((event_name, payload))
                        if event_name == "done":
                            break
    except Exception:
        pass


class TestStep02Server(unittest.TestCase):
    """覆盖流式测速、本地 HTTP/SSE 服务、并发锁与报告导出的离线测试。"""

    def test_benchmark_progress_and_cancel(self):
        payload_server = ThreadingHTTPServer(("127.0.0.1", 0), _ChunkedPayloadHandler)
        port = payload_server.server_address[1]
        srv_thread = threading.Thread(target=payload_server.serve_forever, daemon=True)
        srv_thread.start()

        try:
            url_tpl = f"http://127.0.0.1:{port}/__down?bytes={{bytes}}"
            samples = []

            res = test_download_speed(
                proxy_url=None,
                size_mb=1,
                timeout_sec=5.0,
                chunk_size=32768,
                on_progress=lambda s: samples.append(s),
                url_template=url_tpl,
            )
            self.assertEqual(res["status"], "SUCCESS")
            self.assertGreater(res["speed_mb_s"], 0.0)
            self.assertGreaterEqual(len(samples), 1)

            # 验证在传输途中触发 stop_event 能够立即中止并返回 CANCELLED
            stop_event = threading.Event()

            def cancel_on_sample(_sample):
                stop_event.set()

            cancelled_res = test_download_speed(
                proxy_url=None,
                size_mb=1,
                timeout_sec=5.0,
                chunk_size=32768,
                stop_event=stop_event,
                on_progress=cancel_on_sample,
                url_template=url_tpl,
            )
            self.assertEqual(cancelled_res["status"], "CANCELLED")
            self.assertLess(cancelled_res["downloaded_bytes"], 512 * 1024)
        finally:
            payload_server.shutdown()
            payload_server.server_close()

    def test_server_full_lifecycle_sse_and_lock(self):
        _MockRunner.instances.clear()
        proxies = [
            {"name": "HK-Fast", "type": "vless"},
            {"name": "JP-Mid", "type": "http"},
            {"name": "US-Dead", "type": "tuic"},
        ]

        def fake_benchmark(proxy_url, size_mb=5, timeout_sec=6.0, stop_event=None, on_progress=None):
            # 根据最近选中的节点模拟不同速率与采样推送
            current = _MockRunner.instances[-1].selected[-1]
            speed = 12.5 if current == "HK-Fast" else 3.2
            if on_progress:
                on_progress(
                    {
                        "speed_mb_s": speed,
                        "speed_mbps": speed * 8.0,
                        "downloaded_bytes": 1024 * 1024,
                        "total_bytes": size_mb * 1024 * 1024,
                        "elapsed_s": 0.15,
                        "ttfb_ms": 120,
                    }
                )
            time.sleep(0.18)
            return {
                "status": "SUCCESS",
                "speed_mb_s": speed,
                "speed_mbps": round(speed * 8.0, 2),
                "ttfb_ms": 120,
                "downloaded_bytes": size_mb * 1024 * 1024,
                "duration_s": 0.4,
            }

        with tempfile.TemporaryDirectory() as tmp_dir:
            report_path = os.path.join(tmp_dir, "report.md")
            manager = SpeedtestSessionManager(
                find_core_fn=lambda: "mock-mihomo.exe",
                find_config_dir_fn=lambda: tmp_dir,
                load_proxies_fn=lambda _dir: (proxies, os.path.join(tmp_dir, "clash-verge.yaml")),
                runner_cls=_MockRunner,
                benchmark_fn=fake_benchmark,
                export_fn=export_markdown_report,
                default_export_path=report_path,
            )
            server = create_server(port=0, manager=manager, ui_dir=tmp_dir)
            port = server.server_address[1]
            base_url = f"http://127.0.0.1:{port}"
            srv_thread = threading.Thread(target=server.serve_forever, daemon=True)
            srv_thread.start()

            events = []
            sse_stop = threading.Event()
            sse_thread = threading.Thread(
                target=_collect_sse_events,
                args=(f"{base_url}/api/events", events, sse_stop),
                daemon=True,
            )
            sse_thread.start()

            try:
                with _local_session() as s:
                    env_resp = s.get(f"{base_url}/api/env", timeout=3).json()
                    self.assertTrue(env_resp["ok"])
                    self.assertEqual(env_resp["total_nodes"], 3)

                    # 等待初始 snapshot 事件到达
                    deadline = time.monotonic() + 3.0
                    while time.monotonic() < deadline and not any(e[0] == "snapshot" for e in events):
                        time.sleep(0.03)
                    self.assertTrue(any(e[0] == "snapshot" for e in events))

                    start_resp = s.post(f"{base_url}/api/start", json={"size_mb": 5, "timeout_sec": 6}, timeout=3)
                    self.assertEqual(start_resp.status_code, 200)

                    # 并发重入应返回 409
                    dup_resp = s.post(f"{base_url}/api/start", json={"size_mb": 5}, timeout=3)
                    self.assertEqual(dup_resp.status_code, 409)

                    sse_thread.join(timeout=6.0)
                    event_names = [e[0] for e in events]
                    self.assertIn("speed_sample", event_names)
                    self.assertIn("node_result", event_names)
                    self.assertIn("done", event_names)

                    state = s.get(f"{base_url}/api/state", timeout=3).json()
                    self.assertFalse(state["running"])
                    self.assertEqual(state["phase"], "completed")
                    self.assertEqual(len(state["results"]), 3)
                    self.assertEqual(state["results"][0]["name"], "HK-Fast")
                    self.assertEqual(state["results"][1]["name"], "JP-Mid")
                    self.assertEqual(state["results"][2]["status"], "TIMEOUT")
                    self.assertTrue(_MockRunner.instances[-1].stopped)
                    self.assertTrue(os.path.exists(report_path))
            finally:
                sse_stop.set()
                shutdown_server(server)
                sse_thread.join(timeout=2.0)

    def test_invalid_regex_stop_reset_and_export(self):
        _MockRunner.instances.clear()
        proxies = [
            {"name": "HK-1", "type": "http"},
            {"name": "JP-1", "type": "http"},
        ]

        def slow_cancel_benchmark(proxy_url, size_mb=5, timeout_sec=6.0, stop_event=None, on_progress=None):
            for _ in range(40):
                if stop_event is not None and stop_event.is_set():
                    return {
                        "status": "CANCELLED",
                        "speed_mb_s": 0.0,
                        "speed_mbps": 0.0,
                        "ttfb_ms": 0,
                        "downloaded_bytes": 0,
                    }
                time.sleep(0.05)
            return {
                "status": "SUCCESS",
                "speed_mb_s": 8.0,
                "speed_mbps": 64.0,
                "ttfb_ms": 80,
                "downloaded_bytes": 1024,
            }

        with tempfile.TemporaryDirectory() as tmp_dir:
            report_path = os.path.join(tmp_dir, "manual_report.md")
            manager = SpeedtestSessionManager(
                find_core_fn=lambda: "mock-mihomo.exe",
                find_config_dir_fn=lambda: tmp_dir,
                load_proxies_fn=lambda _dir: (proxies, os.path.join(tmp_dir, "clash-verge.yaml")),
                runner_cls=_MockRunner,
                benchmark_fn=slow_cancel_benchmark,
                export_fn=export_markdown_report,
                default_export_path=report_path,
            )
            server = create_server(port=0, manager=manager, ui_dir=tmp_dir)
            base_url = f"http://127.0.0.1:{server.server_address[1]}"
            srv_thread = threading.Thread(target=server.serve_forever, daemon=True)
            srv_thread.start()

            try:
                with _local_session() as s:
                    # 1. 非法正则返回 400
                    bad_resp = s.post(f"{base_url}/api/start", json={"filter": "[invalid("}, timeout=3)
                    self.assertEqual(bad_resp.status_code, 400)

                    # 2. 启动慢速任务并在运行中中止
                    ok_resp = s.post(f"{base_url}/api/start", json={"skip_ping": True}, timeout=3)
                    self.assertEqual(ok_resp.status_code, 200)
                    time.sleep(0.15)

                    stop_resp = s.post(f"{base_url}/api/stop", json={}, timeout=3)
                    self.assertEqual(stop_resp.status_code, 200)

                    deadline = time.monotonic() + 3.0
                    state = {}
                    while time.monotonic() < deadline:
                        state = s.get(f"{base_url}/api/state", timeout=3).json()
                        if not state["running"]:
                            break
                        time.sleep(0.05)
                    self.assertFalse(state["running"])
                    self.assertEqual(state["phase"], "cancelled")
                    self.assertTrue(_MockRunner.instances[-1].stopped)

                    # 3. 校验 Origin 同源防护与 /api/export 路径锁定
                    evil_resp = s.post(
                        f"{base_url}/api/stop",
                        json={},
                        headers={"Origin": "https://evil.example"},
                        timeout=3,
                    )
                    self.assertEqual(evil_resp.status_code, 403)

                    same_origin_resp = s.post(
                        f"{base_url}/api/stop",
                        json={},
                        headers={"Origin": base_url},
                        timeout=3,
                    )
                    self.assertEqual(same_origin_resp.status_code, 200)

                    # 验证客户端断连计数逻辑
                    sub_q = manager.subscribe()
                    self.assertTrue(manager.has_ever_connected())
                    self.assertIsNone(manager.idle_seconds_after_disconnect())
                    manager.unsubscribe(sub_q)
                    self.assertIsNotNone(manager.idle_seconds_after_disconnect())

                    # 4. 再次运行完整任务并测试安全导出与 reset
                    manager._benchmark_fn = lambda *a, **kw: {
                        "status": "SUCCESS",
                        "speed_mb_s": 9.5,
                        "speed_mbps": 76.0,
                        "ttfb_ms": 90,
                        "downloaded_bytes": 1024,
                    }
                    s.post(f"{base_url}/api/start", json={"skip_ping": True}, timeout=3)
                    deadline = time.monotonic() + 3.0
                    while time.monotonic() < deadline:
                        state = s.get(f"{base_url}/api/state", timeout=3).json()
                        if not state["running"]:
                            break
                        time.sleep(0.05)
                    self.assertEqual(state["phase"], "completed")

                    outside_attempt = os.path.join(tmp_dir, "should_not_write.md")
                    exp_resp = s.post(f"{base_url}/api/export", json={"path": outside_attempt}, timeout=3)
                    self.assertEqual(exp_resp.status_code, 200)
                    self.assertEqual(exp_resp.json()["path"], report_path)
                    self.assertFalse(os.path.exists(outside_attempt))
                    self.assertTrue(os.path.exists(report_path))
                    with open(report_path, "r", encoding="utf-8") as f:
                        content = f.read()
                    self.assertIn("HK-1", content)

                    reset_resp = s.post(f"{base_url}/api/reset", json={}, timeout=3)
                    self.assertEqual(reset_resp.status_code, 200)
                    after_reset = reset_resp.json()["state"]
                    self.assertEqual(after_reset["phase"], "idle")
                    self.assertEqual(after_reset["results"], [])
            finally:
                shutdown_server(server)


if __name__ == "__main__":
    unittest.main()
