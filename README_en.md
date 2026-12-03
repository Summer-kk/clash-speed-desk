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

![Desktop speed test with sanitized demo nodes](docs/preview.png)

## Quick start

Use Windows with a local Clash Verge and Mihomo installation for testing. The desktop window uses Microsoft Edge.

1. Download `ClashSpeedtest-win64.zip` from [GitHub Releases](https://github.com/Summer-kk/clash-speed-desk/releases).
2. Extract it and open `ClashSpeedtest.exe`. Select Clash Verge as the configuration source to see the detected nodes.
3. Click Start. Compatibility mode accepts hostname-based nodes by default. Testing uses network traffic.

## Test scope

The isolated Mihomo core handles hostname-based nodes by default. Enable strict outbound verification in the desktop app or use --strict-egress in the CLI for standalone HTTP/SOCKS5 nodes with public IPv4 literals, a verifiable physical exit, and a readable Clash Verge control pipe. Valid short samples show measured data. Compatibility mode passed a live test with one hostname-based SOCKS5 node.

The desktop shows throughput (MiB/s and Mbps), latency, and time to first byte. It exports Markdown on request and asks before replacing an existing report. The portable app writes the report next to the EXE.

The [sample YAML](examples/sample_config.yaml) uses addresses reserved for documentation.

## Run from source and build

Run from the repository root with Python 3.10 or newer. Set `MIHOMO_CORE_PATH` to select a local Mihomo executable.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
.\.venv\Scripts\python.exe main.py --cli --help
```

Use `--export <path>` to export from the CLI. Add `--overwrite` to replace an existing file.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s 03_tests -v
.\.venv\Scripts\python.exe -m pip install "pyinstaller>=6.0"
pwsh -File 02_src/tools/build_exe.ps1
```

The build script checks loopback startup, static assets, and clean shutdown. It writes `04_runs/windows_build/results/ClashSpeedtest.exe`.

[Contributing](CONTRIBUTING.md) · [Report a security issue](SECURITY.md) · [MIT License](LICENSE)
