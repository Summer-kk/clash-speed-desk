"""多配置源（YAML / 订阅 URL）与开源隐私门禁的离线单元测试。"""

import os
import sys
import tempfile
import threading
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
from utils.detector import fetch_proxies_from_url, parse_proxies_from_yaml_text

SAMPLE_YAML = """
proxies:
  - name: "Sample-HK-01"
    type: http
    server: 198.51.100.1
    port: 8080
  - name: "Sample-JP-02"
    type: socks5
    server: 198.51.100.2
    port: 1080
"""


class _SubHandler(BaseHTTPRequestHandler):
    """本地离线模拟 Clash YAML 订阅响应。"""

    def log_message(self, format, *args):
        return

    def do_GET(self):
        body = SAMPLE_YAML.encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/yaml; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class TestStep04OpenSource(unittest.TestCase):
    """验证多源解析、/api/source 切换与隐私扫描门禁。"""

    def test_parse_yaml_and_url_validation(self):
        proxies = parse_proxies_from_yaml_text(SAMPLE_YAML)
        self.assertEqual(len(proxies), 2)
        self.assertEqual(proxies[0]["name"], "Sample-HK-01")

        with self.assertRaises(ValueError):
            parse_proxies_from_yaml_text("proxies: []")

        with self.assertRaises(ValueError):
            fetch_proxies_from_url("file:///etc/passwd")

        # 本地回环订阅解析测试
        srv = ThreadingHTTPServer(("127.0.0.1", 0), _SubHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            url_proxies = fetch_proxies_from_url(f"http://127.0.0.1:{port}/sub.yaml")
            self.assertEqual(len(url_proxies), 2)
            self.assertEqual(url_proxies[1]["name"], "Sample-JP-02")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_api_source_switching_without_verge_dir(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            def missing_verge_dir():
                raise FileNotFoundError("no verge dir")

            manager = SpeedtestSessionManager(
                find_core_fn=lambda: "mock-mihomo.exe",
                find_config_dir_fn=missing_verge_dir,
                load_proxies_fn=lambda _d: ([], ""),
            )
            server = create_server(port=0, manager=manager, ui_dir=tmp_dir)
            base_url = f"http://127.0.0.1:{server.server_address[1]}"
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()

            try:
                s = requests.Session()
                s.trust_env = False

                # 默认 verge 不可用时，导入 YAML 后应变为就绪
                env_before = s.get(f"{base_url}/api/env", timeout=3).json()
                self.assertFalse(env_before["ok"])

                res_yaml = s.post(
                    f"{base_url}/api/source",
                    json={"type": "yaml", "filename": "demo.yaml", "content": SAMPLE_YAML},
                    timeout=3,
                )
                self.assertEqual(res_yaml.status_code, 200)
                data = res_yaml.json()
                self.assertTrue(data["env"]["ok"])
                self.assertEqual(data["env"]["source_type"], "yaml")
                self.assertEqual(data["env"]["total_nodes"], 2)

                # 切回 verge 应成功更新 source_type
                res_verge = s.post(f"{base_url}/api/source", json={"type": "verge"}, timeout=3)
                self.assertEqual(res_verge.status_code, 200)
                self.assertEqual(res_verge.json()["env"]["source_type"], "verge")
            finally:
                shutdown_server(server)

    def test_privacy_scanner_gate(self):
        try:
            from step04_export_oss import scan_privacy_issues
        except ImportError:
            self.skipTest("step04_export_oss 仅在开发仓运行，净室包中跳过")

        with tempfile.TemporaryDirectory() as tmp_dir:
            clean_file = os.path.join(tmp_dir, "clean.py")
            with open(clean_file, "w", encoding="utf-8") as f:
                f.write("print('hello world')\n")
            self.assertEqual(scan_privacy_issues(tmp_dir), [])

            leaky_file = os.path.join(tmp_dir, "leaky.txt")
            sample_leaky = "path = C:\\" + "Users\\alice\\secret\n"
            with open(leaky_file, "w", encoding="utf-8") as f:
                f.write(sample_leaky)
            issues = scan_privacy_issues(tmp_dir)
            self.assertTrue(any("绝对路径" in item for item in issues))


if __name__ == "__main__":
    unittest.main()
