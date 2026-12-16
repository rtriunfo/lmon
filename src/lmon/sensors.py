"""Sensors from sysfs: CPU and NVMe temperature, fans, power (RAPL), batteries.

Every path is probed once at start-up; only the ones that answered are re-read.
"""
from . import fs

CPU_ZONE_TYPES = ('x86_pkg_temp', 'cpu-thermal', 'cpu_thermal', 'cpu0-thermal', 'soc-thermal')
GPU_HWMON = ('amdgpu', 'nouveau', 'radeon')   # GPU fans are not shown
POWERCAP = '/sys/class/powercap'


def hwmon_dirs():
    """[(chip name, hwmon path)] in numeric order."""
    names = [n for n in fs.listdir('/sys/class/hwmon') if n.startswith('hwmon')]
    names.sort(key=lambda n: int(n[5:]) if n[5:].isdigit() else 0)
    out = []
    for n in names:
        p = '/sys/class/hwmon/' + n
        out.append(((fs.rd(p + '/name') or '').strip(), p))
    return out


def hwmon_inputs(path, prefix):
    """[(label, stem, input path)] for the tempN or fanN inputs of one chip."""
    res = []
    for f in sorted(fs.listdir(path)):
        if f.startswith(prefix) and f.endswith('_input'):
            stem = f[:-6]
            label = (fs.rd('%s/%s_label' % (path, stem)) or '').strip()
            res.append((label, stem, '%s/%s' % (path, f)))
    return res


def find_cpu_temp(hw):
    """(path, description) of the CPU temperature, in the spec's priority order."""
    for chip, wanted in (('coretemp', ['Package id 0']), ('k10temp', ['Tdie', 'Tctl']),
                         ('zenpower', ['Tdie'])):
        for name, p in hw:
            if name != chip:
                continue
            temps = {lab: path for lab, _, path in hwmon_inputs(p, 'temp')}
            for w in wanted:
                if w in temps and fs.rnum(temps[w]) is not None:
                    return temps[w], '%s %s' % (chip, w)
    for z in sorted(fs.listdir('/sys/class/thermal')):
        if not z.startswith('thermal_zone'):
            continue
        zp = '/sys/class/thermal/' + z
        if (fs.rd(zp + '/type') or '').strip() in CPU_ZONE_TYPES and fs.rnum(zp + '/temp') is not None:
            return zp + '/temp', zp
    for name, p in hw:
        if name == 'acpitz' and fs.rnum(p + '/temp1_input') is not None:
            return p + '/temp1_input', 'acpitz'
    return None, None


def find_nvme(hw):
    """Composite temperature paths of every NVMe drive."""
    paths = []
    for name, p in hw:
        if name != 'nvme':
            continue
        temps = hwmon_inputs(p, 'temp')
        pick = ([path for lab, _, path in temps if lab == 'Composite'] or
                [path for _, stem, path in temps if stem == 'temp1'])
        paths += [x for x in pick if fs.rnum(x) is not None]
    return paths


def find_fans(hw):
    """[(input path, fanN_max or None, chip)] for non-GPU fans spinning at start-up."""
    fans = []
    for name, p in hw:
        if name in GPU_HWMON:
            continue
        for _, stem, path in hwmon_inputs(p, 'fan'):
            v = fs.rnum(path)
            if v and v > 0:
                mx = fs.rnum('%s/%s_max' % (p, stem))
                fans.append((path, mx if mx and mx > 0 else None, name))
    return fans


def rapl_domains():
    """Readable RAPL energy counters, grouped by domain name.

    Returns {domain: [counter dir]} for core, uncore (the integrated GPU),
    package, dram and psys (the whole platform, on some laptops). Since kernel
    5.10 the counters are root only, unless a udev rule makes them readable.
    """
    out = {}
    for n in sorted(fs.listdir(POWERCAP)):
        if not n.startswith(('intel-rapl:', 'amd-rapl:')):
            continue
        d = POWERCAP + '/' + n
        name = (fs.rd(d + '/name') or '').strip()
        name = 'package' if name.startswith('package') else name
        if name not in ('core', 'uncore', 'package', 'dram', 'psys'):
            continue
        p = d + '/energy_uj'
        if fs.readable(p) and fs.rnum(p) is not None:
            out.setdefault(name, []).append(d)
    return out


class Energy:
    """Watts from one or more RAPL energy counters (summed), handling wraparound."""

    def __init__(self, dirs):
        self.dirs = dirs
        self.max = [fs.rnum(d + '/max_energy_range_uj') for d in dirs]
        self.prev = None

    def sample(self, dt):
        cur = [fs.rnum(d + '/energy_uj') for d in self.dirs]
        if None in cur:
            self.prev = None
            return None
        prev, self.prev = self.prev, cur
        if prev is None or dt <= 0:
            return 0.0
        total = 0
        for c, p, mx in zip(cur, prev, self.max):
            d = c - p
            if d < 0 and mx:
                d += mx   # counter wrapped
            total += max(d, 0)
        return total / dt / 1e6


class Power:
    """The power panels' sources, chosen from the readable RAPL domains.

    cpuw:   the cores; the whole package when there is no core domain
    uncore: the integrated GPU (Intel client CPUs); shown as that GPU's GPU W
    pwr:    psys when present, else package + dram; left out when it would
            only repeat CPU W
    """

    def __init__(self, domains=None):
        dom = rapl_domains() if domains is None else domains
        self.src, self.meters = {}, {}

        def use(key, names):
            names = [n for n in names if n in dom]
            if names:
                self.meters[key] = Energy([d for n in names for d in dom[n]])
                self.src[key] = 'RAPL ' + '+'.join(names)

        use('cpuw', ['core'] if 'core' in dom else ['package'])
        use('uncore', ['uncore'])
        if 'psys' in dom:
            use('pwr', ['psys'])
        elif 'package' in dom and ('core' in dom or 'dram' in dom):
            use('pwr', ['package', 'dram'])

    def sample(self, dt, v):
        for key, m in self.meters.items():
            v[key] = m.sample(dt)


def find_batteries():
    """System batteries: type Battery, not scope Device (mice, headsets)."""
    bats = []
    for n in sorted(fs.listdir('/sys/class/power_supply')):
        p = '/sys/class/power_supply/' + n
        if (fs.rd(p + '/type') or '').strip() != 'Battery':
            continue
        if (fs.rd(p + '/scope') or '').strip() == 'Device':
            continue
        if fs.rnum(p + '/capacity') is None:
            continue
        bats.append(p)
    return bats


def battery_state(bats):
    """Values for the BAT panel: capacity, status suffix and discharge watts."""
    caps, weights, states, watts = [], [], [], 0.0
    for b in bats:
        c = fs.rnum(b + '/capacity')
        if c is None:
            continue
        w = fs.rnum(b + '/energy_full') or fs.rnum(b + '/charge_full') or 1
        caps.append(c * w)
        weights.append(w)
        s = (fs.rd(b + '/status') or '').strip()
        states.append(s)
        if s == 'Discharging':
            pw = fs.rnum(b + '/power_now')
            if pw is None:
                cu, vo = fs.rnum(b + '/current_now'), fs.rnum(b + '/voltage_now')
                pw = cu * vo / 1e6 if cu is not None and vo is not None else None
            if pw:
                watts += abs(pw) / 1e6
    if not weights:
        return {'bat': None}
    if 'Discharging' in states:
        sfx = '↓'
    elif 'Charging' in states:
        sfx = '↑'
    elif states and all(s == 'Full' for s in states):
        sfx = '='
    else:
        sfx = ''
    return {'bat': sum(caps) / sum(weights), 'bat_sfx': sfx,
            'bat_w': watts if 'Discharging' in states and watts > 0 else None}


class Sensors:
    def __init__(self):
        hw = hwmon_dirs()
        self.cputemp, self.cputemp_src = find_cpu_temp(hw)
        self.nvme = find_nvme(hw)
        self.fans = find_fans(hw)
        self.power = Power()
        self.bats = find_batteries()

    def sample(self, dt, v):
        if self.cputemp:
            t = fs.rnum(self.cputemp)
            v['cputemp'] = t / 1000.0 if t is not None else None
        if self.nvme:
            ts = [t for t in (fs.rnum(p) for p in self.nvme) if t is not None]
            v['nvme'] = max(ts) / 1000.0 if ts else None
        if self.fans:
            best, bmax = None, None
            for path, mx, _ in self.fans:
                r = fs.rnum(path)
                if r is not None and (best is None or r > best):
                    best, bmax = r, mx
            v['fan'], v['fan_max'] = best, bmax
        self.power.sample(dt, v)
        if self.bats:
            v.update(battery_state(self.bats))
