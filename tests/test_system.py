"""Core panels: CPU, RAM, SWAP, LOAD, NET and DISK."""
import unittest

from fakesys import FakeTestCase
from lmon import system
from lmon.system import Core, Rates


class ParseTest(unittest.TestCase):
    def test_cpu_percent_uses_idle_plus_iowait(self):
        a = system.parse_cpu('cpu  100 0 100 700 100 0 0 0 0 0\n')
        b = system.parse_cpu('cpu  150 0 150 750 150 0 0 0 0 0\n')
        self.assertEqual(a, (800, 1000))
        self.assertAlmostEqual(system.cpu_percent(a, b), 50.0)

    def test_cpu_first_sample_and_no_progress_is_zero(self):
        self.assertEqual(system.cpu_percent(None, (1, 2)), 0.0)
        self.assertEqual(system.cpu_percent((1, 2), (1, 2)), 0.0)

    def test_ram_prefers_memavailable_then_memfree(self):
        mem = system.parse_meminfo('MemTotal: 1000 kB\nMemFree: 100 kB\nMemAvailable: 750 kB\n')
        self.assertAlmostEqual(system.ram_percent(mem), 25.0)
        mem = system.parse_meminfo('MemTotal: 1000 kB\nMemFree: 100 kB\n')
        self.assertAlmostEqual(system.ram_percent(mem), 90.0)

    def test_swap_is_none_without_swap(self):
        self.assertIsNone(system.swap_percent({}))
        self.assertIsNone(system.swap_percent({'SwapTotal': 0, 'SwapFree': 0}))
        self.assertEqual(system.swap_percent({'SwapTotal': 400, 'SwapFree': 400}), 0.0)
        self.assertAlmostEqual(system.swap_percent({'SwapTotal': 400, 'SwapFree': 300}), 25.0)

    def test_net_counts_physical_interfaces_only(self):
        rows = [('lo', 1, 1), ('eno2', 10, 20), ('docker0', 100, 100), ('tailscale0', 5, 5)]
        self.assertEqual(system.net_totals(rows, lambda n: n == 'eno2'), (10, 20))

    def test_net_falls_back_to_all_but_lo_in_containers(self):
        rows = [('lo', 1, 1), ('eth0', 10, 20), ('eth1', 1, 2)]
        self.assertEqual(system.net_totals(rows, lambda n: False), (11, 22))

    def test_whole_disks_exclude_virtual_and_stacked_devices(self):
        names = ['sda', 'nvme0n1', 'mmcblk0', 'loop3', 'zram0', 'dm-1', 'md0', 'sr0', 'zd16',
                 'nbd0', 'fd0', 'ram1']
        self.assertEqual(system.whole_disks(names), {'sda', 'nvme0n1', 'mmcblk0'})

    def test_disk_totals_use_fields_5_and_9_in_sectors(self):
        text = '   8 0 sda 1 0 10 0 2 0 20 0 0 0 0\n   8 1 sda1 1 0 10 0 2 0 20 0 0 0 0\n'
        self.assertEqual(system.disk_totals(text, {'sda'}), (10 * 512, 20 * 512))

    def test_rates_start_at_zero_and_never_go_negative(self):
        rate = Rates()
        self.assertEqual(rate('x', 100, 1.0), 0.0)
        self.assertEqual(rate('x', 600, 2.0), 250.0)
        self.assertEqual(rate('x', 10, 1.0), 0.0)   # interface vanished, counter dropped


class CoreSampleTest(FakeTestCase):
    def setUp(self):
        super().setUp()
        r = self.root
        r.cpu(user=100, idle=900)
        r.meminfo(1000, avail_kb=800, swap_total_kb=100, swap_free_kb=75)
        r.write('/proc/loadavg', '1.50 1.00 0.50 1/100 1\n')
        r.mkdir('/sys/class/net/eth0/device')
        r.netdev({'lo': (0, 0), 'eth0': (1000, 2000), 'veth9': (50, 50)})
        r.mkdir('/sys/block/sda')
        r.mkdir('/sys/block/loop0')
        r.diskstats({'sda': (10, 20), 'loop0': (99, 99)})

    def test_two_samples(self):
        core = Core()
        v = {}
        core.sample(0.0, v)
        self.assertEqual((v['cpu'], v['netrx'], v['diskr']), (0.0, 0.0, 0.0))
        self.assertAlmostEqual(v['ram'], 20.0)
        self.assertAlmostEqual(v['swap'], 25.0)
        self.assertEqual(v['load'], 1.5)
        self.assertEqual(core.memtotal, 1000 * 1024)

        self.root.cpu(user=150, idle=950)
        self.root.netdev({'lo': (500, 500), 'eth0': (3000, 2500), 'veth9': (9999, 9999)})
        self.root.diskstats({'sda': (14, 20), 'loop0': (500, 500)})
        v = {}
        core.sample(2.0, v)
        self.assertAlmostEqual(v['cpu'], 50.0)
        self.assertEqual((v['netrx'], v['nettx']), (1000.0, 250.0))
        self.assertEqual((v['diskr'], v['diskw']), (4 * 512 / 2.0, 0.0))

    def test_missing_files_give_none_not_crash(self):
        self.root.remove('/proc/stat')
        self.root.remove('/proc/loadavg')
        self.root.remove('/proc/meminfo')
        v = {}
        Core().sample(1.0, v)
        self.assertIsNone(v['cpu'])
        self.assertIsNone(v['load'])
        self.assertIsNone(v['ram'])


if __name__ == '__main__':
    unittest.main()
