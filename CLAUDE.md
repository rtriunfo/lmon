# CLAUDE.md

lmon is a terminal system monitor for Linux, built to be readable on a phone over SSH. It's a Python package in `src/lmon/` that gets bundled into one executable zipapp. README.md is the user guide. `lmon-spec.md` is the design spec: what panels exist, where the data comes from, and the layout rules.

## Commands

```sh
./lmon                                   # run from the checkout (no install needed)
./lmon --dump 54x30                      # print one frame as text; good for checking layout
./lmon --list-panels                     # what was detected, with sources
python3 -m unittest discover -s tests    # full suite, ~10 s; must stay green
UPDATE_SNAPSHOTS=1 python3 -m unittest discover -s tests   # regenerate screen snapshots
python3 build.py OUT [BUILD]             # bundle the zipapp (reproducible bytes)
./install.sh                             # build + install to ~/.local/bin/lmon
./release.sh patch|minor|major --yes     # bump, changelog, commit, tag, push, GitHub release
# or on GitHub: Actions -> release -> Run workflow (patch|minor|major, dry run by default; needs the RELEASE_TOKEN secret)
./release.sh --github vX.Y.Z             # (re)publish the GitHub release for an existing tag
./release.sh --brew vX.Y.Z               # (re)point the Homebrew formula at an existing tag
lmon --enable-extra|--disable-extra|--extra-status   # power + VID without root (src/lmon/access.py; re-runs itself via sudo)
```

## Hard rules

- **Use the standard library only, on Python 3.8+.** No pip dependencies and nothing newer than 3.8: no `match`, no `X | Y` or `list[int]` annotations, no `str.removeprefix`. NVIDIA goes through NVML via `ctypes`, and the i915 PMU goes through `perf_event_open` via `ctypes`.
- **Never need root.** Sources that need root (RAPL energy, i915 perf counters, other users' `fdinfo`) must fail quietly, and their panel is then simply absent. Running as root only adds panels.
- **Never show a missing source as 0.** Probe at start-up and leave out panels whose source can't be read. If a source stops answering while running, its panel stays and shows `–`.
- **Read the kernel only through `fs.py`.** Use `fs.rd`, `fs.rdb`, `fs.rnum`, `fs.listdir`, `fs.readlink` and the like so tests can redirect `fs.ROOT` to a fake tree. Calling `open('/proc/…')` directly breaks the tests, and `tests/test_fs_rule.py` fails on it; the few direct filesystem calls that don't read the kernel are listed there with their reasons.
- **Keep it cheap.** Stay under about 2% of one core at a 1 s interval. `procs.py` caches cmdline by (pid, starttime) and rescans DRM fds every `RESCAN` samples.

## Layout of the code

- `app.py` probes at start-up and samples once per tick into a dict of values keyed by panel key. `panels.py` turns that dict into boxes, and `render.py` draws them. `cli.py` holds the arguments, `--dump`, and the curses loop.
- `panels.py` `TABLE` lists each `(id, priority)` in display order. It drives which panels exist, `--panels` ids, and which ones get dropped. The cap is `cap_for(width, height)`: 8 on narrow screens (<44 cols), 12 on wide ones, and 16 on wide screens at least 30 (`TALL`) rows high. Higher-priority numbers are dropped first.
- `render.grid()` gives the grid half the screen height, or two thirds when there are 4 rows of 4 boxes. The process table gets whatever is left.
- GPU vendors live in `gpu.py` (Intel RC6/MHz, AMD sysfs) and `nvidia.py` (NVML, with `nvidia-smi` as a fallback). The Intel video engines (VID) live in `pmu.py`. RAPL power lives in `sensors.py` (`rapl_domains`, `Energy`, `Power`).

## Tests

- `tests/fakesys.py` builds fake `/proc` and `/sys` trees: the spec's reference box, an Intel media server with Plex (`intel_media_box`), AMD, NVIDIA, batteries and so on. `make_app(...)` wires up an `App` with fakes. Its `video_find` defaults to "none found", so tests never open real perf counters. Use `uid=0` to simulate root.
- `tests/snapshots/*.txt` hold whole-screen renders. After a deliberate screen change, regenerate them and **read the diff** before committing. Never regenerate just to make a failure go away.
- `test_scripts.py` runs `build.py`, `install.sh` and `release.sh` in throwaway dirs and repos. `release.sh` only talks to GitHub when origin is a github.com URL, so it stays offline in tests.
- CI (`.github/workflows/test.yml`) runs the suite on Python 3.8 and the latest 3.x on every push and pull request, then builds the zipapp and runs `--dump`. Locally, `test_compat.py` catches syntax and typing/str features newer than 3.8.
- Root-only tests, such as a real i915 counter, are skipped unless running as root. Claude can't run sudo, so ask the user to run, for example, `sudo python3 -m unittest discover -s tests -p test_pmu.py`.

## Workflow conventions

- Add a line under `## [Unreleased]` in CHANGELOG.md for each user-visible change. `release.sh` turns that section into the release notes, both in the changelog and on GitHub.
- When behaviour, a panel, a source or the layout rules change, update README.md and lmon-spec.md in the same change.
- Versions follow semver, and the version lives in `src/lmon/__init__.py` (`VERSION`). Cut releases only from a clean, up-to-date `main` with `release.sh`; don't tag by hand. After releasing, run `./install.sh` to update this machine.
- The repo is public (github.com/rtriunfo/lmon). Releases carry the built `lmon` as an asset.
- Homebrew: the tap is github.com/rtriunfo/homebrew-lmon, checked out at `../homebrew-lmon`. `release.sh` bumps `Formula/lmon.rb` (url + sha256) after each release; `./release.sh --brew vX.Y.Z` redoes it. The formula builds with `build.py`, installs the untouched zipapp in `libexec` and a `bin/lmon` sh wrapper that runs it with brew's Python. `release.sh` then builds an `all` bottle locally (`brew install --build-bottle`, `brew bottle --json`), uploads it to a `lmon-X.Y.Z` release on the tap repo and writes the `bottle do` block; without a bottle, `brew install` demands a C compiler. Check formula changes with `brew audit --strict rtriunfo/lmon/lmon` and `brew test rtriunfo/lmon/lmon`.

## Machine this is developed on

The machine is a Dell OptiPlex 7060 (hostname mediabox), with an i7-8700T and UHD 630 graphics (i915, `0000:00:02.0`), running kernel 7.0 and Plex. It has no NVIDIA or AMD GPU, so those paths are covered only by the fake-tree tests. Out of the box RAPL is root only and `perf_event_paranoid` is 4. The user has opened both (`perf_event_paranoid = 0`, RAPL readable), so power and VID show without sudo here; tests must not depend on that.
