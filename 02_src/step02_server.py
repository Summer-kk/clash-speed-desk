"""本地 HTTP 与 SSE 实时测速服务模块。"""

import copy
import json
import mimetypes
import os
import queue
import re
import sys
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, List, Optional, Tuple

# 确保 02_src 与项目根目录在 sys.path 中
SRC_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.abspath(os.path.join(SRC_DIR, ".."))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from utils.benchmark import test_download_speed
from utils.core_runner import IsolatedMihomoRunner, find_free_port
from utils.detector import (
    MAX_CONFIG_BYTES,
    fetch_proxies_from_url,
    find_mihomo_core,
    find_verge_config_dir,
    load_verge_proxies,
    parse_proxies_from_yaml_text,
)
from utils.reporter import export_markdown_report

if getattr(sys, "frozen", False):
    _BASE_BUNDLE = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    _CANDIDATE_UI = os.path.join(_BASE_BUNDLE, "02_src", "ui")
    UI_DIR = _CANDIDATE_UI if os.path.isdir(_CANDIDATE_UI) else os.path.join(SRC_DIR, "ui")
    DEFAULT_EXPORT_PATH = os.path.join(os.path.dirname(sys.executable), "speedtest_report.md")
else:
    UI_DIR = os.path.join(SRC_DIR, "ui")
    DEFAULT_EXPORT_PATH = os.path.join(ROOT_DIR, "04_delivery", "speedtest_report.md")


class BusyError(RuntimeError):
    """当测速任务正在执行时触发并发冲突异常。"""


def _sort_results(results: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """按成功状态优先、下载速度降序排列测速结果。"""
    return sorted(
        results,
        key=lambda x: (1 if x.get("status") == "SUCCESS" else 0, float(x.get("speed_mb_s", 0.0))),
        reverse=True,
    )


def _empty_live_speed() -> Dict[str, Any]:
    """返回空的实时速率采样结构。"""
    return {
        "speed_mb_s": 0.0,
        "speed_mbps": 0.0,
        "ttfb_ms": 0,
        "downloaded_bytes": 0,
        "total_bytes": 0,
    }


def _default_params() -> Dict[str, Any]:
    """返回默认测速参数。"""
    return {
        "filter": "",
        "size_mb": 5,
        "timeout_sec": 6.0,
        "top_n": 0,
        "skip_ping": False,
    }


class SpeedtestSessionManager:
    """线程安全的测速会话管理器，负责任务调度、状态快照与 SSE 事件广播。"""

    def __init__(
        self,
        find_core_fn: Callable[[], str] = find_mihomo_core,
        find_config_dir_fn: Callable[[], str] = find_verge_config_dir,
        load_proxies_fn: Callable[[Optional[str]], Tuple[list, str]] = load_verge_proxies,
        runner_cls: Any = IsolatedMihomoRunner,
        benchmark_fn: Callable[..., Dict[str, Any]] = test_download_speed,
        export_fn: Callable[[List[Dict[str, Any]], str], None] = export_markdown_report,
        free_port_fn: Callable[[], int] = find_free_port,
        parse_yaml_fn: Callable[[str], List[Dict[str, Any]]] = parse_proxies_from_yaml_text,
        fetch_url_fn: Callable[[str], List[Dict[str, Any]]] = fetch_proxies_from_url,
        default_export_path: str = DEFAULT_EXPORT_PATH,
    ):
        """初始化测速会话状态与可注入依赖。"""
        self._find_core = find_core_fn
        self._find_config_dir = find_config_dir_fn
        self._load_proxies = load_proxies_fn
        self._runner_cls = runner_cls
        self._benchmark_fn = benchmark_fn
        self._export_fn = export_fn
        self._free_port_fn = free_port_fn
        self._parse_yaml = parse_yaml_fn
        self._fetch_url = fetch_url_fn
        self._default_export_path = default_export_path

        self._lock = threading.Lock()
        self._subscribers: List[queue.Queue] = []
        self._ever_had_subscriber = False
        self._last_disconnect_at: Optional[float] = None
        self._stop_event = threading.Event()
        self._worker_thread: Optional[threading.Thread] = None

        self._source_type = "verge"
        self._source_label = "Clash Verge 自动探测"
        self._custom_proxies: Optional[List[Dict[str, Any]]] = None

        self._run_id = 0
        self._running = False
        self._phase = "idle"
        self._message = "就绪"
        self._progress = {"current": 0, "total": 0, "percent": 0.0}
        self._current_node: Optional[str] = None
        self._live_speed = _empty_live_speed()
        self._params = _default_params()
        self._matched_count = 0
        self._alive_count = 0
        self._total_count = 0
        self._results: List[Dict[str, Any]] = []
        self._error: Optional[str] = None
        self._exported_path: Optional[str] = None

    def get_environment(self) -> Dict[str, Any]:
        """探测本地 Mihomo 核心与当前所选配置源的节点清单。"""
        core_path = None
        core_error = None
        try:
            core_path = self._find_core()
        except Exception as e:
            core_error = str(e)

        with self._lock:
            source_type = self._source_type
            source_label = self._source_label
            custom_proxies = copy.deepcopy(self._custom_proxies)

        if source_type != "verge" and custom_proxies is not None:
            node_list = [
                {"name": p.get("name", "Unknown"), "type": p.get("type", "unknown")}
                for p in custom_proxies
            ]
            return {
                "ok": core_path is not None,
                "core_ok": core_path is not None,
                "core_path": core_path,
                "error": core_error,
                "source_type": source_type,
                "source_label": source_label,
                "total_nodes": len(node_list),
                "nodes": node_list,
            }

        try:
            config_dir = self._find_config_dir()
            proxies, config_file = self._load_proxies(config_dir)
            node_list = [
                {"name": p.get("name", "Unknown"), "type": p.get("type", "unknown")}
                for p in proxies
            ]
            return {
                "ok": core_path is not None,
                "core_ok": core_path is not None,
                "core_path": core_path,
                "config_dir": config_dir,
                "config_file": config_file,
                "error": core_error,
                "source_type": source_type,
                "source_label": source_label,
                "total_nodes": len(node_list),
                "nodes": node_list,
            }
        except Exception as e:
            return {
                "ok": False,
                "core_ok": core_path is not None,
                "core_path": core_path,
                "error": core_error or str(e),
                "source_type": source_type,
                "source_label": source_label,
                "total_nodes": 0,
                "nodes": [],
            }

    def set_source(
        self,
        source_type: str,
        content: Optional[str] = None,
        filename: Optional[str] = None,
        url: Optional[str] = None,
    ) -> Dict[str, Any]:
        """切换内存态配置来源（verge / yaml / url）并重置旧测速结果。"""
        kind = str(source_type or "").strip().lower()
        if kind not in ("verge", "yaml", "url"):
            raise ValueError("不支持的配置源类型")

        with self._lock:
            if self._running:
                raise BusyError("测速进行中，请先停止当前任务后再切换配置源")

        if kind == "verge":
            new_proxies = None
            new_label = "Clash Verge 自动探测"
            msg = "已切换为 Clash Verge 自动探测"
        elif kind == "yaml":
            parsed = self._parse_yaml(content or "")
            safe_name = os.path.basename((filename or "").strip()) or "导入配置.yaml"
            new_proxies = parsed
            new_label = f"本地 YAML: {safe_name}"
            msg = f"已加载 {len(parsed)} 个节点 ({safe_name})"
        else:
            parsed = self._fetch_url(url or "")
            new_proxies = parsed
            new_label = "远程订阅（仅内存解析）"
            msg = f"已从订阅加载 {len(parsed)} 个节点"

        with self._lock:
            if self._running:
                raise BusyError("测速进行中，请先停止当前任务后再切换配置源")
            self._source_type = kind
            self._source_label = new_label
            self._custom_proxies = new_proxies
            self._phase = "idle"
            self._message = msg
            self._progress = {"current": 0, "total": 0, "percent": 0.0}
            self._current_node = None
            self._live_speed = _empty_live_speed()
            self._matched_count = 0
            self._alive_count = 0
            self._total_count = len(new_proxies) if new_proxies is not None else 0
            self._results = []
            self._error = None
            self._exported_path = None
            snapshot = self._snapshot_locked()

        self._broadcast("snapshot", snapshot)
        return snapshot

    def _build_summary_locked(self) -> Dict[str, Any]:
        """在持有锁的条件下生成结果统计摘要。"""
        sorted_items = _sort_results(self._results)
        success_items = [item for item in sorted_items if item.get("status") == "SUCCESS"]
        failed_items = [
            item
            for item in sorted_items
            if item.get("status") != "SUCCESS" and "已略过" not in str(item.get("status", ""))
        ]
        best_node = copy.deepcopy(success_items[0]) if success_items else None
        return {
            "total": self._total_count,
            "matched": self._matched_count,
            "alive": self._alive_count,
            "tested": len(sorted_items),
            "success": len(success_items),
            "failed": len(failed_items),
            "best_node": best_node,
        }

    def _snapshot_locked(self) -> Dict[str, Any]:
        """在持有锁的条件下构建只读状态快照。"""
        sorted_items = _sort_results(self._results)
        return {
            "run_id": self._run_id,
            "running": self._running,
            "phase": self._phase,
            "message": self._message,
            "progress": copy.deepcopy(self._progress),
            "current_node": self._current_node,
            "live_speed": copy.deepcopy(self._live_speed),
            "params": copy.deepcopy(self._params),
            "summary": self._build_summary_locked(),
            "results": copy.deepcopy(sorted_items),
            "error": self._error,
            "exported_path": self._exported_path,
        }

    def get_state(self) -> Dict[str, Any]:
        """获取当前测速状态完整快照。"""
        with self._lock:
            return self._snapshot_locked()

    def subscribe(self) -> queue.Queue:
        """注册一个新的 SSE 客户端事件队列。"""
        q: queue.Queue = queue.Queue(maxsize=256)
        with self._lock:
            self._subscribers.append(q)
            self._ever_had_subscriber = True
            self._last_disconnect_at = None
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        """注销 SSE 客户端事件队列，无活跃客户端时记录断开时刻。"""
        with self._lock:
            if q in self._subscribers:
                self._subscribers.remove(q)
            if not self._subscribers and self._ever_had_subscriber:
                self._last_disconnect_at = time.monotonic()

    def has_ever_connected(self) -> bool:
        """返回是否已有客户端连入过 SSE 事件流。"""
        with self._lock:
            return self._ever_had_subscriber

    def idle_seconds_after_disconnect(self) -> Optional[float]:
        """当所有客户端断开且当前未测速时，返回距最后断连的空闲秒数。"""
        with self._lock:
            if not self._ever_had_subscriber or self._subscribers or self._running:
                return None
            if self._last_disconnect_at is None:
                return None
            return max(0.0, time.monotonic() - self._last_disconnect_at)

    def close_all_subscribers(self) -> None:
        """向所有 SSE 订阅者发送关闭哨兵，确保长连接立即退出。"""
        with self._lock:
            subscribers = list(self._subscribers)
        for q in subscribers:
            try:
                q.put_nowait(None)
            except queue.Full:
                try:
                    q.get_nowait()
                    q.put_nowait(None)
                except Exception:
                    pass

    def _broadcast(self, event_name: str, data: Dict[str, Any]) -> None:
        """向所有已连接的 SSE 客户端非阻塞广播事件。"""
        with self._lock:
            subscribers = list(self._subscribers)

        payload = {"event": event_name, "data": data}
        for q in subscribers:
            try:
                q.put_nowait(payload)
            except queue.Full:
                # 丢弃最旧一条消息，避免慢消费者阻塞测速线程
                try:
                    q.get_nowait()
                    q.put_nowait(payload)
                except Exception:
                    pass

    def _validate_params(self, raw_params: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """校验并规范化测速请求参数。"""
        raw = raw_params or {}
        if not isinstance(raw, dict):
            raise ValueError("请求体必须为 JSON 对象")

        filter_pattern = str(raw.get("filter", "") or "")
        if filter_pattern:
            try:
                re.compile(filter_pattern, re.IGNORECASE)
            except re.error as e:
                raise ValueError(f"筛选正则表达式无效: {e}") from e

        try:
            size_mb = int(raw.get("size_mb", 5))
        except (TypeError, ValueError) as e:
            raise ValueError("size_mb 必须为整数") from e
        if not 1 <= size_mb <= 50:
            raise ValueError("size_mb 取值范围应为 1 到 50")

        try:
            timeout_sec = float(raw.get("timeout_sec", 6.0))
        except (TypeError, ValueError) as e:
            raise ValueError("timeout_sec 必须为数字") from e
        if not 2.0 <= timeout_sec <= 30.0:
            raise ValueError("timeout_sec 取值范围应为 2.0 到 30.0")

        try:
            top_n = int(raw.get("top_n", 0))
        except (TypeError, ValueError) as e:
            raise ValueError("top_n 必须为整数") from e
        if top_n < 0:
            raise ValueError("top_n 不能小于 0")

        skip_ping = bool(raw.get("skip_ping", False))

        return {
            "filter": filter_pattern,
            "size_mb": size_mb,
            "timeout_sec": timeout_sec,
            "top_n": top_n,
            "skip_ping": skip_ping,
        }

    def start_test(self, raw_params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """校验参数、锁定会话并启动后台测速线程。"""
        params = self._validate_params(raw_params)

        with self._lock:
            if self._running:
                raise BusyError("测速任务正在进行中，请先等待完成或停止当前任务")

            self._run_id += 1
            run_id = self._run_id
            self._running = True
            self._phase = "starting"
            self._message = "正在准备测速环境..."
            self._progress = {"current": 0, "total": 0, "percent": 0.0}
            self._current_node = None
            self._live_speed = _empty_live_speed()
            self._params = params
            self._matched_count = 0
            self._alive_count = 0
            self._total_count = 0
            self._results = []
            self._error = None
            self._exported_path = None
            self._stop_event = threading.Event()
            stop_event = self._stop_event

            snapshot = self._snapshot_locked()

        self._broadcast("status", snapshot)

        worker = threading.Thread(
            target=self._run_worker,
            args=(run_id, params, stop_event),
            name=f"speedtest-worker-{run_id}",
            daemon=True,
        )
        self._worker_thread = worker
        worker.start()
        return snapshot

    def stop_test(self) -> Dict[str, Any]:
        """请求中止当前正在进行的测速任务。"""
        with self._lock:
            if not self._running:
                return self._snapshot_locked()
            self._stop_event.set()
            self._phase = "stopping"
            self._message = "正在中止测速并清理测试核心..."
            snapshot = self._snapshot_locked()

        self._broadcast("status", snapshot)
        return snapshot

    def reset_results(self) -> Dict[str, Any]:
        """在空闲状态下清空历史测速结果与状态摘要。"""
        with self._lock:
            if self._running:
                raise BusyError("测速进行中，无法清空当前结果")

            self._phase = "idle"
            self._message = "就绪"
            self._progress = {"current": 0, "total": 0, "percent": 0.0}
            self._current_node = None
            self._live_speed = _empty_live_speed()
            self._matched_count = 0
            self._alive_count = 0
            self._total_count = 0
            self._results = []
            self._error = None
            self._exported_path = None
            snapshot = self._snapshot_locked()

        self._broadcast("snapshot", snapshot)
        return snapshot

    def export_report(self, export_path: Optional[str] = None) -> str:
        """将当前测速结果导出为 Markdown 报告。"""
        with self._lock:
            if not self._results:
                raise ValueError("当前没有可导出的测速结果")
            results_copy = copy.deepcopy(self._results)

        target_path = export_path or self._default_export_path
        self._export_fn(results_copy, target_path)

        with self._lock:
            self._exported_path = target_path

        return target_path

    def _update_status(
        self,
        phase: Optional[str] = None,
        message: Optional[str] = None,
        current: Optional[int] = None,
        total: Optional[int] = None,
        current_node: Optional[str] = None,
        clear_current_node: bool = False,
        broadcast_event: str = "status",
    ) -> Dict[str, Any]:
        """线程安全地更新状态字段并广播事件。"""
        with self._lock:
            if phase is not None:
                self._phase = phase
            if message is not None:
                self._message = message
            if current is not None or total is not None:
                cur = current if current is not None else self._progress["current"]
                tot = total if total is not None else self._progress["total"]
                pct = round((cur / tot) * 100.0, 1) if tot > 0 else 0.0
                self._progress = {"current": cur, "total": tot, "percent": pct}
            if clear_current_node:
                self._current_node = None
            elif current_node is not None:
                self._current_node = current_node
            snapshot = self._snapshot_locked()

        self._broadcast(broadcast_event, snapshot)
        return snapshot

    def _run_worker(
        self,
        run_id: int,
        params: Dict[str, Any],
        stop_event: threading.Event,
    ) -> None:
        """后台测速主流程，负责启动隔离核心、初筛延时、下载测速与自动导出。"""
        runner = None
        try:
            core_path = self._find_core()
            with self._lock:
                source_type = self._source_type
                custom_proxies = copy.deepcopy(self._custom_proxies)

            if source_type != "verge" and custom_proxies is not None:
                all_proxies = custom_proxies
                try:
                    config_dir = self._find_config_dir()
                except Exception:
                    config_dir = os.path.dirname(core_path) or "."
            else:
                config_dir = self._find_config_dir()
                all_proxies, _ = self._load_proxies(config_dir)

            filter_pattern = params["filter"]
            if filter_pattern:
                regex = re.compile(filter_pattern, re.IGNORECASE)
                target_proxies = [p for p in all_proxies if regex.search(p.get("name", ""))]
            else:
                target_proxies = list(all_proxies)

            with self._lock:
                self._total_count = len(all_proxies)
                self._matched_count = len(target_proxies)

            if not target_proxies:
                with self._lock:
                    self._running = False
                    self._phase = "completed"
                    self._message = "没有匹配到符合条件的节点"
                    self._progress = {"current": 0, "total": 0, "percent": 100.0}
                    snapshot = self._snapshot_locked()
                self._broadcast("done", snapshot)
                return

            if stop_event.is_set():
                self._finish_cancelled()
                return

            mixed_port = self._free_port_fn()
            controller_port = self._free_port_fn()
            while controller_port == mixed_port:
                controller_port = self._free_port_fn()

            self._update_status(
                phase="starting",
                message=f"正在启动独立测试核心（端口 {mixed_port} / {controller_port}）...",
            )

            runner = self._runner_cls(
                core_path=core_path,
                config_dir=config_dir,
                proxies=target_proxies,
                mixed_port=mixed_port,
                controller_port=controller_port,
                secret=f"speedtest-{run_id}",
            )
            runner.start()

            if stop_event.is_set():
                self._finish_cancelled()
                return

            # 阶段一：并发连通性与延时初筛
            alive_proxies: List[Tuple[Dict[str, Any], Optional[int]]] = []
            if not params["skip_ping"]:
                total_ping = len(target_proxies)
                self._update_status(
                    phase="pinging",
                    message=f"正在并发初筛 {total_ping} 个节点可用性...",
                    current=0,
                    total=total_ping,
                )

                def check_delay(proxy_dict: Dict[str, Any]) -> Tuple[Dict[str, Any], Optional[int]]:
                    if stop_event.is_set():
                        return proxy_dict, None
                    p_name = proxy_dict.get("name", "Unknown")
                    delay = runner.query_delay(p_name, timeout_ms=2500)
                    return proxy_dict, delay

                completed_ping = 0
                with ThreadPoolExecutor(max_workers=10) as executor:
                    futures = [executor.submit(check_delay, p) for p in target_proxies]
                    for future in as_completed(futures):
                        if stop_event.is_set():
                            for f in futures:
                                f.cancel()
                            break
                        proxy_dict, delay = future.result()
                        completed_ping += 1
                        p_name = proxy_dict.get("name", "Unknown")
                        p_type = proxy_dict.get("type", "unknown")

                        if delay is not None and delay > 0:
                            alive_proxies.append((proxy_dict, delay))
                            ping_item = {
                                "name": p_name,
                                "type": p_type,
                                "delay_ms": delay,
                                "alive": True,
                            }
                        else:
                            ping_item = {
                                "name": p_name,
                                "type": p_type,
                                "delay_ms": None,
                                "alive": False,
                            }
                            with self._lock:
                                self._results.append(
                                    {
                                        "name": p_name,
                                        "type": p_type,
                                        "delay_ms": None,
                                        "status": "TIMEOUT",
                                        "speed_mb_s": 0.0,
                                        "speed_mbps": 0.0,
                                        "ttfb_ms": 0,
                                    }
                                )

                        with self._lock:
                            self._alive_count = len(alive_proxies)
                            self._progress = {
                                "current": completed_ping,
                                "total": total_ping,
                                "percent": round((completed_ping / total_ping) * 100.0, 1) if total_ping else 0.0,
                            }
                            snapshot = self._snapshot_locked()

                        self._broadcast(
                            "ping_result",
                            {
                                "node": ping_item,
                                "progress": snapshot["progress"],
                                "summary": snapshot["summary"],
                            },
                        )

                if stop_event.is_set():
                    self._finish_cancelled()
                    return

                alive_proxies.sort(key=lambda x: x[1] if x[1] is not None else 10**9)
                top_n = params["top_n"]
                if top_n > 0 and len(alive_proxies) > top_n:
                    skipped = alive_proxies[top_n:]
                    alive_proxies = alive_proxies[:top_n]
                    with self._lock:
                        for p, d in skipped:
                            self._results.append(
                                {
                                    "name": p.get("name", "Unknown"),
                                    "type": p.get("type", "unknown"),
                                    "delay_ms": d,
                                    "status": "已略过(Top限额)",
                                    "speed_mb_s": 0.0,
                                    "speed_mbps": 0.0,
                                    "ttfb_ms": 0,
                                }
                            )
            else:
                alive_proxies = [(p, None) for p in target_proxies]
                with self._lock:
                    self._alive_count = len(alive_proxies)

            # 阶段二：逐节点真实下载带宽测试
            total_bench = len(alive_proxies)
            self._update_status(
                phase="benchmarking",
                message=f"开始真实下载测速，共 {total_bench} 个待测节点...",
                current=0,
                total=total_bench,
            )

            for idx, (proxy_dict, delay) in enumerate(alive_proxies, start=1):
                if stop_event.is_set():
                    self._finish_cancelled()
                    return

                p_name = proxy_dict.get("name", "Unknown")
                p_type = proxy_dict.get("type", "unknown")

                with self._lock:
                    self._current_node = p_name
                    self._live_speed = _empty_live_speed()
                    self._live_speed["total_bytes"] = params["size_mb"] * 1024 * 1024
                    self._message = f"正在测速 ({idx}/{total_bench}): {p_name}"
                    self._progress = {
                        "current": idx - 1,
                        "total": total_bench,
                        "percent": round(((idx - 1) / total_bench) * 100.0, 1) if total_bench else 0.0,
                    }
                    status_snap = self._snapshot_locked()
                self._broadcast("status", status_snap)

                runner.select_proxy(p_name)

                def on_sample(sample: Dict[str, Any], node_name: str = p_name) -> None:
                    if stop_event.is_set():
                        return
                    with self._lock:
                        self._live_speed = dict(sample)
                    self._broadcast(
                        "speed_sample",
                        {
                            "node": node_name,
                            "sample": sample,
                        },
                    )

                bench = self._benchmark_fn(
                    proxy_url=runner.proxy_url,
                    size_mb=params["size_mb"],
                    timeout_sec=params["timeout_sec"],
                    stop_event=stop_event,
                    on_progress=on_sample,
                )

                if stop_event.is_set() or bench.get("status") == "CANCELLED":
                    self._finish_cancelled()
                    return

                item = {
                    "name": p_name,
                    "type": p_type,
                    "delay_ms": delay,
                    **bench,
                }
                with self._lock:
                    self._results.append(item)
                    self._progress = {
                        "current": idx,
                        "total": total_bench,
                        "percent": round((idx / total_bench) * 100.0, 1) if total_bench else 100.0,
                    }
                    snapshot = self._snapshot_locked()

                self._broadcast(
                    "node_result",
                    {
                        "result": item,
                        "progress": snapshot["progress"],
                        "summary": snapshot["summary"],
                        "results": snapshot["results"],
                    },
                )

            # 完成收尾并自动导出报告
            with self._lock:
                results_copy = copy.deepcopy(self._results)

            exported_path = None
            if results_copy:
                try:
                    self._export_fn(results_copy, self._default_export_path)
                    exported_path = self._default_export_path
                except Exception:
                    exported_path = None

            with self._lock:
                self._running = False
                self._phase = "completed"
                self._current_node = None
                self._exported_path = exported_path
                self._message = "测速已完成"
                snapshot = self._snapshot_locked()
            self._broadcast("done", snapshot)

        except Exception as e:
            if stop_event.is_set():
                self._finish_cancelled()
                return
            with self._lock:
                self._running = False
                self._phase = "error"
                self._current_node = None
                self._error = str(e)
                self._message = f"测速失败: {e}"
                snapshot = self._snapshot_locked()
            self._broadcast("done", snapshot)
        finally:
            if runner is not None:
                try:
                    runner.stop()
                except Exception:
                    pass

    def _finish_cancelled(self) -> None:
        """记录任务已中止状态并通知所有订阅者。"""
        with self._lock:
            self._running = False
            self._phase = "cancelled"
            self._current_node = None
            self._message = "测速已中止"
            snapshot = self._snapshot_locked()
        self._broadcast("done", snapshot)


class SpeedtestHTTPServer(ThreadingHTTPServer):
    """支持优雅关闭 SSE 长连接的本地多线程 HTTP 服务。"""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: Tuple[str, int],
        RequestHandlerClass: Any,
        manager: SpeedtestSessionManager,
        ui_dir: str = UI_DIR,
    ):
        """绑定管理器、前端目录与全局关闭信号。"""
        self.manager = manager
        self.ui_dir = os.path.realpath(ui_dir)
        self.shutdown_event = threading.Event()
        self._serving = False
        super().__init__(server_address, RequestHandlerClass)

    def serve_forever(self, poll_interval: float = 0.5) -> None:
        """运行请求循环并追踪服务激活状态，避免未启动时关闭死锁。"""
        self._serving = True
        try:
            super().serve_forever(poll_interval=poll_interval)
        finally:
            self._serving = False


class SpeedtestRequestHandler(BaseHTTPRequestHandler):
    """处理本地测速 API、SSE 实时推送与静态界面资源请求。"""

    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        """抑制标准 HTTP 访问日志向控制台刷屏。"""
        return

    def _send_json(self, status_code: int, payload: Any) -> None:
        """发送 UTF-8 编码的 JSON 响应。"""
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> Dict[str, Any]:
        """读取并解析请求的 JSON 数据体（限制最大 5 MB）。"""
        content_len = int(self.headers.get("Content-Length", "0") or "0")
        if content_len <= 0:
            return {}
        if content_len > MAX_CONFIG_BYTES:
            raise ValueError("请求体超过 5 MB 大小限制")
        raw = self.rfile.read(content_len)
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception as e:
            raise ValueError(f"JSON 格式错误: {e}") from e
        if not isinstance(data, dict):
            raise ValueError("请求体必须为 JSON 对象")
        return data

    def do_GET(self) -> None:
        """分发 GET 请求至接口、SSE 流或静态资源。"""
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/api/env":
            self._send_json(HTTPStatus.OK, self.server.manager.get_environment())
            return

        if path == "/api/state":
            self._send_json(HTTPStatus.OK, self.server.manager.get_state())
            return

        if path == "/api/events":
            self._handle_sse()
            return

        self._serve_static(path)

    def _is_allowed_origin(self) -> bool:
        """校验存在 Origin 请求头时必须为本地同源地址。"""
        origin = (self.headers.get("Origin") or "").strip().rstrip("/")
        if not origin:
            return True
        port = self.server.server_address[1]
        return origin in (f"http://127.0.0.1:{port}", f"http://localhost:{port}")

    def do_POST(self) -> None:
        """分发 POST 控制请求。"""
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        manager: SpeedtestSessionManager = self.server.manager

        # 先读取请求体再返回 403，避免提前关闭 socket 触发 Windows TCP RST (WinError 10053)
        try:
            body = self._read_json_body()
        except ValueError as e:
            self.close_connection = True
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(e)})
            return

        if not self._is_allowed_origin():
            self.close_connection = True
            self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "禁止跨源请求"})
            return

        if path == "/api/start":
            try:
                snapshot = manager.start_test(body)
                self._send_json(HTTPStatus.OK, {"ok": True, "state": snapshot})
            except BusyError as e:
                self._send_json(HTTPStatus.CONFLICT, {"ok": False, "error": str(e)})
            except ValueError as e:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(e)})
            return

        if path == "/api/stop":
            snapshot = manager.stop_test()
            self._send_json(HTTPStatus.OK, {"ok": True, "state": snapshot})
            return

        if path == "/api/reset":
            try:
                snapshot = manager.reset_results()
                self._send_json(HTTPStatus.OK, {"ok": True, "state": snapshot})
            except BusyError as e:
                self._send_json(HTTPStatus.CONFLICT, {"ok": False, "error": str(e)})
            return

        if path == "/api/export":
            try:
                saved_path = manager.export_report()
                self._send_json(HTTPStatus.OK, {"ok": True, "path": saved_path})
            except ValueError as e:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(e)})
            return

        if path == "/api/source":
            try:
                snapshot = manager.set_source(
                    source_type=body.get("type", ""),
                    content=body.get("content"),
                    filename=body.get("filename"),
                    url=body.get("url"),
                )
                self._send_json(HTTPStatus.OK, {"ok": True, "state": snapshot, "env": manager.get_environment()})
            except BusyError as e:
                self._send_json(HTTPStatus.CONFLICT, {"ok": False, "error": str(e)})
            except ValueError as e:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(e)})
            return

        if path == "/api/shutdown":
            self._send_json(HTTPStatus.OK, {"ok": True})
            threading.Thread(
                target=shutdown_server,
                args=(self.server,),
                daemon=True,
            ).start()
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "未知接口"})

    def _handle_sse(self) -> None:
        """建立并维持 Server-Sent Events 实时推送连接。"""
        manager: SpeedtestSessionManager = self.server.manager
        sub_queue = manager.subscribe()
        self.close_connection = True

        try:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()

            # 首次建连立即推送完整状态快照
            initial_snapshot = manager.get_state()
            self._write_sse_event("snapshot", initial_snapshot)

            while not self.server.shutdown_event.is_set():
                try:
                    msg = sub_queue.get(timeout=15.0)
                except queue.Empty:
                    # 周期心跳维持连接活性
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
                    continue

                if msg is None or self.server.shutdown_event.is_set():
                    break

                self._write_sse_event(msg["event"], msg["data"])

        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            manager.unsubscribe(sub_queue)

    def _write_sse_event(self, event_name: str, data: Dict[str, Any]) -> None:
        """按 SSE 协议格式写入单条事件并刷新缓冲区。"""
        payload = json.dumps(data, ensure_ascii=False)
        frame = f"event: {event_name}\ndata: {payload}\n\n".encode("utf-8")
        self.wfile.write(frame)
        self.wfile.flush()

    def _serve_static(self, req_path: str) -> None:
        """安全提供前端静态资源，并对目录穿越做规范化校验。"""
        ui_dir = self.server.ui_dir
        if not os.path.isdir(ui_dir):
            self._send_json(
                HTTPStatus.OK,
                {"ok": True, "message": "UI 尚未部署，API 服务已就绪"},
            )
            return

        rel_path = urllib.parse.unquote(req_path).lstrip("/") or "index.html"
        target_path = os.path.realpath(os.path.join(ui_dir, rel_path))

        # 防止路径穿越读取 ui_dir 之外的文件
        if target_path != ui_dir and not target_path.startswith(ui_dir + os.sep):
            self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "禁止访问"})
            return

        if os.path.isdir(target_path):
            target_path = os.path.realpath(os.path.join(target_path, "index.html"))

        if not os.path.isfile(target_path):
            if req_path in ("/", "/index.html"):
                self._send_json(
                    HTTPStatus.OK,
                    {"ok": True, "message": "UI 入口文件尚未就绪，API 服务运行正常"},
                )
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "资源不存在"})
            return

        explicit_mime_map = {
            ".html": "text/html",
            ".htm": "text/html",
            ".css": "text/css",
            ".js": "application/javascript",
            ".mjs": "application/javascript",
            ".json": "application/json",
            ".svg": "image/svg+xml",
            ".png": "image/png",
            ".ico": "image/x-icon",
        }
        ext = os.path.splitext(target_path)[1].lower()
        mime_type = explicit_mime_map.get(ext) or mimetypes.guess_type(target_path)[0]
        content_type = mime_type or "application/octet-stream"
        if content_type.startswith("text/") or content_type in ("application/javascript", "application/json", "image/svg+xml"):
            content_type = f"{content_type}; charset=utf-8"

        with open(target_path, "rb") as f:
            data = f.read()

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)


def create_server(
    host: str = "127.0.0.1",
    port: int = 0,
    manager: Optional[SpeedtestSessionManager] = None,
    ui_dir: str = UI_DIR,
) -> SpeedtestHTTPServer:
    """创建本地测速 HTTP/SSE 服务实例。"""
    session_manager = manager or SpeedtestSessionManager()
    return SpeedtestHTTPServer((host, port), SpeedtestRequestHandler, session_manager, ui_dir=ui_dir)


def shutdown_server(server: SpeedtestHTTPServer) -> None:
    """优雅关闭测速服务、中止后台任务并释放所有 SSE 连接。"""
    server.shutdown_event.set()
    server.manager.stop_test()
    server.manager.close_all_subscribers()
    if getattr(server, "_serving", False):
        try:
            server.shutdown()
        except Exception:
            pass
    try:
        server.server_close()
    except Exception:
        pass


if __name__ == "__main__":
    srv = create_server(port=0)
    bound_host, bound_port = srv.server_address
    print(f"Speedtest local server listening on http://{bound_host}:{bound_port}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        shutdown_server(srv)
