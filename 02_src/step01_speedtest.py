import argparse
import re
import sys
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Dict, Any

# Ensure UTF-8 output on Windows consoles
if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# Ensure 02_src and project root are in sys.path
SRC_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.abspath(os.path.join(SRC_DIR, ".."))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TimeRemainingColumn

from utils.detector import (
    fetch_proxies_from_url,
    find_mihomo_core,
    find_verge_config_dir,
    load_verge_proxies,
    parse_proxies_from_yaml_text,
)
from utils.core_runner import IsolatedMihomoRunner
from utils.benchmark import test_download_speed
from utils.reporter import print_results_table, export_markdown_report


def parse_args():
    parser = argparse.ArgumentParser(description="Clash Verge 节点带宽与真实下载速度测速工具")
    parser.add_argument("--filter", "-f", type=str, default="", help="按节点名称关键词或正则筛选测试节点（如 '香港|日本'）")
    parser.add_argument("--size", "-s", type=int, default=5, help="单节点测速下载大小（MB，默认 5MB）")
    parser.add_argument("--timeout", "-t", type=float, default=6.0, help="单节点测速最大超时时间（秒，默认 6.0）")
    parser.add_argument("--top", type=int, default=0, help="仅对延时最低的前 N 个节点进行带宽测速（0 表示测速全部）")
    parser.add_argument("--skip-ping", action="store_true", help="跳过初筛 Ping 延时测试，直接全量测速")
    parser.add_argument("--config", "-c", type=str, default="", help="指定本地 Clash YAML 配置文件路径（可选）")
    parser.add_argument("--url", "-u", type=str, default="", help="指定 Clash 订阅链接（仅内存解析，可选）")
    parser.add_argument("--export", "-e", type=str, default=r"04_delivery/speedtest_report.md", help="输出 Markdown 测速报告路径")
    return parser.parse_args()


def run_speedtest(
    filter_pattern: str = "",
    size_mb: int = 5,
    timeout_sec: float = 6.0,
    top_n: int = 0,
    skip_ping: bool = False,
    export_path: str = r"04_delivery/speedtest_report.md",
    config_path: str = "",
    sub_url: str = "",
):
    console = Console()
    console.print("[bold cyan]>>> Clash Verge 节点带宽（真实下载速率）测试启动[/bold cyan]")

    # 1. 检测本地环境与配置来源
    try:
        core_path = find_mihomo_core()
        console.print(f"[*] 检测到核心: [green]{core_path}[/green]")
        if config_path:
            with open(config_path, "r", encoding="utf-8") as f:
                all_proxies = parse_proxies_from_yaml_text(f.read())
            config_dir = os.path.dirname(core_path) or "."
            console.print(f"[*] 读取本地配置: [green]{config_path}[/green] (共 {len(all_proxies)} 个节点)")
        elif sub_url:
            all_proxies = fetch_proxies_from_url(sub_url)
            config_dir = os.path.dirname(core_path) or "."
            console.print(f"[*] 从订阅链接加载成功 (共 {len(all_proxies)} 个节点)")
        else:
            config_dir = find_verge_config_dir()
            all_proxies, config_file = load_verge_proxies(config_dir)
            console.print(f"[*] 读取到配置: [green]{config_file}[/green] (共 {len(all_proxies)} 个节点)")
    except Exception as e:
        console.print(f"[bold red][!] 环境检测或配置加载失败: {e}[/bold red]")
        sys.exit(1)

    # 2. 筛选节点
    target_proxies = all_proxies
    if filter_pattern:
        regex = re.compile(filter_pattern, re.IGNORECASE)
        target_proxies = [p for p in all_proxies if regex.search(p.get("name", ""))]
        console.print(f"[*] 关键词筛选 '{filter_pattern}' 匹配到 [cyan]{len(target_proxies)}[/cyan] 个节点")

    if not target_proxies:
        console.print("[yellow][!] 没有找到需要测试的节点。[/yellow]")
        return []

    # 3. 启动隔离测试核心
    console.print("[*] 正在启动独立隔离测试核心（端口 27897 / 29097，不影响正常上网）...")
    runner = IsolatedMihomoRunner(
        core_path=core_path,
        config_dir=config_dir,
        proxies=target_proxies,
    )
    try:
        runner.start()
        console.print("[*] [green]独立测试核心已就绪。[/green]")
    except Exception as e:
        console.print(f"[bold red][!] 独立核心启动失败: {e}[/bold red]")
        runner.stop()
        sys.exit(1)

    results: List[Dict[str, Any]] = []

    try:
        # 4. 初筛阶段：延时测试（并发初筛，排除完全断网的节点）
        alive_proxies = []
        if not skip_ping:
            console.print("[*] 正在进行快速可用性初筛（并发检测）...")
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                BarColumn(),
                TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
                console=console,
            ) as progress:
                task = progress.add_task("检测可用性...", total=len(target_proxies))
                
                def check_delay(proxy_dict):
                    p_name = proxy_dict.get("name")
                    d = runner.query_delay(p_name, timeout_ms=2500)
                    return proxy_dict, d

                with ThreadPoolExecutor(max_workers=10) as executor:
                    future_to_proxy = {executor.submit(check_delay, p): p for p in target_proxies}
                    for future in as_completed(future_to_proxy):
                        p, delay = future.result()
                        progress.advance(task)
                        name = p.get("name")
                        if delay is not None and delay > 0:
                            alive_proxies.append((p, delay))
                        else:
                            results.append({
                                "name": name,
                                "type": p.get("type", "unknown"),
                                "delay_ms": None,
                                "status": "TIMEOUT",
                                "speed_mb_s": 0.0,
                                "speed_mbps": 0.0,
                                "ttfb_ms": 0,
                            })

            console.print(f"[*] 可用节点: [green]{len(alive_proxies)}[/green] / {len(target_proxies)} 个")
            # 按延时从低到高排序
            alive_proxies.sort(key=lambda x: x[1])
            if top_n > 0 and len(alive_proxies) > top_n:
                console.print(f"[*] 按照 --top {top_n} 限制，仅测速延时最低的前 {top_n} 个节点")
                skipped_proxies = alive_proxies[top_n:]
                alive_proxies = alive_proxies[:top_n]
                for p, delay in skipped_proxies:
                    results.append({
                        "name": p.get("name"),
                        "type": p.get("type", "unknown"),
                        "delay_ms": delay,
                        "status": "已略过(Top限额)",
                        "speed_mb_s": 0.0,
                        "speed_mbps": 0.0,
                        "ttfb_ms": 0,
                    })
        else:
            alive_proxies = [(p, None) for p in target_proxies]

        # 5. 真实带宽下载测速
        console.print(f"[*] 开始进行真实带宽测速 (单节点测速上限: {size_mb} MB, 最长 {timeout_sec} 秒)...")
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
            TimeRemainingColumn(),
            console=console,
        ) as progress:
            speed_task = progress.add_task("下载测速进行中...", total=len(alive_proxies))
            for p, delay in alive_proxies:
                name = p.get("name")
                progress.update(speed_task, description=f"测速: [cyan]{name}[/cyan]")
                
                # 切换节点
                runner.select_proxy(name)
                
                # 执行下载测速
                bench = test_download_speed(
                    proxy_url=runner.proxy_url,
                    size_mb=size_mb,
                    timeout_sec=timeout_sec,
                )

                item = {
                    "name": name,
                    "type": p.get("type", "unknown"),
                    "delay_ms": delay,
                    **bench,
                }
                results.append(item)
                progress.advance(speed_task)

    finally:
        console.print("[*] 正在安全停止独立测试核心...")
        runner.stop()

    # 6. 展示排行榜
    print_results_table(results)

    # 7. 导出报告
    if export_path:
        export_markdown_report(results, export_path)
        console.print(f"[*] 完整测速报告已导出至: [green]{export_path}[/green]")

    return results


if __name__ == "__main__":
    args = parse_args()
    run_speedtest(
        filter_pattern=args.filter,
        size_mb=args.size,
        timeout_sec=args.timeout,
        top_n=args.top,
        skip_ping=args.skip_ping,
        export_path=args.export,
        config_path=args.config,
        sub_url=args.url,
    )
