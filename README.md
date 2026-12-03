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

![桌面测速界面，使用脱敏演示节点](docs/preview.png)

## 快速上手

在 Windows 上使用。测速需要本机有 Clash Verge 和 Mihomo，桌面窗口使用 Microsoft Edge。

1. 从 [GitHub Releases](https://github.com/Summer-kk/clash-speed-desk/releases) 下载 `ClashSpeedtest-win64.zip`。
2. 解压并打开 `ClashSpeedtest.exe`。配置来源选择「Clash Verge」，首页会显示识别到的节点数。
3. 点击开始后，默认兼容模式支持域名节点。测速会消耗网络流量。

## 测速范围

默认由独立 Mihomo 处理域名节点。桌面「严格出站验证」或 CLI 参数 --strict-egress 可选，要求公网 IPv4 字面地址的独立 HTTP/SOCKS5 节点、可验证的物理出口和可读的 Clash Verge 控制管道。有效短样本会显示测速数据。兼容模式已在单个域名 SOCKS5 节点上实测通过。

桌面可查看吞吐量（MiB/s、Mbps）、延时和首包时间，并手动导出 Markdown 报告。测速大小单位为 MiB。双击 EXE 后，手动导出的报告保存在 EXE 同目录，覆盖前需确认。

[示例 YAML](examples/sample_config.yaml) 使用文档保留地址，仅示范结构。

## 源码运行与打包

在仓库根目录执行。源码需要 Python 3.10 或更新版本。可用 `MIHOMO_CORE_PATH` 指定本机 Mihomo 程序。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
.\.venv\Scripts\python.exe main.py --cli --help
```

使用 CLI 时可传入 `--export <路径>` 手动导出，覆盖需加 `--overwrite`。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s 03_tests -v
.\.venv\Scripts\python.exe -m pip install "pyinstaller>=6.0"
pwsh -File 02_src/tools/build_exe.ps1
```

构建脚本会验证 EXE 的回环启动、静态资源和正常退出。产物位于 `04_runs/windows_build/results/ClashSpeedtest.exe`。

[参与贡献](CONTRIBUTING.md) · [安全上报](SECURITY.md) · [MIT License](LICENSE)
