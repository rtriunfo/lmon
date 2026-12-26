# lmon

A terminal system monitor for Linux that stays readable on a phone over SSH. It installs as a single executable file with no dependencies: it reads `/proc` and `/sys` directly and needs neither root nor `pip`.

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

<p align="center">
  <img src="docs/iphone.png" width="360" alt="lmon over SSH on an iPhone Pro Max, run with sudo: 16 panels including VID, CPU/GPU power and PWR, above the process table">
</p>
<p align="center"><em>Over SSH on an iPhone Pro Max, run with sudo (Intel media server, 16 panels)</em></p>

## Requirements

- Linux with Python 3.8 or newer (standard library only)
- A terminal with UTF-8 support, for the box and bar characters
- NVIDIA panels only: the NVIDIA driver, which provides `libnvidia-ml.so.1` and `nvidia-smi`

## Install

Three ways, all giving the same single `lmon` file: Homebrew, a release download, or a clone with `install.sh`. The clone is best if you want to follow `main` or work on lmon.

### Homebrew (Linux)

```sh
brew install rtriunfo/lmon/lmon
brew upgrade lmon          # after a new release
```

This uses the [rtriunfo/homebrew-lmon](https://github.com/rtriunfo/homebrew-lmon) tap. It installs a prebuilt bottle (lmon is pure Python, so one bottle fits every Linux machine), so no compiler is needed, and runs lmon with Homebrew's Python. `lmon --version` shows `(brew)` in place of a git commit. lmon is Linux-only, so there's no macOS formula. If you also installed with `install.sh`, whichever of `~/.local/bin` and Homebrew's `bin` comes first on your `PATH` wins; brew warns about this. Remove one with `./install.sh --uninstall` or `brew uninstall lmon`.

### From a clone

```sh
git clone https://github.com/rtriunfo/lmon.git
cd lmon
./install.sh
```

`install.sh` checks for Python 3.8 or newer, bundles the code in `src/lmon/` into one executable file, test-runs it, then installs it as `~/.local/bin/lmon`. It warns if that folder isn't on your `PATH`; most distributions add it automatically, otherwise add this line to `~/.bashrc` or `~/.zshrc`:

```sh
export PATH="$HOME/.local/bin:$PATH"
```

### Install from a GitHub release

Each [release](https://github.com/rtriunfo/lmon/releases) has the built `lmon` file attached, so you can install it without cloning or building. It's the same single executable `install.sh` produces. Download it with `curl`:

```sh
mkdir -p ~/.local/bin
curl -fL -o ~/.local/bin/lmon https://github.com/rtriunfo/lmon/releases/latest/download/lmon
chmod +x ~/.local/bin/lmon
lmon --version
```

For a specific version, use `https://github.com/rtriunfo/lmon/releases/download/v1.2.0/lmon`. With `gh`: `gh release download --repo rtriunfo/lmon --pattern lmon --dir ~/.local/bin --clobber`. Run the same commands again to update. For a root-owned copy to use with sudo, download into a temporary folder and `sudo install -m 755 lmon /usr/local/bin/lmon`.

### Update

```sh
cd lmon
./install.sh --pull     # git pull, then install the new version
```

This is the same as running `git pull` and then `./install.sh`. The script reports the change, for example `updated lmon 1.0.0 (c001ea8) -> lmon 1.1.0 (4f2a9e1)`, or says the version is already installed. A running lmon keeps working while it updates; restart it to get the new version.

### Install options

| Option | Effect |
|---|---|
| `--pull` | Run `git pull --ff-only` in the clone before installing |
| `--dir DIR` | Install into `DIR` instead of `~/.local/bin` (or set `LMON_DIR`) |
| `--uninstall` | Remove the installed `lmon` |

To check what is installed, run `lmon --version`. It prints the version and the git commit it was installed from, for example `lmon 1.0.0 (c001ea8)`. A `-dirty` suffix means the clone had uncommitted changes to the code in `src/` when it was installed.

## Usage

```sh
lmon                    # live view
lmon --interval 2000    # sample every 2 s instead of every 1 s
lmon --panels cpu,gpu,ram,net,tx   # choose the panels and their order
lmon --list-panels      # list the panels found on this machine, with their sources
lmon --dump 54x30       # print one 54x30 frame as plain text and exit
lmon --version          # print the installed version
```

| Flag | Effect |
|---|---|
| `--interval MS` | Starting sample interval, 250–5000 ms (default 1000) |
| `--panels a,b,c` | Show exactly these panels in this order, ignoring the usual priority and cap. Also works with `--dump`. |
| `--list-panels` | Print the detected panels with their ids and data sources, then exit |
| `--dump WxH` | Take two samples 1 s apart, print one frame at W columns by H rows, then exit. Useful for testing and for scripts. |
| `--version` | Print the version (and the git commit when installed with `install.sh`), then exit |

### Keys

| Key | Action |
|---|---|
| `q`, `Q`, `Esc`, `Ctrl-C` | Quit (with a filter set, `Esc` clears the filter first) |
| `s` | Cycle the process sort: cpu, mem, gpu (when the GPU column is shown), pid |
| `↓` / `j`, `↑` / `k` | Scroll the process list one row |
| `PgDn`, `PgUp` | Scroll 10 rows |
| `g` / `Home`, `G` / `End` | Jump to the top or bottom of the process list |
| `/` | Filter the process list by name or arguments, case ignored. The list narrows as you type; `Enter` keeps the filter, `Esc` cancels. The title then shows how many processes match. |
| `p`, `P` | Hide the process list so the graphs fill the screen, or bring it back. Sort, filter and scroll position are kept. While it is hidden, `s` and the scroll keys do nothing, `/` brings it back, and `Esc` quits. |
| `+` or `=`, `-` | Make sampling slower or faster by 250 ms |

## Panels

| Id | Label | Shown when | Source |
|---|---|---|---|
| `cpu` | CPU % | always | `/proc/stat` |
| `gpu` | GPU % | a GPU is found | Intel: sleep (RC6) counter; AMD: `gpu_busy_percent`; NVIDIA: NVML or `nvidia-smi` |
| `vid` | VID % | Intel GPU, run as root | i915 video engine counters (the hardware encoder) |
| `ram` | RAM % | always | `/proc/meminfo` |
| `vram` | VRAM | the GPU reports VRAM (AMD, NVIDIA) | sysfs or NVML |
| `cputemp` | CPU ° | a CPU temperature sensor is found | `coretemp`, `k10temp`, `zenpower`, thermal zones |
| `gputemp` | GPU ° | the GPU reports a temperature | hwmon or NVML |
| `cpuw` | CPU W | RAPL is readable (root, or `lmon --enable-extra`) | RAPL `core`, else `package` |
| `gpuw` | GPU W | the GPU reports power | hwmon or NVML; integrated Intel: RAPL `uncore` |
| `pwr` | PWR | RAPL is readable | RAPL `psys`, else `package` + `dram`: the chip and memory, not wall power |
| `tx` | TX | a media server (Plex, Jellyfin, Emby) is visible | process command lines |
| `swap` | SWAP % | the machine has swap (also added when swap is turned on later) | `/proc/meminfo` |
| `load` | LOAD | always | `/proc/loadavg` |
| `netrx`, `nettx` | NET↓, NET↑ | always | `/proc/net/dev`, physical interfaces only |
| `diskr`, `diskw` | DISK R, DISK W | always | `/proc/diskstats`, whole disks only |
| `bat` | BAT % | a battery exists | `/sys/class/power_supply` |
| `fan` | FAN | a fan reads above 0 RPM | hwmon |
| `nvme` | NVMe ° | an NVMe drive reports a temperature | hwmon |

`--panels` also accepts `net` (both network panels) and `disk` (both disk panels). On a machine with several GPUs, `gpu` means every GPU and `gpu1` means only the second; the same applies to `vid`, `vram`, `gputemp` and `gpuw`.

Screens 44 columns or wider show 4 boxes per row: up to 12 panels, or 16 when the screen is at least 30 rows tall (the 4th row takes its space from the process table). Narrower screens show 2 per row, up to 8. When more are available, the most important ones are kept: CPU, GPU and RAM first, then VID, temperatures and network, then power and TX, then SWAP, LOAD and disk, then FAN and NVMe. Use `--panels` to choose your own set.

Value colours: green under 60%, yellow from 60% to 85%, red above 85%. Temperatures turn yellow at 70° and red at 85°. Battery is inverted: yellow under 30%, red under 15%.

### TX: media transcodes

On a media server, `TX` counts running transcodes (`Plex Transcoder` or `ffmpeg` processes) and shows how they run:

- `hw`: on the GPU (VAAPI, Quick Sync, NVENC and similar)
- `sw`: on the CPU, shown in yellow because it usually means hardware transcoding failed
- `mix`: some of each
- `cp`: video copied without transcoding (a remux)

Closing a browser tab doesn't always stop a Plex transcode straight away. Plex ends it when the session times out, a few minutes later, so `TX` can stay up for a while. Press stop in the player first to end it at once.

### Power and the hardware encoder (root-only readings)

Some readings are root only on current kernels:

- **CPU W, GPU W and PWR**: power from the CPU's RAPL counters, like macmon on a Mac. CPU W is the cores, GPU W is the integrated Intel GPU, and PWR is the whole chip plus memory. Disks, fans and the power supply aren't included, so PWR reads below the wall.
- **VID**: how busy the Intel GPU's video engines are. These are the engines Quick Sync and VAAPI use to decode, encode and scale video. During a Plex hardware transcode, `TX` shows `hw` and `VID` rises; if `TX` says `hw` but `VID` stays at 0, the transcode isn't really on the GPU.
- **GPU use for every process**: the GPU column covers other users' processes too, so the Plex Transcoder shows its own GPU %.

**Without sudo (recommended):** run this once and enter your password when sudo asks:

```sh
lmon --enable-extra       # open the power and VID counters to normal users, now and at boot
lmon --extra-status       # what is enabled (no password)
lmon --disable-extra      # undo, restoring the previous settings
```

From then on plain `lmon`, including the Homebrew one, shows those panels. `lmon --list-panels` reminds you of this when the counters exist but are root only. (`sudo ./access.sh` in a clone does the same.)

It installs a udev rule that makes the RAPL energy counters readable (`/etc/udev/rules.d/90-lmon-rapl.rules`), and sets `kernel.perf_event_paranoid = 0` (`/etc/sysctl.d/90-lmon.conf`) so normal users can open the i915 perf counters. Both are root only by default because they can leak information to other local users: power readings through a side channel (CVE-2020-8694), perf counters through system-wide profiling. Exploiting either takes effort and matters most on shared machines. On a single-user home server the risk is small, but it is your call. The GPU column still covers only your own processes.

To do this, lmon runs itself once as root (`sudo <python> <path to lmon> --enable-extra`). With a Homebrew or `~/.local/bin` install, that file is writable by your user, so this is the same trust as running any of your own scripts with sudo once. lmon never runs as root afterwards.

**With sudo:** to also see every user's GPU use, run lmon as root from a root-owned copy:

```sh
sudo ./install.sh --dir /usr/local/bin    # once: a root-owned copy
sudo lmon
```

Use a root-owned copy rather than `sudo ~/.local/bin/lmon` or the Homebrew one. Those files can be changed by anything running as you, and sudo would then run the changed file as root. `sudo lmon` also can't find them, because sudo uses its own `PATH`.

### Process table

The process table lists every process with PID, name and arguments, CPU % and memory, sorted by CPU by default. A GPU column is added on NVIDIA machines (GPU memory per process) or when lmon finds a process using the GPU (busy %). On Intel and AMD, busy % adds up the time a process keeps each GPU engine busy (render, video, copy and so on), so a process using several engines at once can show more than 100%, much as CPU % can in `top` on a multi-core machine. A Plex transcode keeping the render engine 90% busy and the video engine 80% busy shows 170%. GPU usage is only visible for your own processes; others show `–`, unless lmon runs as root.

## Notes

- lmon never needs root. Sources that need root, such as power and the Intel video engines, are skipped unless you run `lmon --enable-extra` once or run lmon with sudo (see above).
- Sampling uses under 2% of one core at the default 1 s interval. Most of that is the kernel producing `/proc/<pid>/stat` for the process table.
- A sensor that stops answering while lmon runs keeps its panel and shows `–`. lmon only probes for hardware at start-up, so restart it to pick up new hardware. A media server (Plex, Jellyfin, Emby) started after lmon gets its `TX` panel as soon as it appears.
- The design and data sources are described in detail in [lmon-spec.md](lmon-spec.md).

## Development

The code is a Python package in `src/lmon/`, one small module per job:

| Module | Job |
|---|---|
| `fs.py` | Reads `/proc` and `/sys`. Everything else goes through it, so tests can point it at a fake tree. |
| `fmt.py` | Number and text formats (`12.3G`, `11h 40m`, `…`) |
| `system.py` | CPU, RAM, SWAP, LOAD, NET and DISK |
| `gpu.py`, `nvidia.py` | GPU detection and sampling: Intel, AMD, and NVIDIA through NVML or `nvidia-smi` |
| `pmu.py` | Intel video engine use from the i915 perf counters (VID; root, or after `--enable-extra`) |
| `sensors.py` | Temperatures, fans, power (RAPL) and batteries |
| `procs.py` | The process table, and per-process GPU use from DRM `fdinfo` |
| `media.py` | The TX transcode panel |
| `panels.py` | Which panels exist, their priority and cap, titles, colours and graph scales |
| `app.py` | Start-up probing and one sample per tick |
| `render.py` | Grid layout and drawing into a plain-text canvas |
| `cli.py` | Command-line options, `--dump`, and the live curses view with its keys |
| `access.py` | `--enable-extra` / `--disable-extra` / `--extra-status`: open the power and VID counters to normal users |

Run lmon straight from the checkout with `./lmon`; there is no need to install while working on it. `python3 build.py FILE` bundles the package into one executable file, which is what `install.sh` installs.

### Tests

```sh
python3 -m unittest discover -s tests       # about 10 s, standard library only
```

Most tests build a fake `/proc` and `/sys` in a temporary folder (`tests/fakesys.py`). This covers the spec's reference machine, an Intel media server with Plex transcodes, AMD and NVIDIA cards, sensors and batteries, so they pass on any machine. Others run the real `./lmon` (`--dump`, `--list-panels`, and a live session in a pseudo-terminal), and run `build.py`, `install.sh` and `release.sh` in throwaway folders and git repos.

Whole screens are compared with the text files in `tests/snapshots/`. If you change the screen on purpose, regenerate them and check the diff before committing:

```sh
UPDATE_SNAPSHOTS=1 python3 -m unittest discover -s tests
git diff tests/snapshots
```

## Versioning

lmon follows [semantic versioning](https://semver.org). The version lives in the `VERSION` line of `src/lmon/__init__.py`, and changes are listed in [CHANGELOG.md](CHANGELOG.md). Each release is a git tag such as `v1.0.0`.

To release a new version, use `release.sh` from a clean, up-to-date `main`:

```sh
./release.sh patch      # bug fixes:             1.0.0 -> 1.0.1
./release.sh minor      # new features:          1.0.0 -> 1.1.0
./release.sh major      # breaks existing use:   1.0.0 -> 2.0.0
./release.sh 1.4.0      # an exact version
```

It does the following:

1. Checks that you're on `main`, have no uncommitted changes, aren't behind GitHub, and that the new tag doesn't exist yet.
2. Bumps `VERSION` in `src/lmon/__init__.py`.
3. Moves the **Unreleased** notes in `CHANGELOG.md` into a new section for the version, dated today. If Unreleased is empty, it uses the commit messages since the last release instead.
4. Opens the changelog in your editor (`$VISUAL` or `$EDITOR`, else `vi`) so you can polish the notes, then asks for confirmation. Answering no undoes the changes.
5. Commits `Release X.Y.Z`, tags `vX.Y.Z` and pushes both.
6. Publishes a GitHub release for the tag (needs `gh` logged in), with the notes and the built `lmon` file attached. To publish or retry one for a tag that already exists, use `./release.sh --github vX.Y.Z`.
7. Updates the Homebrew formula: if a checkout of [homebrew-lmon](https://github.com/rtriunfo/homebrew-lmon) sits next to this one (`../homebrew-lmon`, or set `LMON_TAP`), it points `Formula/lmon.rb` at the new tag's tarball and sha256, commits and pushes. If `brew` and `gh` are on this machine, it then builds a bottle, attaches it to a `lmon-X.Y.Z` release of the tap repo and adds the `bottle do` block, so installs need no compiler. To redo either step for an existing tag, use `./release.sh --brew vX.Y.Z`.

Then run `./install.sh` on each machine to pick up the new version, or `brew upgrade lmon` where it came from Homebrew.

### Releasing from GitHub

The same release can run on GitHub instead of your machine: in the Actions tab, choose **release**, then **Run workflow**, and pick patch, minor or major. It checks out `main`, runs the tests, and runs `./release.sh <bump> --yes` with the Homebrew tap checked out next to it, so it does all seven steps above (without the editor). **Dry run** is ticked by default: it prints the new version and notes and changes nothing. Untick it to release.

It needs one repo secret, `RELEASE_TOKEN`: a [fine-grained personal access token](https://github.com/settings/personal-access-tokens/new) with access to `rtriunfo/lmon` and `rtriunfo/homebrew-lmon` and **Contents: Read and write**. Add it under Settings → Secrets and variables → Actions. A dry run works without it.

To redo only the Homebrew part for a tag that already exists (the same as `./release.sh --brew vX.Y.Z`), enter the tag under **Homebrew only** and untick **Dry run**.

| Option | Effect |
|---|---|
| `--dry-run` | Show the new version and release notes, change nothing |
| `--yes` | Skip the editor and the confirmation (for scripts) |
| `--no-push` | Commit and tag locally only; push later with `git push --follow-tags` |

Tip: as you make changes, add a line for each under **Unreleased** in `CHANGELOG.md`. That gives better release notes than commit messages.

## License

MIT, see [LICENSE](LICENSE).
