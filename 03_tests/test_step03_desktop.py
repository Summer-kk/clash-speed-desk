"""step03_desktop 与统一入口 main.py 的离线单元测试。"""

import os
import subprocess
import sys
import tempfile
import threading
import unittest

import requests

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SRC_DIR = os.path.join(ROOT_DIR, "02_src")
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from step02_server import SpeedtestSessionManager, create_server, shutdown_server
from step03_desktop import _wait_until_clients_gone, build_edge_app_cmd, find_edge_executable


class TestStep03Desktop(unittest.TestCase):
    """验证前端静态资源服务、Edge 应用模式命令与入口帮助信息。"""

    def test_static_ui_serving_and_traversal_guard(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            manager = SpeedtestSessionManager(
                find_core_fn=lambda: "mock-mihomo.exe",
                find_config_dir_fn=lambda: tmp_dir,
                load_proxies_fn=lambda _d: ([], os.path.join(tmp_dir, "clash-verge.yaml")),
            )
            server = create_server(port=0, manager=manager)
            base_url = f"http://127.0.0.1:{server.server_address[1]}"
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()

            try:
                session = requests.Session()
                session.trust_env = False

                r_html = session.get(f"{base_url}/", timeout=3)
                self.assertEqual(r_html.status_code, 200)
                self.assertIn("text/html", r_html.headers.get("Content-Type", ""))
                self.assertIn("Clash 带宽测速", r_html.text)
                self.assertIn("/kit/kit.css", r_html.text)

                r_uikit = session.get(f"{base_url}/kit/kit.css", timeout=3)
                self.assertEqual(r_uikit.status_code, 200)
                self.assertIn("text/css", r_uikit.headers.get("Content-Type", ""))

                r_uikit_js = session.get(f"{base_url}/kit/kit.js", timeout=3)
                self.assertEqual(r_uikit_js.status_code, 200)
                self.assertIn("javascript", r_uikit_js.headers.get("Content-Type", ""))

                r_demo = session.get(f"{base_url}/kit/demo.html", timeout=3)
                self.assertEqual(r_demo.status_code, 200)
                self.assertIn("text/html", r_demo.headers.get("Content-Type", ""))

                r_css = session.get(f"{base_url}/styles.css", timeout=3)
                self.assertEqual(r_css.status_code, 200)
                self.assertIn("text/css", r_css.headers.get("Content-Type", ""))

                r_js = session.get(f"{base_url}/app.js", timeout=3)
                self.assertEqual(r_js.status_code, 200)
                self.assertIn("javascript", r_js.headers.get("Content-Type", ""))

                # 测试目录穿越拦截
                r_traversal = session.get(f"{base_url}/..%2fstep02_server.py", timeout=3)
                self.assertEqual(r_traversal.status_code, 403)
            finally:
                shutdown_server(server)

    def test_edge_cmd_builder_and_detection(self):
        edge_path = find_edge_executable()
        self.assertIsNotNone(edge_path, "Windows 环境应能探测到 Microsoft Edge")
        self.assertTrue(os.path.isfile(edge_path))

        cmd = build_edge_app_cmd(
            url="http://127.0.0.1:18888/",
            profile_dir=r"C:\Temp\edge_profile",
            width=1280,
            height=800,
            edge_path=edge_path,
        )
        self.assertEqual(cmd[0], edge_path)
        self.assertIn("--app=http://127.0.0.1:18888/", cmd)
        self.assertIn(r"--user-data-dir=C:\Temp\edge_profile", cmd)
        self.assertIn("--window-size=1280,800", cmd)

    def test_main_help_flags(self):
        main_py = os.path.join(ROOT_DIR, "main.py")
        res_gui = subprocess.run(
            [sys.executable, main_py, "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=5,
        )
        self.assertEqual(res_gui.returncode, 0)
        self.assertIn("--no-browser", res_gui.stdout)
        self.assertIn("--cli", res_gui.stdout)

        res_cli = subprocess.run(
            [sys.executable, main_py, "--cli", "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=5,
        )
        self.assertEqual(res_cli.returncode, 0)
        self.assertIn("--filter", res_cli.stdout)
        self.assertIn("--skip-ping", res_cli.stdout)

    def test_wait_until_clients_gone_exits_after_grace(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            manager = SpeedtestSessionManager(
                find_core_fn=lambda: "mock-mihomo.exe",
                find_config_dir_fn=lambda: tmp_dir,
                load_proxies_fn=lambda _d: ([], os.path.join(tmp_dir, "clash-verge.yaml")),
            )
            server = create_server(port=0, manager=manager)
            try:
                q = manager.subscribe()
                manager.unsubscribe(q)
                _wait_until_clients_gone(server, disconnect_grace_sec=0.05, initial_connect_timeout_sec=1.0)
            finally:
                shutdown_server(server)


if __name__ == "__main__":
    unittest.main()
