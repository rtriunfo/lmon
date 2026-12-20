"""Process table data: /proc/<pid>/stat and cmdline, plus per-process GPU use."""
import os

from . import fs
from .fmt import clean

CLK_TCK = os.sysconf('SC_CLK_TCK')
PAGE = os.sysconf('SC_PAGE_SIZE')

# A row is a list: [pid, comm, args, cpu %, rss bytes, gpu value or None].
PID, COMM, ARGS, CPU, MEM, GPU = range(6)


def parse_stat(raw):
    """(comm, ticks, starttime, rss bytes) from /proc/<pid>/stat bytes.

    Fields are counted from the last ')', because comm can hold spaces and brackets.
    Raises ValueError or IndexError on malformed input.
    """
    r = raw.rfind(b')')
    comm = clean(raw[raw.find(b'(') + 1:r].decode('utf-8', 'replace'))
    f = raw[r + 2:].split(None, 22)
    return comm, int(f[11]) + int(f[12]), f[19], int(f[21]) * PAGE


def parse_cmdline(raw):
    """Arguments after argv[0], joined with spaces and cleaned."""
    parts = raw.rstrip(b'\0').split(b'\0')
    return clean(' '.join(x.decode('utf-8', 'replace') for x in parts[1:]))


class Procs:
    def __init__(self):
        self.prev = {}   # pid -> (starttime, ticks)
        self.cmd = {}    # (pid, starttime, comm) -> args; cmdline is read once per process
                         # (comm is in the key because exec keeps pid and starttime)
        self.t = None
        self.rows = []

    def scan(self, now):
        dt = now - self.t if self.t is not None else 0.0
        new, rows, live = {}, [], set()
        for d in fs.listdir('/proc'):
            if not d.isdigit():
                continue
            st = fs.rdb('/proc/%s/stat' % d, 4096)
            if not st:
                continue
            try:
                comm, ticks, start, rss = parse_stat(st)
            except (ValueError, IndexError):
                continue
            pid = int(d)
            p = self.prev.get(pid)
            cpu = 0.0
            if p is not None and p[0] == start and dt > 0:
                cpu = max(ticks - p[1], 0) / CLK_TCK / dt * 100.0
            new[pid] = (start, ticks)
            key = (pid, start, comm)
            live.add(key)
            args = self.cmd.get(key)
            if args is None:
                args = self.cmd[key] = parse_cmdline(fs.rdb('/proc/%s/cmdline' % d, 4096) or b'')
            rows.append([pid, comm, args, cpu, rss, None])
        self.prev, self.t = new, now   # only after a full scan, so a failed one skews nothing
        if len(self.cmd) > len(new) * 2 + 64:
            self.cmd = {k: v for k, v in self.cmd.items() if k in live}
        self.rows = rows
        return rows


def parse_fdinfo(text):
    """drm-* keys of one fdinfo file."""
    kv = {}
    for ln in text.splitlines():
        if ln.startswith('drm-'):
            k, _, v = ln.partition(':')
            kv[k] = v.strip()
    return kv


def client_counters(clients):
    """(engine ns, {engine: cycles}, {engine: total cycles}) summed over DRM clients."""
    ns, cyc, tot = 0, {}, {}
    for kv in clients:
        for k, v in kv.items():
            try:
                num = int(v.split()[0])
            except (ValueError, IndexError):
                continue
            if k.startswith('drm-engine-') and not k.startswith('drm-engine-capacity-'):
                ns += num
            elif k.startswith('drm-cycles-'):
                e = k[11:]
                cyc[e] = cyc.get(e, 0) + num
            elif k.startswith('drm-total-cycles-'):
                e = k[17:]
                tot[e] = max(tot.get(e, 0), num)
    return ns, cyc, tot


def busy_percent(old, new, dt):
    """GPU busy % between two client_counters() results."""
    if old is None or dt <= 0:
        return 0.0
    busy = max(new[0] - old[0], 0) / (dt * 1e9) * 100.0
    for e, c in new[1].items():
        dtot = new[2].get(e, 0) - old[2].get(e, 0)
        if dtot > 0:
            busy += max(c - old[1].get(e, 0), 0) / dtot * 100.0
    return busy


class DRMClients:
    """Per-process GPU busy % from /proc/<pid>/fdinfo (own processes; every process as root)."""
    RESCAN = 5   # look for new GPU clients every 5 samples

    def __init__(self, uid=None):
        self.fds = {}
        self.prev = {}
        self.n = 0
        self.seen = False
        self.uid = os.getuid() if uid is None else uid

    def rescan(self, pids):
        fds = {}
        for pid in pids:
            base = '/proc/%d' % pid
            try:
                if self.uid != 0 and fs.owner(base) != self.uid:   # root sees everyone
                    continue
                names = fs.listdir(base + '/fd')
            except OSError:
                continue
            lst = []
            for fd in names:
                try:
                    if fs.readlink('%s/fd/%s' % (base, fd)).startswith('/dev/dri/'):
                        lst.append('%s/fdinfo/%s' % (base, fd))
                except OSError:
                    pass
            if lst:
                fds[pid] = lst
        self.fds = fds

    def sample(self, pids, dt):
        if self.n % self.RESCAN == 0:
            self.rescan(pids)
        self.n += 1
        res, prev = {}, {}
        for pid, paths in self.fds.items():
            clients = {}
            for p in paths:
                t = fs.rd(p)
                if not t:
                    continue
                kv = parse_fdinfo(t)
                cid = kv.get('drm-client-id')
                if cid is not None:
                    clients.setdefault((kv.get('drm-pdev'), cid), kv)   # one fd per client
            if not clients:
                continue
            self.seen = True
            prev[pid] = client_counters(clients.values())
            res[pid] = busy_percent(self.prev.get(pid), prev[pid], dt)
        self.prev = prev
        return res
