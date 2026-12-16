"""Panel detection, priority and cap, --panels, titles and graph scales."""
import unittest

from fakesys import (FakeTestCase, intel_media_box, make_app, reference_machine, video_engines,
                     PLEX_HW_ARGS)
from lmon import panels as pn
from lmon.panels import Panel


def ids(panels):
    return [p.id for p in panels]


class SelectionTest(FakeTestCase):
    def test_reference_machine_gets_the_reference_layout(self):
        app = make_app(self.root, reference_machine, hostname='miniserver')
        expected = ['cpu', 'ram', 'swap', 'load', 'netrx', 'nettx', 'diskr', 'diskw']
        self.assertEqual(ids(app.panels), expected)
        self.assertEqual(ids(app.visible_panels(54)), expected)
        self.assertEqual(ids(app.visible_panels(38)), expected)

    def test_intel_media_box_wide_and_narrow(self):
        app = make_app(self.root, intel_media_box, ncpu=12, transcodes=[PLEX_HW_ARGS])
        self.assertEqual(ids(app.visible_panels(54)),
                         ['cpu', 'gpu', 'ram', 'cputemp', 'tx', 'swap', 'load', 'netrx', 'nettx',
                          'diskr', 'diskw', 'fan'])
        # 8 on narrow screens: priority first, ties in table order, then table order.
        self.assertEqual(ids(app.visible_panels(38)),
                         ['cpu', 'gpu', 'ram', 'cputemp', 'tx', 'swap', 'netrx', 'nettx'])

    def test_as_root_power_and_video_panels_appear(self):
        app = make_app(self.root, intel_media_box, ncpu=12, transcodes=[PLEX_HW_ARGS],
                       rapl_readable=True, video_find=video_engines())
        self.assertEqual(ids(app.panels),
                         ['cpu', 'gpu', 'vid', 'ram', 'cputemp', 'cpuw', 'gpuw', 'pwr', 'tx',
                          'swap', 'load', 'netrx', 'nettx', 'diskr', 'diskw', 'fan'])
        # A tall wide screen has 16 slots: everything shows.
        self.assertEqual(ids(app.visible_panels(54, 50)), ids(app.panels))
        # A short one has 12: power beats disk throughput, load and fan.
        self.assertEqual(ids(app.visible_panels(54, 29)),
                         ['cpu', 'gpu', 'vid', 'ram', 'cputemp', 'cpuw', 'gpuw', 'pwr', 'tx',
                          'swap', 'netrx', 'nettx'])
        # Narrow screens keep 8, however tall.
        self.assertEqual(ids(app.visible_panels(38, 80)),
                         ['cpu', 'gpu', 'vid', 'ram', 'cputemp', 'cpuw', 'netrx', 'nettx'])

    def test_as_root_values(self):
        app = make_app(self.root, intel_media_box, ncpu=12, rapl_readable=True,
                       video_find=video_engines())
        vals = {p.id: pn.title_value(p, app.vals, app.ncpu)[0] for p in app.panels}
        self.assertEqual((vals['cpuw'], vals['gpuw'], vals['pwr'], vals['vid']),
                         ('3.2W', '1.1W', '10.3W', '40%'))
        listed = {p.id: p.source for p in app.panels}
        self.assertEqual(listed['cpuw'], 'RAPL core')
        self.assertEqual(listed['gpuw'], 'RAPL uncore')
        self.assertEqual(listed['pwr'], 'RAPL package+dram')
        self.assertEqual(listed['vid'], 'i915 vcs0 vecs0')

    def test_vid_is_a_gpu_panel_for_panels_flag(self):
        app = make_app(self.root, intel_media_box, ncpu=12, video_find=video_engines())
        self.assertEqual(ids(pn.resolve(app.panels, 'vid0,gpu')[0]), ['vid', 'gpu'])

    def test_cap_switches_at_44_columns(self):
        app = make_app(self.root, intel_media_box, ncpu=12, transcodes=[PLEX_HW_ARGS])
        self.assertEqual(len(app.visible_panels(43)), 8)
        self.assertEqual(len(app.visible_panels(44)), 12)

    def test_cap_by_size(self):
        self.assertEqual([pn.cap_for(w, h) for w, h in ((38, 80), (54, 29), (54, 30), (160, 50))],
                         [8, 12, 16, 16])

    def test_missing_sources_are_absent_not_zero(self):
        app = make_app(self.root, intel_media_box, ncpu=12)
        for absent in ('cpuw', 'bat', 'nvme', 'vram', 'gputemp', 'gpuw'):
            self.assertNotIn(absent, ids(app.panels))

    def test_sensor_lost_while_running_shows_dash(self):
        app = make_app(self.root, intel_media_box, ncpu=12)
        self.root.remove('/sys/class/hwmon/hwmon4')
        app.tick(now=app.clock.advance(1.0))
        temp = [p for p in app.panels if p.id == 'cputemp'][0]
        self.assertIsNone(temp.val)
        self.assertEqual(pn.title_value(temp, app.vals, app.ncpu)[0], '–')
        self.assertEqual(temp.hist[-1], 0.0)


class ResolveTest(FakeTestCase):
    def setUp(self):
        super().setUp()
        self.app = make_app(self.root, intel_media_box, ncpu=12)

    def test_order_groups_and_warnings(self):
        got, warnings = pn.resolve(self.app.panels, 'gpu,cpu,net,nvme')
        self.assertEqual(ids(got), ['gpu', 'cpu', 'netrx', 'nettx'])
        self.assertEqual(warnings, ["panel 'nvme' not detected on this machine, skipped"])

    def test_gpu_index(self):
        self.assertEqual(ids(pn.resolve(self.app.panels, 'gpu0')[0]), ['gpu'])
        self.assertEqual(ids(pn.resolve(self.app.panels, 'gpu1')[0]), [])

    def test_unknown_id(self):
        with self.assertRaises(pn.UnknownPanel):
            pn.resolve(self.app.panels, 'cpu,bogus')


class TitleTest(unittest.TestCase):
    def panel(self, kind, val):
        p = Panel('x', 'X', kind, 'x', 1, 1)
        p.push(val)
        return p

    def test_percent_levels(self):
        self.assertEqual(pn.title_value(self.panel('pct', 59.4), {}, 2), ('59%', 'g'))
        self.assertEqual(pn.title_value(self.panel('pct', 60), {}, 2), ('60%', 'y'))
        self.assertEqual(pn.title_value(self.panel('pct', 85.5), {}, 2), ('86%', 'r'))

    def test_load_is_relative_to_cpu_count(self):
        self.assertEqual(pn.title_value(self.panel('load', 1.5), {}, 2), ('1.50', 'y'))
        self.assertEqual(pn.title_value(self.panel('load', 1.5), {}, 12), ('1.50', 'g'))

    def test_temperature_thresholds(self):
        self.assertEqual(pn.title_value(self.panel('temp', 54.2), {}, 2), ('54°', 'g'))
        self.assertEqual(pn.title_value(self.panel('temp', 70), {}, 2), ('70°', 'y'))
        self.assertEqual(pn.title_value(self.panel('temp', 86), {}, 2), ('86°', 'r'))

    def test_battery_is_inverted(self):
        self.assertEqual(pn.title_value(self.panel('bat', 82), {'bat_sfx': '↓'}, 2),
                         ('82% ↓', 'g'))
        self.assertEqual(pn.title_value(self.panel('bat', 20), {}, 2), ('20%', 'y'))
        self.assertEqual(pn.title_value(self.panel('bat', 10), {}, 2), ('10%', 'r'))

    def test_other_kinds(self):
        self.assertEqual(pn.title_value(self.panel('rate', 367), {}, 2), ('367B', 'g'))
        self.assertEqual(pn.title_value(self.panel('power', 12.44), {}, 2), ('12.4W', 'g'))
        self.assertEqual(pn.title_value(self.panel('fan', 1183.4), {}, 2), ('1183', 'g'))
        self.assertEqual(pn.title_value(self.panel('pct', None), {}, 2), ('–', 'g'))


class ScaleTest(unittest.TestCase):
    def test_scales(self):
        def scale(kind, vis, lim=None, ncpu=2):
            p = Panel('x', 'X', kind, 'x', 1, 1)
            p.lim = lim
            return pn.scale(p, vis, ncpu)
        self.assertEqual(scale('pct', [5]), 100.0)
        self.assertEqual(scale('temp', [5]), 100.0)
        self.assertEqual(scale('load', [5], ncpu=12), 12.0)
        self.assertEqual(scale('rate', [10, 300]), 1024.0)      # 1 KiB/s floor
        self.assertEqual(scale('rate', [10, 5000]), 5000.0)
        self.assertEqual(scale('power', [10, 50], lim=200.0), 200.0)
        self.assertEqual(scale('power', [10, 50]), 50.0)        # no limit: visible max
        self.assertEqual(scale('power', [0.1, 0.3]), 5.0)       # ...but at least 5 W
        self.assertEqual(scale('power', []), 5.0)
        self.assertEqual(scale('fan', [1183], lim=6100), 6100)
        self.assertEqual(scale('tx', [1]), 4.0)

    def test_fan_limit_falls_back_to_highest_seen(self):
        p = Panel('fan', 'FAN', 'fan', 'fan', 5, 17)
        p.push(900)
        p.push(1200)
        pn.set_lim(p, {'fan_max': None})
        self.assertEqual(p.lim, 1200)
        pn.set_lim(p, {'fan_max': 6100})
        self.assertEqual(p.lim, 6100)


if __name__ == '__main__':
    unittest.main()
