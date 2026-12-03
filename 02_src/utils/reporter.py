"""格式化测速结果并导出 Markdown 报告。"""

import os
import json
import sys
import tempfile
from typing import List, Dict, Any
from rich.console import Console
from rich.table import Table
from rich import box
from rich.markup import escape


if getattr(sys, "frozen", False):
    DEFAULT_EXPORT_PATH = os.path.join(os.path.dirname(sys.executable), "speedtest_report.md")
else:
    DEFAULT_EXPORT_PATH = os.path.abspath(os.path.join(
        os.path.dirname(__file__), "..", "..", "04_runs", "speedtest", "results", "speedtest_report.md"
    ))


def sort_results(results):
    """完整采样及短样本依次按速度排序。"""
    priority = {"SUCCESS": 2, "SHORT_SAMPLE": 1}
    return sorted(results, key=lambda item: (
        priority.get(item.get("status"), 0), float(item.get("speed_mb_s", 0.0)),
    ), reverse=True)


def _short_sample_details(item) -> str:
    """以原始字节数与采样时长说明短样本。"""
    return f"短样本（{item['downloaded_bytes']:,} B，{item['duration_s']:.3f} s）"


def print_results_table(results: List[Dict[str, Any]]) -> None:
    """Print results in a formatted Rich table sorted by download speed descending."""
    console = Console()

    # Sort: SUCCESS first sorted by speed_mb_s desc, then errors
    sorted_results = sort_results(results)

    table = Table(
        title="Clash Verge 节点带宽（真实下载速度）测试榜单",
        box=box.ROUNDED,
        header_style="bold magenta",
        title_style="bold cyan",
    )

    table.add_column("排名", justify="right", style="cyan", width=5)
    table.add_column("节点名称", justify="left", style="white", min_width=18)
    table.add_column("类型", justify="center", style="dim", width=8)
    table.add_column("延时", justify="right", width=9)
    table.add_column("首包TTFB", justify="right", width=9)
    table.add_column("下载速度 (MiB/s)", justify="right", style="bold green", width=16)
    table.add_column("带宽速率 (Mbps)", justify="right", style="bold yellow", width=16)
    table.add_column("状态", justify="center", width=18)

    for idx, item in enumerate(sorted_results, 1):
        status = item.get("status", "UNKNOWN")
        speed_mb = item.get("speed_mb_s", 0.0)
        speed_mbps = item.get("speed_mbps", 0.0)
        delay = item.get("delay_ms")
        ttfb = item.get("ttfb_ms", 0)

        delay_str = f"{delay} ms" if delay is not None else "--"
        ttfb_str = f"{ttfb} ms" if ttfb and status in ("SUCCESS", "SHORT_SAMPLE") else "--"

        if status == "SUCCESS":
            status_str = "[green]正常[/green]"
            # Highlight top speed
            if speed_mb >= 5.0:
                speed_str = f"[bold green]{speed_mb:.2f} MiB/s[/bold green]"
                mbps_str = f"[bold green]{speed_mbps:.2f} Mbps[/bold green]"
            elif speed_mb >= 1.0:
                speed_str = f"[green]{speed_mb:.2f} MiB/s[/green]"
                mbps_str = f"[yellow]{speed_mbps:.2f} Mbps[/yellow]"
            else:
                speed_str = f"[dim]{speed_mb:.2f} MiB/s[/dim]"
                mbps_str = f"[dim]{speed_mbps:.2f} Mbps[/dim]"
        elif status == "SHORT_SAMPLE":
            status_str = f"[yellow]{_short_sample_details(item)}[/yellow]"
            speed_str = f"{speed_mb:.2f} MiB/s"
            mbps_str = f"{speed_mbps:.2f} Mbps"
        elif "已略过" in status:
            status_str = "[dim]略过[/dim]"
            speed_str = "[dim]--[/dim]"
            mbps_str = "[dim]--[/dim]"
        else:
            reason = item.get("reason") or status
            status_str = f"[red]{escape(str(reason))}[/red]"
            speed_str = mbps_str = "[dim]--[/dim]"

        table.add_row(
            str(idx),
            item.get("name", "Unknown"),
            item.get("type", "unknown"),
            delay_str,
            ttfb_str,
            speed_str,
            mbps_str,
            status_str,
        )

    console.print()
    console.print(table)
    console.print()


def _markdown_cell(value) -> str:
    """保留表格结构并转义输入中的 Markdown 和 HTML 字符。"""
    text = str(value or "").replace("\\", "\\\\").replace("|", "\\|")
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\r", " ").replace("\n", " ")


def export_markdown_report(results: List[Dict[str, Any]], export_path: str, *, overwrite: bool = False) -> None:
    """Export benchmark results to Markdown report."""
    sorted_results = sort_results(results)

    lines = [
        "# Clash Verge 节点带宽与真实下载速度测速报告\n",
        f"测试节点总数: {len(results)}\n",
        "| 排名 | 节点名称 | 类型 | Ping延迟 | TTFB | 下载速度 (MiB/s) | 带宽速率 (Mbps) | 状态 |",
        "| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]

    for idx, item in enumerate(sorted_results, 1):
        status = item.get("status", "UNKNOWN")
        speed_mb = item.get("speed_mb_s", 0.0)
        speed_mbps = item.get("speed_mbps", 0.0)
        delay = item.get("delay_ms")
        ttfb = item.get("ttfb_ms", 0)

        delay_str = f"{delay} ms" if delay is not None else "--"
        has_sample = status in ("SUCCESS", "SHORT_SAMPLE")
        ttfb_str = f"{ttfb} ms" if ttfb and has_sample else "--"

        speed_text = f"{speed_mb:.2f}" if has_sample else "--"
        mbps_text = f"{speed_mbps:.2f}" if has_sample else "--"
        description = _short_sample_details(item) if status == "SHORT_SAMPLE" else item.get("reason") or status
        cells = (idx, item.get("name"), item.get("type"), delay_str, ttfb_str, speed_text, mbps_text, description)
        lines.append("| " + " | ".join(_markdown_cell(value) for value in cells) + " |")

    export_path = os.path.abspath(export_path)
    directory = os.path.dirname(export_path)
    os.makedirs(directory, exist_ok=True)
    pending = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory,
                                         prefix=".speedtest-", suffix=".tmp", delete=False) as out:
            pending = out.name
            out.write("\n".join(lines) + "\n")
            out.flush()
            os.fsync(out.fileno())
        if overwrite:
            os.replace(pending, export_path)
        else:
            # 目标已存在时，创建硬链接会失败并保留原报告。
            os.link(pending, export_path)
    finally:
        if pending is not None:
            try:
                os.remove(pending)
            except FileNotFoundError:
                pass
