<div align="center">

# clash-speed-desk · Clash 带宽测速

**面向 Clash Verge / Mihomo 的独立真实下载带宽测速桌面与命令行工具**

[English](README_en.md) · 简体中文

[![Release](https://img.shields.io/github/v/release/Summer-kk/clash-speed-desk?style=flat-square&color=0D6EFF)](https://github.com/Summer-kk/clash-speed-desk/releases)
[![CI](https://img.shields.io/github/actions/workflow/status/Summer-kk/clash-speed-desk/ci-release.yml?branch=main&style=flat-square&label=CI)](https://github.com/Summer-kk/clash-speed-desk/actions)
[![License](https://img.shields.io/badge/License-MIT-0BA360.svg?style=flat-square)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square)](pyproject.toml)
[![Platform](https://img.shields.io/badge/Platform-Windows-0078D6?style=flat-square)](#快速上手)

</div>

[快速上手](#快速上手) · [功能对比](#为什么选择-clash-speed-desk) · [隔离原理](#隔离测速原理) · [常见问题](#常见问题) · [隐私与合规](#隐私与开源合规)

> **Ping 延迟低 ≠ 下载速度快。** 客户端自带的 `url-test` 测速仅测量往返握手耗时，无法识别出口限速与晚高峰拥塞。**clash-speed-desk** 通过独立沙盒拉取真实流式数据块，实测 `MB/s`、`Mbps` 与首包时间（`TTFB`），测速期间完全不影响你当前的日常上网。

![clash-speed-desk 桌面界面预览](docs/preview.png)
*桌面端浅色主题预览（图中为脱敏示例节点）：包含顶部动态状态胶囊、实时下行速率读数、参数开关及可排序全量带宽榜单。*

## 为什么选择 clash-speed-desk？

| 对比维度 | 客户端自带延迟测速 | 传统命令行测速工具 | **clash-speed-desk** |
| :--- | :---: | :---: | :---: |
| 真实下行带宽（`MB/s`、`Mbps`、`TTFB`） | 不支持 | 支持 | **支持 + 实时速率波形** |
| Clash Verge 零配置伴侣 | 原生 | 需手动传订阅或文件 | **自动探测 + YAML + 订阅** |
| 不中断当前 TUN 与日常上网 | 支持 | 部分工具会抢占端口 | **动态空闲端口完全隔离** |
| 独立桌面窗口（浅/深双主题） | 客户端内嵌 | 黑框 CLI / Docker Web | **Edge `--app` 独立应用窗** |
| 运行时依赖 | - | - | **纯 Python 标准库 + 本地前端** |

## 运行前置条件

- **操作系统**：Windows 10/11（桌面模式调用系统 Edge `--app` 独立窗口；`--cli` 模式可跨平台运行）。
- **Mihomo 核心**：需本机已安装 `verge-mihomo` / `mihomo`（自动探测 Clash Verge、Mihomo Party、FlClash、系统 `PATH` 或环境变量 `MIHOMO_CORE_PATH`）。本仓库**不内置**任何第三方 GPL 内核文件。

## 快速上手

### 方式一：下载便携版 EXE（免装 Python，推荐普通用户）

1. 前往 [GitHub Releases](https://github.com/Summer-kk/clash-speed-desk/releases) 下载 `ClashSpeedtest-win64.zip`。
2. 解压后双击 `ClashSpeedtest.exe` 即可打开独立桌面窗口。

### 方式二：源码运行

需 Python `>= 3.10`（已在 Windows Python 3.12 CI 与 3.14 环境验证）。

```powershell
git clone https://github.com/Summer-kk/clash-speed-desk.git
cd clash-speed-desk
pip install -r requirements.txt
python main.py
```

Windows 用户也可直接双击根目录的 `启动测速软件.bat`，将自动通过 `pythonw.exe` 无黑框静默拉起桌面窗口。

### 方式三：经典命令行模式（`--cli`）

```powershell
# 自动读取 Clash Verge 配置并全量测速
python main.py --cli

# 按正则筛选，并只测延时最低的前 5 个节点（单节点上限 10 MB）
python main.py --cli --filter "香港|日本|新加坡" --top 5 --size 10

# 指定本地 YAML 配置文件或远程订阅链接（仅内存解析）
python main.py --cli --config path/to/your_config.yaml
python main.py --cli --url "https://example.com/sub"
```

> 提示：[`examples/sample_config.yaml`](examples/sample_config.yaml) 仅使用 RFC-5737 占位 IP（`198.51.100.x`）演示格式，实际测速请使用你自己的配置文件。

<details>
<summary>展开查看完整 CLI 参数（`python main.py --cli --help`）</summary>

| 参数 | 缩写 | 默认值 | 说明 |
| :--- | :---: | :---: | :--- |
| `--filter` | `-f` | `""` | 按节点名称关键词或正则筛选测试节点 |
| `--size` | `-s` | `5` | 单节点下载数据量上限（MB，范围 `1`–`50`） |
| `--timeout` | `-t` | `6.0` | 单节点最大测速超时（秒） |
| `--top` | - | `0` | 仅测试初筛延时最低的前 N 个节点（`0` 为全部） |
| `--skip-ping` | - | `False` | 跳过并发 HTTP 204 初筛，直接全量下载测速 |
| `--config` | `-c` | `""` | 指定本地 Clash YAML 配置文件路径 |
| `--url` | `-u` | `""` | 指定 Clash YAML 订阅链接（仅内存解析） |
| `--export` | `-e` | `04_delivery/speedtest_report.md` | Markdown 报告输出路径（打包版默认输出到 EXE 同级 `speedtest_report.md`） |

</details>

## 隔离测速原理

```mermaid
flowchart LR
    UI["桌面界面 / CLI"] -->|"HTTP + SSE (127.0.0.1)"| Server["本地测速控制服务"]
    Server -->|"动态分配空闲端口"| Sandbox["独立 mihomo 测试核心"]
    Sandbox -->|"流式数据块测速"| CF["speed.cloudflare.com"]
    Daily["日常网页与 TUN 流量"] -.->|"零干扰互不冲突"| Verge["运行中的 Clash Verge"]
```

1. **阶段一（快速初筛）**：在隔离控制口并发执行 HTTP 204 探测（`gstatic.com/generate_204`），迅速剔除超时或死节点。
2. **阶段二（真实带宽）**：在沙盒中逐个切换节点，从 `speed.cloudflare.com/__down` 流式拉取数据块，实测 `MB/s`、`Mbps` 与首包时间 `TTFB`。

## 本地打包便携版 EXE

```powershell
pwsh -File scripts/build_exe.ps1
```

## 常见问题

- **测速会消耗很多代理流量吗？**  
  不会。第一阶段会先用极轻量的 204 请求剔除无效节点；第二阶段默认单节点上限仅 `5 MB`（可在界面自由切换 `3 / 5 / 10 / 20 MB`），默认超时 `6 秒` 自动截断。
- **没有安装 Clash Verge 可以使用吗？**  
  可以。在界面「配置来源」切换为「本地 YAML」或「订阅链接」即可；若你的 `mihomo.exe` 不在默认安装目录，设置环境变量 `MIHOMO_CORE_PATH` 指向该程序即可。
- **订阅链接和节点密码会被保存或上传吗？**  
  不会。所有导入的 YAML 与订阅链接均只在本地内存中解析，测速期间产生的临时核心配置在结束或中止后立即删除。

## 隐私与开源合规

- **不随附第三方 GPL 内核**：本仓库不内置也不二次分发 `mihomo` / `verge-mihomo.exe`，仅通过子进程调用用户本机已有核心，保持 [MIT License](LICENSE) 纯粹性。
- **仅限本地回环访问**：内置 HTTP/SSE 服务严格绑定 `127.0.0.1`，并对所有状态变更 `POST` 接口执行 `Origin` 同源校验。
- **参与贡献与安全上报**：请参阅 [CONTRIBUTING.md](CONTRIBUTING.md) 与 [SECURITY.md](SECURITY.md)。
