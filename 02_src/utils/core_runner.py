"""独立 Mihomo 核心隔离运行器模块。"""

import atexit
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
from typing import Any, Dict, List, Optional

import requests
from ruamel.yaml import YAML

from utils import egress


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
        mixed_port: Optional[int] = None,
        controller_port: Optional[int] = None,
        secret: Optional[str] = None,
        *,
        strict_egress: bool = False,
    ):
        """初始化隔离测试核心配置与清理钩子。"""
        self.core_path = core_path
        self.config_dir = config_dir
        self.proxies = proxies
        self.strict_egress = strict_egress
        self.mixed_port = mixed_port or find_free_port()
        self.controller_port = controller_port or find_free_port()
        while self.controller_port == self.mixed_port:
            self.controller_port = find_free_port()
        self.secret = secret or secrets.token_hex(32)
        self.proc = None
        if getattr(sys, "frozen", False):
            temp_dir = tempfile.gettempdir()
        else:
            temp_dir = os.path.abspath(
                os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "04_runs", "speedtest", "temp")
            )
        self._temp_root = os.path.abspath(temp_dir)
        self._work_dir = None
        self.temp_config_path = None
        self._interface = None
        self._verge = None
        self._endpoints = {}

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
            "bind-address": "127.0.0.1",
            "tun": {"enable": False},
            "dns": {"enable": False},
            "sniffer": {"enable": False},
            "geo-auto-update": False,
            "profile": {"store-selected": False, "store-fake-ip": False},
        }
        if self.strict_egress:
            eligible = [(node, egress.node_endpoint(node)) for node in self.proxies]
            eligible = [(node, endpoint) for node, endpoint in eligible if endpoint is not None]
            if not eligible:
                raise egress.PathBlocked("严格出站验证需要使用公网 IPv4 地址的独立 HTTP 或 SOCKS5 节点")
            self._interface = egress.physical_interface()
            self._verge = egress.read_verge_settings(self.config_dir)
            interface_name = self._interface[0]
            self._endpoints = {node["name"]: endpoint for node, endpoint in eligible}
            test_config["interface-name"] = interface_name
            test_config["proxies"] = [
                {**node, "interface-name": interface_name, "udp": False} for node, _ in eligible
            ]

        os.makedirs(self._temp_root, exist_ok=True)
        self._work_dir = tempfile.mkdtemp(prefix="mihomo-", dir=self._temp_root)
        self.temp_config_path = os.path.join(self._work_dir, "config.yaml")
        yaml = YAML(typ="safe")
        with open(self.temp_config_path, "w", encoding="utf-8") as f:
            yaml.dump(test_config, f)

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        child_env = {key: value for key, value in os.environ.items()
                     if key.lower() not in {"http_proxy", "https_proxy", "all_proxy"}}
        self.proc = subprocess.Popen(
            [os.path.abspath(self.core_path), "-f", self.temp_config_path, "-d", self._work_dir],
            cwd=self._work_dir,
            env=child_env,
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
                    if not self.strict_egress:
                        return
                    response = self._session.get(f"{self.api_url}/configs", headers=self.headers, timeout=0.8)
                    response.raise_for_status()
                    settings = response.json()
                    if (settings.get("mixed-port") != self.mixed_port or settings.get("allow-lan") is not False
                        or settings.get("interface-name") != interface_name or settings.get("tun", {}).get("enable") is not False):
                        raise egress.PathBlocked("独立核心未确认应用隔离配置")
                    return
            except (requests.RequestException, ValueError):
                pass
            time.sleep(0.1)

        self.stop()
        raise TimeoutError("Mihomo core failed to start and respond within timeout.")

    def select_proxy(self, proxy_name: str) -> bool:
        """切换 GLOBAL 策略组到指定节点。"""
        if self.strict_egress and proxy_name not in self._endpoints:
            return False
        try:
            r = self._session.put(
                f"{self.api_url}/proxies/GLOBAL",
                headers=self.headers,
                json={"name": proxy_name},
                timeout=2.0,
            )
            if r.status_code not in (200, 204):
                return False
            current = self._session.get(f"{self.api_url}/proxies/GLOBAL", headers=self.headers, timeout=2.0)
            return current.status_code == 200 and current.json().get("now") == proxy_name
        except Exception:
            return False

    def query_delay(
        self,
        proxy_name: str,
        test_url: str = "http://www.gstatic.com/generate_204",
        timeout_ms: int = 4000,
    ) -> Optional[int]:
        """通过 Mihomo 控制接口测试节点连通延时。"""
        if self.strict_egress and proxy_name not in self._endpoints:
            return None
        try:
            encoded_name = urllib.parse.quote(proxy_name, safe="")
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

    def verify_egress(self, proxy_name: str) -> None:
        """在测速隧道已连接、发送下载请求前校验实际出站。"""
        if self.proc is None or self.proc.poll() is not None or proxy_name not in self._endpoints:
            raise egress.PathBlocked("独立核心或节点连接不可验证")
        egress.verify_egress(self.proc.pid, self._interface, self._endpoints[proxy_name], self._verge)

    def stop(self) -> None:
        """安全终止 Mihomo 子进程、删除临时配置并注销退出钩子。"""
        if self.proc is not None:
            if self.proc.poll() is None:
                try:
                    self.proc.terminate()
                    self.proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait(timeout=2)
            self.proc = None

        if self._work_dir is not None:
            shutil.rmtree(self._work_dir)
            self._work_dir = None

        if self._session is not None:
            self._session.close()
            self._session = None
        atexit.unregister(self.stop)
