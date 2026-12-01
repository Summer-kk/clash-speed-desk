# clash-speed-desk (Clash Verge Speedtest)

[简体中文](README.md) | English

A lightweight, isolated **real-download bandwidth speedtest** desktop & CLI tool for Clash Verge / Mihomo. Designed to solve the common issue where a proxy node shows low Ping latency but suffers from poor actual download throughput.

## Why This Tool?

- **Real Throughput over Ping**: Streams real payload chunks (via Cloudflare speedtest endpoint) to measure actual `MB/s`, `Mbps`, and Time-To-First-Byte (`TTFB`), rather than relying solely on ICMP/TCP ping.
- **Isolated Sandbox Core**: Spawns a separate `mihomo` process on dynamic local ports (`127.0.0.1`) so your active TUN mode and daily browsing remain uninterrupted.
- **Multiple Config Sources**:
  - **Clash Verge Auto-Detection** (zero-config companion mode)
  - **Local YAML Import** (drag & drop or select file)
  - **Subscription URL** (parsed strictly in-memory, never written to disk)
- **Modern Desktop UI & CLI**: Zero extra GUI dependencies on Windows (Edge `--app` mode with Light/Dark themes and live waveform), plus a full-featured `--cli` mode.

## Quick Start

### 1. Run from Source
```bash
pip install -r requirements.txt
python main.py
```

On Windows, you can also double-click `启动测速软件.bat` to launch silently without a console window.

### 2. CLI Mode
```bash
# Test all available nodes
python main.py --cli

# Filter nodes by keyword/regex and test top 5 lowest-latency nodes
python main.py --cli --filter "HK|JP" --top 5 --size 10

# Test a standalone YAML file or subscription URL
python main.py --cli --config examples/sample_config.yaml
python main.py --cli --url "https://example.com/sub"
```

## Build Windows Portable EXE

```powershell
pwsh -File scripts/build_exe.ps1
```

## Privacy & Compliance

- **No Bundled GPL Core**: This project does not bundle or redistribute `mihomo` / `verge-mihomo.exe`. It invokes the user's locally installed core binary (or `MIHOMO_CORE_PATH`) as an external subprocess.
- **In-Memory Subscription Handling**: Imported YAML content and subscription URLs are processed in memory only; temporary test configs created during runs are removed immediately upon completion or cancellation.
- **Localhost Only**: The built-in HTTP/SSE server binds strictly to `127.0.0.1` with `Origin` validation on state-mutating endpoints.

## License

[MIT License](LICENSE)
