# clash-speed-desk · Clash 带宽测速

[English](README_en.md) | 简体中文

专为 Clash Verge / Mihomo 设计的独立**真实下载带宽测速**桌面与命令行工具，解决“Ping 延迟低但实际下载龟速、看视频卡顿”的痛点。

## 核心特性

- **真实下载吞吐量测试**：基于流式数据块下载实测真实 `MB/s`、`Mbps` 与首包时间（`TTFB`），拒绝只看表面 Ping 延迟。
- **独立沙盒隔离**：在自动分配的本地空闲端口启动独立 `mihomo` 核心进程，**完全不打断你当前的日常上网与 TUN 模式**，支持随时安全中止。
- **三种配置来源**：
  - **Clash Verge 自动探测**（零配置开箱即测）
  - **本地 YAML 文件导入**（支持拖拽或选择文件）
  - **订阅链接解析**（纯内存拉取解析，不落盘保存）
- **现代磨砂桌面界面 + CLI 双模式**：Windows 下零第三方 GUI 依赖直接通过 Edge 独立应用窗口呈现（支持浅/深双主题、动态状态胶囊实时状态、实时下载波形与可排序榜单），同时保留 `--cli` 命令行模式。

## 快速开始

### 1. 源码运行
```bash
pip install -r requirements.txt
python main.py
```
Windows 用户可直接双击根目录的 `启动测速软件.bat` 无黑框一键启动。

### 2. 命令行模式（`--cli`）
```bash
# 全量测速
python main.py --cli

# 正则筛选并仅测延时最低的前 5 个节点（单节点 10 MB）
python main.py --cli --filter "香港|日本" --top 5 --size 10

# 指定本地 YAML 或订阅链接
python main.py --cli --config examples/sample_config.yaml
python main.py --cli --url "https://example.com/sub"
```

## 打包 Windows 便携版 EXE

```powershell
pwsh -File scripts/build_exe.ps1
```

## 隐私与开源合规说明

- **不随附第三方内核**：本项目不内置也不二次分发 `mihomo` / `verge-mihomo.exe`，仅在运行时通过子进程调用用户本机已有核心（或通过 `MIHOMO_CORE_PATH` 指定），保持 MIT 协议纯粹性。
- **订阅与配置不落盘**：导入的本地 YAML 内容与订阅链接仅在本地内存解析，测速期间生成的临时核心配置在结束或中止后立即清理。
- **仅限本地回环访问**：内置 HTTP/SSE 服务严格绑定 `127.0.0.1`，并对状态变更接口执行 `Origin` 同源校验。

## 开源协议

[MIT License](LICENSE)
