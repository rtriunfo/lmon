"""Layout, titles, bars and whole-frame snapshots.

Snapshot files live in tests/snapshots/. After an intended change to the screen,
regenerate them with:  UPDATE_SNAPSHOTS=1 python3 -m unittest discover -s tests
then review the diff before committing.
"""
import os
import unittest

from fakesys import (HERE, FakeTestCase, PLEX_HW_ARGS, PLEX_SW_ARGS, intel_media_box,
                     make_app, reference_machine, video_engines)
from lmon.render import Canvas, bar, grid, render, title, NO_ATTRS

SNAPSHOTS = os.path.join(HERE, 'snapshots')


class GridTest(unittest.TestCase):
    def test_widths_split_evenly_with_leftover_to_the_left(self):
        g = grid(54, 50, 8)
        self.assertEqual((g.per_row, g.widths), (4, [14, 14, 13, 13]))
        self.assertEqual(sum(grid(160, 50, 8).widths), 160)

    def test_four_per_row_from_44_columns(self):
        self.assertEqual(grid(44, 30, 8).per_row, 4)
        self.assertEqual(grid(43, 30, 8).per_row, 2)

    def test_heights(self):
        self.assertEqual(grid(54, 14, 8).heights, [3, 3])           # half of 13, min 3 each
        self.assertEqual(grid(54, 50, 12).heights, [8, 8, 8])
        self.assertEqual(grid(54, 50, 8).heights, [12, 12])
        self.assertEqual(grid(38, 34, 8).heights, [4, 4, 4, 4])
        self.assertEqual(grid(54, 20, 8).heights, [5, 4])           # leftover row goes on top

    def test_a_fourth_wide_row_takes_two_thirds_and_keeps_box_size(self):
        self.assertEqual(grid(54, 50, 16).heights, [8, 8, 8, 8])    # same as 12 panels
        self.assertEqual(grid(54, 50, 16).bottom, 33)               # 17 rows left for processes
        self.assertEqual(grid(54, 30, 16).heights, [5, 5, 5, 4])
        self.assertEqual(grid(38, 34, 8).heights, [4, 4, 4, 4])     # narrow: still half

    def test_without_processes_the_boxes_leave_one_hint_row(self):
        g = grid(54, 30, 8, procs=False)
        self.assertEqual((g.heights, g.bottom), ([14, 14], 29))
        self.assertEqual(grid(54, 30, 16, procs=False).heights, [7, 7, 7, 7])
        self.assertEqual(grid(38, 34, 8, procs=False).heights, [8, 8, 8, 8])
        self.assertEqual(grid(54, 7, 8, procs=False).bottom, 7)     # exact fit: no hint row
        self.assertIsNone(grid(54, 6, 8, procs=False))

    def test_short_last_row_is_left_aligned(self):
        rects = grid(54, 30, 11).rects(11)
        self.assertEqual([r[1] for r in rects[8:]], [0, 14, 28])

    def test_too_small(self):
        self.assertIsNone(grid(19, 50, 8))
        self.assertIsNone(grid(54, 6, 8))       # needs 1 + 3 x 2 rows
        self.assertIsNotNone(grid(54, 7, 8))


class WideCanvasTest(unittest.TestCase):
    def test_wide_characters_take_two_cells(self):
        cv = Canvas(8, 1)
        cv.put(0, 0, '|日本|')
        self.assertEqual(cv.ch[0][:6], ['|', '日', '', '本', '', '|'])
        self.assertEqual(cv.text(), '|日本|  ')

    def test_overwriting_half_a_wide_character_blanks_the_other_half(self):
        cv = Canvas(6, 1)
        cv.put(0, 0, '日本語')
        cv.put(0, 1, 'x')        # right half of 日
        cv.put(0, 2, 'y')        # left half of 本
        self.assertEqual(cv.text(), ' xy 語')

    def test_wide_character_at_the_right_edge(self):
        cv = Canvas(3, 1)
        cv.put(0, 1, '日本')
        self.assertEqual(cv.text(), ' 日')
        cv = Canvas(3, 1)
        cv.put(0, 2, '日')
        self.assertEqual(cv.text(), '   ')


class TitleTest(unittest.TestCase):
    def draw(self, w, label, value):
        cv = Canvas(w, 1)
        cv.put(0, 0, '╭' + '─' * (w - 2) + '╮')
        title(cv, 0, 0, w, label, value, 0, NO_ATTRS)
        return cv.text()

    def test_padded_when_it_fits_in_width_minus_5(self):
        self.assertEqual(self.draw(14, 'CPU', '2%'), '╭─ CPU 2% ───╮')
        self.assertEqual(self.draw(14, 'NET↓', '367B'), '╭─ NET↓ 367B ╮')
        self.assertEqual(self.draw(13, 'SWAP', '0%'), '╭─ SWAP 0% ─╮')

    def test_unpadded_then_cut(self):
        self.assertEqual(self.draw(13, 'LOAD', '0.01'), '╭LOAD 0.01──╮')
        self.assertEqual(self.draw(13, 'DISK W', '1023K'), '╭DISK W 102…╮')


class BarTest(unittest.TestCase):
    def test_eighths(self):
        self.assertEqual(bar(16, 100, 3), ['▄'])                 # round(0.16 x 24) = 4
        self.assertEqual(bar(54, 100, 3), ['█', '▅'])       # 13 eighths
        self.assertEqual(bar(100, 100, 3), ['█'] * 3)

    def test_any_value_above_zero_shows(self):
        self.assertEqual(bar(0.01, 100, 1), ['▁'])
        self.assertEqual(bar(0, 100, 1), [])

    def test_clamped_to_the_box(self):
        self.assertEqual(bar(500, 100, 2), ['█', '█'])
        self.assertEqual(bar(-5, 100, 2), [])


class SnapshotTest(FakeTestCase):
    def check(self, name, text):
        path = os.path.join(SNAPSHOTS, name)
        if os.environ.get('UPDATE_SNAPSHOTS'):
            os.makedirs(SNAPSHOTS, exist_ok=True)
            with open(path, 'w') as f:
                f.write(text + '\n')
            return
        with open(path) as f:
            expected = f.read().rstrip('\n')
        self.maxDiff = None
        self.assertEqual(text, expected, 'screen changed; see the module docstring to update')

    def test_reference_render_54x14(self):
        """The spec's reference machine, drawn by the spec's rules."""
        app = make_app(self.root, reference_machine, hostname='miniserver', ncpu=2)
        self.check('reference_54x14.txt', render(app, 54, 14).text())

    def test_intel_media_box_phone_54x50(self):
        app = make_app(self.root, intel_media_box, hostname='mediabox', ncpu=12,
                       transcodes=[PLEX_HW_ARGS, PLEX_SW_ARGS])
        self.check('intel_54x50.txt', render(app, 54, 50).text())

    def test_intel_media_box_narrow_38x34(self):
        app = make_app(self.root, intel_media_box, hostname='mediabox', ncpu=12,
                       transcodes=[PLEX_HW_ARGS])
        self.check('intel_38x34.txt', render(app, 38, 34).text())

    def test_intel_media_box_as_root_54x30(self):
        """With sudo: power panels and the video engine (hardware encoder) panel."""
        app = make_app(self.root, intel_media_box, hostname='mediabox', ncpu=12,
                       transcodes=[PLEX_HW_ARGS], rapl_readable=True,
                       video_find=video_engines())
        self.check('intel_root_54x30.txt', render(app, 54, 30).text())

    def test_intel_media_box_desktop_160x50(self):
        app = make_app(self.root, intel_media_box, hostname='mediabox', ncpu=12)
        text = render(app, 160, 50).text()
        self.assertTrue(all(len(line) == 160 for line in text.split('\n')))
        self.check('intel_160x50.txt', text)

    def test_processes_hidden_54x30(self):
        app = make_app(self.root, intel_media_box, hostname='mediabox', ncpu=12,
                       transcodes=[PLEX_HW_ARGS])
        app.show_procs = False
        self.check('intel_hidden_54x30.txt', render(app, 54, 30).text())

    def test_processes_hidden_exact_fit_has_no_hint(self):
        app = make_app(self.root, reference_machine)
        app.show_procs = False
        last = render(app, 54, 7).text().split('\n')[-1]
        self.assertTrue(last.startswith('╰') and last.endswith('╯'), last)

    def test_wide_process_names_keep_the_border(self):
        def machine(root, second=False):
            reference_machine(root, second)
            root.proc(900, '日本語プロセス', ['x', '--title', '🎬 映画 cafe\u0301\u200d'],
                      ticks=10 ** 6)
        app = make_app(self.root, machine, hostname='miniserver', ncpu=2)
        for w in (54, 38, 160):
            lines = render(app, w, 30).text().split('\n')
            row = [ln for ln in lines if ' 900 ' in ln][0]
            self.assertIn('日本', row)
            self.assertEqual(sum(2 if c in '日本語プロセス🎬映画' else 1 for c in row), w, row)
            self.assertTrue(row.endswith('│'), row)

    def test_too_small(self):
        app = make_app(self.root, reference_machine)
        self.assertEqual(render(app, 30, 6).text().split('\n')[0], 'terminal too small' + ' ' * 12)


if __name__ == '__main__':
    unittest.main()
