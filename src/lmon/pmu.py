"""Intel GPU engine use from the i915 PMU (the kernel's perf counters for the GPU).

The video engines are what Quick Sync uses: vcs (video codec: decode and encode)
and vecs (video enhancement: scaling, colour conversion). Their busy time shows
directly whether a transcode is running on the hardware encoder.

Opening these counters needs root, CAP_PERFMON, or kernel.perf_event_paranoid
at 0 or below. Without that, find() returns None and the VID panel is left out.
"""
import ctypes
import os
import platform
import struct

from . import fs

EVENTS = '/sys/bus/event_source/devices'
# perf_event_open syscall numbers; Intel GPUs only come with x86 CPUs.
SYSCALL = {'x86_64': 298, 'amd64': 298, 'i386': 336, 'i686': 336}
PERF_FLAG_FD_CLOEXEC = 8
ATTR_SIZE = 64   # PERF_ATTR_SIZE_VER0: type, size and config are all lmon sets


def pmu_dir(pci):
    """The i915 PMU for a GPU: 'i915' is the integrated one, discrete cards get
    'i915_<pci address>' (with ':' replaced by '_')."""
    named = 'i915_' + pci.replace(':', '_')
    if fs.exists('%s/%s/type' % (EVENTS, named)):
        return EVENTS + '/' + named
    if pci.endswith(':00:02.0') and fs.exists(EVENTS + '/i915/type'):
        return EVENTS + '/i915'
    return None


def parse_config(text):
    """'config=0x2000' -> 0x2000; None for events with other terms."""
    for term in (text or '').strip().split(','):
        k, _, val = term.partition('=')
        if k == 'config':
            try:
                return int(val, 0)
            except ValueError:
                return None
    return None


def video_events(d):
    """{engine: config} for the video engines (vcs0, vcs1, vecs0 ...)."""
    out = {}
    for name in sorted(fs.listdir(d + '/events')):
        if name.endswith('-busy') and name.startswith(('vcs', 'vecs')):
            cfg = parse_config(fs.rd('%s/events/%s' % (d, name)))
            if cfg is not None:
                out[name[:-5]] = cfg
    return out


class PerfCounter:
    """One system-wide perf counter, read as a running total of nanoseconds."""
    _libc = None

    def __init__(self, pmu_type, config, cpu):
        nr = SYSCALL.get(platform.machine().lower())
        if nr is None:
            raise OSError('perf_event_open: unsupported CPU architecture')
        if PerfCounter._libc is None:
            PerfCounter._libc = ctypes.CDLL(None, use_errno=True)
        attr = ctypes.create_string_buffer(struct.pack('IIQ', pmu_type, ATTR_SIZE, config),
                                           ATTR_SIZE)
        fd = PerfCounter._libc.syscall(nr, attr, -1, cpu, -1, PERF_FLAG_FD_CLOEXEC)
        if fd < 0:
            e = ctypes.get_errno()
            raise OSError(e, os.strerror(e))
        self.fd = fd

    def read(self):
        return struct.unpack('Q', os.read(self.fd, 8))[0]   # each read gives the current total

    def close(self):
        os.close(self.fd)


class VideoEngines:
    """Busy % of the busiest video engine between two samples."""

    def __init__(self, counters, source):
        self.counters = counters   # {engine: counter with read() -> ns}
        self.source = source
        self.prev = {}

    def sample(self, dt):
        cur, busy = {}, None
        for eng, c in self.counters.items():
            try:
                cur[eng] = c.read()
            except OSError:
                continue
            b = 0.0
            if eng in self.prev and dt > 0:
                b = (cur[eng] - self.prev[eng]) / (dt * 1e9) * 100.0
            busy = max(busy or 0.0, min(max(b, 0.0), 100.0))
        self.prev = cur
        return busy


def find(pci, opener=PerfCounter):
    """VideoEngines for the Intel GPU at this PCI address, or None if the
    counters are missing or this user may not open them."""
    d = pmu_dir(pci)
    if not d:
        return None
    events = video_events(d)
    try:
        pmu_type = int(fs.rd(d + '/type').strip())
        cpu = int((fs.rd(d + '/cpumask') or '0').strip().split(',')[0].split('-')[0] or 0)
    except (ValueError, AttributeError):
        return None
    counters = {}
    try:
        for eng, cfg in events.items():
            counters[eng] = opener(pmu_type, cfg, cpu)
    except OSError:
        for c in counters.values():
            c.close()
        return None
    if not counters:
        return None
    return VideoEngines(counters, '%s %s' % (os.path.basename(d), ' '.join(sorted(counters))))
