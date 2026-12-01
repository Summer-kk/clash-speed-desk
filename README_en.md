<div align="center">

# clash-speed-desk

**Isolated real-download bandwidth speedtest desktop & CLI tool for Clash Verge / Mihomo**

[简体中文](README.md) · English

[![Release](https://img.shields.io/github/v/release/Summer-kk/clash-speed-desk?style=flat-square&color=0D6EFF)](https://github.com/Summer-kk/clash-speed-desk/releases)
[![CI](https://img.shields.io/github/actions/workflow/status/Summer-kk/clash-speed-desk/ci-release.yml?branch=main&style=flat-square&label=CI)](https://github.com/Summer-kk/clash-speed-desk/actions)
[![License](https://img.shields.io/badge/License-MIT-0BA360.svg?style=flat-square)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square)](pyproject.toml)
[![Platform](https://img.shields.io/badge/Platform-Windows-0078D6?style=flat-square)](#quick-start)

</div>

[Quick Start](#quick-start) · [Comparison](#why-clash-speed-desk) · [How It Works](#how-it-works) · [FAQ](#faq) · [Privacy & Compliance](#privacy--compliance)

> **Low Ping ≠ High Speed.** Built-in proxy latency checks (`url-test` / TCP Ping) only measure round-trip handshake time, often pointing to congested or throttled nodes. **clash-speed-desk** spawns an isolated `mihomo` core on dynamic local ports to measure real streaming download throughput (`MB/s`, `Mbps`) and Time-To-First-Byte (`TTFB`) without interrupting your daily traffic.

![clash-speed-desk Desktop UI Preview](docs/preview.png)
*Desktop preview (light theme with sanitized demo nodes): top status capsule, live download throughput readout, parameter controls, and sortable ranking table.*

## Why clash-speed-desk?

| Capability | Client Built-in Ping | Traditional CLI Speedtesters | **clash-speed-desk** |
| :--- | :---: | :---: | :---: |
| Real Download Throughput (`MB/s`, `Mbps`, `TTFB`) | No | Yes | **Yes + Live Waveform** |
| Clash Verge Zero-Config Companion | Yes | No (manual YAML/URL) | **Auto-Detect + YAML + URL** |
| Non-Disruptive to Active TUN / Proxy | Yes | May conflict on ports | **Dynamic Free Ports** |
| Standalone Desktop Window (Light / Dark) | Client-bound | CLI / Docker Web | **Edge `--app` Window** |
| Lightweight Runtime | - | - | **Python Stdlib + Local UI** |

## Prerequisites

- **OS**: Windows 10/11 (GUI desktop mode uses Microsoft Edge `--app` window; `--cli` works cross-platform where `mihomo` is available).
- **Mihomo Core**: Requires a local `verge-mihomo` / `mihomo` binary (automatically detected from Clash Verge, Mihomo Party, FlClash, `PATH`, or `MIHOMO_CORE_PATH`). This project does **not** bundle any GPL core binary.

## Quick Start

### Option 1: Portable Windows EXE (No Python Required)

1. Download `ClashSpeedtest-win64.zip` from [GitHub Releases](https://github.com/Summer-kk/clash-speed-desk/releases).
2. Extract the archive and double-click `ClashSpeedtest.exe`.

### Option 2: Run from Source

Requires Python `>= 3.10` (CI-tested on Windows with Python 3.12).

```powershell
git clone https://github.com/Summer-kk/clash-speed-desk.git
cd clash-speed-desk
pip install -r requirements.txt
python main.py
```

On Windows, you can also double-click `启动测速软件.bat` to launch silently via `pythonw.exe` without keeping a terminal window open.

### Option 3: Classic CLI Mode (`--cli`)

```powershell
# Benchmark all available nodes from auto-detected Clash Verge config
python main.py --cli

# Filter by regex and test the top 5 lowest-latency nodes (10 MB cap per node)
python main.py --cli --filter "HK|JP|SG" --top 5 --size 10

# Load nodes from a standalone Clash YAML file or subscription URL (in-memory only)
python main.py --cli --config path/to/your_config.yaml
python main.py --cli --url "https://example.com/sub"
```

> Note: [`examples/sample_config.yaml`](examples/sample_config.yaml) contains placeholder RFC-5737 IPs (`198.51.100.x`) for format reference only.

<details>
<summary>Full CLI options (`python main.py --cli --help`)</summary>

| Option | Short | Default | Description |
| :--- | :---: | :---: | :--- |
| `--filter` | `-f` | `""` | Filter node names by keyword or regex |
| `--size` | `-s` | `5` | Max download size per node in MB (`1`–`50`) |
| `--timeout` | `-t` | `6.0` | Per-node timeout in seconds |
| `--top` | - | `0` | Benchmark only the top N lowest-latency nodes (`0` = all) |
| `--skip-ping` | - | `False` | Skip concurrent HTTP 204 pre-screening |
| `--config` | `-c` | `""` | Path to a local Clash YAML config file |
| `--url` | `-u` | `""` | Clash YAML subscription URL (parsed in-memory only) |
| `--export` | `-e` | `04_delivery/speedtest_report.md` | Markdown report output path (`speedtest_report.md` next to EXE when packaged) |

</details>

## How It Works

```mermaid
flowchart LR
    UI["Desktop UI / CLI"] -->|"HTTP + SSE (127.0.0.1)"| Server["Local Controller"]
    Server -->|"Dynamic Free Ports"| Sandbox["Isolated mihomo Subprocess"]
    Sandbox -->|"Stream Payload"| CF["speed.cloudflare.com"]
    Daily["Your Daily Apps & TUN"] -.->|"Untouched"| Verge["Active Clash Verge"]
```

1. **Stage 1 (Pre-screen)**: Runs concurrent HTTP 204 checks (`gstatic.com/generate_204`) via the isolated controller to drop unreachable nodes quickly.
2. **Stage 2 (Bandwidth Test)**: Switches nodes sequentially in the sandbox and streams payload chunks from `speed.cloudflare.com/__down` to compute real `MB/s`, `Mbps`, and `TTFB`.

## Build Portable EXE Locally

```powershell
pwsh -File scripts/build_exe.ps1
```

## FAQ

- **Does this consume a lot of proxy data?**  
  Unreachable nodes are filtered out before downloading. Valid nodes default to a `5 MB` cap (selectable `3 / 5 / 10 / 20 MB` in UI) and stop at `6s` by default.
- **Can I use it without Clash Verge installed?**  
  Yes. Switch the source selector in the UI to **Local YAML** or **Subscription URL**, and set `MIHOMO_CORE_PATH` if your `mihomo.exe` is in a custom location.
- **Are my subscription links or node credentials stored?**  
  No. Uploaded YAML files and subscription URLs stay strictly in memory, and temporary runner configs are deleted immediately on completion or cancellation.

## Privacy & Compliance

- **No Bundled GPL Core**: Does not redistribute `mihomo` / `verge-mihomo.exe`; invokes your local binary via subprocess to keep this repository cleanly under the [MIT License](LICENSE).
- **Localhost Only**: The built-in HTTP/SSE server binds strictly to `127.0.0.1` and enforces `Origin` validation on all state-mutating `POST` routes.
- **Contribute & Security**: See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).
