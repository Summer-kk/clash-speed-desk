"""桌面与 CLI 共用的测速参数默认值和校验。"""

import re

DEFAULT_PARAMS = {
    "filter": "", "size_mb": 5, "timeout_sec": 6.0, "top_n": 0,
    "skip_ping": False, "strict_egress": False,
}


def normalize_params(raw=None):
    """拒绝无效筛选、大小、超时和条数，返回可直接使用的参数。"""
    if raw is not None and not isinstance(raw, dict):
        raise ValueError("测速参数必须为 JSON 对象")
    params = {**DEFAULT_PARAMS, **(raw or {})}
    pattern = params["filter"]
    if not isinstance(pattern, str):
        raise ValueError("筛选条件必须为文本")
    try:
        re.compile(pattern, re.IGNORECASE)
    except re.error:
        raise ValueError("筛选正则表达式无效") from None
    size = params["size_mb"]
    if type(size) is not int or not 1 <= size <= 50:
        raise ValueError("采样大小必须为 1 到 50 MiB 的整数")
    timeout = params["timeout_sec"]
    if type(timeout) not in (int, float) or not 2 <= timeout <= 30:
        raise ValueError("超时必须为 2 到 30 秒")
    top = params["top_n"]
    if type(top) is not int or top < 0:
        raise ValueError("测速条数必须为非负整数")
    skip = params["skip_ping"]
    if type(skip) is not bool:
        raise ValueError("跳过延时初筛必须为布尔值")
    strict = params["strict_egress"]
    if type(strict) is not bool:
        raise ValueError("严格出站验证必须为布尔值")
    return {
        "filter": pattern, "size_mb": size, "timeout_sec": timeout,
        "top_n": top, "skip_ping": skip, "strict_egress": strict,
    }
