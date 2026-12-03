"""从独立工作目录验证开发版 EXE 回环启动、静态资源和正常退出。"""

import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import requests


def verify(executable):
    """用空配置用户目录启动成品，仅访问 127.0.0.1。"""
    temp_root = Path(__file__).resolve().parents[1] / "04_runs" / "windows_build" / "temp"
    temp_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="smoke-", dir=temp_root) as folder:
        root = Path(folder)
        roaming, local = root / "roaming", root / "local"
        roaming.mkdir()
        local.mkdir()
        env = {**os.environ, "APPDATA": str(roaming), "LOCALAPPDATA": str(local),
               "USERPROFILE": folder, "TEMP": folder, "TMP": folder}
        env.pop("MIHOMO_CORE_PATH", None)
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        origin = f"http://127.0.0.1:{port}"
        process = subprocess.Popen([str(executable), "--no-browser", "--port", str(port)],
                                   cwd=folder, env=env, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            with requests.Session() as session:
                session.trust_env = False
                deadline = time.monotonic() + 20
                while time.monotonic() < deadline and process.poll() is None:
                    try:
                        page = session.get(origin + "/", timeout=1)
                        break
                    except requests.RequestException:
                        time.sleep(0.15)
                else:
                    raise RuntimeError(f"EXE 未启动回环服务，退出状态 {process.poll()}")
                if page.status_code != 200 or "Clash 带宽测速" not in page.text:
                    raise RuntimeError("EXE 回环首页校验失败")
                script = session.get(origin + "/app.js", timeout=3)
                if script.status_code != 200 or "EventSource" not in script.text:
                    raise RuntimeError("EXE 静态资源校验失败")
                reply = session.post(origin + "/api/shutdown", headers={"Origin": origin}, json={}, timeout=3)
                if reply.status_code != 200 or reply.json().get("ok") is not True:
                    raise RuntimeError("EXE 不接受正常退出请求")
                if process.wait(timeout=8) != 0:
                    raise RuntimeError("EXE 退出状态异常")
        finally:
            if process.poll() is None:
                # PyInstaller 单文件引导器还会启动一个子进程。
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], timeout=5, check=False,
                               capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
                process.wait(timeout=5)
        print("EXE 回环启动、静态资源与正常退出验收通过")


if __name__ == "__main__":
    verify(Path(sys.argv[1]).resolve(strict=True))
