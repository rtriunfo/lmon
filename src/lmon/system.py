"""Core panels from /proc: CPU, RAM, SWAP, LOAD, NET and DISK."""
from . import fs

# Whole disks only: these prefixes are partitions of nothing, or would count the
# same I/O twice through LVM, RAID or ZFS volumes.
DISK_EXCLUDE = ('loop', 'ram', 'zram', 'dm-', 'md', 'sr', 'zd', 'nbd', 'fd')


class Rates:
    """Turn cumulative counters into per-second rates. The first sample is 0."""

    def __init__(self):
        self.prev = {}

    def __call__(self, key, raw, dt):
        p = self.prev.get(key)
        self.prev[key] = raw
        if p is None or dt <= 0:
            return 0.0
        return max(raw - p, 0) / dt


def parse_cpu(text):
    """(idle + iowait, total) from the first line of /proc/stat, fields 1-8."""
    f = [int(x) for x in text.split('\n', 1)[0].split()[1:9]]
    return f[3] + f[4], sum(f)


def cpu_percent(prev, cur):
    """100 x (1 - delta idle / delta total), clamped to 0-100."""
    if not prev or cur[1] <= prev[1]:
        return 0.0
    pct = 100.0 * (1 - (cur[0] - prev[0]) / (cur[1] - prev[1]))
    return min(max(pct, 0.0), 100.0)


def parse_meminfo(text):
    """/proc/meminfo as {key: bytes}."""
    mem = {}
    for ln in text.splitlines():
        k, _, rest = ln.partition(':')
        try:
            mem[k] = int(rest.split()[0]) * 1024
        except (ValueError, IndexError):
            pass
    return mem


def ram_percent(mem):
    total = mem.get('MemTotal')
    avail = mem.get('MemAvailable', mem.get('MemFree'))
    return 100.0 * (total - avail) / total if total and avail is not None else None


def swap_percent(mem):
    total, free = mem.get('SwapTotal', 0), mem.get('SwapFree', 0)
    return 100.0 * (total - free) / total if total else None   # None: no swap


def parse_netdev(text):
    """[(interface, rx bytes, tx bytes)] from /proc/net/dev."""
    rows = []
    for ln in text.splitlines()[2:]:
        name, _, data = ln.partition(':')
        cols = data.split()
        if len(cols) >= 9:
            rows.append((name.strip(), int(cols[0]), int(cols[8])))
    return rows


def net_totals(rows, is_physical):
    """Sum physical interfaces; with none (in a container), everything but lo."""
    use = [r for r in rows if is_physical(r[0])] or [r for r in rows if r[0] != 'lo']
    return sum(r[1] for r in use), sum(r[2] for r in use)


def whole_disks(names):
    return set(n for n in names if not n.startswith(DISK_EXCLUDE))


def disk_totals(text, whole):
    """Bytes read and written by whole disks, from /proc/diskstats (512-byte sectors)."""
    r = w = 0
    for ln in text.splitlines():
        p = ln.split()
        if len(p) > 9 and p[2] in whole:
            r += int(p[5])
            w += int(p[9])
    return r * 512, w * 512


class Core:
    """Samples the eight core panels into a values dict."""

    def __init__(self):
        self.rate = Rates()
        self.prev_cpu = None
        self.netdev = {}
        self.memtotal = None

    def is_physical(self, name):
        r = self.netdev.get(name)
        if r is None:
            r = self.netdev[name] = fs.exists('/sys/class/net/%s/device' % name)
        return r

    def sample(self, dt, v):
        try:
            cur = parse_cpu(fs.rd('/proc/stat'))
            v['cpu'] = cpu_percent(self.prev_cpu, cur)
            self.prev_cpu = cur
        except (AttributeError, ValueError, IndexError):
            v['cpu'] = None

        mem = parse_meminfo(fs.rd('/proc/meminfo') or '')
        self.memtotal = mem.get('MemTotal')
        v['ram'] = ram_percent(mem)
        v['swap'] = swap_percent(mem)

        try:
            v['load'] = float(fs.rd('/proc/loadavg').split()[0])
        except (AttributeError, ValueError, IndexError):
            v['load'] = None

        rx, tx = net_totals(parse_netdev(fs.rd('/proc/net/dev') or ''), self.is_physical)
        v['netrx'] = self.rate('netrx', rx, dt)
        v['nettx'] = self.rate('nettx', tx, dt)

        dr, dw = disk_totals(fs.rd('/proc/diskstats') or '', whole_disks(fs.listdir('/sys/block')))
        v['diskr'] = self.rate('diskr', dr, dt)
        v['diskw'] = self.rate('diskw', dw, dt)
