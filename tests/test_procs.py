"""Process scanning and per-process GPU use."""
import os
import unittest

from fakesys import CLK_TCK, PAGE, FakeTestCase
from lmon import procs
from lmon.procs import DRMClients, Procs


class ParseTest(unittest.TestCase):
    def test_comm_with_spaces_and_brackets(self):
        tail = ['S'] + ['0'] * 10 + ['7', '3'] + ['0'] * 6 + ['555', '0', '10'] + ['0'] * 10
        raw = ('42 (my (weird) prog) %s\n' % ' '.join(tail)).encode()
        comm, ticks, start, rss = procs.parse_stat(raw)
        self.assertEqual((comm, ticks, start, rss), ('my (weird) prog', 10, b'555', 10 * PAGE))

    def test_cmdline(self):
        self.assertEqual(procs.parse_cmdline(b'python3\0/x.py\0--flag\0'), '/x.py --flag')
        self.assertEqual(procs.parse_cmdline(b''), '')
        self.assertEqual(procs.parse_cmdline(b'sh\0-c\0echo\nhi\0'), '-c echo hi')


class ScanTest(FakeTestCase):
    def test_cpu_percent_and_memory(self):
        self.root.proc(10, 'worker', ['worker', '-v'], ticks=100, rss_bytes=8 << 20)
        p = Procs()
        rows = p.scan(100.0)
        self.assertEqual(rows, [[10, 'worker', '-v', 0.0, 8 << 20, None]])
        self.root.proc(10, 'worker', ['worker', '-v'], ticks=100 + CLK_TCK // 2, rss_bytes=8 << 20)
        self.assertAlmostEqual(p.scan(101.0)[0][3], 50.0)

    def test_reused_pid_restarts_cpu_count(self):
        self.root.proc(10, 'a', ['a'], ticks=500, start=1)
        p = Procs()
        p.scan(1.0)
        self.root.proc(10, 'b', ['b', 'new'], ticks=900, start=2)
        row = p.scan(2.0)[0]
        self.assertEqual((row[1], row[2], row[3]), ('b', 'new', 0.0))

    def test_cmdline_is_read_once_per_process(self):
        self.root.proc(10, 'a', ['a', 'first'])
        p = Procs()
        p.scan(1.0)
        self.root.writeb('/proc/10/cmdline', b'a\0changed\0')
        self.assertEqual(p.scan(2.0)[0][2], 'first')

    def test_exec_rereads_cmdline(self):
        # exec keeps pid and starttime; a new comm means new arguments.
        self.root.proc(10, 'sh', ['sh', '-c', 'exec ffmpeg -hwaccel vaapi'], start=5)
        p = Procs()
        p.scan(1.0)
        self.root.proc(10, 'ffmpeg', ['ffmpeg', '-hwaccel', 'vaapi'], start=5)
        row = p.scan(2.0)[0]
        self.assertEqual((row[1], row[2]), ('ffmpeg', '-hwaccel vaapi'))

    def test_vanished_and_garbage_entries_are_skipped(self):
        self.root.proc(10, 'a', ['a'])
        self.root.write('/proc/11/stat', 'garbage')
        self.root.mkdir('/proc/12')            # exited between listdir and open
        self.root.write('/proc/self/stat', '') # not a pid
        self.assertEqual([r[0] for r in Procs().scan(1.0)], [10])


class DRMTest(FakeTestCase):
    def client(self, pid, fd, cid, engines, pdev='0000:00:02.0', extra=''):
        self.root.rawlink('/proc/%d/fd/%d' % (pid, fd), '/dev/dri/renderD128')
        body = 'pos:\t0\ndrm-driver:\ti915\ndrm-pdev:\t%s\ndrm-client-id:\t%d\n' % (pdev, cid)
        body += ''.join('drm-engine-%s:\t%d ns\n' % kv for kv in engines.items()) + extra
        self.root.write('/proc/%d/fdinfo/%d' % (pid, fd), body)

    def test_busy_percent_dedupes_clients(self):
        self.root.proc(50, 'player', ['player'])
        self.root.rawlink('/proc/50/fd/0', '/dev/null')
        self.client(50, 3, 7, {'render': 0, 'video': 0})
        self.client(50, 4, 7, {'render': 0, 'video': 0})      # same client, second fd
        drm = DRMClients(uid=os.getuid())
        self.assertEqual(drm.sample([50], 0.0), {50: 0.0})
        self.assertTrue(drm.seen)
        self.client(50, 3, 7, {'render': 100000000, 'video': 150000000})
        self.client(50, 4, 7, {'render': 100000000, 'video': 150000000})
        self.assertAlmostEqual(drm.sample([50], 1.0)[50], 25.0)

    def test_xe_cycles(self):
        self.root.proc(51, 'game', ['game'])
        self.client(51, 3, 9, {}, extra='drm-cycles-rcs:\t100\ndrm-total-cycles-rcs:\t1000\n')
        drm = DRMClients(uid=os.getuid())
        drm.sample([51], 0.0)
        self.client(51, 3, 9, {}, extra='drm-cycles-rcs:\t400\ndrm-total-cycles-rcs:\t2000\n')
        self.assertAlmostEqual(drm.sample([51], 1.0)[51], 30.0)

    def test_root_scans_every_users_processes(self):
        # Plex runs as its own user; under sudo its transcoder's GPU use shows.
        self.root.proc(52, 'Plex Transcoder', ['Plex Transcoder'])
        self.client(52, 3, 1, {'render': 0, 'video': 0})
        drm = DRMClients(uid=0)
        self.assertEqual(drm.sample([52], 0.0), {52: 0.0})
        self.client(52, 3, 1, {'render': 0, 'video': 600000000})
        self.assertAlmostEqual(drm.sample([52], 1.0)[52], 60.0)

    def test_other_users_processes_are_not_scanned(self):
        self.root.proc(52, 'x', ['x'])
        self.client(52, 3, 1, {'render': 1})
        drm = DRMClients(uid=os.getuid() + 1)
        self.assertEqual(drm.sample([52], 1.0), {})
        self.assertFalse(drm.seen)


if __name__ == '__main__':
    unittest.main()
