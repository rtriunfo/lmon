# TODO

Improvements from a review of the code on 2026-12-19 (lmon 1.3.1). Each task says
what is wrong, what to change, and how to know it is done. Follow the workflow in
CLAUDE.md: a CHANGELOG line for each user-visible change, README.md and
lmon-spec.md updated when behaviour changes, and snapshot diffs read before
committing.

## Bugs

### 1. ✅ Usage errors don't say what was wrong
- **Problem:** `cli.main()` catches `UsageError` and prints only the usage text, so
  `lmon --interval x` doesn't say that `x` is the bad value.
- **Change:** print `lmon: <message>` on stderr before the usage text.
- **Done when:** `lmon --interval x` prints `lmon: bad --interval 'x'`, then the
  usage text, and exits with 2. A test covers it.

### 2. ✅ Stale arguments after `exec`
- **Problem:** `Procs.scan` caches each command line by `(pid, starttime)`. `exec`
  keeps both, so a process seen before it called `exec` keeps the old arguments.
  Examples are a fork that hasn't exec'd yet and `sh -c "exec ffmpeg …"`. The table
  then shows the new name with the old arguments, and `media.tx_kind` can call a
  hardware transcode `sw`.
- **Change:** add `comm` to the cache key, `(pid, starttime, comm)`, and prune the
  cache to the keys that are live. Update the spec's cost note.
- **Done when:** a test that changes a process's comm and cmdline with the same pid
  and start time sees the new arguments, and the existing "cmdline is read once"
  test still passes.

### 3. ✅ Wide and zero-width characters break the layout
- **Problem:** `Canvas.put` and `fmt.cut` count one cell per character. CJK text and
  emoji in process names or arguments take two terminal cells, and combining marks
  and format characters (ZWJ, bidi controls) take none. The rest of the row and the
  right border then move out of line.
- **Change:**
  - `fmt.clean`: NFC-normalise, then drop combining marks and format characters
    (Mn, Me, Cf), and turn other unprintable characters into spaces.
  - `fmt.cwidth` / `fmt.swidth`: 2 cells for East Asian Wide and Fullwidth, 1 for
    everything else. Ambiguous characters stay 1 cell, as the spec already says.
  - `fmt.cut` counts cells.
  - `Canvas.put` gives a wide character two cells, the second one empty. When
    another character overwrites half of a wide character, the other half becomes
    a space. A wide character that doesn't fit at the right edge becomes a space.
  - The NAME column in `draw_procs` moves by the cell width.
  - Keep a fast path for ASCII text (`str.isascii()`), so the usual case costs
    nothing extra.
- **Done when:** a render with a CJK or emoji process name keeps every row exactly
  W cells wide and the border in place, the tests cover `clean`, `cut` and `put`,
  and the snapshots are unchanged.

## Checks for the hard rules

### 4. ✅ CI on Python 3.8 (confirm the first run is green) and the latest Python
- **Problem:** the repo has no CI, and this machine only has Python 3.14, so the
  "Python 3.8+" rule is never tested.
- **Change:** add `.github/workflows/test.yml`, which runs
  `python3 -m unittest discover -s tests` on Ubuntu with Python 3.8 and 3.x, on
  push and pull request. Also add a test that parses every file in `src/lmon/` with
  `ast.parse(..., feature_version=(3, 8))`, so syntax newer than 3.8 fails locally
  too. That test doesn't catch runtime-only things like `removeprefix`; CI on 3.8
  does.
- **Done when:** the workflow passes on GitHub for both versions.

### 5. ✅ Check the "only through fs.py" rule
- **Problem:** nothing stops code from reading `/proc` or `/sys` directly.
- **Change:** add a test that searches `src/lmon/` (except `fs.py`, and `access.py`
  if it needs to) for `open(` calls and `'/proc` / `'/sys` paths that don't go
  through `fs.`.
- **Done when:** the test passes now and fails when a direct `open('/proc/…')` is
  added.

## Behaviour (decide first)

### 6. ✅ Hide SWAP when there is no swap
- **Now:** SWAP shows 0% when `SwapTotal` is 0, which the spec states on purpose.
- **Proposal:** leave the panel out when there is no swap at start-up, like other
  missing sources. This only matters when the cap is reached (under 44 columns,
  under 30 rows, or more than 16 panels).
- **Needs:** a decision, then spec, README, snapshot and changelog updates.

### 7. ✅ Re-probe for a media server while running
- **Now:** TX is detected only at start-up. The spec says so on purpose: "re-probe
  only on start".
- **Proposal:** re-run `media.detect_tx` every N ticks until it is found, so Plex
  or Jellyfin started after lmon still gets a TX panel.
- **Needs:** a decision. It would change the spec's start-up-only rule.

### 8. ✅ One failing source must not end the live view
- **Problem:** `App.tick` catches exceptions for each GPU, but not for `Core`,
  `Sensors` or `Procs`. A malformed kernel file raises inside the curses loop and
  ends lmon.
- **Change:** catch exceptions for each source in `tick`. The values that source
  owns become `None`, so its panels stay and show `–`, as the spec requires.
- **Done when:** a test where a source raises still ticks and renders `–`.

## Small things

### 9. ✅ Jump to the top or bottom of the process table
- Add `g`/Home and `G`/End. Update the keys table in the spec and README.

### 10. ✅ Filter the process table
- A `/` key to filter by name or arguments. It is a larger change: it needs text
  input in the curses loop and a mention in the hint line.

### 11. ✅ Document per-process GPU% over 100
- DRM fdinfo busy time is summed over engines, so one process can show more than
  100%. Say so in README and the spec, or cap the value (decide which).
- **Decided:** document it, keep the summed value.

## Release follow-ups

### 12. ✅ Homebrew bottle in the GitHub release workflow
- **Problem:** the 1.3.2 release run built everything but the bottle, and the
  log was lost with the runner. The bottle was then published from this machine
  with `./release.sh --brew v1.3.2`.
- **Done so far:** `release.sh` prints the last 40 lines of the bottle log when
  it runs in GitHub Actions.
- **Cause (1.3.3 run):** the runner's Homebrew answered "No available formula
  with the name python@3.15", although that formula exists (3.15.3, with a Linux
  bottle) and builds fine on this machine's Homebrew 7.0.21. The runner's
  preinstalled Homebrew is probably too old to load it, and `release.sh` turns
  off brew's auto-update. The 1.3.3 bottle was published from this machine.
- **Tried:** `brew update` before `release.sh` (1.4.0): the update ran, the
  same error came back. So it isn't an old Homebrew.
- **Now:** in GitHub Actions, `release.sh` no longer sets
  `HOMEBREW_NO_INSTALL_FROM_API=1`, so brew resolves `python@3.15` from its API
  instead of a fresh homebrew/core clone. The release workflow also has a
  "Homebrew only" input to rerun `./release.sh --brew vX.Y.Z` for an existing
  tag, so a fix can be tried without cutting a release. Bottles for 1.3.2, 1.3.3
  and 1.4.0 were published from this machine.
- **Done when:** the next release run publishes the bottle itself, with no
  `./release.sh --brew` needed afterwards.
