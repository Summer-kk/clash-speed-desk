"""Windows 物理 IPv4 出站证据与 Verge 只读交叉检查。"""

import http.client
import io
import ipaddress
import json
import os
import re
import subprocess
from pathlib import Path

from ruamel.yaml import YAML


class PathBlocked(RuntimeError):
    """缺少可接受的出站证据时阻止发送测速正文请求。"""


def node_endpoint(node):
    """识别当前支持的、无需解析节点域名的独立 TCP 节点。"""
    try:
        address = ipaddress.IPv4Address(node.get("server"))
    except (ipaddress.AddressValueError, TypeError):
        return None
    port = node.get("port")
    if (
        node.get("type") not in {"http", "socks5"}
        or "dialer-proxy" in node
        or "proxy" in node
        or not address.is_global
        or address.is_multicast
        or address.is_reserved
        or type(port) is not int
        or not 1 <= port <= 65535
    ):
        return None
    return str(address), port


def _powershell(script, **values):
    """以固定脚本和环境参数查询 Windows 网络或只读控制接口。"""
    try:
        return subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
             "$ErrorActionPreference='Stop'; " + script],
            env={**os.environ, **{key: str(value) for key, value in values.items()}},
            check=True, capture_output=True, timeout=6,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
    except (OSError, subprocess.SubprocessError):
        raise PathBlocked("无法读取 Windows 出站证据") from None


def physical_interface():
    """选取有默认路由、关闭转发且地址唯一的物理 IPv4 接口。"""
    script = r"""
[Console]::OutputEncoding=[Text.Encoding]::UTF8
$items=@(Get-NetAdapter -Physical | Where-Object Status -eq Up | ForEach-Object {
  $a=$_
  $r=@(Get-NetRoute -InterfaceIndex $a.ifIndex -AddressFamily IPv4 | Where-Object DestinationPrefix -eq '0.0.0.0/0')
  if ($r.Count -gt 0) {
    $i=Get-NetIPInterface -InterfaceIndex $a.ifIndex -AddressFamily IPv4
    $v=@(Get-NetIPAddress -InterfaceIndex $a.ifIndex -AddressFamily IPv4 | Where-Object AddressState -eq Preferred | Select-Object -ExpandProperty IPAddress)
    [pscustomobject]@{name=$a.Name; index=$a.ifIndex; forwarding=[string]$i.Forwarding; addresses=$v}
  }
})
ConvertTo-Json -InputObject $items -Compress -Depth 4
"""
    try:
        interfaces = json.loads(_powershell(script).decode("utf-8-sig"))
        if not isinstance(interfaces, list) or len(interfaces) != 1:
            raise ValueError
        item = interfaces[0]
        if item["forwarding"] != "Disabled" or len(item["addresses"]) != 1:
            raise ValueError
        if not item["name"] or type(item["index"]) is not int or item["index"] <= 0:
            raise ValueError
        return item["name"], item["index"], str(ipaddress.IPv4Address(item["addresses"][0]))
    except (KeyError, TypeError, ValueError):
        raise PathBlocked("无法唯一确认转发关闭的物理 IPv4 出口") from None


def read_verge_settings(config_dir):
    """获取原 Verge 的命名管道与只读鉴权信息。"""
    try:
        with (Path(config_dir) / "clash-verge.yaml").open(encoding="utf-8-sig") as source:
            content = source.read(5 * 1024 * 1024 + 1)
        if len(content) > 5 * 1024 * 1024:
            raise ValueError
        config = YAML(typ="safe").load(content)
        pipe = config.get("external-controller-pipe")
        secret = config.get("secret") or ""
        if not isinstance(pipe, str) or not re.fullmatch(r"\\\\\.\\pipe\\[^\\/\r\n]+", pipe):
            raise ValueError
        if not isinstance(secret, str) or not re.fullmatch(r"[\x21-\x7e]*", secret):
            raise ValueError
        return pipe.rsplit("\\", 1)[1], secret
    except Exception:
        raise PathBlocked("无法读取 Verge 的本机只读控制管道") from None


def _verge_connections(pipe, secret):
    """只读取现有控制器的连接表。"""
    script = r"""
$pipe=[IO.Pipes.NamedPipeClientStream]::new('.', $env:CLASH_AUDIT_PIPE, [IO.Pipes.PipeDirection]::InOut)
try {
  $pipe.Connect(2000)
  $request=[Text.Encoding]::ASCII.GetBytes("GET /connections HTTP/1.1"+[char]13+[char]10+"Host: localhost"+[char]13+[char]10+"Authorization: Bearer "+$env:CLASH_AUDIT_SECRET+[char]13+[char]10+"Connection: close"+[char]13+[char]10+[char]13+[char]10)
  $pipe.Write($request,0,$request.Length)
  $buffer=New-Object byte[] 4096
  $out=[Console]::OpenStandardOutput()
  $total=0
  while (($count=$pipe.Read($buffer,0,$buffer.Length)) -gt 0) {
    $total += $count
    if ($total -gt 4194304) { throw 'Response exceeds limit' }
    $out.Write($buffer,0,$count)
  }
} finally { $pipe.Dispose() }
"""
    raw = _powershell(script, CLASH_AUDIT_PIPE=pipe, CLASH_AUDIT_SECRET=secret)
    class ResponseSocket:
        def makefile(self, *_):
            return io.BytesIO(raw)
    try:
        with http.client.HTTPResponse(ResponseSocket()) as response:
            response.begin()
            if response.status != 200:
                raise ValueError
            body = response.read(4 * 1024 * 1024 + 1)
            if len(body) > 4 * 1024 * 1024:
                raise ValueError
            connections = json.loads(body)["connections"]
        if not isinstance(connections, list):
            raise ValueError
        return connections
    except (ValueError, KeyError, http.client.HTTPException, OSError):
        raise PathBlocked("Verge 连接表未返回可验证结果") from None


def verify_egress(pid, interface, endpoint, verge):
    """验证节点实际连接、匹配物理接口路径并排除 Verge 接管。"""
    _, index, local = interface
    address, port = endpoint
    script = r"""
[Console]::OutputEncoding=[Text.Encoding]::UTF8
$idx=[int]$env:CLASH_AUDIT_IF
$a=Get-NetAdapter -InterfaceIndex $idx
$i=Get-NetIPInterface -InterfaceIndex $idx -AddressFamily IPv4
if (!$a.HardwareInterface -or [string]$a.Status -ne 'Up' -or [string]$i.Forwarding -ne 'Disabled') { throw 'Interface state changed' }
$rows=@(Get-NetTCPConnection -OwningProcess ([int]$env:CLASH_AUDIT_PID) -State Established |
  Where-Object { $_.RemoteAddress -eq $env:CLASH_AUDIT_IP -and $_.RemotePort -eq [int]$env:CLASH_AUDIT_PORT } |
  Select-Object LocalAddress,LocalPort)
$route=@(Find-NetRoute -RemoteIPAddress $env:CLASH_AUDIT_IP -InterfaceIndex $idx | Where-Object { $_.PSObject.Properties.Name -contains 'DestinationPrefix' })
if ($route.Count -ne 1 -or $route[0].InterfaceIndex -ne $idx) { throw 'Route does not match' }
ConvertTo-Json -InputObject $rows -Compress
"""
    try:
        sockets = json.loads(_powershell(script, CLASH_AUDIT_IF=index, CLASH_AUDIT_PID=pid,
                                        CLASH_AUDIT_IP=address, CLASH_AUDIT_PORT=port).decode("utf-8-sig"))
        if not sockets or any(row["LocalAddress"] != local for row in sockets):
            raise ValueError
        ports = {str(row["LocalPort"]) for row in sockets}
        for connection in _verge_connections(*verge):
            meta = connection["metadata"]
            if meta.get("sourceIP") == local and meta.get("destinationIP") == address and str(meta.get("sourcePort")) in ports:
                raise PathBlocked("Verge 已接管测速节点连接")
    except (KeyError, TypeError, ValueError):
        raise PathBlocked("未观察到可确认的物理 IPv4 节点连接") from None
