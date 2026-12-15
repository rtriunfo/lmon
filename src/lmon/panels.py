"""Panels: which exist, which are shown, and how their titles and graphs scale."""
import collections

from .fmt import DASH, fmt_bytes, fmt_watts
from .gpu import IntelGPU

HIST = 400   # samples kept per panel

# Panel ids in table order (lmon-spec.md, Panel auto-detection).
PANEL_IDS = ['cpu', 'gpu', 'ram', 'vram', 'cputemp', 'gputemp', 'cpuw', 'gpuw', 'tx', 'swap', 'load',
             'netrx', 'nettx', 'diskr', 'diskw', 'bat', 'fan', 'nvme']
GPU_IDS = ('gpu', 'vram', 'gputemp', 'gpuw')
GROUPS = {'net': ['netrx', 'nettx'], 'disk': ['diskr', 'diskw']}


class UnknownPanel(ValueError):
    pass


class Panel:
    def __init__(self, pid, label, kind, key, prio, order, gi=0, source=''):
        self.id, self.label, self.kind, self.key = pid, label, kind, key
        self.prio, self.order, self.gi, self.source = prio, order, gi, source
        self.hist = collections.deque([0.0] * HIST, maxlen=HIST)
        self.val = None
        self.lim = None    # scale reference: power limit, fan max, MHz max
        self.hi = 0.0      # highest value seen (fans without a max)

    def push(self, v):
        self.val = v
        x = float(v) if v is not None else 0.0
        self.hist.append(x)
        if x > self.hi:
            self.hi = x

    def __repr__(self):
        return 'Panel(%s %r)' % (self.id, self.label)


def build_panels(vals, gpus, sensors, tx_src):
    """Every panel whose source answered at start-up, in table order."""
    v = vals
    P = [Panel('cpu', 'CPU', 'pct', 'cpu', 1, 1, source='/proc/stat'),
         Panel('ram', 'RAM', 'pct', 'ram', 1, 3, source='/proc/meminfo'),
         Panel('swap', 'SWAP', 'pct', 'swap', 4, 10, source='/proc/meminfo'),
         Panel('load', 'LOAD', 'load', 'load', 4, 11, source='/proc/loadavg'),
         Panel('netrx', 'NET↓', 'rate', 'netrx', 2, 12, source='/proc/net/dev'),
         Panel('nettx', 'NET↑', 'rate', 'nettx', 2, 13, source='/proc/net/dev'),
         Panel('diskr', 'DISK R', 'rate', 'diskr', 3, 14, source='/proc/diskstats'),
         Panel('diskw', 'DISK W', 'rate', 'diskw', 3, 15, source='/proc/diskstats')]
    multi = len(gpus) > 1
    for i, g in enumerate(gpus):
        sfx = str(i) if multi else ''
        src = '%s %s (%s)' % (g.vendor, g.pci, g.source)
        if v.get('gpu%d' % i) is not None:
            if isinstance(g, IntelGPU) and not g.rc6:
                P.append(Panel('gpu', 'GPU%s MHz' % sfx, 'mhz', 'gpu%d' % i, 1, 2, i, g.act))
            else:
                P.append(Panel('gpu', 'GPU' + sfx, 'pct', 'gpu%d' % i, 1, 2, i, src))
        if v.get('vram%d_has' % i):
            kind = 'bytes' if getattr(g, 'apu', False) else 'pct'
            P.append(Panel('vram', 'VRAM' + sfx, kind, 'vram%d' % i, 2, 4, i, src))
        if v.get('gputemp%d' % i) is not None:
            P.append(Panel('gputemp', 'GPU' + sfx, 'temp', 'gputemp%d' % i, 2, 6, i, src))
        if v.get('gpuw%d' % i) is not None:
            P.append(Panel('gpuw', 'GPU' + sfx, 'power', 'gpuw%d' % i, 3, 8, i, src))
    if tx_src:
        P.append(Panel('tx', 'TX', 'tx', 'tx', 3, 9, source=tx_src))
    if v.get('cputemp') is not None:
        P.append(Panel('cputemp', 'CPU', 'temp', 'cputemp', 2, 5, source=sensors.cputemp_src))
    if v.get('cpuw') is not None:
        P.append(Panel('cpuw', 'CPU', 'power', 'cpuw', 3, 7, source=sensors.rapl))
    if v.get('bat') is not None:
        P.append(Panel('bat', 'BAT', 'bat', 'bat', 3, 16, source=', '.join(sensors.bats)))
    if v.get('fan') is not None:
        P.append(Panel('fan', 'FAN', 'fan', 'fan', 5, 17,
                       source=', '.join('%s %s' % (n, p) for p, _, n in sensors.fans)))
    if v.get('nvme') is not None:
        P.append(Panel('nvme', 'NVMe', 'temp', 'nvme', 5, 18, source=', '.join(sensors.nvme)))
    P.sort(key=lambda p: (p.order, p.gi))
    for p in P:
        set_lim(p, v)
    return P


def cap_for(width):
    return 12 if width >= 44 else 8


def select(panels, width):
    """Keep the highest-priority panels up to the cap, then lay them out in table order."""
    keep = sorted(panels, key=lambda p: (p.prio, p.order, p.gi))[:cap_for(width)]
    return sorted(keep, key=lambda p: (p.order, p.gi))


def resolve(panels, spec):
    """Panels named by a --panels list, in that order. Returns (panels, warnings).

    Raises UnknownPanel for an id that doesn't exist at all.
    """
    out, warnings = [], []
    for raw in [x.strip() for x in spec.split(',') if x.strip()]:
        for pid in GROUPS.get(raw, [raw]):
            base, idx = pid, None
            for g in GPU_IDS:
                if pid.startswith(g) and pid[len(g):].isdigit():
                    base, idx = g, int(pid[len(g):])
            if base not in PANEL_IDS:
                raise UnknownPanel(raw)
            hit = [p for p in panels if p.id == base and (idx is None or p.gi == idx)]
            if not hit:
                warnings.append('panel %r not detected on this machine, skipped' % pid)
            out += [p for p in hit if p not in out]
    return out, warnings


def set_lim(p, vals):
    """Update a panel's scale reference from the latest values."""
    if p.kind == 'fan':
        p.lim = vals.get('fan_max') or p.hi or None
    elif p.kind in ('power', 'mhz'):
        p.lim = vals.get(p.key + '_max')


def level(pct):
    """Colour for a percentage of capacity: g, y or r."""
    return 'r' if pct > 85 else 'y' if pct >= 60 else 'g'


def title_value(p, vals, ncpu):
    """(value text, colour) for a panel title."""
    v = p.val
    if v is None:
        return DASH, 'g'
    k = p.kind
    if k == 'pct':
        return '%d%%' % round(v), level(v)
    if k == 'load':
        return '%.2f' % v, level(100.0 * v / ncpu)
    if k == 'temp':
        return '%d°' % round(v), 'r' if v > 85 else 'y' if v >= 70 else 'g'
    if k == 'power':
        return fmt_watts(v), 'g'
    if k in ('rate', 'bytes'):
        return fmt_bytes(v), 'g'
    if k in ('fan', 'mhz'):
        return '%d' % round(v), 'g'
    if k == 'tx':
        sfx = vals.get('tx_sfx') or ''
        return '%d' % v + (' ' + sfx if sfx else ''), 'y' if sfx in ('sw', 'mix') else 'g'
    if k == 'bat':
        sfx = vals.get('bat_sfx') or ''
        return ('%d%%' % round(v) + (' ' + sfx if sfx else ''),
                'g' if v >= 30 else 'y' if v >= 15 else 'r')
    return str(v), 'g'


def scale(p, visible, ncpu):
    """Value that fills the graph to the top, given the visible samples."""
    k = p.kind
    vmax = max(visible) if visible else 0.0
    if k in ('pct', 'bat', 'temp'):
        return 100.0
    if k == 'load':
        return float(ncpu)
    if k == 'rate':
        return max(vmax, 1024.0)
    if k in ('power', 'mhz', 'fan'):
        return p.lim or vmax or 1.0
    if k == 'tx':
        return max(vmax, 4.0)
    return vmax or 1.0
