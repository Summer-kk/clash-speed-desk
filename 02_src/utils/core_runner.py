"""独立 Mihomo 核心隔离运行器模块。"""

import atexit
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
from typing import Any, Dict, List, Optional

import requests
from ruamel.yaml import YAML


def find_free_port() -> int:
    """探测并返回本机 127.0.0.1 上的可用空闲端口。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class IsolatedMihomoRunner:
    """在独立端口和临时配置下管理 Mihomo 测试子进程。"""

    def __init__(
        self,
        core_path: str,
        config_dir: str,
        proxies: List[Dict[str, Any]],
        mixed_port: int = 27897,
        controller_port: int = 29097,
        secret: str = "speedtest-token",
    ):
        """初始化隔离测试核心配置与清理钩子。"""
        self.core_path = core_path
        self.config_dir = config_dir
        self.proxies = proxies
        self.mixed_port = mixed_port
        self.controller_port = controller_port
        self.secret = secret
        self.proc = None
        if getattr(sys, "frozen", False):
            temp_dir = tempfile.gettempdir()
        else:
            temp_dir = os.path.abspath(
                os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "01_inputs")
            )
        self.temp_config_path = os.path.abspath(
            os.path.join(temp_dir, f"temp_mihomo_speedtest_{self.controller_port}.yaml")
        )

        self._session = requests.Session()
        # 绕过系统代理，避免访问本地 127.0.0.1 控制接口被劫持
        self._session.trust_env = False

        atexit.register(self.stop)

    @property
    def api_url(self) -> str:
        """返回 RESTful 控制接口基础地址。"""
        return f"http://127.0.0.1:{self.controller_port}"

    @property
    def proxy_url(self) -> str:
        """返回本地混合代理地址。"""
        return f"http://127.0.0.1:{self.mixed_port}"

    @property
    def headers(self) -> dict:
        """返回控制接口鉴权请求头。"""
        return {"Authorization": f"Bearer {self.secret}"}

    def start(self, timeout_sec: float = 8.0) -> None:
        """生成独立临时配置并启动 Mihomo 核心进程。"""
        test_config = {
            "mixed-port": self.mixed_port,
            "mode": "global",
            "log-level": "error",
            "allow-lan": False,
            "ipv6": False,
            "external-controller": f"127.0.0.1:{self.controller_port}",
            "secret": self.secret,
            "proxies": self.proxies,
        }

        os.makedirs(os.path.dirname(self.temp_config_path), exist_ok=True)
        yaml = YAML(typ="safe")
        with open(self.temp_config_path, "w", encoding="utf-8") as f:
            yaml.dump(test_config, f)

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.proc = subprocess.Popen(
            [self.core_path, "-f", self.temp_config_path, "-d", self.config_dir],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )

        if self._session is None:
            self._session = requests.Session()
            self._session.trust_env = False

        # 等待本地控制端口就绪
        start_t = time.monotonic()
        while time.monotonic() - start_t < timeout_sec:
            if self.proc.poll() is not None:
                raise RuntimeError(f"Mihomo core exited prematurely with code {self.proc.returncode}")
            try:
                r = self._session.get(f"{self.api_url}/version", headers=self.headers, timeout=0.8)
                if r.status_code == 200:
                    return
            except Exception:
                time.sleep(0.25)

        self.stop()
        raise TimeoutError("Mihomo core failed to start and respond within timeout.")

    def select_proxy(self, proxy_name: str) -> bool:
        """切换 GLOBAL 策略组到指定节点。"""
        try:
            r = self._session.put(
                f"{self.api_url}/proxies/GLOBAL",
                headers=self.headers,
                json={"name": proxy_name},
                timeout=2.0,
            )
            return r.status_code in (200, 204)
        except Exception:
            return False

    def query_delay(
        self,
        proxy_name: str,
        test_url: str = "http://www.gstatic.com/generate_204",
        timeout_ms: int = 4000,
    ) -> Optional[int]:
        """通过 Mihomo 控制接口测试节点连通延时。"""
        try:
            encoded_name = urllib.parse.quote(proxy_name)
            params = {"url": test_url, "timeout": timeout_ms}
            r = self._session.get(
                f"{self.api_url}/proxies/{encoded_name}/delay",
                headers=self.headers,
                params=params,
                timeout=(timeout_ms / 1000.0) + 1.0,
            )
            if r.status_code == 200:
                return r.json().get("delay")
        except Exception:
            pass
        return None

    def stop(self) -> None:
        """安全终止 Mihomo 子进程、删除临时配置并注销退出钩子。"""
        if self.proc:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=2)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
            self.proc = None

        if os.path.exists(self.temp_config_path):
            try:
                os.remove(self.temp_config_path)
            except Exception:
                pass

        if self._session is not None:
            try:
                self._session.close()
            except Exception:
                pass
            self._session = None

        try:
            atexit.unregister(self.stop)
        except Exception:
            pass
