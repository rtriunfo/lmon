"""Command line, keys, and end-to-end runs of ./lmon on this machine."""
import io
import os
import subprocess
import sys
import time
import unittest

from fakesys import HERE, FakeTestCase, make_app, reference_machine
from lmon import cli
from lmon.app import App
from lmon.render import render

LAUNCHER = os.path.join(os.path.dirname(HERE), 'lmon')


class ParseArgsTest(unittest.TestCase):
    def test_values_and_forms(self):
        o = cli.parse_args(['--interval', '2000', '--panels=cpu,ram', '--dump', '54X30'])
        self.assertEqual((o.interval, o.panels, o.dump), (2000, 'cpu,ram', (54, 30)))

    def test_interval_is_clamped(self):
        self.assertEqual(cli.parse_args(['--interval', '10']).interval, 250)
        self.assertEqual(cli.parse_args(['--interval=99999']).interval, 5000)

    def test_errors(self):
        for argv in (['--bogus'], ['--interval'], ['--interval', 'x'], ['--dump', '54']):
            with self.assertRaises(cli.UsageError):
                cli.parse_args(argv)


class MainTest(FakeTestCase):
    def run_main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        factory = lambda interval: make_app(self.root, reference_machine, hostname='miniserver')
        code = cli.main(argv, out, err, app_factory=factory)
        return code, out.getvalue(), err.getvalue()

    def test_version_and_help(self):
        code, out, _ = self.run_main(['--version'])
        self.assertEqual((code, out.split()[0]), (0, 'lmon'))
        code, out, _ = self.run_main(['--help'])
        self.assertTrue(out.startswith('usage: lmon'))

    def test_usage_error_exits_2(self):
        code, _, err = self.run_main(['--nope'])
        self.assertEqual(code, 2)
        self.assertIn('usage:', err)

    def test_usage_error_says_what_was_wrong(self):
        code, _, err = self.run_main(['--interval', 'x'])
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("lmon: bad --interval 'x'\nusage: lmon"), err)

    def test_list_panels(self):
        code, out, _ = self.run_main(['--list-panels'])
        self.assertEqual(code, 0)
        self.assertEqual([ln.split()[0] for ln in out.splitlines()],
                         ['cpu', 'ram', 'swap', 'load', 'netrx', 'nettx', 'diskr', 'diskw'])

    def test_panels_flag(self):
        code, out, err = self.run_main(['--panels', 'load,cpu,gpu', '--list-panels'])
        self.assertEqual([ln.split()[0] for ln in out.splitlines()], ['load', 'cpu'])
        self.assertIn("'gpu' not detected", err)
        code, _, err = self.run_main(['--panels', 'bogus'])
        self.assertEqual(code, 2)
        self.assertIn('valid ids', err)


class FakeCurses:
    KEY_DOWN, KEY_UP, KEY_NPAGE, KEY_PPAGE, KEY_HOME, KEY_END = 258, 259, 338, 339, 262, 360


class KeysTest(FakeTestCase):
    def setUp(self):
        super().setUp()
        self.app = make_app(self.root, reference_machine)

    def key(self, k, visible=4):
        return cli.handle_key(self.app, ord(k) if isinstance(k, str) else k, FakeCurses, visible)

    def test_quit_keys(self):
        for k in ('q', 'Q', 27):
            self.assertFalse(self.key(k))

    def test_sort_cycle_skips_gpu_without_column(self):
        seen = []
        for _ in range(3):
            self.key('s')
            seen.append(self.app.sort)
        self.assertEqual(seen, ['mem', 'pid', 'cpu'])
        self.app.gpu_col = True
        self.key('s')
        self.key('s')
        self.assertEqual(self.app.sort, 'gpu')

    def test_scrolling_clamps(self):
        self.key(FakeCurses.KEY_NPAGE)
        self.assertEqual(self.app.scroll, 10)
        for _ in range(100):
            self.key(FakeCurses.KEY_NPAGE)
        self.assertEqual(self.app.scroll, 202 - 4)    # last row stays at the bottom
        self.key('k')
        self.assertEqual(self.app.scroll, 202 - 5)
        for _ in range(50):
            self.key(FakeCurses.KEY_PPAGE)
        self.assertEqual(self.app.scroll, 0)

    def test_jump_to_bottom_and_top(self):
        for bottom, top in (('G', 'g'), (FakeCurses.KEY_END, FakeCurses.KEY_HOME)):
            self.assertTrue(self.key(bottom))
            self.assertEqual(self.app.scroll, 202 - 4)    # last row at the bottom of the box
            self.assertTrue(self.key(top))
            self.assertEqual(self.app.scroll, 0)

    def test_sort_change_resets_scroll(self):
        self.key('j')
        self.key('s')
        self.assertEqual(self.app.scroll, 0)

    def type(self, text):
        for c in text.encode('utf-8'):
            self.assertTrue(self.key(c))

    def names(self):
        return [r[1] for r in self.app.sorted_rows()]

    def test_filter_by_name_or_arguments(self):
        self.key('/')
        self.type('SSH')                         # case is ignored
        self.assertEqual(self.names(), ['sshd'])
        self.key(10)                             # Enter keeps it
        self.assertFalse(self.app.editing)
        self.assertEqual(self.app.filter, 'SSH')
        self.key('/')
        self.key(21)                             # Ctrl-U clears the line
        self.type('.local')                      # matches the arguments
        self.assertEqual(self.names(), ['python3'])

    def test_typing_does_not_run_commands(self):
        self.key('/')
        self.assertTrue(self.key('q'))           # q is text while typing
        self.assertTrue(self.key('s'))
        self.assertEqual((self.app.filter, self.app.sort), ('qs', 'cpu'))

    def test_backspace_and_esc(self):
        self.key('/')
        self.type('sshx')
        self.assertEqual(self.names(), [])
        self.key(127)
        self.assertEqual(self.names(), ['sshd'])
        self.key(10)
        self.key('/')
        self.type('zzz')
        self.key(27)                             # Esc while typing: back to 'ssh'
        self.assertEqual((self.app.editing, self.app.filter), (False, 'ssh'))
        self.assertTrue(self.key(27))            # Esc clears a filter...
        self.assertEqual(self.app.filter, '')
        self.assertEqual(len(self.names()), 202)
        self.assertFalse(self.key(27))           # ...and only then quits

    def test_utf8_and_scrolling_while_typing(self):
        self.key('/')
        self.type('é')
        self.assertEqual(self.app.filter, 'é')
        self.key(127)
        self.key(FakeCurses.KEY_NPAGE)           # arrows and pages still scroll
        self.assertEqual(self.app.scroll, 10)
        self.type('s')                           # a new filter starts at the top
        self.assertEqual(self.app.scroll, 0)

    def test_scroll_clamps_to_the_filtered_rows(self):
        self.key('/')
        self.type('ssh')
        self.key(10)
        self.key('G')
        self.assertEqual(self.app.scroll, 0)

    def test_filter_is_shown(self):
        self.key('/')
        self.type('ssh')
        text = render(self.app, 54, 14).text()
        self.assertIn('proc 1 ─ sort cpu', text)
        self.assertIn('/ssh_ │ Enter keep │ Esc cancel', text)
        self.key(10)
        text = render(self.app, 54, 14).text()
        self.assertIn('proc 1/202 ─ sort cpu ─ /ssh', text)
        self.assertIn('q quit │ s sort │ / filter', text)

    def test_p_hides_and_restores_the_list(self):
        for k in ('p', 'P'):
            self.assertTrue(self.key(k))
            self.assertFalse(self.app.show_procs)
            text = render(self.app, 54, 14).text()
            self.assertNotIn('PID', text)
            self.assertIn('q quit │ p processes │ -/+ 1000ms', text)
            self.assertTrue(self.key(k, 0))
            self.assertTrue(self.app.show_procs)
            self.assertIn('PID', render(self.app, 54, 14).text())

    def test_p_is_text_while_filtering(self):
        self.key('/')
        self.type('pP')
        self.assertEqual((self.app.filter, self.app.show_procs), ('pP', True))

    def test_hiding_keeps_sort_filter_and_scroll(self):
        self.key('s')
        self.key('/')
        self.type('k')
        self.key(10)
        self.key('j')
        before = (self.app.sort, self.app.filter, self.app.scroll)
        self.assertEqual(before, ('mem', 'k', 1))
        self.key('p')
        for k in ('s', 'j', 'k', 'g', 'G', FakeCurses.KEY_NPAGE, FakeCurses.KEY_PPAGE,
                  FakeCurses.KEY_HOME, FakeCurses.KEY_END):
            self.assertTrue(self.key(k, 0))
        self.key('+', 0)                         # the interval keys still work
        self.assertEqual(self.app.interval, 1250)
        self.key('p', 0)
        self.assertEqual((self.app.sort, self.app.filter, self.app.scroll), before)

    def test_slash_brings_the_list_back(self):
        self.key('p')
        self.key('/', 0)
        self.assertTrue(self.app.show_procs and self.app.editing)

    def test_esc_quits_while_hidden_with_a_filter(self):
        self.key('/')
        self.type('ssh')
        self.key(10)
        self.key('p')
        self.assertFalse(self.key(27, 0))

    def test_interval_keys(self):
        self.key('+')
        self.key('=')
        self.assertEqual(self.app.interval, 1500)
        for _ in range(30):
            self.key('-')
        self.assertEqual(self.app.interval, 250)
        for _ in range(30):
            self.key('+')
        self.assertEqual(self.app.interval, 5000)


class EndToEndTest(unittest.TestCase):
    """Runs the real ./lmon against this machine's /proc and /sys."""

    def run_lmon(self, *args):
        return subprocess.run([sys.executable, LAUNCHER] + list(args), stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, universal_newlines=True, timeout=30)

    def test_dump_sizes(self):
        for w, h, per_row in ((54, 50, 4), (38, 34, 2), (160, 50, 4)):
            r = self.run_lmon('--dump', '%dx%d' % (w, h))
            self.assertEqual(r.returncode, 0, r.stderr)
            lines = r.stdout.rstrip('\n').split('\n')
            self.assertEqual(len(lines), h)
            self.assertTrue(all(len(ln) == w for ln in lines), 'line width != %d' % w)
            self.assertEqual(lines[1].count('╭'), per_row)

    def test_list_panels_has_the_core_panels(self):
        r = self.run_lmon('--list-panels')
        got = [ln.split()[0] for ln in r.stdout.splitlines()]
        for pid in ('cpu', 'ram', 'netrx', 'nettx', 'diskr', 'diskw'):
            self.assertIn(pid, got)

    @unittest.skipUnless(hasattr(os, 'fork'), 'needs a pty')
    def test_live_mode_starts_and_quits(self):
        import pty
        import select
        pid, fd = pty.fork()
        if pid == 0:
            os.environ['TERM'] = 'xterm-256color'
            os.execv(sys.executable, [sys.executable, LAUNCHER])
        out = b''
        try:
            end = time.time() + 5
            while time.time() < end and b'proc' not in out:
                if select.select([fd], [], [], 0.2)[0]:
                    out += os.read(fd, 65536)
            self.assertIn(b'proc', out)
            os.write(fd, b'q')
            end = time.time() + 5
            while time.time() < end:
                done, status = os.waitpid(pid, os.WNOHANG)
                if done:
                    self.assertEqual(os.WEXITSTATUS(status), 0)
                    return
                if select.select([fd], [], [], 0.1)[0]:
                    try:
                        os.read(fd, 65536)
                    except OSError:
                        pass
            self.fail('lmon did not quit on q')
        finally:
            try:
                os.kill(pid, 9)
                os.waitpid(pid, 0)
            except (ProcessLookupError, ChildProcessError):
                pass
            os.close(fd)


if __name__ == '__main__':
    unittest.main()
