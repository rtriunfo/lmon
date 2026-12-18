"""--enable-extra, --disable-extra and --extra-status (lmon.access), against a fake root."""
import io
import os
import stat

from fakesys import FakeTestCase, intel_media_box, make_app, reference_machine
from lmon import access, cli

RULES = '/etc/udev/rules.d'


class AccessTest(FakeTestCase):
    def setUp(self):
        super().setUp()
        intel_media_box(self.root)                     # RAPL domains, root only
        self.root.write(access.PARANOID, '4\n')
        self.energy = access.energy_files()

    def read(self, p):
        with open(self.root.p(p)) as f:
            return f.read()

    def modes(self):
        return {stat.S_IMODE(os.stat(f).st_mode) for f in self.energy}

    def say(self):
        lines = []
        return lines, lines.append

    def test_finds_the_rapl_counters(self):
        self.assertEqual(len(self.energy), 4)
        self.assertIn('power: 0 of 4 RAPL counters readable by everyone, no udev rule',
                      access.status())
        self.assertIn('vid:   perf_event_paranoid = 4 (root only)', access.status())

    def test_enable_twice_then_disable_restores(self):
        lines, say = self.say()
        access.enable(say)
        self.assertIn('power: 4 of 4 RAPL counters readable by everyone, udev rule installed', lines)
        self.assertIn('vid:   perf_event_paranoid = 0 (allowed), set at boot', lines)
        self.assertEqual(self.modes(), {0o444})
        self.assertEqual(self.read(access.PARANOID).strip(), '0')
        self.assertIn('chmod 0444 /sys%p/energy_uj', self.read(access.RULE))
        self.assertIn('# previous: 4', self.read(access.CONF))
        access.enable(say)                             # again: still remembers 4
        self.assertIn('# previous: 4', self.read(access.CONF))
        lines, say = self.say()
        access.disable(say)
        self.assertEqual(self.read(access.PARANOID).strip(), '4')
        self.assertEqual(self.modes(), {0o400})
        self.assertFalse(os.path.exists(self.root.p(access.RULE)))
        self.assertFalse(os.path.exists(self.root.p(access.CONF)))
        self.assertIn('vid:   perf_event_paranoid = 4 (root only)', lines)

    def test_replaces_the_old_hand_made_rule(self):
        self.root.write(access.OLD_RULE, 'SUBSYSTEM=="powercap", KERNEL=="intel-rapl:*",\n'
                        '  RUN+="/bin/chmod 0444 /sys%p/energy_uj"\n')
        lines, say = self.say()
        access.enable(say)
        self.assertIn('removed the old rule %s' % access.OLD_RULE, lines)
        self.assertFalse(os.path.exists(self.root.p(access.OLD_RULE)))

    def test_leaves_an_unrelated_rule_alone(self):
        self.root.write(access.OLD_RULE, 'SUBSYSTEM=="usb", MODE="0666"\n')
        access.enable(lambda ln: None)
        self.assertTrue(os.path.exists(self.root.p(access.OLD_RULE)))

    def test_hand_made_conf_is_not_restored_to_zero(self):
        self.root.write(access.CONF, 'kernel.perf_event_paranoid=0\n')
        self.root.write(access.PARANOID, '0\n')
        access.enable(lambda ln: None)
        self.assertIn('# previous: unknown', self.read(access.CONF))
        lines, say = self.say()
        access.disable(say)
        self.assertIn('previous perf_event_paranoid unknown; reboot to return to the system default',
                      lines)
        self.assertEqual(self.read(access.PARANOID).strip(), '0')

    def test_hint(self):
        self.root.write('/sys/bus/event_source/devices/i915/type', '23\n')
        self.assertEqual(access.hint(1000), 'power and VID: root only on this machine; '
                         'run `lmon --enable-extra` once to show them')
        self.assertIsNone(access.hint(0))
        access.enable(lambda ln: None)
        self.assertIsNone(access.hint(1000))

    def test_no_hint_without_the_hardware(self):
        self.root.write(access.PARANOID, '4\n')
        for f in self.energy:
            os.remove(f)
        self.assertIsNone(access.hint(1000))       # no RAPL counters, no i915 PMU


class ExtraFlagsTest(FakeTestCase):
    def setUp(self):
        super().setUp()
        intel_media_box(self.root)
        self.root.write(access.PARANOID, '4\n')
        self.calls = []

    def run_main(self, argv, uid):
        out, err = io.StringIO(), io.StringIO()

        def sudo(cmd):
            self.calls.append(cmd)
            return 0

        factory = lambda interval: make_app(self.root, reference_machine)
        code = cli.main(argv, out, err, app_factory=factory, uid=uid, sudo=sudo)
        return code, out.getvalue(), err.getvalue()

    def test_status_needs_no_root(self):
        code, out, _ = self.run_main(['--extra-status'], uid=1000)
        self.assertEqual(code, 0)
        self.assertIn('perf_event_paranoid = 4', out)
        self.assertEqual(self.calls, [])

    def test_normal_user_reruns_itself_through_sudo(self):
        real_root = access.fs.ROOT
        access.fs.ROOT = ''                            # as on a real machine
        try:
            code, _, err = self.run_main(['--enable-extra'], uid=1000)
        finally:
            access.fs.ROOT = real_root
        self.assertEqual(code, 0)
        self.assertEqual(len(self.calls), 1)
        cmd = self.calls[0]
        self.assertEqual(cmd[0], 'sudo')
        self.assertTrue(os.path.isabs(cmd[2]))
        self.assertEqual(cmd[-1], '--enable-extra')
        self.assertIn('sudo lmon --enable-extra', err)

    def test_root_applies_directly(self):
        code, out, _ = self.run_main(['--enable-extra'], uid=0)
        self.assertEqual(code, 0)
        self.assertEqual(self.calls, [])
        self.assertIn('restart lmon', out)
        code, out, _ = self.run_main(['--disable-extra'], uid=0)
        self.assertEqual(code, 0)
        self.assertIn('perf_event_paranoid = 4 (root only)', out)

    def test_list_panels_shows_the_hint(self):
        self.root.write('/sys/bus/event_source/devices/i915/type', '23\n')
        _, _, err = self.run_main(['--list-panels'], uid=1000)
        self.assertIn('lmon --enable-extra', err)
        _, _, err = self.run_main(['--list-panels'], uid=0)
        self.assertNotIn('enable-extra', err)
