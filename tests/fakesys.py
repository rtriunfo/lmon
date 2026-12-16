"""Fake /proc and /sys trees for tests.

FakeRoot builds a directory tree and points lmon.fs at it, so every kernel read in
lmon sees the fake machine. Builders below describe whole machines.
"""
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'src'))

from lmon import fs  # noqa: E402
from lmon.procs import CLK_TCK, PAGE  # noqa: E402

GIB = 1 << 30


class FakeRoot:
    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix='lmon-test-')
        self.pids = {}

    def p(self, path):
        return self.dir + path

    def write(self, path, content=''):
        full = self.p(path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, 'w') as f:
            f.write(content if isinstance(content, str) else str(content))
        return self

    def writeb(self, path, data):
        full = self.p(path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, 'wb') as f:
            f.write(data)
        return self

    def mkdir(self, path):
        os.makedirs(self.p(path), exist_ok=True)
        return self

    def link(self, path, target):
        """Symlink inside the fake tree; target is a fake absolute path."""
        full = self.p(path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        os.makedirs(self.p(target), exist_ok=True)
        if os.path.lexists(full):
            os.remove(full)
        os.symlink(os.path.relpath(self.p(target), os.path.dirname(full)), full)
        return self

    def rawlink(self, path, target):
        """Symlink whose stored target is exactly target (may dangle)."""
        full = self.p(path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        if os.path.lexists(full):
            os.remove(full)
        os.symlink(target, full)
        return self

    def remove(self, path):
        full = self.p(path)
        if os.path.isdir(full) and not os.path.islink(full):
            shutil.rmtree(full)
        elif os.path.lexists(full):
            os.remove(full)

    # ---- /proc helpers
    def cpu(self, user=0, nice=0, system=0, idle=0, iowait=0, irq=0, softirq=0, steal=0, ncpu=2):
        line = 'cpu  %d %d %d %d %d %d %d %d 0 0\n' % (user, nice, system, idle, iowait, irq,
                                                        softirq, steal)
        cores = ''.join('cpu%d 0 0 0 0 0 0 0 0 0 0\n' % i for i in range(ncpu))
        return self.write('/proc/stat', line + cores)

    def meminfo(self, total_kb, avail_kb=None, free_kb=None, swap_total_kb=0, swap_free_kb=0):
        s = 'MemTotal:       %d kB\n' % total_kb
        if free_kb is not None:
            s += 'MemFree:        %d kB\n' % free_kb
        if avail_kb is not None:
            s += 'MemAvailable:   %d kB\n' % avail_kb
        s += 'SwapTotal:      %d kB\nSwapFree:       %d kB\n' % (swap_total_kb, swap_free_kb)
        return self.write('/proc/meminfo', s)

    def netdev(self, ifaces):
        """ifaces: {name: (rx, tx)}"""
        s = 'Inter-|   Receive\n face |bytes    packets\n'
        for name, (rx, tx) in ifaces.items():
            s += '%6s: %d 0 0 0 0 0 0 0 %d 0 0 0 0 0 0 0\n' % (name, rx, tx)
        return self.write('/proc/net/dev', s)

    def diskstats(self, disks):
        """disks: {name: (sectors read, sectors written)}"""
        s = ''
        for name, (r, w) in disks.items():
            s += '   8       0 %s 10 0 %d 0 20 0 %d 0 0 0 0\n' % (name, r, w)
        return self.write('/proc/diskstats', s)

    def proc(self, pid, comm, args=(), ticks=0, rss_bytes=0, start=1000, state='S'):
        """A process: comm, argv (argv[0] first), CPU ticks and RSS."""
        utime, stime = ticks, 0
        fields = [state, '1', str(pid), str(pid), '0', '-1', '4194304', '0', '0', '0', '0',
                  str(utime), str(stime), '0', '0', '20', '0', '1', '0', str(start),
                  '1000000', str(rss_bytes // PAGE)] + ['0'] * 30
        self.write('/proc/%d/stat' % pid, '%d (%s) %s\n' % (pid, comm, ' '.join(fields)))
        argv = list(args) if args else []
        self.writeb('/proc/%d/cmdline' % pid, b''.join(a.encode() + b'\0' for a in argv))
        self.mkdir('/proc/%d/fd' % pid)
        self.pids[pid] = comm
        return self

    def __enter__(self):
        self.old_root = fs.ROOT
        fs.ROOT = self.dir
        return self

    def __exit__(self, *exc):
        fs.ROOT = self.old_root
        shutil.rmtree(self.dir, ignore_errors=True)


class Clock:
    """A controllable replacement for time.monotonic."""

    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t

    def advance(self, s=1.0):
        self.t += s
        return self.t


def no_gpus():
    return [], None, None


class FakeCounter:
    """Stands in for a perf counter: returns the given totals in turn, then the last."""

    def __init__(self, *values):
        self.values = list(values)
        self.closed = False

    def read(self):
        return self.values.pop(0) if len(self.values) > 1 else self.values[0]

    def close(self):
        self.closed = True


def video_engines(vcs_ns=(0, 400000000), vecs_ns=(0, 100000000)):
    """A video_find for make_app: the iGPU's video engines, by default 40% busy
    (vcs0) and 10% (vecs0) over the first second."""
    from lmon.pmu import VideoEngines

    def find(pci):
        return VideoEngines({'vcs0': FakeCounter(*vcs_ns), 'vecs0': FakeCounter(*vecs_ns)},
                            'i915 vcs0 vecs0')
    return find


def make_app(root, machine, hostname='testhost', ncpu=2, gpu_detect=None, uid=None,
             video_find=None, **machine_kw):
    """Build an App on a fake machine and take its second sample one second later.

    Never touches the real perf counters: video_find defaults to none found.
    """
    from lmon.app import App
    from lmon.gpu import detect_gpus
    clock = Clock()
    machine(root, **machine_kw)
    app = App(hostname=hostname, ncpu=ncpu, uid=os.getuid() if uid is None else uid,
              clock=clock, gpu_detect=gpu_detect or detect_gpus, start_threads=False,
              video_find=video_find or (lambda pci: None))
    machine(root, second=True, **machine_kw)
    clock.advance(1.0)
    app.tick()
    return app


class FakeTestCase(unittest.TestCase):
    """Gives each test a FakeRoot as self.root, active for the whole test."""

    def setUp(self):
        self.root = FakeRoot()
        self.root.__enter__()
        self.addCleanup(self.root.__exit__, None, None, None)


# ---------------------------------------------------------------- machines

REF_TOTAL_KB = 5557452            # 5.3G
REF_UPTIME = 112 * 86400 + 5 * 3600 + 120


def reference_machine(root, second=False):
    """The spec's miniserver: 2 CPUs, 5.3G, no GPU or sensors.

    The first call writes the start-up state; second=True writes the state one
    second later, which gives the values in the spec's reference render.
    """
    r = root
    r.write('/proc/uptime', '%d.00 100.00\n' % REF_UPTIME)
    # CPU 2%: 4 busy of 200 ticks in the second sample.
    if second:
        r.cpu(user=1004, idle=10196)
    else:
        r.cpu(user=1000, idle=10000)
    r.meminfo(REF_TOTAL_KB, avail_kb=int(REF_TOTAL_KB * 0.84), swap_total_kb=1048572,
              swap_free_kb=1048572)
    r.write('/proc/loadavg', '0.01 0.03 0.00 1/202 12345\n')
    # NET: eth0 is physical; docker0 (bridge) and a veth must be ignored.
    r.mkdir('/sys/class/net/eth0/device')
    r.mkdir('/sys/class/net/docker0/bridge')
    r.mkdir('/sys/class/net/veth1a2b')
    r.mkdir('/sys/class/net/lo')
    eth = (1000367, 2000832) if second else (1000000, 2000000)
    r.netdev({'lo': (5000, 5000), 'eth0': eth, 'docker0': (77777, 77777),
              'veth1a2b': (99999, 99999)})
    # DISK: sda is a whole disk; loop0 and dm-0 are excluded.
    for d in ('sda', 'loop0', 'dm-0'):
        r.mkdir('/sys/block/' + d)
    r.diskstats({'sda': (500, 900), 'sda1': (500, 900), 'loop0': (7, 7), 'dm-0': (900, 900)})
    # Processes: 202 in all.
    btm_ticks = 100 + (2 * CLK_TCK // 100 if second else 0)      # 2.0 %
    py_ticks = 50 + (CLK_TCK // 100 if second else 0)            # 1.0 %
    r.proc(2136285, 'btm', ['btm'], ticks=btm_ticks, rss_bytes=6 << 20)
    r.proc(2137018, 'python3', ['python3', '/home/triunfr/.local/bin/lmon'],
           ticks=py_ticks, rss_bytes=15 << 20)
    r.proc(1, 'systemd', ['/sbin/init', 'splash'], ticks=900, rss_bytes=12 << 20)
    r.proc(812, 'sshd', ['sshd: /usr/sbin/sshd -D'], ticks=40, rss_bytes=9 << 20)
    for i in range(198):
        r.proc(2000 + i, 'kworker/%d:1' % (i % 2), [], ticks=0, rss_bytes=0)
    return r


RAPL_DOMAINS = [   # (dir, name, joules used in the test second)
    ('intel-rapl:0', 'package-0', 9.5),
    ('intel-rapl:0/intel-rapl:0:0', 'core', 3.2),
    ('intel-rapl:0/intel-rapl:0:1', 'uncore', 1.1),
    ('intel-rapl:0/intel-rapl:0:2', 'dram', 0.8),
]


def intel_media_box(root, second=False, transcodes=(), rapl_readable=False):
    """Like the OptiPlex: Intel UHD 630 (i915), coretemp, dell_smm fan, Plex.

    transcodes: argument lists for running 'Plex Transcoder' processes.
    rapl_readable: the power counters are readable (running as root, or a udev
    rule); by default they are root only, as on a stock kernel.
    """
    r = root
    r.write('/proc/uptime', '42000.00 100.00\n')
    r.cpu(user=5000 + (60 if second else 0), idle=90000 + (1140 if second else 0), ncpu=12)
    r.meminfo(15636332, avail_kb=12000000, swap_total_kb=4194300, swap_free_kb=4194280)
    r.write('/proc/loadavg', '0.42 0.40 0.38 2/440 999\n')
    r.mkdir('/sys/class/net/eno2/device')
    r.netdev({'lo': (1, 1), 'eno2': (5000 + (2048 if second else 0), 9000 + (300000 if second else 0))})
    r.mkdir('/sys/block/sda')
    r.diskstats({'sda': (100, 100 + (16 if second else 0))})
    # GPU: card0 is Intel on i915, with an RC6 counter. Awake 25% of the second.
    pci = '/sys/devices/pci0000:00/0000:00:02.0'
    r.write(pci + '/vendor', '0x8086\n')
    r.link('/sys/class/drm/card0/device', pci)
    r.link(pci + '/driver', '/sys/bus/pci/drivers/i915')
    r.mkdir('/sys/class/drm/card0-HDMI-A-1')
    r.write('/sys/class/drm/card0/gt/gt0/rc6_residency_ms', str(100000 + (750 if second else 0)))
    r.write('/sys/class/drm/card0/gt_act_freq_mhz', '350')
    r.write('/sys/class/drm/card0/gt_max_freq_mhz', '1200')
    # Sensors.
    r.write('/sys/class/hwmon/hwmon0/name', 'acpitz\n')
    r.write('/sys/class/hwmon/hwmon0/temp1_input', '27800\n')
    r.write('/sys/class/hwmon/hwmon4/name', 'coretemp\n')
    r.write('/sys/class/hwmon/hwmon4/temp1_input', '54000\n')
    r.write('/sys/class/hwmon/hwmon4/temp1_label', 'Package id 0\n')
    r.write('/sys/class/hwmon/hwmon4/temp2_input', '53000\n')
    r.write('/sys/class/hwmon/hwmon4/temp2_label', 'Core 0\n')
    r.write('/sys/class/hwmon/hwmon2/name', 'dell_smm\n')
    r.write('/sys/class/hwmon/hwmon2/fan1_input', '1183\n')
    r.write('/sys/class/hwmon/hwmon2/fan1_max', '6100\n')
    # Power: RAPL domains, as /sys/class/powercap shows them (one link per domain).
    for sub, name, joules in RAPL_DOMAINS:
        d = '/sys/devices/virtual/powercap/intel-rapl/' + sub
        link = '/sys/class/powercap/' + sub.split('/')[-1]
        if second and not rapl_readable:
            continue
        r.write(d + '/name', name + '\n')
        r.write(d + '/max_energy_range_uj', '262143328850\n')
        energy = r.p(d + '/energy_uj')
        if os.path.exists(energy):
            os.chmod(energy, 0o600)
        r.write(d + '/energy_uj', str(5000000000 + (int(joules * 1e6) if second else 0)))
        if not rapl_readable:
            os.chmod(energy, 0)   # root only
        r.link(link, d)
    # Processes.
    r.proc(5343, 'Plex Media Serv', ['/usr/lib/plexmediaserver/Plex Media Server'],
           ticks=5000, rss_bytes=74 << 20)
    r.proc(3204, 'grafana', ['grafana', 'server', '--homepath=/usr/share/grafana'],
           ticks=1000 + (7 if second else 0), rss_bytes=315 << 20)
    for i, args in enumerate(transcodes):
        r.proc(9000 + i, 'Plex Transcoder', ['/usr/lib/plexmediaserver/Plex Transcoder'] + list(args),
               ticks=10 + (30 if second else 0), rss_bytes=120 << 20)
    return r


PLEX_HW_ARGS = ['-codec:0', 'h264', '-hwaccel:0', 'vaapi', '-hwaccel_output_format:0', 'vaapi',
                '-i', '/data/media/movie.mkv', '-codec:0', 'h264_vaapi', '-f', 'dash']
PLEX_SW_ARGS = ['-codec:0', 'h264', '-i', '/data/media/movie.mkv', '-codec:0', 'libx264',
                '-f', 'dash']
PLEX_COPY_ARGS = ['-i', '/data/media/movie.mkv', '-codec:0', 'copy', '-codec:1', 'aac']
