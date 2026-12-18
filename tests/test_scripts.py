"""build.py, install.sh and release.sh, run in temporary folders and git repos."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from fakesys import HERE

REPO = os.path.dirname(HERE)
HAVE_GIT = shutil.which('git') is not None


def run(cmd, cwd=None, env=None, check=True):
    e = dict(os.environ)
    e.update({'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': os.devnull,
              'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@t',
              'GIT_COMMITTER_NAME': 't', 'GIT_COMMITTER_EMAIL': 't@t'})
    e.update(env or {})
    r = subprocess.run(cmd, cwd=cwd, env=e, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       universal_newlines=True, timeout=60, stdin=subprocess.DEVNULL)
    if check and r.returncode != 0:
        raise AssertionError('%s failed (%d):\n%s' % (cmd, r.returncode, r.stdout))
    return r


class TempDirTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='lmon-scripts-')
        self.addCleanup(shutil.rmtree, self.tmp, True)


class BuildTest(TempDirTest):
    def test_reproducible_executable_with_build_stamp(self):
        a, b = os.path.join(self.tmp, 'a'), os.path.join(self.tmp, 'b')
        run([sys.executable, os.path.join(REPO, 'build.py'), a, 'abc1234'])
        run([sys.executable, os.path.join(REPO, 'build.py'), b, 'abc1234'])
        with open(a, 'rb') as fa, open(b, 'rb') as fb:
            self.assertEqual(fa.read(), fb.read())
        self.assertTrue(os.access(a, os.X_OK))
        self.assertRegex(run([a, '--version']).stdout, r'^lmon \d+\.\d+\.\d+ \(abc1234\)\n$')


class InstallTest(TempDirTest):
    def test_install_again_and_uninstall(self):
        d = os.path.join(self.tmp, 'bin')
        sh = os.path.join(REPO, 'install.sh')
        out = run(['sh', sh, '--dir', d]).stdout
        self.assertIn('installed lmon', out)
        self.assertIn('is not on your PATH', out)
        self.assertRegex(run([os.path.join(d, 'lmon'), '--version']).stdout, r'^lmon \d')
        self.assertIn('is already installed', run(['sh', sh, '--dir', d]).stdout)
        self.assertEqual(os.listdir(d), ['lmon'])    # no temp files left behind
        self.assertIn('removed', run(['sh', sh, '--dir', d, '--uninstall']).stdout)
        self.assertEqual(os.listdir(d), [])

    def test_updates_an_older_copy(self):
        d = os.path.join(self.tmp, 'bin')
        os.makedirs(d)
        with open(os.path.join(d, 'lmon'), 'w') as f:
            f.write('#!/bin/sh\nexit 2\n')          # a build from before --version existed
        os.chmod(os.path.join(d, 'lmon'), 0o755)
        out = run(['sh', os.path.join(REPO, 'install.sh'), '--dir', d]).stdout
        self.assertIn('updated lmon (version unknown) -> lmon', out)

    def test_bad_option(self):
        self.assertEqual(run(['sh', os.path.join(REPO, 'install.sh'), '--nope'], check=False)
                         .returncode, 2)


@unittest.skipUnless(HAVE_GIT, 'needs git')
class ReleaseTest(TempDirTest):
    def setUp(self):
        super().setUp()
        self.remote = os.path.join(self.tmp, 'remote.git')
        self.work = os.path.join(self.tmp, 'work')
        run(['git', 'init', '-q', '--bare', '-b', 'main', self.remote])
        run(['git', 'init', '-q', '-b', 'main', self.work])
        os.makedirs(os.path.join(self.work, 'src', 'lmon'))
        shutil.copy(os.path.join(REPO, 'release.sh'), self.work)
        with open(os.path.join(self.work, 'src', 'lmon', '__init__.py'), 'w') as f:
            f.write("VERSION = '1.0.0'\nBUILD = ''\n")
        with open(os.path.join(self.work, 'CHANGELOG.md'), 'w') as f:
            f.write('# Changelog\n\n## [Unreleased]\n\n- New thing\n\n## [1.0.0] - 2026-01-01\n\n'
                    '- First\n\n[1.0.0]: https://github.com/o/r/releases/tag/v1.0.0\n')
        self.git('add', '-A')
        self.git('commit', '-qm', 'Initial')
        self.git('tag', '-a', 'v1.0.0', '-m', 'lmon 1.0.0')
        self.git('remote', 'add', 'origin', self.remote)
        self.git('push', '-q', '-u', 'origin', 'main', '--tags')

    def git(self, *args):
        return run(['git'] + list(args), cwd=self.work).stdout

    def release(self, *args):
        return run(['sh', './release.sh'] + list(args), cwd=self.work, check=False)

    def read(self, *path):
        with open(os.path.join(self.work, *path)) as f:
            return f.read()

    def test_minor_release(self):
        r = self.release('minor', '--yes')
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("VERSION = '1.1.0'", self.read('src', 'lmon', '__init__.py'))
        log = self.read('CHANGELOG.md')
        self.assertRegex(log, r'## \[Unreleased\]\n\n## \[1\.1\.0\] - \d{4}-\d\d-\d\d\n\n- New thing\n')
        self.assertIn('[1.1.0]: /', log)
        self.assertIn('v1.1.0', run(['git', 'ls-remote', '--tags', self.remote]).stdout)
        self.assertEqual(self.git('log', '-1', '--format=%s').strip(), 'Release 1.1.0')
        # Nothing new since: refuse.
        r = self.release('patch', '--yes')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('nothing to release', r.stdout)

    def test_notes_from_commits_when_unreleased_is_empty(self):
        log = self.read('CHANGELOG.md').replace('- New thing\n\n', '')
        with open(os.path.join(self.work, 'CHANGELOG.md'), 'w') as f:
            f.write(log)
        self.git('commit', '-qam', 'Fix the fan scale')
        r = self.release('patch', '--yes', '--no-push')
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('## [1.0.1]', self.read('CHANGELOG.md'))
        self.assertIn('- Fix the fan scale', self.read('CHANGELOG.md'))

    def test_dry_run_changes_nothing(self):
        r = self.release('major', '--dry-run')
        self.assertIn('1.0.0 -> 2.0.0', r.stdout)
        self.assertEqual(self.git('status', '--porcelain'), '')

    def make_tap(self):
        tap = os.path.join(self.tmp, 'homebrew-lmon')
        os.makedirs(os.path.join(tap, 'Formula'))
        with open(os.path.join(tap, 'Formula', 'lmon.rb'), 'w') as f:
            f.write('class Lmon < Formula\n'
                    '  url "https://github.com/o/r/archive/refs/tags/v1.0.0.tar.gz"\n'
                    '  sha256 "%s"\n'
                    'end\n' % ('0' * 64))
        run(['git', 'init', '-q', '-b', 'main', tap])
        run(['git', 'add', '-A'], cwd=tap)
        run(['git', 'commit', '-qm', 'Initial'], cwd=tap)
        return tap

    def test_brew_updates_the_tap_formula(self):
        tap = self.make_tap()
        self.release('patch', '--yes')          # tags v1.0.1; the tap sits at ../homebrew-lmon
        env = {'LMON_TARBALL_SHA': 'ab' * 32}
        r = run(['sh', './release.sh', '--brew', 'v1.0.1'], cwd=self.work, env=env, check=False)
        self.assertEqual(r.returncode, 0, r.stdout)
        with open(os.path.join(tap, 'Formula', 'lmon.rb')) as f:
            rb = f.read()
        self.assertIn('url "https://github.com/o/r/archive/refs/tags/v1.0.1.tar.gz"', rb)
        self.assertIn('sha256 "%s"' % ('ab' * 32), rb)
        self.assertIn('lmon 1.0.1', run(['git', 'log', '-1', '--format=%s'], cwd=tap).stdout)
        r = run(['sh', './release.sh', '--brew', 'v1.0.1'], cwd=self.work, env=env, check=False)
        self.assertIn('already at v1.0.1', r.stdout)
        self.assertIn('no tag', run(['sh', './release.sh', '--brew', 'v9.9.9'], cwd=self.work,
                                    check=False).stdout)

    def test_release_leaves_a_tap_alone_off_github(self):
        tap = self.make_tap()
        self.release('patch', '--yes')          # origin is a local path, not GitHub
        with open(os.path.join(tap, 'Formula', 'lmon.rb')) as f:
            self.assertIn('v1.0.0.tar.gz', f.read())

    def test_refusals(self):
        with open(os.path.join(self.work, 'CHANGELOG.md'), 'a') as f:
            f.write('dirty\n')
        self.assertIn('uncommitted changes', self.release('minor', '--yes').stdout)
        self.git('checkout', '-q', '--', 'CHANGELOG.md')
        self.assertIn('not newer', self.release('0.9.0', '--yes').stdout)
        self.git('tag', 'v1.1.0')
        self.assertIn('already exists', self.release('minor', '--yes').stdout)
        self.git('switch', '-qc', 'feature')
        self.assertIn('cut from main', self.release('patch', '--yes').stdout)


if __name__ == '__main__':
    unittest.main()


class AccessTest(TempDirTest):
    """access.sh against a fake root (LMON_ACCESS_ROOT)."""

    def setUp(self):
        super().setUp()
        self.energy = []
        for d in ('intel-rapl:0', 'intel-rapl:0:0'):
            path = os.path.join(self.tmp, 'sys', 'class', 'powercap', d)
            os.makedirs(path)
            f = os.path.join(path, 'energy_uj')
            with open(f, 'w') as fh:
                fh.write('1\n')
            os.chmod(f, 0o400)
            self.energy.append(f)
        os.makedirs(os.path.join(self.tmp, 'proc', 'sys', 'kernel'))
        self.paranoid = os.path.join(self.tmp, 'proc', 'sys', 'kernel', 'perf_event_paranoid')
        self.write(self.paranoid, '4\n')

    def write(self, path, text):
        with open(path, 'w') as f:
            f.write(text)

    def read(self, path):
        with open(path) as f:
            return f.read()

    def access(self, *args):
        return run(['sh', os.path.join(REPO, 'access.sh')] + list(args),
                   env={'LMON_ACCESS_ROOT': self.tmp}, check=False)

    def modes(self):
        return [oct(os.stat(f).st_mode & 0o777) for f in self.energy]

    def test_enable_twice_then_remove_restores(self):
        self.assertIn('0 of 2', self.access('--status').stdout)
        r = self.access()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('2 of 2 RAPL counters readable by everyone, udev rule installed', r.stdout)
        self.assertIn('perf_event_paranoid = 0 (allowed), set at boot', r.stdout)
        self.assertEqual(self.modes(), ['0o444', '0o444'])
        self.assertEqual(self.read(self.paranoid).strip(), '0')
        rule = self.read(os.path.join(self.tmp, 'etc', 'udev', 'rules.d', '90-lmon-rapl.rules'))
        self.assertIn('chmod 0444 /sys%p/energy_uj', rule)
        self.access()                       # again: must still remember the original 4
        r = self.access('--remove')
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(self.read(self.paranoid).strip(), '4')
        self.assertEqual(self.modes(), ['0o400', '0o400'])
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'etc', 'sysctl.d', '90-lmon.conf')))
        self.assertIn('root only', r.stdout)

    def test_replaces_the_old_hand_made_rule(self):
        rules = os.path.join(self.tmp, 'etc', 'udev', 'rules.d')
        os.makedirs(rules)
        old = os.path.join(rules, '90-rapl.rules')
        self.write(old, 'SUBSYSTEM=="powercap", KERNEL=="intel-rapl:*",\n  RUN+="/bin/chmod 0444 /sys%p/energy_uj"\n')
        self.assertIn('removed the old rule', self.access().stdout)
        self.assertFalse(os.path.exists(old))
        self.assertTrue(os.path.exists(os.path.join(rules, '90-lmon-rapl.rules')))

    def test_hand_made_conf_is_not_restored_to_zero(self):
        conf_dir = os.path.join(self.tmp, 'etc', 'sysctl.d')
        os.makedirs(conf_dir)
        self.write(os.path.join(conf_dir, '90-lmon.conf'), 'kernel.perf_event_paranoid=0\n')
        self.write(self.paranoid, '0\n')
        self.access()
        self.assertIn('# previous: unknown', self.read(os.path.join(conf_dir, '90-lmon.conf')))
        r = self.access('--remove')
        self.assertIn('reboot to return to the system default', r.stdout)
        self.assertEqual(self.read(self.paranoid).strip(), '0')

    def test_hand_made_conf_is_not_restored_to_zero(self):
        conf_dir = os.path.join(self.tmp, 'etc', 'sysctl.d')
        os.makedirs(conf_dir)
        self.write(os.path.join(conf_dir, '90-lmon.conf'), 'kernel.perf_event_paranoid=0\n')
        self.write(self.paranoid, '0\n')
        self.access()
        self.assertIn('# previous: unknown', self.read(os.path.join(conf_dir, '90-lmon.conf')))
        r = self.access('--remove')
        self.assertIn('reboot to return to the system default', r.stdout)
        self.assertEqual(self.read(self.paranoid).strip(), '0')

    def test_bad_option(self):
        self.assertEqual(self.access('--nope').returncode, 2)
