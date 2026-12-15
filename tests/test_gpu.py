"""GPU detection and sampling for Intel, AMD and NVIDIA."""
import unittest

from fakesys import GIB, FakeTestCase
from lmon import gpu, nvidia


def card(root, n, vendor, driver, pci):
    dev = '/sys/devices/pci0000:00/' + pci
    root.write(dev + '/vendor', vendor + '\n')
    root.link('/sys/class/drm/card%d/device' % n, dev)
    if driver:
        root.link(dev + '/driver', '/sys/bus/pci/drivers/' + driver)
    root.mkdir('/sys/class/drm/card%d-DP-1' % n)   # a connector, must be ignored
    return '/sys/class/drm/card%d' % n


class FakeNVML:
    """Stands in for the NVML ctypes wrapper."""

    def __init__(self, values=None):
        self.values = values or {'busy': 40, 'vram_used': 2 * GIB, 'vram_total': 8 * GIB,
                                 'temp': 61, 'power': 120.0, 'power_lim': 200.0}

    def handle(self, pci):
        return 'h-' + pci

    def name(self, h):
        return 'NVIDIA GeForce RTX 4070'

    def sample(self, h):
        return dict(self.values)

    def procs(self, h, out):
        out[4242] = 512 << 20


def no_nvml():
    raise OSError('no libnvidia-ml')


class DetectTest(FakeTestCase):
    def test_no_drm_means_no_gpus(self):
        self.assertEqual(gpu.detect_gpus(), ([], None, None))

    def test_virtual_adapters_and_connectors_are_skipped(self):
        card(self.root, 0, '0x15ad', 'vmwgfx', '0000:00:0f.0')
        self.assertEqual(gpu.detect_gpus()[0], [])

    def test_nouveau_and_missing_nvidia_tools_give_no_panel(self):
        card(self.root, 0, '0x10de', 'nouveau', '0000:01:00.0')
        self.assertEqual(gpu.detect_gpus(no_nvml, lambda: None)[0], [])
        self.root.remove('/sys/class/drm/card0')
        card(self.root, 0, '0x10de', 'nvidia', '0000:01:00.0')
        self.assertEqual(gpu.detect_gpus(no_nvml, lambda: None)[0], [])

    def test_headless_nvidia_found_through_proc(self):
        self.root.mkdir('/proc/driver/nvidia/gpus/0000:01:00.0')
        gpus, nvml, smi = gpu.detect_gpus(FakeNVML, lambda: None)
        self.assertEqual([(g.vendor, g.pci) for g in gpus], [('nvidia', '0000:01:00.0')])
        self.assertEqual(gpus[0].name, 'NVIDIA GeForce RTX 4070')
        self.assertEqual(gpus[0].sample(1.0)['busy'], 40)

    def test_nvidia_smi_is_the_fallback(self):
        self.root.mkdir('/proc/driver/nvidia/gpus/0000:01:00.0')
        gpus, nvml, smi = gpu.detect_gpus(no_nvml, lambda: '/usr/bin/nvidia-smi')
        self.assertIsNone(nvml)
        self.assertEqual(smi, '/usr/bin/nvidia-smi')
        self.assertEqual(gpus[0].source, 'nvidia-smi')

    def test_gpus_are_ordered_by_pci_address(self):
        card(self.root, 0, '0x1002', 'amdgpu', '0000:03:00.0')
        self.root.write('/sys/devices/pci0000:00/0000:03:00.0/gpu_busy_percent', '5')
        card(self.root, 1, '0x8086', 'i915', '0000:00:02.0')
        self.root.write('/sys/class/drm/card1/gt/gt0/rc6_residency_ms', '100')
        gpus = gpu.detect_gpus()[0]
        self.assertEqual([g.vendor for g in gpus], ['intel', 'amd'])


class IntelTest(FakeTestCase):
    def test_busy_from_rc6_sleep_counter(self):
        c = card(self.root, 0, '0x8086', 'i915', '0000:00:02.0')
        self.root.write(c + '/gt/gt0/rc6_residency_ms', '10000')
        g = gpu.IntelGPU(c, '0000:00:02.0')
        self.assertEqual(g.sample(0.0)['busy'], 0.0)        # first sample
        self.root.write(c + '/gt/gt0/rc6_residency_ms', '10600')
        self.assertAlmostEqual(g.sample(1.0)['busy'], 40.0)  # slept 600 of 1000 ms
        self.root.write(c + '/gt/gt0/rc6_residency_ms', '12000')
        self.assertEqual(g.sample(1.0)['busy'], 0.0)        # clamped, never negative

    def test_older_kernels_and_xe_paths(self):
        c = card(self.root, 0, '0x8086', 'i915', '0000:00:02.0')
        self.root.write(c + '/power/rc6_residency_ms', '5')
        self.assertEqual(gpu.IntelGPU(c, 'x').rc6, c + '/power/rc6_residency_ms')
        self.root.remove(c + '/power')
        self.root.write(c + '/device/tile0/gt0/gtidle/idle_residency_ms', '5')
        self.assertEqual(gpu.IntelGPU(c, 'x').rc6, c + '/device/tile0/gt0/gtidle/idle_residency_ms')

    def test_clock_fallback_without_rc6(self):
        c = card(self.root, 0, '0x8086', 'i915', '0000:00:02.0')
        self.root.write(c + '/gt_act_freq_mhz', '350')
        self.root.write(c + '/gt_max_freq_mhz', '1200')
        v = gpu.IntelGPU(c, 'x').sample(1.0)
        self.assertEqual((v['mhz'], v['mhz_max']), (350, 1200))


class AMDTest(FakeTestCase):
    def amd(self, vram_total):
        c = card(self.root, 0, '0x1002', 'amdgpu', '0000:03:00.0')
        d = '/sys/devices/pci0000:00/0000:03:00.0'
        self.root.write(d + '/gpu_busy_percent', '37')
        self.root.write(d + '/mem_info_vram_used', str(GIB))
        self.root.write(d + '/mem_info_vram_total', str(vram_total))
        self.root.write(d + '/hwmon/hwmon5/temp1_input', '50000')
        self.root.write(d + '/hwmon/hwmon5/temp2_input', '64000')
        self.root.write(d + '/hwmon/hwmon5/power1_input', '150000000')
        self.root.write(d + '/hwmon/hwmon5/power1_cap', '220000000')
        return gpu.AMDGPU(c, '0000:03:00.0')

    def test_discrete_card(self):
        g = self.amd(16 * GIB)
        self.assertFalse(g.apu)
        v = g.sample(1.0)
        self.assertEqual(v['busy'], 37)
        self.assertEqual(v['temp'], 64.0)          # junction preferred over edge
        self.assertEqual((v['power'], v['power_lim']), (150.0, 220.0))

    def test_apu_has_small_carve_out(self):
        self.assertTrue(self.amd(512 << 20).apu)


class SMIParseTest(unittest.TestCase):
    def test_query_and_na_values(self):
        out = '00000000:01:00.0, NVIDIA GeForce RTX 4070, 45, 1024, 12282, 60, [N/A], 200.00\n'
        d = nvidia.SMI.parse_query(out)['0000:01:00.0']
        self.assertEqual(d['busy'], 45.0)
        self.assertEqual(d['vram_used'], 1024 * 1048576)
        self.assertIsNone(d['power'])

    def test_apps(self):
        self.assertEqual(nvidia.SMI.parse_apps('123, 300\n123, 100\nbad line\n'),
                         {123: 400 * 1048576})


if __name__ == '__main__':
    unittest.main()
