import os
import sys
import unittest

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SRC_DIR = os.path.join(ROOT_DIR, "02_src")
sys.path.insert(0, ROOT_DIR)
sys.path.insert(0, SRC_DIR)

from utils.detector import find_mihomo_core, find_verge_config_dir, load_verge_proxies
from utils.core_runner import IsolatedMihomoRunner
from utils.benchmark import test_download_speed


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

        runner = IsolatedMihomoRunner(
            core_path=core,
            config_dir=config_dir,
            proxies=proxies[:2],
            mixed_port=27899,
            controller_port=29099,
            secret="test-unit-token",
        )
        try:
            runner.start(timeout_sec=5.0)
            # Test proxy switch
            success = runner.select_proxy(proxies[0]["name"])
            self.assertTrue(success, "Should successfully switch proxy")
        finally:
            runner.stop()
            self.assertFalse(os.path.exists(runner.temp_config_path), "Temp config should be removed")


if __name__ == "__main__":
    unittest.main()
