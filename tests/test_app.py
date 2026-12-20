"""App.tick: one failing source must not end the live view."""
from unittest import mock

from fakesys import CLK_TCK, FakeTestCase, intel_media_box, make_app, reference_machine
from lmon import procs
from lmon.procs import Procs
from lmon.render import render


def boom(*args):
    raise RuntimeError('kernel file in a format lmon does not know')


class SourceErrorTest(FakeTestCase):
    def tick(self, app):
        app.tick(now=app.clock.advance(1.0))

    def test_core_error_shows_dash_and_recovers(self):
        app = make_app(self.root, reference_machine, hostname='miniserver')
        good = app.core.sample
        app.core.sample = boom
        self.tick(app)
        self.assertIsNone(app.vals.get('cpu'))
        self.assertIn('CPU –', render(app, 54, 14).text())
        app.core.sample = good
        self.tick(app)
        self.assertIsNotNone(app.vals.get('cpu'))

    def test_sensor_error_keeps_the_panels(self):
        app = make_app(self.root, intel_media_box, hostname='mediabox', ncpu=12)
        ids = [p.id for p in app.panels]
        self.assertIn('cputemp', ids)
        app.sensors.sample = boom
        self.tick(app)
        self.assertEqual([p.id for p in app.panels], ids)
        self.assertIsNone(app.vals.get('cputemp'))
        self.assertIsNotNone(app.vals.get('cpu'))          # other sources still sampled
        render(app, 54, 30)

    def test_process_scan_error_keeps_the_last_table(self):
        app = make_app(self.root, reference_machine)
        before = list(app.procs.rows)
        self.assertTrue(before)
        app.procs.scan = boom
        app.sample_gpu_procs = boom
        self.tick(app)
        self.assertEqual(app.procs.rows, before)
        self.assertEqual(len(app.sorted_rows()), len(before))
        render(app, 54, 30)

    def test_first_tick_survives_too(self):
        with mock.patch('lmon.system.Core.sample', boom):
            app = make_app(self.root, reference_machine)
        self.assertIsNone(app.vals.get('cpu'))


class FailedScanTest(FakeTestCase):
    def test_failed_scan_does_not_skew_the_next_cpu_percent(self):
        self.root.proc(10, 'worker', ['worker'], ticks=100)
        p = Procs()
        p.scan(1.0)
        with mock.patch.object(procs, 'parse_stat', side_effect=TypeError):
            with self.assertRaises(TypeError):
                p.scan(2.0)
        self.root.proc(10, 'worker', ['worker'], ticks=100 + CLK_TCK)
        self.assertAlmostEqual(p.scan(3.0)[0][3], 50.0)   # one second of CPU over two
