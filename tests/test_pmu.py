"""Intel video engine use from the i915 PMU (VID panel)."""
import os
import unittest

from fakesys import FakeCounter, FakeTestCase
from lmon import pmu

EV = '/sys/bus/event_source/devices'


def i915(root, name='i915', events=None):
    d = EV + '/' + name
    root.write(d + '/type', '23\n')
    root.write(d + '/cpumask', '0\n')
    for ev, cfg in (events or {'rcs0-busy': 'config=0x0', 'vcs0-busy': 'config=0x2000',
                               'vecs0-busy': 'config=0x3000', 'bcs0-busy': 'config=0x1000',
                               'vcs0-busy.unit': 'ns', 'rc6-residency': 'config=0x100002'}).items():
        root.write('%s/events/%s' % (d, ev), cfg + '\n')
    return d


class FindTest(FakeTestCase):
    def test_integrated_gpu_uses_the_plain_i915_pmu(self):
        i915(self.root)
        self.assertEqual(pmu.pmu_dir('0000:00:02.0'), EV + '/i915')
        self.assertIsNone(pmu.pmu_dir('0000:03:00.0'))

    def test_discrete_gpu_has_its_own_pmu(self):
        i915(self.root, 'i915_0000_03_00.0')
        self.assertEqual(pmu.pmu_dir('0000:03:00.0'), EV + '/i915_0000_03_00.0')

    def test_only_video_engines_are_opened(self):
        d = i915(self.root, events={'vcs0-busy': 'config=0x2000', 'vcs1-busy': 'config=0x2010',
                                    'vecs0-busy': 'config=0x3000', 'rcs0-busy': 'config=0x0'})
        self.assertEqual(pmu.video_events(d), {'vcs0': 0x2000, 'vcs1': 0x2010, 'vecs0': 0x3000})
        opened = []

        def opener(t, cfg, cpu):
            opened.append((t, cfg, cpu))
            return FakeCounter(0)
        v = pmu.find('0000:00:02.0', opener)
        self.assertEqual(sorted(opened), [(23, 0x2000, 0), (23, 0x2010, 0), (23, 0x3000, 0)])
        self.assertEqual(v.source, 'i915 vcs0 vcs1 vecs0')

    def test_not_allowed_means_no_panel_and_nothing_left_open(self):
        i915(self.root)
        opened = []

        def opener(t, cfg, cpu):
            if opened:
                raise PermissionError(13, 'Permission denied')
            opened.append(FakeCounter(0))
            return opened[-1]
        self.assertIsNone(pmu.find('0000:00:02.0', opener))
        self.assertTrue(opened[0].closed)

    def test_no_pmu(self):
        self.assertIsNone(pmu.find('0000:00:02.0', lambda *a: FakeCounter(0)))

    def test_config_parsing(self):
        self.assertEqual(pmu.parse_config('config=0x2000\n'), 0x2000)
        self.assertEqual(pmu.parse_config('event=0x3c,umask=0x00'), None)
        self.assertEqual(pmu.parse_config(''), None)


class BusyTest(unittest.TestCase):
    def test_busiest_engine_over_the_interval(self):
        v = pmu.VideoEngines({'vcs0': FakeCounter(0, 250000000, 1250000000),
                              'vecs0': FakeCounter(0, 500000000, 500000000)}, 'x')
        self.assertEqual(v.sample(0.0), 0.0)
        self.assertAlmostEqual(v.sample(1.0), 50.0)    # vecs0 busiest
        self.assertAlmostEqual(v.sample(1.0), 100.0)   # vcs0 busy the whole second

    def test_clamped(self):
        v = pmu.VideoEngines({'vcs0': FakeCounter(0, 3000000000)}, 'x')
        v.sample(0.0)
        self.assertEqual(v.sample(1.0), 100.0)

    def test_read_failure(self):
        class Broken:
            def read(self):
                raise OSError(5, 'EIO')
        self.assertIsNone(pmu.VideoEngines({'vcs0': Broken()}, 'x').sample(1.0))


class RealCounterTest(unittest.TestCase):
    """Opens the real counters when allowed (run as root to exercise this)."""

    def test_open_and_read_on_this_machine(self):
        v = pmu.find('0000:00:02.0')
        if v is None:
            self.skipTest('no i915 PMU here, or not allowed to open it (needs root)')
        first = {e: c.read() for e, c in v.counters.items()}
        self.assertTrue(all(isinstance(x, int) and x >= 0 for x in first.values()))
        for c in v.counters.values():
            c.close()


if __name__ == '__main__':
    unittest.main()
