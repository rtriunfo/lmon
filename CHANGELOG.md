# Changelog

lmon uses [semantic versioning](https://semver.org): `MAJOR.MINOR.PATCH`.

- **MAJOR**: a change that breaks how people use lmon, such as a removed or renamed flag, key or panel id
- **MINOR**: a new feature that keeps existing use working, such as a new panel, flag or data source
- **PATCH**: a bug fix or small change with no new features

Note changes under **Unreleased** as you make them. `./release.sh` turns that section into the next version's entry.

## [Unreleased]

- Add `release.sh` to cut releases: bump the version, write the changelog entry, commit, tag and push.
- Split the code into a package of small modules in `src/lmon/`. `./lmon` runs it from the checkout. `install.sh` still installs a single executable file, now bundled by `build.py`. Behaviour and output are unchanged.
- Add a test suite (`python3 -m unittest discover -s tests`, standard library only), with fake `/proc` and `/sys` trees and screen snapshots.
- The version now lives in `src/lmon/__init__.py`.

## [1.0.0] - 2026-12-15

First release, built from `lmon-spec.md`.

- Grid of metric boxes with bar-history graphs above a sortable, scrollable process table. Rounded borders and colour levels. Lays out 4 boxes per row on screens 44+ columns wide and 2 per row on narrower ones.
- Core panels: CPU, RAM, SWAP, LOAD, NET↓/NET↑ (physical interfaces only) and DISK R/W (whole disks only).
- GPU panels:
  - Intel: busy % from the sleep (RC6) counter, falling back to the clock in MHz.
  - AMD (amdgpu): busy %, VRAM, temperature and power.
  - NVIDIA: through NVML, with `nvidia-smi` as a fallback.
- Sensor panels: CPU temperature, NVMe temperature, fan (scaled to the fan's reported maximum), CPU power (RAPL, when readable) and battery.
- TX panel for media servers (Plex, Jellyfin, Emby): counts transcodes and marks them hw, sw, mix or cp.
- Process table: GPU column on NVIDIA machines, or once a GPU client process is found.
- Panel auto-detection with a priority cap. Missing sources are left out, never shown as 0.
- Flags: `--interval`, `--panels`, `--list-panels`, `--dump` and `--version`.
- `install.sh` to install, update (`--pull`) and uninstall. It stamps the git commit into the installed copy.

[1.0.0]: https://github.com/rtriunfo/lmon/releases/tag/v1.0.0
