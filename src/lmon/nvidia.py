"""NVIDIA access: NVML through ctypes (primary) and nvidia-smi (fallback)."""
import ctypes
import os
import subprocess
import threading
import time


class NvUtil(ctypes.Structure):
    _fields_ = [('gpu', ctypes.c_uint), ('memory', ctypes.c_uint)]


class NvMem(ctypes.Structure):
    _fields_ = [('total', ctypes.c_ulonglong), ('free', ctypes.c_ulonglong),
                ('used', ctypes.c_ulonglong)]


class NvProc(ctypes.Structure):
    _fields_ = [('pid', ctypes.c_uint), ('usedGpuMemory', ctypes.c_ulonglong),
                ('gpuInstanceId', ctypes.c_uint), ('computeInstanceId', ctypes.c_uint)]


def which(prog):
    for d in os.environ.get('PATH', '').split(os.pathsep):
        p = os.path.join(d, prog)
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return None


class NVML:
    """Direct NVML access through ctypes. Raises OSError if the library won't load."""

    def __init__(self):
        self.lib = ctypes.CDLL('libnvidia-ml.so.1')
        if self.lib.nvmlInit_v2() != 0:
            raise OSError('nvmlInit failed')

    def handle(self, pci):
        h = ctypes.c_void_p()
        for bid in (pci, '0000' + pci, pci.upper(), ('0000' + pci).upper()):
            try:
                if self.lib.nvmlDeviceGetHandleByPciBusId_v2(bid.encode(), ctypes.byref(h)) == 0:
                    return h
            except AttributeError:
                return None
        return None

    def name(self, h):
        buf = ctypes.create_string_buffer(96)
        if self.lib.nvmlDeviceGetName(h, buf, 96) == 0:
            return buf.value.decode('utf-8', 'replace')
        return None

    def sample(self, h):
        L, v = self.lib, {}
        u = NvUtil()
        v['busy'] = u.gpu if L.nvmlDeviceGetUtilizationRates(h, ctypes.byref(u)) == 0 else None
        m = NvMem()
        if L.nvmlDeviceGetMemoryInfo(h, ctypes.byref(m)) == 0:
            v['vram_used'], v['vram_total'] = m.used, m.total
        t = ctypes.c_uint()
        v['temp'] = t.value if L.nvmlDeviceGetTemperature(h, 0, ctypes.byref(t)) == 0 else None
        p = ctypes.c_uint()
        v['power'] = p.value / 1000.0 if L.nvmlDeviceGetPowerUsage(h, ctypes.byref(p)) == 0 else None
        lim = ctypes.c_uint()
        v['power_lim'] = (lim.value / 1000.0
                          if L.nvmlDeviceGetEnforcedPowerLimit(h, ctypes.byref(lim)) == 0 else None)
        return v

    def procs(self, h, out):
        """Add {pid: GPU memory bytes} for compute and graphics processes to out."""
        for kind in ('Compute', 'Graphics'):
            fn = (getattr(self.lib, 'nvmlDeviceGet%sRunningProcesses_v3' % kind, None) or
                  getattr(self.lib, 'nvmlDeviceGet%sRunningProcesses_v2' % kind, None))
            if fn is None:
                continue
            n = ctypes.c_uint(0)
            fn(h, ctypes.byref(n), None)
            if n.value == 0:
                continue
            cnt = ctypes.c_uint(n.value + 8)
            arr = (NvProc * cnt.value)()
            if fn(h, ctypes.byref(cnt), arr) == 0:
                for i in range(cnt.value):
                    mem = arr[i].usedGpuMemory
                    if mem < (1 << 62):  # NVML_VALUE_NOT_AVAILABLE is all ones
                        out[arr[i].pid] = out.get(arr[i].pid, 0) + mem


class SMI(threading.Thread):
    """nvidia-smi fallback, polled in the background at most every 5 s."""
    QUERY = ['--query-gpu=pci.bus_id,name,utilization.gpu,memory.used,memory.total,'
             'temperature.gpu,power.draw,power.limit', '--format=csv,noheader,nounits']
    APPS = ['--query-compute-apps=pid,used_memory', '--format=csv,noheader,nounits']

    def __init__(self, exe, interval_ms):
        super().__init__(daemon=True)
        self.exe, self.interval_ms = exe, interval_ms   # interval_ms: callable
        self.data, self.procs = {}, {}
        self.ready = threading.Event()

    @staticmethod
    def num(s):
        s = s.strip()
        try:
            return float(s)
        except ValueError:
            return None  # [N/A], [Not Supported]

    def call(self, args):
        try:
            r = subprocess.run([self.exe] + args, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, timeout=2)
            return r.stdout.decode('utf-8', 'replace') if r.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            return None

    @classmethod
    def parse_query(cls, out):
        data = {}
        for ln in out.splitlines():
            f = [x.strip() for x in ln.split(',')]
            if len(f) < 8:
                continue
            pci = f[0].lower()[-12:]   # 00000000:01:00.0 -> 0000:01:00.0
            mu, mt = cls.num(f[3]), cls.num(f[4])
            data[pci] = {
                'name': f[1], 'busy': cls.num(f[2]),
                'vram_used': mu * 1048576 if mu is not None else None,
                'vram_total': mt * 1048576 if mt is not None else None,
                'temp': cls.num(f[5]), 'power': cls.num(f[6]), 'power_lim': cls.num(f[7])}
        return data

    @classmethod
    def parse_apps(cls, out):
        procs = {}
        for ln in out.splitlines():
            f = ln.split(',')
            if len(f) >= 2 and f[0].strip().isdigit():
                m = cls.num(f[1])
                if m is not None:
                    pid = int(f[0])
                    procs[pid] = procs.get(pid, 0) + m * 1048576
        return procs

    def poll(self):
        out = self.call(self.QUERY)
        if out is not None:
            self.data = self.parse_query(out)
        apps = self.call(self.APPS)
        if apps is not None:
            self.procs = self.parse_apps(apps)

    def run(self):
        while True:
            self.poll()
            self.ready.set()
            time.sleep(max(5.0, self.interval_ms() / 1000.0))
