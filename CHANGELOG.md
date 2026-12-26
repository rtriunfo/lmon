# Changelog

lmon uses [semantic versioning](https://semver.org): `MAJOR.MINOR.PATCH`.

- **MAJOR**: a change that breaks how people use lmon, such as a removed or renamed flag, key or panel id
- **MINOR**: a new feature that keeps existing use working, such as a new panel, flag or data source
- **PATCH**: a bug fix or small change with no new features

Note changes under **Unreleased** as you make them. `./release.sh` turns that section into the next version's entry.

## [Unreleased]

## [1.7.0] - 2026-12-26

- `p` or `P` hides the process list, and the graphs grow to fill the screen. Press it again to bring the list back with the same sort, filter and scroll position. The hint line shows `p hide`.

## [1.6.0] - 2026-12-21

- README: explain why a process's GPU % can pass 100% on Intel and AMD (busy time is added up across GPU engines).
- `/` filters the process list by name or arguments as you type. `Enter` keeps the filter and `Esc` cancels or clears it. The hint line shows `/ filter` in place of `↑↓ scroll`.
- SWAP is left out on machines with no swap, instead of showing a constant 0%, freeing its slot for another panel. It appears if swap is turned on while lmon runs.

## [1.5.0] - 2026-12-20

- `g` / `Home` and `G` / `End` jump to the top or bottom of the process list.

## [1.4.0] - 2026-12-20

- A media server (Plex, Jellyfin, Emby) started after lmon now gets its `TX` panel straight away, instead of on the next start. A one-off `ffmpeg` doesn't add the panel. `--panels ...,tx` shows it as soon as it appears.

## [1.3.3] - 2026-12-20

- An unexpected error in one source (for example a kernel file in a format lmon doesn't know) no longer ends lmon: that source's panels show `–` until it answers again, and a failed process scan keeps the last table.

## [1.3.2] - 2026-12-19

- A bad option now says what was wrong (`lmon: bad --interval 'x'`) before the usage text.
- The process table no longer keeps a process's old arguments after it `exec`s another program (for example `sh -c "exec ffmpeg …"`), so the TX panel's hw/sw check also sees the right command line.
- Process names and arguments with CJK characters or emoji no longer push the rest of the row and the right border out of line, and combining marks, zero-width joiners and bidi controls are dropped.

## [1.3.1] - 2026-12-18

- Homebrew installs no longer need a C compiler: each release now publishes a prebuilt bottle. The formula runs the untouched lmon zipapp through a small wrapper with Homebrew's Python.

## [1.3.0] - 2026-12-18

- `lmon --enable-extra`: one command, with one sudo password prompt, to get the power and VID panels without running lmon as root. It installs a RAPL udev rule and sets `kernel.perf_event_paranoid = 0`, now and at boot. `--extra-status` shows what is enabled and `--disable-extra` undoes it. `--list-panels` suggests it when the counters are root only. `access.sh` does the same from a clone.
- Homebrew (Linux): `brew install rtriunfo/lmon/lmon` from the new rtriunfo/homebrew-lmon tap. `release.sh` updates the formula on each release, and `./release.sh --brew vX.Y.Z` redoes it for an existing tag.
- `release.sh` now publishes a GitHub release with the built `lmon` attached, and `./release.sh --github vX.Y.Z` publishes one for an existing tag.

## [1.2.0] - 2026-12-16

- Wide screens at least 30 rows tall show up to 16 panels in 4 rows (was 12). The process table gets shorter instead of the boxes, so running with sudo no longer drops LOAD, DISK R, DISK W and FAN.

## [1.1.0] - 2026-12-16

- Add `release.sh` to cut releases: bump the version, write the changelog entry, commit, tag and push.
- Split the code into a package of small modules in `src/lmon/`. `./lmon` runs it from the checkout. `install.sh` still installs a single executable file, now bundled by `build.py`. Behaviour and output are unchanged.
- Add a test suite (`python3 -m unittest discover -s tests`, standard library only), with fake `/proc` and `/sys` trees and screen snapshots.
- The version now lives in `src/lmon/__init__.py`.
- Power panels when RAPL is readable (run with sudo, or a udev rule): CPU W now measures the cores, the integrated Intel GPU gets GPU W from the uncore counter, and a new PWR panel shows the whole chip plus memory.
- New VID panel (run with sudo): Intel video engine use from the i915 perf counters, showing whether transcodes really use the hardware encoder.
- As root, the GPU column covers every user's processes, so a media server's transcoder shows its own GPU use.
- Power graphs without a known power limit scale against at least 5 W, so idle readings such as GPU 0.1W no longer fill the box.
- DISK R and DISK W drop to priority 4, so power and VID panels win the last slots on a full screen. Narrow screens on machines with a media server now show SWAP instead of DISK R.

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

[1.7.0]: https://github.com/rtriunfo/lmon/releases/tag/v1.7.0
[1.6.0]: https://github.com/rtriunfo/lmon/releases/tag/v1.6.0
[1.5.0]: https://github.com/rtriunfo/lmon/releases/tag/v1.5.0
[1.4.0]: https://github.com/rtriunfo/lmon/releases/tag/v1.4.0
[1.3.3]: https://github.com/rtriunfo/lmon/releases/tag/v1.3.3
[1.3.2]: https://github.com/rtriunfo/lmon/releases/tag/v1.3.2
[1.3.1]: https://github.com/rtriunfo/lmon/releases/tag/v1.3.1
[1.3.0]: https://github.com/rtriunfo/lmon/releases/tag/v1.3.0
[1.2.0]: https://github.com/rtriunfo/lmon/releases/tag/v1.2.0
[1.1.0]: https://github.com/rtriunfo/lmon/releases/tag/v1.1.0
[1.0.0]: https://github.com/rtriunfo/lmon/releases/tag/v1.0.0
