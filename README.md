# lmon

A terminal system monitor for Linux that stays readable on a phone over SSH. It is a single Python file with no dependencies: it reads `/proc` and `/sys` directly and needs neither root nor `pip`.

```
 myhost (12 CPU · 14.9G) · up 11h 43m
╭─ CPU 3% ───╮╭─ GPU 0% ───╮╭─ RAM 23% ─╮╭─ CPU 50° ─╮
│          ▁ ││            ││        ▂▂ ││        ▅▄ │
╰────────────╯╰────────────╯╰───────────╯╰───────────╯
╭─ TX 0 ─────╮╭─ SWAP 0% ──╮╭LOAD 0.18──╮╭─ NET↓ 11K ╮
│            ││         ▁▁ ││        ▁▁ ││         █ │
╰────────────╯╰────────────╯╰───────────╯╰───────────╯
╭─ NET↑ 278K ╮╭─ DISK R 3K ╮╭DISK W 869K╮╭─ FAN 1184 ╮
│          █ ││          █ ││         █ ││        ▂▂ │
╰────────────╯╰────────────╯╰───────────╯╰───────────╯
```

The screen is a grid of metric boxes, each with a bar-history graph, above a scrollable process table. lmon probes the machine at start-up and shows only the panels it can actually read, so a GPU, sensor or battery that isn't there is left out rather than shown as 0.

## Requirements

- Linux with Python 3.8 or newer (standard library only)
- A terminal with UTF-8 support, for the box and bar characters
- NVIDIA panels only: the NVIDIA driver, which provides `libnvidia-ml.so.1` and `nvidia-smi`

## Install

```sh
git clone https://github.com/rtriunfo/lmon.git
cd lmon
mkdir -p ~/.local/bin
cp lmon ~/.local/bin/lmon
chmod +x ~/.local/bin/lmon
```

The repository is private, so cloning needs GitHub access: run `gh auth login` first, or use `gh repo clone rtriunfo/lmon`.

Make sure `~/.local/bin` is on your `PATH`. Most distributions add it automatically; otherwise add this line to `~/.bashrc` or `~/.zshrc`:

```sh
export PATH="$HOME/.local/bin:$PATH"
```

To update, run `git pull` in the clone and copy the file again.

## Usage

```sh
lmon                    # live view
lmon --interval 2000    # sample every 2 s instead of every 1 s
lmon --panels cpu,gpu,ram,net,tx   # choose the panels and their order
lmon --list-panels      # list the panels found on this machine, with their sources
lmon --dump 54x30       # print one 54x30 frame as plain text and exit
```

| Flag | Effect |
|---|---|
| `--interval MS` | Starting sample interval, 250–5000 ms (default 1000) |
| `--panels a,b,c` | Show exactly these panels in this order, ignoring the usual priority and cap. Also works with `--dump`. |
| `--list-panels` | Print the detected panels with their ids and data sources, then exit |
| `--dump WxH` | Take two samples 1 s apart, print one frame at W columns by H rows, then exit. Useful for testing and for scripts. |

### Keys

| Key | Action |
|---|---|
| `q`, `Q`, `Esc`, `Ctrl-C` | Quit |
| `s` | Cycle the process sort: cpu, mem, gpu (when the GPU column is shown), pid |
| `↓` / `j`, `↑` / `k` | Scroll the process list one row |
| `PgDn`, `PgUp` | Scroll 10 rows |
| `+` or `=`, `-` | Make sampling slower or faster by 250 ms |

## Panels

| Id | Label | Shown when | Source |
|---|---|---|---|
| `cpu` | CPU % | always | `/proc/stat` |
| `gpu` | GPU % | a GPU is found | Intel: sleep (RC6) counter; AMD: `gpu_busy_percent`; NVIDIA: NVML or `nvidia-smi` |
| `ram` | RAM % | always | `/proc/meminfo` |
| `vram` | VRAM | the GPU reports VRAM (AMD, NVIDIA) | sysfs or NVML |
| `cputemp` | CPU ° | a CPU temperature sensor is found | `coretemp`, `k10temp`, `zenpower`, thermal zones |
| `gputemp` | GPU ° | the GPU reports a temperature | hwmon or NVML |
| `cpuw` | CPU W | RAPL energy counter is readable (usually root only) | `/sys/class/powercap` |
| `gpuw` | GPU W | the GPU reports power | hwmon or NVML |
| `tx` | TX | a media server (Plex, Jellyfin, Emby) is visible | process command lines |
| `swap` | SWAP % | always | `/proc/meminfo` |
| `load` | LOAD | always | `/proc/loadavg` |
| `netrx`, `nettx` | NET↓, NET↑ | always | `/proc/net/dev`, physical interfaces only |
| `diskr`, `diskw` | DISK R, DISK W | always | `/proc/diskstats`, whole disks only |
| `bat` | BAT % | a battery exists | `/sys/class/power_supply` |
| `fan` | FAN | a fan reads above 0 RPM | hwmon |
| `nvme` | NVMe ° | an NVMe drive reports a temperature | hwmon |

`--panels` also accepts `net` (both network panels) and `disk` (both disk panels). On a machine with several GPUs, `gpu` means every GPU and `gpu1` means only the second; the same applies to `vram`, `gputemp` and `gpuw`.

Up to 12 panels are shown on screens 44 columns or wider (4 per row), and up to 8 on narrower screens (2 per row). When more are available, the most important ones are kept.

Value colours: green under 60%, yellow from 60% to 85%, red above 85%. Temperatures turn yellow at 70° and red at 85°. Battery is inverted: yellow under 30%, red under 15%.

### TX: media transcodes

On a media server, `TX` counts running transcodes (`Plex Transcoder` or `ffmpeg` processes) and shows how they run:

- `hw`: on the GPU (VAAPI, Quick Sync, NVENC and similar)
- `sw`: on the CPU, shown in yellow because it usually means hardware transcoding failed
- `mix`: some of each
- `cp`: video copied without transcoding (a remux)

Closing a browser tab doesn't always stop a Plex transcode straight away. Plex ends it when the session times out, a few minutes later, so `TX` can stay up for a while. Press stop in the player first to end it at once.

### Process table

The process table lists every process with PID, name and arguments, CPU % and memory, sorted by CPU by default. A GPU column is added on NVIDIA machines (GPU memory per process) or when lmon finds a process using the GPU (busy %). GPU usage is only visible for your own processes; others show `–`.

## Notes

- lmon never needs root. Sources that need root, such as CPU power on recent kernels, are skipped.
- Sampling uses under 2% of one core at the default 1 s interval. Most of that is the kernel producing `/proc/<pid>/stat` for the process table.
- A sensor that stops answering while lmon runs keeps its panel and shows `–`. lmon only probes for sources at start-up, so restart it to pick up new hardware or a media server started later.
- The design and data sources are described in detail in [lmon-spec.md](lmon-spec.md).
