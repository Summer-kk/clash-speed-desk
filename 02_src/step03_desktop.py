"""现代磨砂桌面窗口启动器，基于本地服务与 Edge 独立应用模式。"""

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from typing import List, Optional

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.abspath(os.path.join(SRC_DIR, ".."))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from step02_server import create_server, shutdown_server


def find_edge_executable() -> Optional[str]:
    """探测本地 Microsoft Edge 可执行文件路径。"""
    candidates = [
        os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
        os.path.join(os.environ.get("ProgramFiles", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    which_edge = shutil.which("msedge") or shutil.which("msedge.exe")
    return which_edge


def build_edge_app_cmd(
    url: str,
    profile_dir: Optional[str] = None,
    width: int = 1220,
    height: int = 840,
    edge_path: Optional[str] = None,
) -> List[str]:
    """构造 Edge 独立应用窗口（无地址栏）启动参数列表。"""
    exe = edge_path or find_edge_executable()
    if not exe:
        raise FileNotFoundError("未找到 Microsoft Edge 可执行文件")

    user_data_dir = profile_dir or os.path.join(tempfile.gettempdir(), "clash_speed_edge_profile")
    return [
        exe,
        f"--app={url}",
        f"--user-data-dir={user_data_dir}",
        f"--window-size={width},{height}",
        "--disable-extensions",
        "--no-first-run",
        "--no-default-browser-check",
    ]


def _wait_until_clients_gone(
    server,
    disconnect_grace_sec: float = 5.0,
    initial_connect_timeout_sec: float = 30.0,
) -> None:
    """在托管窗口退出后等待所有前端连接断开，超时后自动结束服务防后台驻留。"""
    started_at = time.monotonic()
    while not server.shutdown_event.is_set():
        idle_sec = server.manager.idle_seconds_after_disconnect()
        if idle_sec is not None and idle_sec >= disconnect_grace_sec:
            break
        if not server.manager.has_ever_connected() and (time.monotonic() - started_at) >= initial_connect_timeout_sec:
            break
        server.shutdown_event.wait(timeout=0.5)


def launch_desktop_app(
    port: int = 0,
    open_browser: bool = True,
    width: int = 1220,
    height: int = 840,
) -> None:
    """启动本地测速服务并拉起独立桌面窗口，退出时自动释放测试核心。"""
    server = create_server(host="127.0.0.1", port=port)
    bound_host, bound_port = server.server_address
    url = f"http://{bound_host}:{bound_port}/"

    server_thread = threading.Thread(
        target=server.serve_forever,
        name="speedtest-http-server",
        daemon=True,
    )
    server_thread.start()

    print(f"[Clash 带宽测速] 本地服务已启动: {url}", flush=True)

    proc: Optional[subprocess.Popen] = None
    try:
        if not open_browser:
            print("[Clash 带宽测速] 仅服务模式运行中（按 Ctrl+C 退出）...", flush=True)
            while not server.shutdown_event.is_set():
                server.shutdown_event.wait(timeout=0.5)
            return

        edge_path = find_edge_executable()
        if edge_path:
            profile_dir = os.path.join(tempfile.gettempdir(), "clash_speed_edge_profile")
            os.makedirs(profile_dir, exist_ok=True)
            cmd = build_edge_app_cmd(
                url=url,
                profile_dir=profile_dir,
                width=width,
                height=height,
                edge_path=edge_path,
            )
            started_at = time.monotonic()
            proc = subprocess.Popen(cmd)

            while not server.shutdown_event.is_set():
                ret = proc.poll()
                if ret is not None:
                    # 若被已有 Edge 进程接管导致 2 秒内秒退，在前端断连或未连入超时后自动回收服务
                    if time.monotonic() - started_at < 2.0:
                        print(
                            f"[Clash 带宽测速] 窗口已交由现有 Edge 实例托管，请访问: {url}",
                            flush=True,
                        )
                        _wait_until_clients_gone(server)
                    break
                server.shutdown_event.wait(timeout=0.35)
        else:
            print("[Clash 带宽测速] 未检测到 Edge，改用系统默认浏览器打开...", flush=True)
            webbrowser.open(url)
            _wait_until_clients_gone(server)

    except KeyboardInterrupt:
        print("\n[Clash 带宽测速] 收到中断信号，正在清理资源...", flush=True)
    finally:
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass
        shutdown_server(server)
        print("[Clash 带宽测速] 服务已安全退出。", flush=True)
