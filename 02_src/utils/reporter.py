import os
import json
from typing import List, Dict, Any
from rich.console import Console
from rich.table import Table
from rich import box


def print_results_table(results: List[Dict[str, Any]]) -> None:
    """Print results in a formatted Rich table sorted by download speed descending."""
    console = Console()

    # Sort: SUCCESS first sorted by speed_mb_s desc, then errors
    sorted_results = sorted(
        results,
        key=lambda x: (1 if x.get("status") == "SUCCESS" else 0, x.get("speed_mb_s", 0.0)),
        reverse=True,
    )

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
    table.add_column("下载速度 (MB/s)", justify="right", style="bold green", width=16)
    table.add_column("带宽速率 (Mbps)", justify="right", style="bold yellow", width=16)
    table.add_column("状态", justify="center", width=10)

    for idx, item in enumerate(sorted_results, 1):
        status = item.get("status", "UNKNOWN")
        speed_mb = item.get("speed_mb_s", 0.0)
        speed_mbps = item.get("speed_mbps", 0.0)
        delay = item.get("delay_ms")
        ttfb = item.get("ttfb_ms", 0)

        delay_str = f"{delay} ms" if delay is not None else "--"
        ttfb_str = f"{ttfb} ms" if ttfb and status == "SUCCESS" else "--"

        if status == "SUCCESS":
            status_str = "[green]正常[/green]"
            # Highlight top speed
            if speed_mb >= 5.0:
                speed_str = f"[bold green]{speed_mb:.2f} MB/s[/bold green]"
                mbps_str = f"[bold green]{speed_mbps:.2f} Mbps[/bold green]"
            elif speed_mb >= 1.0:
                speed_str = f"[green]{speed_mb:.2f} MB/s[/green]"
                mbps_str = f"[yellow]{speed_mbps:.2f} Mbps[/yellow]"
            else:
                speed_str = f"[dim]{speed_mb:.2f} MB/s[/dim]"
                mbps_str = f"[dim]{speed_mbps:.2f} Mbps[/dim]"
        elif "已略过" in status:
            status_str = "[dim]略过[/dim]"
            speed_str = "[dim]--[/dim]"
            mbps_str = "[dim]--[/dim]"
        else:
            status_str = f"[red]{status}[/red]"
            speed_str = "[dim]0.00 MB/s[/dim]"
            mbps_str = "[dim]0.00 Mbps[/dim]"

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


def export_markdown_report(results: List[Dict[str, Any]], export_path: str) -> None:
    """Export benchmark results to Markdown report."""
    sorted_results = sorted(
        results,
        key=lambda x: (1 if x.get("status") == "SUCCESS" else 0, x.get("speed_mb_s", 0.0)),
        reverse=True,
    )

    lines = [
        "# Clash Verge 节点带宽与真实下载速度测速报告\n",
        f"测试节点总数: {len(results)}\n",
        "| 排名 | 节点名称 | 类型 | Ping延迟 | TTFB | 下载速度 (MB/s) | 带宽速率 (Mbps) | 状态 |",
        "| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]

    for idx, item in enumerate(sorted_results, 1):
        status = item.get("status", "UNKNOWN")
        speed_mb = item.get("speed_mb_s", 0.0)
        speed_mbps = item.get("speed_mbps", 0.0)
        delay = item.get("delay_ms")
        ttfb = item.get("ttfb_ms", 0)

        delay_str = f"{delay} ms" if delay is not None else "--"
        ttfb_str = f"{ttfb} ms" if ttfb and status == "SUCCESS" else "--"

        lines.append(
            f"| {idx} | {item.get('name')} | {item.get('type')} | {delay_str} | {ttfb_str} | {speed_mb:.2f} | {speed_mbps:.2f} | {status} |"
        )

    os.makedirs(os.path.dirname(os.path.abspath(export_path)), exist_ok=True)
    with open(export_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
