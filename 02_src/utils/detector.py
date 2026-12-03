"""本地 Mihomo 核心探测、Clash Verge 配置读取与多源节点解析模块。"""

import os
import shutil
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

import requests
from ruamel.yaml import YAML

MAX_CONFIG_BYTES = 5 * 1024 * 1024  # 5 MB

DEFAULT_CORE_PATHS = [
    r"C:\Program Files\Clash Verge\verge-mihomo.exe",
    r"C:\Program Files\Clash Verge\verge-mihomo-alpha.exe",
    r"C:\Program Files\Clash Verge\clash-meta.exe",
    r"C:\Program Files\Clash Verge\clash.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Programs\mihomo-party\resources\sidecar\mihomo.exe"),
    os.path.expandvars(r"%ProgramFiles%\Mihomo Party\resources\sidecar\mihomo.exe"),
    os.path.expandvars(r"%LOCALAPPDATA%\Programs\FlClash\FlClashCore.exe"),
]

DEFAULT_CONFIG_DIRS = [
    os.path.expandvars(r"%APPDATA%\io.github.clash-verge-rev.clash-verge-rev"),
    os.path.expandvars(r"%APPDATA%\clash-verge"),
]


def find_mihomo_core() -> str:
    """按环境变量、PATH、常见客户端安装目录顺序探测 Mihomo 核心路径。"""
    env_core = os.environ.get("MIHOMO_CORE_PATH", "").strip()
    if env_core and os.path.isfile(env_core):
        return env_core

    for exe_name in ("verge-mihomo", "mihomo", "clash-meta", "clash"):
        found = shutil.which(exe_name)
        if found and os.path.isfile(found):
            return found

    for path in DEFAULT_CORE_PATHS:
        if path and os.path.isfile(path):
            return path

    raise FileNotFoundError(
        "未找到 Mihomo / Clash 核心程序，请安装 Clash Verge 或设置环境变量 MIHOMO_CORE_PATH。"
    )


def find_verge_config_dir() -> str:
    """探测本机 Clash Verge 配置目录。"""
    for path in DEFAULT_CONFIG_DIRS:
        if path and os.path.isdir(path):
            return path
    raise FileNotFoundError("未找到本机 Clash Verge 配置目录。")


def load_verge_proxies(config_dir: Optional[str] = None) -> Tuple[List[Dict[str, Any]], str]:
    """从当前激活的 clash-verge.yaml 读取节点列表。"""
    if not config_dir:
        config_dir = find_verge_config_dir()

    config_path = os.path.join(config_dir, "clash-verge.yaml")
    if not os.path.isfile(config_path):
        raise FileNotFoundError(f"未找到配置文件: {config_path}")

    return load_proxies_from_file(config_path), config_path


def load_proxies_from_file(config_path: str) -> List[Dict[str, Any]]:
    """限量读取本地配置，解析错误不回显输入。"""
    try:
        with open(config_path, "rb") as source:
            raw = source.read(MAX_CONFIG_BYTES + 1)
    except OSError:
        raise ValueError("无法读取配置文件，请检查文件及访问权限") from None
    if len(raw) > MAX_CONFIG_BYTES:
        raise ValueError("配置文件超过 5 MB 大小限制")
    try:
        return parse_proxies_from_yaml_text(raw.decode("utf-8-sig"))
    except UnicodeDecodeError:
        raise ValueError("配置文件必须使用 UTF-8 编码") from None


def parse_proxies_from_yaml_text(yaml_text: str) -> List[Dict[str, Any]]:
    """从 Clash YAML 文本中安全解析并校验代理节点列表。"""
    if not isinstance(yaml_text, str) or not yaml_text.strip():
        raise ValueError("YAML 配置内容为空")

    if len(yaml_text.encode("utf-8", errors="ignore")) > MAX_CONFIG_BYTES:
        raise ValueError("配置文件超过 5 MB 大小限制")

    yaml = YAML(typ="safe")
    try:
        data = yaml.load(yaml_text)
    except Exception as e:
        mark = getattr(e, "problem_mark", None)
        location = f"（第 {mark.line + 1} 行，第 {mark.column + 1} 列）" if mark is not None else ""
        raise ValueError(f"YAML 解析失败{location}，请检查配置格式") from None

    if not isinstance(data, dict):
        raise ValueError("配置格式无效：仅支持 Clash YAML 对象格式")

    raw_proxies = data.get("proxies")
    if not isinstance(raw_proxies, list) or not raw_proxies:
        raise ValueError("未在配置中找到有效的 proxies 节点列表")

    names = set()
    proxies = []
    for index, node in enumerate(raw_proxies, 1):
        if not isinstance(node, dict):
            raise ValueError(f"第 {index} 个代理节点必须是对象")
        for key in ("name", "type"):
            value = node.get(key)
            if not isinstance(value, str) or not value.strip() or value != value.strip():
                raise ValueError(f"第 {index} 个代理节点的 {key} 字段无效")
        name = node["name"]
        if name in names:
            raise ValueError(f"第 {index} 个代理节点名称与前面的节点重复")
        names.add(name)
        # Mihomo 直连条目没有代理服务器，不能作为代理节点测速。
        if node["type"] == "direct":
            continue
        server = node.get("server")
        if not isinstance(server, str) or not server or server != server.strip():
            raise ValueError(f"第 {index} 个代理节点的 server 字段无效")
        port = node.get("port")
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError(f"第 {index} 个代理节点的 port 必须为 1 到 65535 的整数")
        proxies.append(node)
    if not proxies:
        raise ValueError("配置中只有直连条目，没有代理节点")
    return proxies


def fetch_proxies_from_url(
    url: str,
    timeout_sec: float = 12.0,
    max_bytes: int = MAX_CONFIG_BYTES,
) -> List[Dict[str, Any]]:
    """从远程 HTTP/HTTPS Clash 订阅链接在内存中拉取并解析节点列表（不落盘）。"""
    if not isinstance(url, str):
        raise ValueError("订阅链接必须为文本")
    clean_url = url.strip()
    try:
        parsed = urllib.parse.urlparse(clean_url)
    except ValueError:
        raise ValueError("订阅链接格式无效") from None
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValueError("订阅链接无效：仅支持 http:// 或 https:// 协议")

    try:
        with requests.Session() as session:
            with session.get(
                clean_url,
                headers={"User-Agent": "Clash.Meta/v1.19"},
                timeout=timeout_sec,
                stream=True,
            ) as resp:
                if resp.status_code != 200:
                    raise ValueError(f"订阅拉取失败：服务器返回 HTTP {resp.status_code}")

                chunks: List[bytes] = []
                total = 0
                for chunk in resp.iter_content(chunk_size=65536):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError("订阅响应体超过 5 MB 大小限制")
                    chunks.append(chunk)
    except ValueError:
        raise
    except requests.exceptions.Timeout as e:
        raise ValueError("拉取订阅超时，请检查网络连接") from e
    except Exception as e:
        # 避免在报错中回显完整订阅链接与查询 Token
        raise ValueError(f"拉取订阅失败: {type(e).__name__}") from e

    try:
        raw_text = b"".join(chunks).decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("订阅内容必须使用 UTF-8 编码") from None
    return parse_proxies_from_yaml_text(raw_text)
