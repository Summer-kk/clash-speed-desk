import os
import sys
import unittest
from unittest.mock import Mock, patch

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SRC_DIR = os.path.join(ROOT_DIR, "02_src")
sys.path.insert(0, ROOT_DIR)
sys.path.insert(0, SRC_DIR)

from utils.detector import find_mihomo_core, find_verge_config_dir, load_verge_proxies
from utils.core_runner import IsolatedMihomoRunner
from utils.benchmark import test_download_speed
from utils.egress import node_endpoint
import s01_speedtest


class TestCliOffline(unittest.TestCase):
    """检查失败节点与正常节点的 CLI 隔离。"""

    def test_switch_failure_does_not_download(self):
        nodes = [{"name": "失败节点", "type": "socks5"}, {"name": "下一节点", "type": "socks5"}]
        runner = Mock()
        runner.select_proxy.side_effect = [False, True]
        download = Mock(return_value={"status": "SUCCESS"})
        with patch.multiple(
            s01_speedtest, find_mihomo_core=lambda: "fake.exe", find_verge_config_dir=lambda: ".",
            load_verge_proxies=lambda _: (nodes, "fixture.yaml"), IsolatedMihomoRunner=lambda **_: runner,
            test_download_speed=download, print_results_table=lambda _: None,
        ):
            results = s01_speedtest.run_speedtest(skip_ping=True)
        self.assertEqual([item["status"] for item in results], ["SWITCH_FAILED", "SUCCESS"])
        download.assert_called_once()
        self.assertIsNone(download.call_args.kwargs["verify_path"])


@unittest.skipUnless(os.environ.get("CLASH_RUN_LIVE_TESTS") == "1", "实机检查需要显式授权")
class TestClashSpeedtest(unittest.TestCase):
    def test_detector(self):
        try:
            core = find_mihomo_core()
            config_dir = find_verge_config_dir()
        except FileNotFoundError as e:
            self.skipTest(f"当前环境未安装 Clash Verge，跳过实机配置探测: {e}")

        self.assertTrue(os.path.exists(core), f"Core binary must exist: {core}")
        self.assertTrue(os.path.isdir(config_dir), f"Config dir must exist: {config_dir}")

        proxies, cfg_path = load_verge_proxies(config_dir)
        self.assertTrue(os.path.exists(cfg_path), f"Config file must exist: {cfg_path}")
        self.assertGreater(len(proxies), 0, "Should load at least one proxy node")

    def test_isolated_core_runner(self):
        try:
            core = find_mihomo_core()
            config_dir = find_verge_config_dir()
            proxies, _ = load_verge_proxies(config_dir)
        except FileNotFoundError as e:
            self.skipTest(f"当前环境未安装 Clash Verge，跳过实机核心启动测试: {e}")

        eligible = [node for node in proxies if node_endpoint(node) is not None]
        if not eligible:
            self.skipTest("配置中没有可验证的公网 IPv4 HTTP/SOCKS5 节点")
        runner = IsolatedMihomoRunner(
            core_path=core,
            config_dir=config_dir,
            proxies=eligible[:1],
            strict_egress=True,
        )
        try:
            runner.start(timeout_sec=5.0)
            # Test proxy switch
            success = runner.select_proxy(eligible[0]["name"])
            self.assertTrue(success, "Should successfully switch proxy")
        finally:
            runner.stop()
            self.assertFalse(os.path.exists(runner.temp_config_path), "Temp config should be removed")


if __name__ == "__main__":
    unittest.main()
