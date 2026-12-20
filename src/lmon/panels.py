"""Panels: which exist, which are shown, and how their titles and graphs scale."""
import collections

from .fmt import DASH, fmt_bytes, fmt_watts
from .gpu import IntelGPU

HIST = 400   # samples kept per panel
POWER_FLOOR = 5.0   # watts: power graphs without a known limit never scale below this

# The panel table (lmon-spec.md, Panel auto-detection): id and priority, in table
# order. Lower priorities are kept first when the cap is reached; ties go by table order.
TABLE = [('cpu', 1), ('gpu', 1), ('vid', 2), ('ram', 1), ('vram', 2), ('cputemp', 2),
         ('gputemp', 2), ('cpuw', 3), ('gpuw', 3), ('pwr', 3), ('tx', 3), ('swap', 4),
         ('load', 4), ('netrx', 2), ('nettx', 2), ('diskr', 4), ('diskw', 4), ('bat', 3),
         ('fan', 5), ('nvme', 5)]
PANEL_IDS = [pid for pid, _ in TABLE]
PRIO = dict(TABLE)
ORDER = {pid: i + 1 for i, pid in enumerate(PANEL_IDS)}
GPU_IDS = ('gpu', 'vid', 'vram', 'gputemp', 'gpuw')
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


def make(pid, label, kind, key, gi=0, source=''):
    """A panel with its priority and order from TABLE."""
    return Panel(pid, label, kind, key, PRIO[pid], ORDER[pid], gi, source)


def build_panels(vals, gpus, sensors, tx_src):
    """Every panel whose source answered at start-up, in table order."""
    v = vals
    P = [make('cpu', 'CPU', 'pct', 'cpu', source='/proc/stat'),
         make('ram', 'RAM', 'pct', 'ram', source='/proc/meminfo'),
         make('load', 'LOAD', 'load', 'load', source='/proc/loadavg'),
         make('netrx', 'NET↓', 'rate', 'netrx', source='/proc/net/dev'),
         make('nettx', 'NET↑', 'rate', 'nettx', source='/proc/net/dev'),
         make('diskr', 'DISK R', 'rate', 'diskr', source='/proc/diskstats'),
         make('diskw', 'DISK W', 'rate', 'diskw', source='/proc/diskstats')]
    multi = len(gpus) > 1
    for i, g in enumerate(gpus):
        sfx = str(i) if multi else ''
        src = '%s %s (%s)' % (g.vendor, g.pci, g.source)
        if v.get('gpu%d' % i) is not None:
            if isinstance(g, IntelGPU) and not g.rc6:
                P.append(make('gpu', 'GPU%s MHz' % sfx, 'mhz', 'gpu%d' % i, i, g.act))
            else:
                P.append(make('gpu', 'GPU' + sfx, 'pct', 'gpu%d' % i, i, src))
        if v.get('vid%d' % i) is not None:
            P.append(make('vid', 'VID' + sfx, 'pct', 'vid%d' % i, i, g.video.source))
        if v.get('vram%d_has' % i):
            kind = 'bytes' if getattr(g, 'apu', False) else 'pct'
            P.append(make('vram', 'VRAM' + sfx, kind, 'vram%d' % i, i, src))
        if v.get('gputemp%d' % i) is not None:
            P.append(make('gputemp', 'GPU' + sfx, 'temp', 'gputemp%d' % i, i, src))
        if v.get('gpuw%d' % i) is not None:
            P.append(make('gpuw', 'GPU' + sfx, 'power', 'gpuw%d' % i, i,
                          v.get('gpuw%d_src' % i) or src))
    if v.get('swap') is not None:
        P.append(swap_panel())
    if tx_src:
        P.append(tx_panel(tx_src))
    if v.get('cputemp') is not None:
        P.append(make('cputemp', 'CPU', 'temp', 'cputemp', source=sensors.cputemp_src))
    if v.get('cpuw') is not None:
        P.append(make('cpuw', 'CPU', 'power', 'cpuw', source=sensors.power.src['cpuw']))
    if v.get('pwr') is not None:
        P.append(make('pwr', 'PWR', 'power', 'pwr', source=sensors.power.src['pwr']))
    if v.get('bat') is not None:
        P.append(make('bat', 'BAT', 'bat', 'bat', source=', '.join(sensors.bats)))
    if v.get('fan') is not None:
        P.append(make('fan', 'FAN', 'fan', 'fan',
                      source=', '.join('%s %s' % (n, p) for p, _, n in sensors.fans)))
    if v.get('nvme') is not None:
        P.append(make('nvme', 'NVMe', 'temp', 'nvme', source=', '.join(sensors.nvme)))
    P.sort(key=lambda p: (p.order, p.gi))
    for p in P:
        set_lim(p, v)
    return P


def swap_panel():
    """SWAP; left out without swap, and added while running after a swapon."""
    return make('swap', 'SWAP', 'pct', 'swap', source='/proc/meminfo')


def tx_panel(src):
    """The TX panel; also added while running when a media server starts."""
    return make('tx', 'TX', 'tx', 'tx', source=src)


TALL = 30   # rows: from this height a wide screen gets a 4th row of boxes


def cap_for(width, height=0):
    """Panels that fit: 2 per row on narrow screens (4 rows), 4 per row on wide
    ones (3 rows, or 4 rows when the screen is TALL)."""
    if width < 44:
        return 8
    return 16 if height >= TALL else 12


def select(panels, width, height=0):
    """Keep the highest-priority panels up to the cap, then lay them out in table order."""
    keep = sorted(panels, key=lambda p: (p.prio, p.order, p.gi))[:cap_for(width, height)]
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
            if not hit and base == 'tx':
                warnings.append("panel 'tx' not detected yet; it appears when a media "
                                "server starts")
            elif not hit and base == 'swap':
                warnings.append("panel 'swap' not shown: this machine has no swap; it "
                                "appears when swap is turned on")
            elif not hit:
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
    if k == 'power':
        return p.lim or max(vmax, POWER_FLOOR)
    if k in ('mhz', 'fan'):
        return p.lim or vmax or 1.0
    if k == 'tx':
        return max(vmax, 4.0)
    return vmax or 1.0
