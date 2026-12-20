"""App.tick: one failing source must not end the live view."""
from unittest import mock

from fakesys import (CLK_TCK, PLEX_HW_ARGS, FakeTestCase, intel_media_box, make_app,
                     reference_machine)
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


class LateMediaServerTest(FakeTestCase):
    PLEX = '/usr/lib/plexmediaserver/Plex Media Server'

    def tick(self, app):
        app.tick(now=app.clock.advance(1.0))

    def test_server_started_later_adds_the_tx_panel(self):
        app = make_app(self.root, reference_machine, hostname='miniserver')
        self.assertNotIn('tx', [p.id for p in app.panels])
        self.tick(app)
        self.assertNotIn('tx', [p.id for p in app.panels])
        self.root.proc(5343, 'Plex Media Serv', [self.PLEX])
        self.root.proc(9000, 'Plex Transcoder', ['Plex Transcoder'] + PLEX_HW_ARGS)
        self.tick(app)
        ids = [p.id for p in app.panels]
        self.assertEqual(ids, ['cpu', 'ram', 'tx', 'swap', 'load', 'netrx', 'nettx',
                               'diskr', 'diskw'])                    # in table order
        tx = app.panels[2]
        self.assertIn('Plex Media Serv (pid 5343)', tx.source)
        self.assertEqual((tx.val, app.vals['tx_sfx']), (1, 'hw'))   # sampled the same tick
        self.assertIn('TX 1 hw', render(app, 54, 30).text())
        self.tick(app)
        self.assertEqual([p.id for p in app.panels].count('tx'), 1)

    def test_a_one_off_ffmpeg_does_not(self):
        app = make_app(self.root, reference_machine)
        self.root.proc(700, 'ffmpeg', ['ffmpeg', '-i', 'a.mkv', 'b.mp4'])
        self.tick(app)
        self.assertNotIn('tx', [p.id for p in app.panels])

    def test_panels_list_shows_it_when_it_appears(self):
        app = make_app(self.root, reference_machine)
        warnings = app.set_fixed('cpu,tx')
        self.assertEqual(warnings, ["panel 'tx' not detected yet; it appears when a "
                                    "media server starts"])
        self.assertEqual([p.id for p in app.visible_panels(54, 30)], ['cpu'])
        self.root.proc(5343, 'jellyfin', ['/usr/lib/jellyfin/bin/jellyfin'])
        self.tick(app)
        self.assertEqual([p.id for p in app.visible_panels(54, 30)], ['cpu', 'tx'])

    def test_present_at_start_up_is_not_added_twice(self):
        app = make_app(self.root, intel_media_box, ncpu=12)
        self.tick(app)
        self.assertEqual([p.id for p in app.panels].count('tx'), 1)


def no_swap_machine(root, second=False):
    reference_machine(root, second)
    root.meminfo(1000, avail_kb=800)


class NoSwapTest(FakeTestCase):
    def no_swap(self):
        self.root.meminfo(1000, avail_kb=800)

    def tick(self, app):
        app.tick(now=app.clock.advance(1.0))

    def test_no_swap_leaves_the_panel_out(self):
        app = make_app(self.root, no_swap_machine)
        self.assertNotIn('swap', [p.id for p in app.panels])
        self.assertNotIn('SWAP', render(app, 54, 30).text())

    def test_swapon_while_running_adds_it(self):
        app = make_app(self.root, no_swap_machine)
        self.assertEqual(app.set_fixed('cpu,swap'),
                         ["panel 'swap' not shown: this machine has no swap; it appears "
                          "when swap is turned on"])
        self.tick(app)
        self.root.meminfo(1000, avail_kb=800, swap_total_kb=400, swap_free_kb=300)
        self.tick(app)
        self.assertEqual([p.id for p in app.panels].count('swap'), 1)
        self.assertEqual([p.id for p in app.visible_panels(54, 30)], ['cpu', 'swap'])
        self.assertAlmostEqual(app.vals['swap'], 25.0)
        self.tick(app)
        self.assertEqual([p.id for p in app.panels].count('swap'), 1)

    def test_swapoff_while_running_shows_a_dash(self):
        app = make_app(self.root, reference_machine)
        self.no_swap()
        self.tick(app)
        swap = [p for p in app.panels if p.id == 'swap'][0]
        self.assertIsNone(swap.val)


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
