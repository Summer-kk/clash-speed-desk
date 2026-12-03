"""通过替身检查下载边界与出站取证，无需实际连接。"""

import io
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from ruamel.yaml import YAML

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "02_src"))

from utils import benchmark, egress
from utils.core_runner import IsolatedMihomoRunner


class TestEgress(unittest.TestCase):
    def test_domain_node_reaches_compatibility_runner_and_strict_mode_blocks(self):
        """域名节点在普通模式进入独立内核，严格模式先拦截。"""
        node = {"name": "sample", "type": "socks5", "server": "proxy.example", "port": 1080}
        with tempfile.TemporaryDirectory() as directory:
            for strict in (False, True):
                with (
                    self.subTest(strict=strict),
                    patch("utils.core_runner.subprocess.Popen") as spawn,
                    patch("utils.egress.physical_interface") as physical,
                ):
                    runner = IsolatedMihomoRunner("fake.exe", directory, [node], 17897, 19097, strict_egress=strict)
                    runner._temp_root = directory
                    spawn.return_value.poll.return_value = None
                    try:
                        with patch.object(runner._session, "get", return_value=Mock(status_code=200)):
                            if strict:
                                with self.assertRaisesRegex(egress.PathBlocked, "严格出站验证"):
                                    runner.start()
                                spawn.assert_not_called()
                            else:
                                runner.start()
                                config_path = pathlib.Path(runner.temp_config_path)
                                config = YAML(typ="safe").load(config_path.read_text(encoding="utf-8"))
                                self.assertEqual(config["proxies"], [node])
                                self.assertEqual(config["tun"], {"enable": False})
                                self.assertNotIn("interface-name", config)
                                self.assertEqual(spawn.call_args.kwargs["cwd"], str(config_path.parent))
                                self.assertNotEqual(config_path.parent, pathlib.Path(directory))
                            physical.assert_not_called()
                    finally:
                        runner.stop()

    def test_unverified_tunnel_does_not_send_download_request(self):
        with patch("utils.benchmark.http.client.HTTPSConnection") as connection:
            verify = Mock(side_effect=egress.PathBlocked("证据不足"))
            result = benchmark.test_download_speed("http://127.0.0.1:2080", verify_path=verify)
            conn = connection.return_value
            conn.connect.assert_called_once()
            conn.request.assert_not_called()
            conn.close.assert_called_once()
        self.assertEqual((result["status"], result["downloaded_bytes"]), ("PATH_BLOCKED", 0))

    def test_route_evidence_and_capture_check(self):
        sockets = b'[{"LocalAddress":"192.168.1.2","LocalPort":55000}]'
        capture = {"metadata": {"sourceIP": "192.168.1.2", "destinationIP": "8.8.8.8", "sourcePort": "55000"}}
        args = (42, ("WLAN", 7, "192.168.1.2"), ("8.8.8.8", 1080), ("fake", "fake"))
        with patch("utils.egress._powershell", return_value=sockets):
            with patch("utils.egress._verge_connections", return_value=[]):
                egress.verify_egress(*args)
            with patch("utils.egress._verge_connections", return_value=[capture]):
                with self.assertRaises(egress.PathBlocked):
                    egress.verify_egress(*args)

    def test_response_type_and_download_cap(self):
        body = io.BytesIO(b"x" * (1024 * 1024 + 65536))
        with patch("utils.benchmark._open_sample") as opener:
            opener.return_value.__enter__.return_value = (200, {"Content-Type": "text/html"}, body)
            invalid = benchmark.test_download_speed(None, size_mb=1)
            self.assertEqual(invalid["status"], "INVALID_RESPONSE")
            self.assertEqual(body.tell(), 0)
            opener.return_value.__enter__.return_value = (200, {"Content-Type": "application/octet-stream"}, body)
            valid = benchmark.test_download_speed(None, size_mb=1)
            self.assertEqual((valid["status"], body.tell()), ("SUCCESS", 1024 * 1024))

    def test_binary_megabytes_and_decimal_megabits(self):
        result = benchmark._build_result("SUCCESS", 1024 * 1024, duration_s=1)
        self.assertEqual((result["speed_mb_s"], result["speed_mbps"]), (1, 8.39))

    def test_progress_at_sampling_deadline_returns_short_sample(self):
        """采样时限前已有正文时保留已测结果。"""
        body = io.BytesIO(b"x" * 524288)
        with (
            patch("utils.benchmark._open_sample") as opener,
            patch("utils.benchmark.time.monotonic", side_effect=[0, 0.1, 0.2, 1.1, 1.1]),
        ):
            opener.return_value.__enter__.return_value = (200, {"Content-Type": "application/octet-stream"}, body)
            result = benchmark.test_download_speed(None, size_mb=1, timeout_sec=1, chunk_size=524288)
        self.assertEqual((result["status"], result["downloaded_bytes"]), ("SHORT_SAMPLE", 524288))
        self.assertEqual(result["reason"], "达到采样时限")
        self.assertGreater(result["speed_mb_s"], 0)
        self.assertGreater(result["duration_s"], 0)

    def test_compatibility_uses_configured_io_timeout(self):
        """兼容模式按用户设定等待，严格模式保持快速探测。"""
        with patch("utils.benchmark._open_sample") as opener:
            opener.return_value.__enter__.return_value = (403, {}, None)
            benchmark.test_download_speed(None, timeout_sec=6)
            self.assertEqual(opener.call_args.args[2], 6)
            benchmark.test_download_speed(None, timeout_sec=6, verify_path=lambda: None)
            self.assertEqual(opener.call_args.args[2], 2)
