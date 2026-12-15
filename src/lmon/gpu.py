"""GPU detection and per-vendor sampling (Intel, AMD, NVIDIA)."""
from . import fs, nvidia

INTEL, AMD, NVIDIA = '0x8086', '0x1002', '0x10de'
VIRTUAL = {'0x15ad', '0x1af4', '0x1b36'}   # VMware, virtio, QXL: no panel


class IntelGPU:
    """Busy % from the RC6 sleep counter; the clock in MHz when there is none."""
    vendor = 'intel'

    def __init__(self, card, pci):
        self.pci, self.name, self.prev = pci, None, None
        self.rc6 = None
        for p in (card + '/gt/gt0/rc6_residency_ms',
                  card + '/power/rc6_residency_ms',
                  card + '/device/tile0/gt0/gtidle/idle_residency_ms'):
            if fs.rnum(p) is not None:
                self.rc6 = p
                break
        self.act = self.maxf = None
        for a, m in ((card + '/gt_act_freq_mhz', card + '/gt_max_freq_mhz'),
                     (card + '/device/tile0/gt0/freq0/act_freq',
                      card + '/device/tile0/gt0/freq0/max_freq')):
            if fs.rnum(a) is not None and fs.rnum(m):
                self.act, self.maxf = a, m
                break
        self.source = self.rc6 or self.act

    def ok(self):
        return bool(self.rc6 or self.act)

    def sample(self, dt):
        v = {}
        if self.rc6:
            r = fs.rnum(self.rc6)
            if r is None:
                v['busy'] = None
            else:
                b = 0.0
                if self.prev is not None and dt > 0:
                    b = 100.0 * (1 - (r - self.prev) / (dt * 1000.0))
                self.prev = r
                v['busy'] = min(max(b, 0.0), 100.0)
        elif self.act:
            v['mhz'] = fs.rnum(self.act)
            v['mhz_max'] = fs.rnum(self.maxf)
        return v


class AMDGPU:
    """amdgpu sysfs: busy %, VRAM, temperature and power."""
    vendor = 'amd'

    def __init__(self, card, pci):
        d = card + '/device'
        self.pci, self.name = pci, None
        self.busy = d + '/gpu_busy_percent'
        if fs.rnum(self.busy) is None:
            self.busy = None
        self.vu, self.vt = d + '/mem_info_vram_used', d + '/mem_info_vram_total'
        total = fs.rnum(self.vt)
        if total is None or fs.rnum(self.vu) is None:
            self.vu = self.vt = None
        self.apu = total is not None and total < (2 << 30)
        self.temp = self.power = self.cap = None
        for h in sorted(fs.listdir(d + '/hwmon')):
            hp = '%s/hwmon/%s' % (d, h)
            for f in ('temp2_input', 'temp1_input'):     # junction, else edge
                if fs.rnum(hp + '/' + f) is not None:
                    self.temp = hp + '/' + f
                    break
            for f in ('power1_average', 'power1_input'):
                if fs.rnum(hp + '/' + f) is not None:
                    self.power = hp + '/' + f
                    break
            if fs.rnum(hp + '/power1_cap'):
                self.cap = hp + '/power1_cap'
            break
        self.source = d

    def ok(self):
        return bool(self.busy or self.vu or self.temp or self.power)

    def sample(self, dt):
        v = {}
        if self.busy:
            v['busy'] = fs.rnum(self.busy)
        if self.vu:
            v['vram_used'], v['vram_total'] = fs.rnum(self.vu), fs.rnum(self.vt)
        if self.temp:
            t = fs.rnum(self.temp)
            v['temp'] = None if t is None else t / 1000.0
        if self.power:
            p = fs.rnum(self.power)
            v['power'] = None if p is None else p / 1e6
            c = fs.rnum(self.cap) if self.cap else None
            v['power_lim'] = c / 1e6 if c else None
        return v


class NvidiaGPU:
    vendor = 'nvidia'

    def __init__(self, pci, nvml=None, smi=None):
        self.pci, self.nvml, self.smi = pci, nvml, smi
        self.h = nvml.handle(pci) if nvml else None
        self.name = nvml.name(self.h) if self.h else None
        self.source = 'NVML' if self.h else 'nvidia-smi'

    def ok(self):
        return bool(self.h) or self.smi is not None

    def sample(self, dt):
        if self.h:
            try:
                return self.nvml.sample(self.h)
            except Exception:
                return {}
        if self.smi and not isinstance(self.smi, str):
            d = self.smi.data.get(self.pci)
            if d:
                if not self.name:
                    self.name = d.get('name')
                return dict(d)
        return {}


def find_cards():
    """{pci address: (vendor id, card path or None, driver name)}."""
    found = {}
    for n in sorted(fs.listdir('/sys/class/drm')):
        if not n.startswith('card') or '-' in n or not n[4:].isdigit():
            continue
        card = '/sys/class/drm/' + n
        dev = card + '/device'
        vendor = (fs.rd(dev + '/vendor') or '').strip().lower()
        if not vendor or vendor in VIRTUAL:
            continue
        pci = fs.realname(dev).lower()
        drv = fs.realname(dev + '/driver') if fs.exists(dev + '/driver') else ''
        found.setdefault(pci, (vendor, card, drv))
    # The proprietary driver has no drm card without nvidia-drm (headless servers).
    for pci in fs.listdir('/proc/driver/nvidia/gpus'):
        found.setdefault(pci.lower(), (NVIDIA, None, 'nvidia'))
    return found


def detect_gpus(nvml_factory=None, find_smi=None):
    """Return (gpus in PCI order, NVML object or None, nvidia-smi path or None)."""
    nvml_factory = nvml_factory or nvidia.NVML
    find_smi = find_smi or (lambda: nvidia.which('nvidia-smi'))
    found = find_cards()
    nvml = smi = None
    if any(v[0] == NVIDIA and v[2] == 'nvidia' for v in found.values()):
        try:
            nvml = nvml_factory()
        except Exception:
            nvml = None
        if nvml is None:
            smi = find_smi()
    gpus = []
    for pci in sorted(found):
        vendor, card, drv = found[pci]
        g = None
        if vendor == INTEL and card:
            g = IntelGPU(card, pci)
        elif vendor == AMD and card and drv == 'amdgpu':
            g = AMDGPU(card, pci)
        elif vendor == NVIDIA and drv == 'nvidia' and (nvml or smi):
            g = NvidiaGPU(pci, nvml, smi)
        if g is not None and g.ok():
            gpus.append(g)
    return gpus, nvml, smi
