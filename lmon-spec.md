lmon spec: portable phone-friendly Linux system monitor
15 Dec 2026 · @Roberto Triunfo
Overview
lmon is a terminal system monitor for Linux that installs as a single executable file. It shows a grid of metric boxes with bar-history graphs above a process list, readable on a phone over SSH. This spec covers rebuilding it on any Linux machine and adding panels for whatever GPU and sensors that machine has.
The reference build is ~/.local/bin/lmon on miniserver (VMware VM, 2 CPUs, 5.3 GB, no GPU or sensors). It is about 300 lines of Python.
Constraints
• Python 3.8+ standard library only: curses, os, time, socket, collections, locale, threading, ctypes (NVML) and subprocess (nvidia-smi fallback). No psutil, no pip installs.
• Runs as a normal user. Never requires root; a source that needs root is skipped. Run with sudo, or after lmon --enable-extra (a RAPL udev rule plus kernel.perf_event_paranoid = 0, applied once through sudo) opens those counters to normal users, lmon adds the root-only panels: power (CPU W, GPU W for the integrated Intel GPU, PWR) and the Intel video engines (VID). As root the per-process GPU column also covers other users' processes.
• Reads kernel interfaces (/proc, /sys) directly. The only allowed subprocess is nvidia-smi, for NVIDIA GPUs.
• Degrades gracefully: a file, driver or sensor that is missing at start-up has no panel, and one that disappears later shows –. Neither crashes the app.
• Total sampling cost stays under 2% of one core at the 1000 ms default interval, counting any helper process lmon starts (so nvidia-smi is a fallback, not the main NVIDIA path).
Non-goals: killing or renicing processes, config files, mouse support, remote or multi-host monitoring.
Layout and visual behaviour
The screen has three parts top to bottom: a one-line header, a grid of metric boxes, and a boxed process table. Reference render, captured from the old miniserver build in a 54-column by 14-row terminal:
 miniserver (2 CPU · 5.3G) · up 112d 5h
╭─ CPU 2% ───╮╭─ RAM 16% ──╮╭─ SWAP 0% ─╮╭LOAD 0.01──╮
│            ││            ││           ││           │
│            ││         ▅▅ ││           ││           │
│          ▁ ││         ██ ││           ││        ▁▁ │
╰────────────╯╰────────────╯╰───────────╯╰───────────╯
╭─ NET↓ 367B ╮╭─ NET↑ 832B ╮╭DISK R 0B──╮╭DISK W 0B──╮
│          █ ││          █ ││           ││           │
╰────────────╯╰────────────╯╰───────────╯╰───────────╯
╭─ proc 202 ─ sort cpu ──────────────────────────────╮
│     PID NAME                           CPU%    MEM │
│ 2136285 btm                             2.0     6M │
│ 2137018 python3 /home/triunfr/.local…   1.0    15M │
╰─ q quit │ s sort │ / filter │ p hide │ -/+ 1000ms ─╯
The render shows the panel set, order, widths, title format and number formats that the rebuild must reproduce. In two places the old build breaks the rules below, and the rules win. First, its grid rows are 5 and 3 tall; the rules give 3 and 3 at 54x14. Second, its RAM bars show about 54%; 16% on 3 rows is a single ▄. Recapture this render from the rebuilt lmon (--dump 54x14) once it passes the acceptance criteria. The test suite already draws the same machine by the rules: tests/snapshots/reference_54x14.txt is the expected frame.
Header:  one space, then <hostname> (<N> CPU · <RAM total>) · up <uptime> in bold, cut to the screen width with …. On an NVIDIA machine, append the GPU name with any leading NVIDIA and GeForce words removed: · RTX 4070. AMD and Intel GPUs have no reliable name source without lspci, so nothing is appended for them. While a battery is discharging, append its rate: · 8.4W.
Grid
• Boxes per row: 4 when the width is at least 44 columns, otherwise 2. The panel count is variable (see Panel auto-detection); a short last row is left-aligned.
• Widths split the screen evenly; the leftover columns go to the leftmost boxes.
• The grid height is half the rows below the header, rounded down, but never less than 3 rows per grid row. With 4 boxes per row and 4 or more grid rows, it is two thirds instead, so the boxes keep the height they have with 3 rows and the process box gives up the space. Grid rows split that height evenly, and the leftover rows go to the top grid rows. The process box gets the rest and is drawn only if it has 4 or more rows. With the process list hidden (see Hiding), the grid takes every row below the header except the last, which holds the key hints; if the boxes need that row for their 3-row minimum, the hints are left out.
• If the terminal is narrower than 20 columns, or has fewer rows than 1 + 3 × grid rows, draw only the line "terminal too small" (cut to the width) until it is resized.
• Borders use rounded corners ╭╮╰╯ with ─│, drawn dim.
Box title sits on the top border as ╭─ LABEL value ─…╮, with the label bold and the value coloured. If LABEL value is longer than box width − 5 (interior width − 3), drop the padding and start right after the corner: ╭LABEL value──╮. If it is longer than box width − 2, cut it with ….
Value colours (applies to anything shown as a percentage of capacity):
Level
Colour
under 60%
green
60 to 85%
yellow
over 85%
red
Load is coloured by load ÷ CPU count. Temperatures use 70 °C and 85 °C as the yellow and red thresholds. Battery is inverted: green at 30% and above, yellow from 15% to 30%, red under 15%. Rates, power, fan RPM and GPU MHz are always green. On a terminal without colour support, draw everything in the default colour and keep bold and dim.
Graph algorithm
1.  Keep a 400-sample ring buffer per metric, pre-filled with zeros.
2.  Graph area = box interior with 1 column padding each side (no padding if the box is under 10 wide).
3.  Plot the last gw samples right-aligned, newest at the right edge, one column per sample.
4.  Scale: percentages against 100; load against CPU count; temperature against 100 °C; power against the device's power limit if known, else max(visible max, 5 W), so an idle reading such as 0.1 W stays a small bar; rates against max(visible max, 1 KiB/s); fan against fanN_max when the chip reports it, else the highest RPM seen; GPU MHz against the maximum clock. Clamp the fraction to 0–1.
5.  Bar height in eighths = round(fraction × rows × 8), at least 1 if the value is above 0. Draw full █ cells bottom-up, then one partial from  ▁▂▃▄▅▆▇ for the remainder. Bars are green.
6.  A sample with no value (shown as –) pushes 0 into the ring buffer.
Number formats: bytes in 1024 steps with B/K/M/G/T suffixes; B/K/M as integers, G/T with one decimal under 100 (711M, 12.3G). Rates use the same format without /s. Percentages are integers (16%). Load has two decimals (0.01). Temperatures are integer degrees (54°), power has one decimal under 100 W (12.4W, 180W), fan RPM and GPU MHz are integers. Uptime is Xd Yh, or Xh Ym under a day.
East Asian ambiguous-width characters (· ° … ↓ ↑) are assumed to be one column wide. CJK locales that draw them two columns wide are not supported.
Text from the system (process names and arguments, the hostname, the GPU name) is cleaned before drawing: NFC-normalised, control characters turned into spaces, and characters that take no column (combining marks, zero-width joiners, bidi controls: Unicode categories Mn, Me, Cf) dropped. East Asian wide and fullwidth characters (CJK, most emoji) take two columns: the canvas gives them two cells, cutting with … counts columns and never splits one, and one that would be half off the edge, or half overwritten, becomes a space. Every row is therefore exactly the screen width.
Rendering: draw each frame into an in-memory canvas (character plus attribute per cell), then flush runs of equal attributes to curses. Swallow the curses.error from writing the bottom-right cell. Redraw only after a new sample or a key press, never on a fixed timer.
Core data sources
The eight core panels read standard kernel files that exist on every Linux machine. Counters are cumulative, so each sample stores the raw values and shows the delta ÷ elapsed time measured with time.monotonic(). The first sample shows 0.
Panel
Source
Calculation
CPU %
/proc/stat, first line, fields 1–8
100 × (1 − Δ(idle + iowait) ÷ Δtotal)
RAM %
/proc/meminfo (kB × 1024)
(MemTotal − MemAvailable) ÷ MemTotal; fall back to MemFree
SWAP %
/proc/meminfo
(SwapTotal − SwapFree) ÷ SwapTotal; no panel when SwapTotal is 0
LOAD
/proc/loadavg, field 0
1-minute load, graphed against CPU count
NET↓ / NET↑
/proc/net/dev
Sum of rx bytes (col 0) and tx bytes (col 8) over physical interfaces only: those with a /sys/class/net/<if>/device entry. This leaves out bridges, veth, docker, VPN and tunnel interfaces (tailscale0, wg0, tun0), whose traffic also passes through a physical interface and would be counted twice. If no interface has a device entry (inside a container), sum every interface except lo
DISK R / DISK W
/proc/diskstats
Sectors read (field 5) and written (field 9) × 512, for whole disks only
Header
socket.gethostname(), /proc/uptime, os.cpu_count()

Whole disks are the names in /sys/block, excluding those starting with loop, ram, zram, dm-, md, sr, zd, nbd and fd. Excluding dm-, md and zd avoids counting the same I/O twice through LVM, RAID or ZFS volumes.
Optional extra: a per-core CPU panel. When the machine has 8 or more cores, the CPU box may add a single row of per-core bars along its bottom edge, using the cpuN lines of /proc/stat.
GPU sources
Detect GPUs by vendor ID, then read each vendor's own interface. For each card in /sys/class/drm/card[0-9]* (skip names containing -, which are connectors), read device/vendor: 0x10de is NVIDIA, 0x1002 is AMD, 0x8086 is Intel. Virtual adapters (VMware 0x15ad, virtio 0x1af4, QXL 0x1b36) get no panel.
NVIDIA cards often have no drm card at all: cardN only exists when the nvidia-drm module is loaded, which headless and compute servers usually skip. Also list /proc/driver/nvidia/gpus/*; each directory name is a PCI bus id. An NVIDIA card driven by nouveau (vendor 0x10de, device/driver is not nvidia) gets no panel.
GPU order is the PCI bus id order, taken from the basename of the card's device symlink or the /proc/driver/nvidia/gpus name. Match NVML or nvidia-smi results to it by PCI bus id (nvmlDeviceGetPciInfo, or the pci.bus_id field), never by index: the NVIDIA index order can differ, for example on hybrid Intel + NVIDIA laptops.
NVIDIA (proprietary driver; sysfs exposes almost nothing)
• Primary path: load libnvidia-ml.so.1 through ctypes and call NVML directly. Use nvmlDeviceGetName, nvmlDeviceGetUtilizationRates, nvmlDeviceGetMemoryInfo, nvmlDeviceGetTemperature, nvmlDeviceGetPowerUsage and nvmlDeviceGetEnforcedPowerLimit. For the process column, use nvmlDeviceGetComputeRunningProcesses and nvmlDeviceGetGraphicsRunningProcesses. This stays within the standard library and costs well under 1 ms per sample.
• Fallback, only when NVML cannot load: nvidia-smi --query-gpu=pci.bus_id,name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw,power.limit --format=csv,noheader,nounits, one CSV line per GPU. The GPU column needs a second call, nvidia-smi --query-compute-apps=pid,used_memory --format=csv,noheader,nounits. That call lists compute processes only, so graphics processes (Xorg, games) show –.
• Each call takes about 50–150 ms, mostly CPU, so the fallback alone can cost 5–15% of a core at 1 s. Run both calls in one background thread with a 2 s timeout. Show the latest result so the UI never stalls. On the fallback, poll at most every 5 s. If a call times out, keep the last values and try again next round.
• Values can be [N/A] or NVML_ERROR_NOT_SUPPORTED (power on some cards): treat as missing and drop that panel.
• GPU fans are not shown, and the FAN panel skips hwmon chips named amdgpu, nouveau or radeon.
AMD (amdgpu driver; everything is in sysfs under /sys/class/drm/cardN/device/)
Metric
File
Unit
Busy %
gpu_busy_percent
%
VRAM used / total
mem_info_vram_used, mem_info_vram_total
bytes
Temperature
hwmon/hwmon*/temp2_input (junction, the hottest point) if present, else temp1_input (edge)
millidegrees C
Power
hwmon/hwmon*/power1_average, else power1_input; limit power1_cap
microwatts
An AMD GPU counts as an APU (integrated) when mem_info_vram_total is under 2 GiB. On an APU that value is only the BIOS carve-out, so the VRAM panel shows the used amount as an absolute value (VRAM 412M), not a percentage. A discrete card shows VRAM as a percentage.
Intel (i915 or xe driver)
• Busy %: sysfs has no direct busy counter, and intel_gpu_top and the i915 perf counters need root or a relaxed perf_event_paranoid. Use the GPU's sleep (RC6) counter instead, which any user can read. It counts the milliseconds the GPU spent powered down. Busy % = 100 × (1 − Δsleep ms ÷ Δelapsed ms), clamped to 0–100. Look for the counter in this order:
  – i915: gt/gt0/rc6_residency_ms under the card, else power/rc6_residency_ms (older kernels)
  – xe: device/tile0/gt0/gtidle/idle_residency_ms
  The figure measures how long the GPU was awake, which is a little above true engine busy time, but it rises and falls with GPU load. The panel label is GPU, as for other vendors. Verified on an OptiPlex 7060 (UHD 630, i915, kernel 7.0): about 1% while idle.
• Fallback when no sleep counter exists: show the clock as GPU MHz. Use gt_act_freq_mhz against gt_max_freq_mhz under the card (i915), or device/tile0/gt0/freq0/act_freq and max_freq (xe). The current clock reads 0 while the GPU sleeps.
• Integrated Intel GPUs have no VRAM or temperature readings, and their power is in the root-only RAPL uncore domain. Without root they get only the GPU panel. When RAPL is readable, the uncore counter becomes the GPU W panel of the Intel GPU at PCI 0000:00:02.0 (always the integrated one), unless that GPU reports power itself.
• Video engines (VID panel): the i915 PMU counts busy nanoseconds per engine. vcsN is the video codec engine (decode and encode; what Quick Sync, VAAPI and Plex hardware transcodes use) and vecsN is video enhancement (scaling, colour conversion, tone mapping). Open each vcsN-busy and vecsN-busy event once at start-up with perf_event_open (type from /sys/bus/event_source/devices/<pmu>/type, config from events/<engine>-busy, pid −1, cpu from cpumask, counting not sampling), via ctypes and the raw syscall. The PMU is i915 for the integrated GPU and i915_<pci address with : replaced by _> for a discrete card. VID % = the busiest video engine's Δbusy ns ÷ Δelapsed ns × 100, clamped to 0–100. Opening needs root, CAP_PERFMON or perf_event_paranoid ≤ 0; when any event fails to open, close the others and leave the panel out. The xe driver's PMU uses different events and is not supported yet. VID answers directly whether a transcode is on the hardware encoder: TX says hw and VID rises.
• Per-process busy time for the user's own GPU clients comes from /proc/<pid>/fdinfo (see GPU column sources).
Several GPUs: one set of panels per GPU, labelled GPU0, GPU1 and so on. Only use the bare label GPU when there is a single card.
Sensors
Temperatures, fans and batteries come from sysfs, readable without root. Power usually needs root on current kernels, so it is optional. Read every sensor path once at start-up, keep the ones that return a number, and re-read only those each sample.
Temperatures: /sys/class/hwmon/hwmon*/. name identifies the chip; tempN_input is in millidegrees C; tempN_label names the reading. Pick the CPU temperature in this order:
1.  coretemp (Intel), the input labelled Package id 0
2.  k10temp (AMD), Tdie, else Tctl. Tctl carries a +20 or +27 °C offset on some Ryzen and Threadripper parts, and the kernel only exposes Tdie when such an offset exists.
3.  zenpower (AMD, out-of-tree driver), Tdie
4.  /sys/class/thermal/thermal_zone*/temp whose type is x86_pkg_temp, cpu-thermal, cpu_thermal, cpu0-thermal or soc-thermal (ARM boards such as Raspberry Pi)
5.  acpitz, as a last resort
Also show nvme (Composite reading) as an NVMe panel when it is present. With several NVMe drives, show the hottest one each sample.
Fans: fanN_input (RPM) on motherboard chips such as nct6775, it87 or thinkpad (not GPU chips, see NVIDIA). Show one FAN panel whose value is the fastest of the kept fans in each sample. Scale it against that fan's fanN_max when the chip reports one above 0 (dell_smm does, for example 6100), else against the highest RPM seen. Skip fans that read 0 at start-up; this also hides laptop fans that are stopped at start-up.
Power (RAPL): /sys/class/powercap/intel-rapl:* (also present on AMD Zen; amd-rapl:* is accepted too). Each directory is one domain, named by its name file: package-N (the whole CPU package, one per socket), core (the CPU cores), uncore (the integrated GPU on Intel client CPUs), dram (memory, on some CPUs) and psys (the whole platform, on some laptops). energy_uj is a cumulative microjoule counter, so watts = ΔµJ ÷ Δs ÷ 10⁶; handle wrap-around using max_energy_range_uj. Sum domains of the same name across sockets. Since kernel 5.10 these files are readable only by root (fix for CVE-2020-8694); check os.access(path, os.R_OK) and leave out the panels whose domains fail. Panels:
• CPU W: core, else package when there is no core domain.
• GPU W of the integrated Intel GPU: uncore (see Intel).
• PWR: psys when present, else package + dram. Left out when it would only repeat CPU W (package is the only domain). This is the chip and memory, not wall power: disks, fans and the power supply are not counted.
To get the power panels without running lmon as root, a udev rule can make the counters readable at every boot: SUBSYSTEM=="powercap", KERNEL=="intel-rapl:*", RUN+="/bin/chmod 0444 /sys%p/energy_uj". This re-opens the side channel the kernel closed, so it is the owner's choice; it is reasonable on a single-user home server.
Battery: every /sys/class/power_supply/* whose type file reads Battery and whose scope (if present) is not Device; the second rule skips mouse and headset batteries. Names vary (BAT0, BAT1, BATT, CMB0). With several batteries, show one BAT panel with capacity averaged weighted by energy_full. Show capacity (%) as a BAT panel with a one-character status suffix: ↑ Charging, ↓ Discharging, = Full, nothing for Not charging or Unknown, as in BAT 82% ↓. Discharge rate = power_now (µW), else current_now × voltage_now ÷ 10¹², shown in the header as watts while discharging.
Media transcodes
The TX panel counts running media transcodes and says whether they use the GPU. It is meant for media servers (Plex, Jellyfin, Emby), where GPU % alone shows that the GPU is busy but not whether the transcodes are on the GPU or fell back to the CPU.
• Source: the process scan the process table already does, at no extra cost. The media server usually runs as another user, so its fds and fdinfo are unreadable. But /proc/<pid>/comm and /proc/<pid>/cmdline are readable by every user unless /proc is mounted with hidepid.
• Detection at start-up: the panel exists only when a process with comm Plex Media Serv (Plex Media Server cut to 15 characters), jellyfin, EmbyServer, Plex Transcoder or ffmpeg is visible and its /proc/<pid>/cmdline reads back non-empty. On a machine without a media server, or where hidepid hides other users' processes, the panel is absent, never shown as 0. While running, until the panel exists, each tick looks for a media server (Plex Media Serv, jellyfin or EmbyServer, not a bare Plex Transcoder or ffmpeg) in the rows the process scan already read. It compares names only and reads a cmdline only on a match, so it costs next to nothing. When one appears, the TX panel is added in table order, and a --panels list that names tx shows it from then on. A one-off ffmpeg started on a desktop therefore never adds the panel. Once added, the panel stays.
• Value: the number of processes whose comm is Plex Transcoder or ffmpeg. Classify each by its arguments, case-insensitive:
  – hw: the arguments contain vaapi, qsv, nvenc, nvdec, cuvid, cuda, amf, v4l2m2m, rkmpp or vulkan.
  – cp (video copied, no video transcode): the arguments contain -c:v copy, -vcodec copy, -codec:v copy, -codec:0 copy or -c:v:0 copy.
  – sw: anything else.
• Title: TX <count> <kind>, where kind is hw (no sw jobs, at least one hw), sw (at least one sw, no hw), mix (both) or cp (only copies); nothing when the count is 0. Examples: TX 0, TX 1 hw, TX 2 mix. The value is yellow when kind is sw or mix, because a CPU fallback is usually unintended; otherwise green.
• Graph: the count, scaled against max(visible max, 4).
• Limits: a plain ffmpeg run by hand also counts. The hw/sw classification depends on the command line, so it can't tell a hardware decode with a software encode apart from a full hardware transcode.
Panel labels and units: CPU °C (shown as CPU 54°), NVMe 41°, FAN 1200, CPU 12.4W, GPU 180W, PWR 10.3W, VID 40%, BAT 82%, TX 1 hw.
Panel auto-detection
At start-up, probe every source once and build the panel list from what works. Pick the highest-priority panels up to the cap: 8 panels when the screen is under 44 columns wide; 12 when it is 44 or more columns wide, or 16 when it is also at least 30 rows tall. Then lay them out in table order.
Order
Panel
Id
Shown when
Priority (1 = kept first)
1
CPU %
cpu
always
1
2
GPU % (Intel without a sleep counter: GPU MHz)
gpu
a GPU was detected
1
3
VID % (Intel video engines: Quick Sync encode, decode and scaling)
vid
the i915 video engine counters can be opened (root, CAP_PERFMON or perf_event_paranoid ≤ 0)
2
4
RAM %
ram
always
1
5
VRAM
vram
the GPU reports VRAM (AMD, NVIDIA)
2
6
CPU °C
cputemp
a CPU temperature was found
2
7
GPU °C
gputemp
the GPU reports a temperature
2
8
CPU W
cpuw
a RAPL core or package counter is readable
3
9
GPU W
gpuw
the GPU reports power (integrated Intel: RAPL uncore is readable)
3
10
PWR
pwr
RAPL psys, or package plus core or dram, is readable
3
11
TX
tx
a media server's or transcoder's command line is readable at start-up, or a media server's later
3
12
SWAP
swap
SwapTotal is above 0 at start-up, or later
4
13
LOAD
load
always
4
14
NET↓
netrx
always
2
15
NET↑
nettx
always
2
16
DISK R
diskr
always
4
17
DISK W
diskw
always
4
18
BAT
bat
a battery exists
3
19
FAN
fan
a fan reads above 0
5
20
NVMe °C
nvme
an nvme hwmon exists
5
A machine with no GPU or sensor panels therefore gets the reference order: CPU, RAM, SWAP, LOAD, NET↓, NET↑, DISK R, DISK W. With more than one GPU, the GPU, VID, VRAM, GPU °C and GPU W entries each repeat once per GPU, in GPU order. When one priority level does not fit in the cap, keep its panels in table order until the cap is full. Example: the OptiPlex media server run with sudo has 16 panels. A wide screen at least 30 rows tall shows all of them in 4 rows. A shorter wide screen shows CPU, GPU, VID, RAM, CPU °C, CPU W, GPU W, PWR, TX, SWAP, NET↓, NET↑ (LOAD, DISK R, DISK W and FAN are dropped). On a narrow screen it shows CPU, GPU, VID, RAM, CPU °C, CPU W, NET↓, NET↑. DISK R and DISK W share priority 4 with SWAP and LOAD, so they drop out before power.
Re-probe only on start, except TX, which is also detected while running (see Media transcodes), and SWAP, which is added in table order when swap is turned on while running (a --panels list that names swap shows it from then on). Swap turned off while running shows –. A source that is missing at start-up has no panel. A source that stops answering later (driver unloaded, file permission changed) keeps its panel and shows – as its value; it must never crash the app. Each tick samples the sources (core /proc panels, GPUs, sensors, the process scan, TX, per-process GPU use) separately, and an unexpected error in one, such as a kernel file in a format lmon doesn't know, only leaves that source's values missing for that tick. A failed process scan keeps the last table, and the next scan measures CPU % from the last complete one.
Command-line override: --panels cpu,gpu,ram,cputemp,netrx sets the panels and their order exactly, ignoring priority and cap. It takes the ids from the table, plus net (netrx,nettx) and disk (diskr,diskw). On a multi-GPU machine, gpu means every GPU and gpu1 means only GPU1; the same goes for vid, vram, gputemp and gpuw. An unknown id prints the valid ids and exits with status 2. A known id whose source was not detected is skipped with a warning on stderr; it is never shown as 0. --list-panels prints the detected panels with their ids and sources and exits.
Process table
The process box lists every process, sorted by CPU by default. It adds a GPU column when the machine has an NVIDIA GPU, or when a scan has found at least one readable DRM client (see GPU column sources). Once shown, the column stays. A headless Intel or AMD machine therefore gets no column full of –. The title reads proc <count> ─ sort <key>, and the bottom border carries the key hints.
Filtering: / starts typing a filter, shown in the bottom border as /<text>_ │ Enter keep │ Esc cancel. The list narrows as you type to processes whose name or arguments contain the text, case ignored, and the scroll goes back to the top. While typing, every printable key (q and s included) is text; Backspace deletes, Ctrl-U clears the line, and arrows and PgUp/PgDn still scroll. Enter keeps the filter, and Esc goes back to the filter that was set before /. With a filter kept, the title reads proc <shown>/<total> ─ sort <key> ─ /<text>, scrolling and G clamp to the shown rows, and Esc clears the filter; only an Esc with no filter quits.
Hiding: p or P hides the process box and the same panels grow to fill the screen (see Grid). The bottom row then reads q quit │ p processes │ -/+ <interval>ms. Sort, filter and scroll position are kept for when the list returns. While hidden, s and the scroll keys do nothing, / brings the list back and starts typing a filter, and Esc quits even with a filter kept. The process scan keeps running, because TX needs it and the list must be current when it returns. The list is always shown at start-up.
Column
Width
Source
Format
PID
7, right
directory name in /proc
integer
NAME
rest of the width
comm from /proc/<pid>/stat, then the arguments from /proc/<pid>/cmdline (NUL-separated, argv[1:])
name normal, arguments dim; cut with …
CPU%
5, right
utime + stime (fields 11 and 12 after the last ) in stat)
Δticks ÷ CLK_TCK ÷ Δs × 100, green; one decimal under 100, integer from 100 up, so 1600 still fits on a 16-core machine
MEM
6, right
rss (field 21) × page size
byte format, green
GPU
6, right, GPU machines only
see below
MiB or %, green; – when none
Parse stat from the last ), because process names can contain spaces and brackets. A process can exit between listdir and open: skip it on any OSError. Kernel threads have an empty cmdline and show their name only.
Cost: read stat for every process each sample, but cache cmdline by (pid, starttime, comm), where starttime is field 19 after the last ). comm is part of the key because exec keeps pid and starttime but changes comm, so a process first seen before its exec (sh -c "exec ffmpeg …") gets its new arguments. Re-read it only for new processes, so a desktop with 1000+ processes stays within the CPU budget.
GPU column sources
The column shows one kind of figure per machine. If the machine has an NVIDIA GPU, it shows GPU memory, headed GMEM, in byte format. Otherwise it shows busy %, headed GPU%. Sorting by gpu uses that figure.
• NVIDIA: GPU memory per process from nvmlDeviceGetComputeRunningProcesses plus nvmlDeviceGetGraphicsRunningProcesses, summed over GPUs. The nvidia-smi fallback is --query-compute-apps (see GPU sources), which misses graphics processes. Inside containers, NVIDIA may report host PIDs that don't match /proc; those show –.
• AMD and Intel: the standard DRM fdinfo interface. Only the user's own processes are readable without root; others show –. As root, scan every process, so a media server's transcoder shows its own GPU use.
  – Finding clients: for each of the user's processes, readlink /proc/<pid>/fd/*, and read /proc/<pid>/fdinfo/<fd> only for links into /dev/dri/. Never read every fdinfo, because browsers hold thousands of fds. Redo this scan every 5 samples, and in between re-read only the fds already found.
  – Count each drm-client-id once per process, because several fds can share one client.
  – Busy ns: sum the drm-engine-<name> counters (AMD: gfx, compute, dec, enc, …; i915: render, copy, video, …). Busy % = Δns ÷ Δt, which can pass 100 across engines. This is deliberate and not capped: the sum keeps a process that uses two engines above one that uses one when sorting by gpu, and the README says so. The xe driver reports drm-cycles-<name> and drm-total-cycles-<name> instead: busy % = Δcycles ÷ Δtotal-cycles. Requires kernel 5.19 or later for i915; older kernels show –.
  – drm-memory-* values carry a unit suffix (KiB, MiB); parse it.
Sorting cycles with s: cpu, mem, gpu (only while the GPU column is shown), pid. CPU and memory sort descending, with the other as the tie-breaker; pid sorts ascending. Changing the sort resets the scroll to the top.
Scrolling clamps so the last row of the list never scrolls above the bottom of the box.
Keys, CLI and testing
Key
Action
q, Q, Esc
quit (Esc first clears a process filter, unless the list is hidden)
s
cycle the sort key
↓ / j, ↑ / k
scroll one row
PgDn, PgUp
scroll 10 rows
g / Home, G / End
jump to the top or the bottom of the list (the last row at the bottom of the box)
/
filter the process list by name or arguments (see Filtering); Esc clears the filter before it quits
p, P
hide the process list or bring it back (see Hiding)
+ or =, -
+ and = lengthen the sampling interval by 250 ms (slower updates); - shortens it by 250 ms. Range 250–5000 ms, default 1000
terminal resize
full re-layout on the next frame
Ctrl-C exits cleanly with the terminal restored. Set ESCDELAY=25 so Esc quits at once, and call locale.setlocale(LC_ALL, "") so the box and block characters render.
Flag
Effect
--dump WxH
take two samples 1 s apart, render one frame at W columns by H rows, print it as plain text and exit
--panels a,b,c
fixed panel list and order, using the ids from the panel table (also applies to --dump)
--list-panels
print the detected panels with their ids and source paths and exit
--interval MS
starting sample interval, clamped to 250–5000
--version
print lmon <VERSION>, plus (<commit>) when installed by install.sh, and exit
--enable-extra
open the RAPL energy counters (a udev rule, plus chmod now) and set kernel.perf_event_paranoid = 0 (a sysctl.d file, plus now), so the power and VID panels work without root. As a normal user lmon re-runs itself as sudo <python> <its own path> --enable-extra, so sudo asks for the password once. Records the previous paranoid value; replaces the older hand-made 90-rapl.rules
--disable-extra
undo --enable-extra, restoring the recorded paranoid value (or saying to reboot when none was recorded)
--extra-status
print whether the counters are open, needs no root. --list-panels also prints a one-line hint on stderr when RAPL or the i915 PMU exists but is root only
Testing: --dump is the main test hook. The live mode needs a real terminal, and terminal monitors started from a script can hang instead of exiting. Check these renders on each target machine:
• lmon --dump 54x50 (portrait phone): 4 boxes per row, readable titles
• lmon --dump 38x34 (narrow): 2 boxes per row, panel cap of 8
• lmon --dump 160x50 (desktop): no gaps or overflow at the right edge
• lmon --list-panels: every expected GPU and sensor panel is listed, and missing ones are absent, not zero
• On an NVIDIA machine, --dump shows real GPU values (not empty bars), so the dump waits up to 2 s for the first GPU result
• On a GPU machine, run a GPU load (for example glxgears or a CUDA job) and confirm the GPU % and GPU W bars rise within 2 samples.
Code layout: the source is a package in src/lmon/, one module per concern:
• fs: every /proc and /sys read goes through it, so tests can point it at a fake tree
• fmt: number and text formats
• system: the core panels
• gpu and nvidia: GPU detection and sampling
• pmu: Intel video engine use from the i915 perf counters
• sensors
• procs: the process table and per-process GPU use
• media: the TX panel
• panels: detection, priority, titles and scales
• app: start-up probing and sampling
• render: layout and drawing
• cli: options, --dump and the live curses view
• access: --enable-extra, --disable-extra and --extra-status
./lmon at the repository root runs the package from the checkout. build.py bundles it into one executable zipapp (still standard library only), byte-for-byte reproducible from the same sources.
Install: run ./install.sh from the git checkout (./install.sh --pull to update). It checks the Python version, builds the single file with the git commit written into lmon.BUILD, smoke-tests it with --version and --dump, then atomically replaces ~/.local/bin/lmon. Make sure ~/.local/bin is on PATH. No root and no packages are needed. NVIDIA panels use the driver's own libnvidia-ml.so.1, or its nvidia-smi as a fallback.
Unit tests: python3 -m unittest discover -s tests runs the suite (standard library unittest, about 10 s). Tests build fake /proc and /sys trees in temporary directories (tests/fakesys.py), including the reference miniserver and an Intel media server. Whole frames are compared with snapshot files in tests/snapshots/; after an intended change to the screen, regenerate them with UPDATE_SNAPSHOTS=1 and review the diff. The suite also drives the real ./lmon (--dump, --list-panels and a live run in a pseudo-terminal), and runs build.py, install.sh and release.sh in temporary folders and git repos.
Acceptance criteria
A build is done when every item below holds on the target machine.
[ ] Runs as a normal user with only the Python standard library (plus the NVIDIA driver's NVML or nvidia-smi on NVIDIA machines).
[ ] With no GPU or sensors, --dump 54x14 matches the reference render in the Layout section in panels, order, box widths (14/14/13/13), title format and number formats. The grid heights and bars follow the rules, not the old capture (see the note under the render).
[ ] Every detected GPU and sensor appears as a panel, labelled as in this spec. Every missing source is absent, never shown as 0.
[ ] Starting without the GPU driver, or with a sensor file denied, leaves that panel out. Losing either while running shows – in that panel. Neither crashes the app.
[ ] CPU % stays within 5 points of top over a 30 s run. RAM % stays within 1 point of free.
[ ] Live mode runs for 10 minutes using under 2% of one core and under 40 MB RSS, counting any helper process such as nvidia-smi.
[ ] At 54 columns, every panel title shows its full label, and its full value whenever label and value together are at most 11 characters (box width − 2 of the narrowest box). Longer ones, such as DISK W 1023K, are cut with … as the title rule says. At 38 columns, the layout switches to 2 boxes per row.
[ ] Resizing the terminal re-lays out on the next frame without leftover characters.
[ ] Every key in the keys table works, and q returns a clean shell prompt.
[ ] Run as a normal user on a stock kernel, no power or VID panel appears. Run with sudo on an Intel machine, CPU W, GPU W (integrated GPU), PWR and VID appear, and --list-panels names their RAPL domains and i915 engines. During a Plex hardware transcode, TX shows hw and VID rises above 0; the transcoder's GPU column shows its own busy %.
