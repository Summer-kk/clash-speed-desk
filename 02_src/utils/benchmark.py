"""节点真实下载带宽流式测速模块。"""

import threading
import time
from typing import Any, Callable, Dict, Optional

import requests

DOWNLOAD_URL_TEMPLATE = "https://speed.cloudflare.com/__down?bytes={bytes}"


def _build_result(
    status: str,
    downloaded: int,
    ttfb_ms: int = 0,
    duration_s: float = 0.0,
) -> Dict[str, Any]:
    """根据已下载字节数与耗时构造标准测速结果字典。"""
    if duration_s > 0.0 and downloaded > 0:
        effective_duration = max(duration_s, 0.001)
        speed_mb_s = (downloaded / (1024 * 1024)) / effective_duration
        speed_mbps = speed_mb_s * 8.0
    else:
        speed_mb_s = 0.0
        speed_mbps = 0.0

    result: Dict[str, Any] = {
        "status": status,
        "speed_mb_s": round(speed_mb_s, 2),
        "speed_mbps": round(speed_mbps, 2),
        "ttfb_ms": ttfb_ms,
        "downloaded_bytes": downloaded,
    }
    if duration_s > 0.0:
        result["duration_s"] = round(duration_s, 2)
    return result


def test_download_speed(
    proxy_url: Optional[str],
    size_mb: int = 5,
    timeout_sec: float = 6.0,
    chunk_size: int = 65536,
    stop_event: Optional[threading.Event] = None,
    on_progress: Optional[Callable[[Dict[str, Any]], None]] = None,
    url_template: str = DOWNLOAD_URL_TEMPLATE,
) -> Dict[str, Any]:
    """
    通过指定代理流式下载测速数据块，返回带宽、TTFB 与下载状态。

    支持通过 stop_event 安全中止，以及通过 on_progress 接收实时速率采样。
    """
    if stop_event is not None and stop_event.is_set():
        return _build_result("CANCELLED", 0)

    bytes_to_download = int(size_mb * 1024 * 1024)
    target_url = url_template.format(bytes=bytes_to_download)
    proxies = {"http": proxy_url, "https": proxy_url} if proxy_url else None

    t_start = time.monotonic()
    t_first_byte: Optional[float] = None
    last_emit = 0.0
    downloaded = 0

    try:
        with requests.Session() as session:
            # 绕过系统环境代理干扰，仅使用显式传入的 proxy_url
            session.trust_env = False
            with session.get(target_url, proxies=proxies, timeout=timeout_sec, stream=True) as resp:
                if resp.status_code != 200:
                    return _build_result(f"HTTP {resp.status_code}", 0)

                for chunk in resp.iter_content(chunk_size=chunk_size):
                    if stop_event is not None and stop_event.is_set():
                        now = time.monotonic()
                        ttfb_ms = int((t_first_byte - t_start) * 1000) if t_first_byte is not None else 0
                        duration = (now - t_first_byte) if t_first_byte is not None else 0.0
                        return _build_result("CANCELLED", downloaded, ttfb_ms=ttfb_ms, duration_s=duration)

                    if not chunk:
                        continue

                    now = time.monotonic()
                    if t_first_byte is None:
                        t_first_byte = now

                    downloaded += len(chunk)
                    elapsed = max(now - t_first_byte, 0.001)
                    ttfb_ms = int((t_first_byte - t_start) * 1000)

                    # 按约 150ms 节流推送实时速率采样，避免高频刷新阻塞
                    if on_progress is not None and (last_emit == 0.0 or now - last_emit >= 0.15):
                        speed_mb_s = (downloaded / (1024 * 1024)) / elapsed
                        on_progress(
                            {
                                "speed_mb_s": round(speed_mb_s, 2),
                                "speed_mbps": round(speed_mb_s * 8.0, 2),
                                "downloaded_bytes": downloaded,
                                "total_bytes": bytes_to_download,
                                "elapsed_s": round(elapsed, 2),
                                "ttfb_ms": ttfb_ms,
                            }
                        )
                        last_emit = now

                    if now - t_first_byte > timeout_sec:
                        break

        t_end = time.monotonic()
        if t_first_byte is None:
            return _build_result("NO DATA", 0)

        ttfb_ms = int((t_first_byte - t_start) * 1000)
        transfer_duration = max(t_end - t_first_byte, 0.001)

        if on_progress is not None:
            final_speed = (downloaded / (1024 * 1024)) / transfer_duration
            on_progress(
                {
                    "speed_mb_s": round(final_speed, 2),
                    "speed_mbps": round(final_speed * 8.0, 2),
                    "downloaded_bytes": downloaded,
                    "total_bytes": bytes_to_download,
                    "elapsed_s": round(transfer_duration, 2),
                    "ttfb_ms": ttfb_ms,
                }
            )

        return _build_result("SUCCESS", downloaded, ttfb_ms=ttfb_ms, duration_s=transfer_duration)

    except requests.exceptions.Timeout:
        return _build_result("TIMEOUT", downloaded)
    except Exception as e:
        if stop_event is not None and stop_event.is_set():
            return _build_result("CANCELLED", downloaded)
        return _build_result(f"ERR: {type(e).__name__}", downloaded)
