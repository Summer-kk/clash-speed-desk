#!/usr/bin/env python3
"""
Clash Verge 节点带宽与真实下载速度测速工具
默认启动现代磨砂桌面风格桌面界面；传入 --cli 可使用原命令行测速模式。
"""
import argparse
import os
import sys

if sys.platform == "win32":
    for _stream in (sys.stdout, sys.stderr):
        if _stream is not None and hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")

SRC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "02_src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)


def _parse_desktop_args(argv):
    """解析桌面启动模式命令行参数。"""
    parser = argparse.ArgumentParser(
        description="Clash 带宽测速（默认启动现代磨砂桌面界面；使用 --cli --help 查看终端模式参数）"
    )
    parser.add_argument("--gui", action="store_true", help="启动现代磨砂桌面界面（默认行为）")
    parser.add_argument("--port", type=int, default=0, help="指定本地服务端口（默认 0 自动分配空闲端口）")
    parser.add_argument("--no-browser", action="store_true", help="仅启动本地服务与界面，不自动弹窗")
    parser.add_argument("--cli", action="store_true", help="切换到经典终端 CLI 测速模式")
    return parser.parse_args(argv)


if __name__ == "__main__":
    if "--cli" in sys.argv[1:]:
        cli_argv = [arg for arg in sys.argv[1:] if arg != "--cli"]
        sys.argv = [sys.argv[0], *cli_argv]
        from s01_speedtest import parse_args, run_speedtest

        cli_args = parse_args()
        run_speedtest(
            filter_pattern=cli_args.filter,
            size_mb=cli_args.size,
            timeout_sec=cli_args.timeout,
            top_n=cli_args.top,
            skip_ping=cli_args.skip_ping,
            strict_egress=cli_args.strict_egress,
            export_path=cli_args.export,
            config_path=cli_args.config,
            sub_url=cli_args.url,
            overwrite=cli_args.overwrite,
        )
    else:
        desktop_args = _parse_desktop_args(sys.argv[1:])
        from s03_desktop import launch_desktop_app

        launch_desktop_app(
            port=desktop_args.port,
            open_browser=not desktop_args.no_browser,
        )
