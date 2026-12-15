"""The TX transcode panel."""
import unittest

from fakesys import PLEX_COPY_ARGS, PLEX_HW_ARGS, PLEX_SW_ARGS, FakeTestCase, intel_media_box, make_app
from lmon import media


class ClassifyTest(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(media.tx_kind(' '.join(PLEX_HW_ARGS)), 'hw')
        self.assertEqual(media.tx_kind(' '.join(PLEX_SW_ARGS)), 'sw')
        self.assertEqual(media.tx_kind(' '.join(PLEX_COPY_ARGS)), 'cp')
        self.assertEqual(media.tx_kind('-hwaccel QSV -c:v h264_qsv'), 'hw')
        self.assertEqual(media.tx_kind('-i a -c:v copy b'), 'cp')

    def test_summary(self):
        self.assertEqual(media.tx_summary([]), '')
        self.assertEqual(media.tx_summary(['hw', 'hw']), 'hw')
        self.assertEqual(media.tx_summary(['hw', 'sw']), 'mix')
        self.assertEqual(media.tx_summary(['sw', 'cp']), 'sw')
        self.assertEqual(media.tx_summary(['hw', 'cp']), 'hw')
        self.assertEqual(media.tx_summary(['cp']), 'cp')


class DetectTest(FakeTestCase):
    def test_present_with_a_readable_media_server(self):
        self.root.proc(5343, 'Plex Media Serv', ['/usr/lib/plexmediaserver/Plex Media Server'])
        rows = [[5343, 'Plex Media Serv', '', 0.0, 0, None]]
        self.assertIn('Plex Media Serv', media.detect_tx(rows))

    def test_absent_without_media_server(self):
        self.root.proc(1, 'systemd', ['/sbin/init'])
        self.assertIsNone(media.detect_tx([[1, 'systemd', '', 0.0, 0, None]]))

    def test_absent_when_cmdline_is_unreadable(self):
        # hidepid or a kernel thread: comm visible, cmdline empty
        self.root.proc(77, 'jellyfin', [])
        self.assertIsNone(media.detect_tx([[77, 'jellyfin', '', 0.0, 0, None]]))


class PanelTest(FakeTestCase):
    def tx_title(self, transcodes):
        app = make_app(self.root, intel_media_box, ncpu=12, transcodes=transcodes)
        tx = [p for p in app.panels if p.id == 'tx'][0]
        from lmon.panels import title_value
        return title_value(tx, app.vals, app.ncpu)

    def test_titles_and_colours(self):
        self.assertEqual(self.tx_title([]), ('0', 'g'))

    def test_hw(self):
        self.assertEqual(self.tx_title([PLEX_HW_ARGS]), ('1 hw', 'g'))

    def test_mix_is_yellow(self):
        self.assertEqual(self.tx_title([PLEX_HW_ARGS, PLEX_SW_ARGS]), ('2 mix', 'y'))

    def test_copy(self):
        self.assertEqual(self.tx_title([PLEX_COPY_ARGS]), ('1 cp', 'g'))


if __name__ == '__main__':
    unittest.main()
