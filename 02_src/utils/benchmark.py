"""节点真实下载带宽流式测速模块。"""

import http.client
import threading
import time
from contextlib import contextmanager
from urllib.parse import urlsplit
from typing import Any, Callable, Dict, Optional

import requests
from urllib3.exceptions import ReadTimeoutError

from utils.egress import PathBlocked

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
        bytes_per_second = downloaded / effective_duration
        speed_mb_s = bytes_per_second / (1024 * 1024)
        speed_mbps = bytes_per_second * 8 / 1_000_000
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
        result["duration_s"] = round(duration_s, 3)
    return result


@contextmanager
def _open_sample(url, proxy_url, timeout, verify_path, before_request):
    """使用独立核心下载，严格模式先核验同一条 HTTPS 隧道。"""
    headers = {"Accept-Encoding": "identity"}
    if verify_path is None:
        proxies = {"http": proxy_url, "https": proxy_url} if proxy_url else None
        with requests.Session() as session:
            session.trust_env = False
            before_request()
            with session.get(url, proxies=proxies, stream=True, timeout=timeout,
                             allow_redirects=False, headers=headers) as response:
                yield response.status_code, response.headers, response.raw
        return

    target = urlsplit(url)
    proxy = urlsplit(proxy_url)
    if target.scheme != "https" or proxy.scheme != "http" or proxy.hostname != "127.0.0.1":
        raise PathBlocked("测速源或本地代理地址不可验证")
    connection = http.client.HTTPSConnection(proxy.hostname, proxy.port, timeout=timeout)
    try:
        connection.set_tunnel(target.hostname, target.port or 443)
        connection.connect()
        verify_path()
        before_request()
        path = target.path or "/"
        if target.query:
            path += "?" + target.query
        connection.request("GET", path, headers={**headers, "Host": target.netloc})
        with connection.getresponse() as response:
            yield response.status, response.headers, response
    finally:
        connection.close()


def test_download_speed(
    proxy_url: Optional[str],
    size_mb: int = 5,
    timeout_sec: float = 6.0,
    chunk_size: int = 65536,
    stop_event: Optional[threading.Event] = None,
    on_progress: Optional[Callable[[Dict[str, Any]], None]] = None,
    url_template: str = DOWNLOAD_URL_TEMPLATE,
    verify_path: Optional[Callable[[], None]] = None,
) -> Dict[str, Any]:
    """
    通过指定代理流式下载测速数据块，返回带宽、TTFB 与下载状态。

    支持通过 stop_event 安全中止，以及通过 on_progress 接收实时速率采样。
    """
    limit = int(size_mb * 1024 * 1024)
    if limit <= 0 or timeout_sec <= 0 or chunk_size <= 0:
        raise ValueError("测速大小、超时和读取块大小必须为正数")

    started = time.monotonic()
    deadline = started + timeout_sec
    first_byte = None
    downloaded = 0
    last_emit = None
    status = "NO_DATA"
    short_reason = "测速源已结束响应"

    def cancelled():
        return stop_event is not None and stop_event.is_set()

    def sample(status, now):
        ttfb = int((first_byte - started) * 1000) if first_byte is not None else 0
        duration = max(now - first_byte, 0.001) if first_byte is not None else 0.0
        return _build_result(status, downloaded, ttfb_ms=ttfb, duration_s=duration)

    if cancelled():
        return sample("CANCELLED", started)

    def before_request():
        nonlocal started, deadline
        if cancelled():
            raise PathBlocked("已取消")
        started = time.monotonic()
        deadline = started + timeout_sec

    io_timeout = min(timeout_sec, 2.0) if verify_path is not None else timeout_sec
    try:
        with _open_sample(url_template.format(bytes=limit), proxy_url, io_timeout,
                          verify_path, before_request) as (status_code, headers, body):
            if cancelled():
                return sample("CANCELLED", time.monotonic())
            if status_code != 200:
                return sample(f"HTTP {status_code}", time.monotonic())
            content_type = headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            encoding = headers.get("Content-Encoding", "identity").strip().lower()
            if content_type != "application/octet-stream" or encoding != "identity":
                return sample("INVALID_RESPONSE", time.monotonic())

            while downloaded < limit:
                if cancelled():
                    status = "CANCELLED"
                    break
                if time.monotonic() >= deadline:
                    status = "SHORT_SAMPLE" if downloaded else "TIMEOUT"
                    short_reason = "达到采样时限"
                    break
                # read1 避免等满整块后才记首字节，并限制本次正文消费量。
                chunk = body.read1(min(chunk_size, limit - downloaded))
                now = time.monotonic()
                if cancelled():
                    status = "CANCELLED"
                    break
                if not chunk:
                    if downloaded:
                        status = "SHORT_SAMPLE"
                    break
                if first_byte is None:
                    first_byte = now
                downloaded += len(chunk)
                if now > deadline:
                    status = "SHORT_SAMPLE"
                    short_reason = "达到采样时限"
                    break
                if on_progress is not None and (last_emit is None or now - last_emit >= 0.15):
                    current = sample("SAMPLING", now)
                    on_progress({**current, "total_bytes": limit, "elapsed_s": current["duration_s"]})
                    last_emit = now
            else:
                status = "SUCCESS"
            if cancelled():
                status = "CANCELLED"
            result = sample(status, time.monotonic())
            if status == "SHORT_SAMPLE":
                result["reason"] = short_reason
    except PathBlocked as exc:
        result = sample("CANCELLED" if cancelled() else "PATH_BLOCKED", time.monotonic())
        if result["status"] == "PATH_BLOCKED":
            result["reason"] = str(exc)
    except (requests.exceptions.Timeout, ReadTimeoutError, TimeoutError):
        result = sample("CANCELLED" if cancelled() else "TIMEOUT", time.monotonic())
    except Exception as exc:
        result = sample("CANCELLED" if cancelled() else f"ERR: {type(exc).__name__}", time.monotonic())

    if on_progress is not None and result["status"] != "CANCELLED" and downloaded:
        on_progress({**result, "total_bytes": limit, "elapsed_s": result["duration_s"]})
    return result
