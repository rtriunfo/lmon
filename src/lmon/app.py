"""App: probes every source at start-up, then samples them all on each tick."""
import os
import socket
import time

from . import media, panels as pn, pmu
from .gpu import detect_gpus
from .nvidia import SMI
from .procs import CPU, MEM, GPU, DRMClients, Procs
from .sensors import Sensors
from .system import Core

SORTS = ('cpu', 'mem', 'gpu', 'pid')


def guard(fn, *args):
    """Run one source's sampling. An unexpected error, such as a kernel file in a
    format lmon doesn't know, must not end the live view: the values that source
    didn't set stay missing, so its panels show – until it answers again."""
    try:
        return fn(*args)
    except Exception:
        return None


class App:
    def __init__(self, interval=1000, hostname=None, ncpu=None, uid=None,
                 clock=time.monotonic, gpu_detect=detect_gpus, start_threads=True,
                 video_find=pmu.find):
        self.interval = interval
        self.host = hostname or socket.gethostname()
        self.ncpu = ncpu or os.cpu_count() or 1
        self.clock = clock
        self.last = None
        self.vals = {}
        self.core = Core()
        self.gpus, self.nvml, smi_exe = gpu_detect()
        self.has_nvidia = any(g.vendor == 'nvidia' for g in self.gpus)
        self.smi = None
        if smi_exe and self.has_nvidia:
            self.smi = SMI(smi_exe, lambda: self.interval)
            for g in self.gpus:
                if g.vendor == 'nvidia':
                    g.smi = self.smi
            if start_threads:
                self.smi.start()
        # Intel: video engine use (needs root or CAP_PERFMON), and the integrated
        # GPU's power from the RAPL uncore counter.
        self.igpu = None
        for i, g in enumerate(self.gpus):
            g.video = video_find(g.pci) if g.vendor == 'intel' else None
            if g.vendor == 'intel' and g.pci.endswith(':00:02.0'):
                self.igpu = i
        self.sensors = Sensors()
        self.procs = Procs()
        self.drm = DRMClients(uid) if self.gpus else None
        self.gpu_col = self.has_nvidia
        self.sort = 'cpu'
        self.scroll = 0
        self.show_procs = True  # p hides the process table
        self.filter = ''        # process filter: shown rows contain it, case ignored
        self.editing = False    # typing the filter after /
        self.saved_filter = ''  # restored by Esc while typing
        self.pending = b''      # bytes of a UTF-8 character still being typed
        self.fixed = None
        self.fixed_spec = None
        self.tx_src = None
        self.panels = []
        self.started = False
        self.tick()
        self.tx_src = media.detect_tx(self.procs.rows)
        if self.tx_src:
            media.sample_tx(self.vals, self.procs.rows)
        self.panels = pn.build_panels(self.vals, self.gpus, self.sensors, self.tx_src)
        for p in self.panels:
            p.push(self.vals.get(p.key))
        self.started = True

    @property
    def memtotal(self):
        return self.core.memtotal

    def tick(self, now=None):
        now = self.clock() if now is None else now
        dt = now - self.last if self.last is not None else 0.0
        self.last = now
        v = {}
        guard(self.core.sample, dt, v)
        self.sample_gpus(dt, v)
        guard(self.sensors.sample, dt, v)
        i = self.igpu
        if i is not None and 'uncore' in v and v.get('gpuw%d' % i) is None:
            v['gpuw%d' % i] = v['uncore']
            v['gpuw%d_src' % i] = self.sensors.power.src['uncore']
        rows = guard(self.procs.scan, now)
        if rows is None:
            rows = self.procs.rows   # keep the last table until the scan works again
        if not self.tx_src and self.started:
            # A media server started after lmon: add the TX panel. Only names are
            # compared until one matches, so this costs next to nothing per tick.
            self.tx_src = guard(media.detect_tx, rows, True)
            if self.tx_src:
                self.add_panel(pn.tx_panel(self.tx_src))
        if self.tx_src:
            guard(media.sample_tx, v, rows)
        if self.started and v.get('swap') is not None and not any(
                p.id == 'swap' for p in self.panels):
            self.add_panel(pn.swap_panel())   # swap turned on after lmon started
        guard(self.sample_gpu_procs, rows, dt)
        self.vals = v
        for p in self.panels:
            p.push(v.get(p.key))
            pn.set_lim(p, v)

    def sample_gpus(self, dt, v):
        for i, g in enumerate(self.gpus):
            try:
                gv = g.sample(dt)
            except Exception:
                gv = {}
            v['gpu%d' % i] = gv.get('busy') if 'mhz' not in gv else gv.get('mhz')
            v['gpu%d_max' % i] = gv.get('mhz_max')
            vu, vt = gv.get('vram_used'), gv.get('vram_total')
            if getattr(g, 'apu', False):
                v['vram%d' % i] = vu
            else:
                v['vram%d' % i] = 100.0 * vu / vt if vu is not None and vt else None
            v['vram%d_has' % i] = vt is not None
            v['gputemp%d' % i] = gv.get('temp')
            v['gpuw%d' % i] = gv.get('power')
            v['gpuw%d_max' % i] = gv.get('power_lim')
            if g.video is not None:
                v['vid%d' % i] = g.video.sample(dt)

    def sample_gpu_procs(self, rows, dt):
        gpu = {}
        if self.nvml:
            for g in self.gpus:
                if g.vendor == 'nvidia' and g.h:
                    try:
                        self.nvml.procs(g.h, gpu)
                    except Exception:
                        pass
        elif self.smi:
            gpu.update(self.smi.procs)
        if self.drm is not None and not self.has_nvidia:
            gpu.update(self.drm.sample([r[0] for r in rows], dt))
            if self.drm.seen:
                self.gpu_col = True
        if self.gpu_col:
            for r in rows:
                r[GPU] = gpu.get(r[0])

    # ---- panels
    def visible_panels(self, width, height=0):
        return self.fixed if self.fixed is not None else pn.select(self.panels, width, height)

    def set_fixed(self, spec):
        """Apply --panels. Returns warnings; raises panels.UnknownPanel."""
        self.fixed, warnings = pn.resolve(self.panels, spec)
        self.fixed_spec = spec
        return warnings

    def add_panel(self, p):
        """A panel whose source appeared while running, placed in table order. A
        --panels list that names it shows it too."""
        self.panels.append(p)
        self.panels.sort(key=lambda q: (q.order, q.gi))
        if self.fixed_spec is not None:
            self.fixed = pn.resolve(self.panels, self.fixed_spec)[0]

    # ---- process table
    def sort_options(self):
        return [s for s in SORTS if s != 'gpu' or self.gpu_col]

    def cycle_sort(self):
        opts = self.sort_options()
        self.sort = opts[(opts.index(self.sort) + 1) % len(opts)] if self.sort in opts else 'cpu'
        self.scroll = 0

    def filtered_rows(self):
        """Process rows whose name or arguments contain the filter, case ignored."""
        f = self.filter.lower()
        if not f:
            return list(self.procs.rows)
        return [r for r in self.procs.rows if f in (r[1] + ' ' + r[2]).lower()]

    def set_filter(self, text):
        self.filter = text
        self.scroll = 0

    def sorted_rows(self):
        rows = self.filtered_rows()
        s = self.sort
        if s == 'cpu':
            rows.sort(key=lambda r: (-r[CPU], -r[MEM], r[0]))
        elif s == 'mem':
            rows.sort(key=lambda r: (-r[MEM], -r[CPU], r[0]))
        elif s == 'gpu':
            rows.sort(key=lambda r: (-(r[GPU] if r[GPU] is not None else -1), -r[CPU], r[0]))
        else:
            rows.sort(key=lambda r: r[0])
        return rows

    def clamp_scroll(self, visible_rows):
        n = len(self.filtered_rows())
        self.scroll = max(0, min(self.scroll, max(0, n - visible_rows)))
