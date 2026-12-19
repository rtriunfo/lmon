import unittest

import fakesys  # noqa: F401  (puts src/ on sys.path)
from lmon.fmt import DASH, clean, cut, cwidth, swidth, fmt_bytes, fmt_pct1, fmt_uptime, fmt_watts


class BytesTest(unittest.TestCase):
    def test_small_units_are_integers(self):
        self.assertEqual(fmt_bytes(0), '0B')
        self.assertEqual(fmt_bytes(367), '367B')
        self.assertEqual(fmt_bytes(1023), '1023B')
        self.assertEqual(fmt_bytes(1024), '1K')
        self.assertEqual(fmt_bytes(1023 * 1024 + 1000), '1023K')   # never rounds up to 1024K
        self.assertEqual(fmt_bytes(711 << 20), '711M')

    def test_large_units_have_one_decimal_under_100(self):
        self.assertEqual(fmt_bytes(int(12.3 * (1 << 30))), '12.3G')
        self.assertEqual(fmt_bytes(int(99.94 * (1 << 30))), '99.9G')
        self.assertEqual(fmt_bytes(int(99.96 * (1 << 30))), '99G')   # never shows 100.0G
        self.assertEqual(fmt_bytes(125 << 30), '125G')
        self.assertEqual(fmt_bytes(3 << 40), '3.0T')

    def test_missing_and_negative(self):
        self.assertEqual(fmt_bytes(None), DASH)
        self.assertEqual(fmt_bytes(-5), '0B')


class OtherFormatsTest(unittest.TestCase):
    def test_watts(self):
        self.assertEqual(fmt_watts(12.44), '12.4W')
        self.assertEqual(fmt_watts(180.2), '180W')

    def test_process_percent(self):
        self.assertEqual(fmt_pct1(2.0), '2.0')
        self.assertEqual(fmt_pct1(99.94), '99.9')
        self.assertEqual(fmt_pct1(1600.4), '1600')   # fits the 5-wide CPU% column

    def test_uptime(self):
        self.assertEqual(fmt_uptime(112 * 86400 + 5 * 3600 + 59), '112d 5h')
        self.assertEqual(fmt_uptime(11 * 3600 + 40 * 60), '11h 40m')
        self.assertEqual(fmt_uptime(59), '0h 0m')

    def test_cut(self):
        self.assertEqual(cut('abcdef', 6), 'abcdef')
        self.assertEqual(cut('abcdefg', 6), 'abcde…')
        self.assertEqual(cut('abc', 0), '')

    def test_clean_replaces_control_characters(self):
        self.assertEqual(clean('python3 -c \nimport os'), 'python3 -c  import os')
        self.assertEqual(clean('esc\x1b[31m'), 'esc [31m')
        self.assertEqual(clean('ok text'), 'ok text')

    def test_clean_drops_zero_width_characters(self):
        self.assertEqual(clean('cafe\u0301'), 'caf\u00e9')         # combined into one character
        self.assertEqual(clean('a\u200db\u202ec\u00add'), 'abcd')   # ZWJ, bidi override, soft hyphen
        self.assertEqual(clean('x\u2028y'), 'x y')                   # line separator

    def test_widths(self):
        self.assertEqual([cwidth(c) for c in 'a·°…↓日本🎬'], [1, 1, 1, 1, 1, 2, 2, 2])
        self.assertEqual(swidth('日本 tv'), 7)

    def test_cut_counts_cells(self):
        self.assertEqual(cut('日本語テキスト', 7), '日本語…')
        self.assertEqual(cut('日本語テキスト', 6), '日本…')   # never splits a wide character
        self.assertEqual(cut('日本語', 6), '日本語')
        self.assertEqual(cut('日本', 1), '…')


if __name__ == '__main__':
    unittest.main()
