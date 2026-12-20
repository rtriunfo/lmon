"""The hard rule "read the kernel only through fs.py".

Tests point fs.ROOT at a fake /proc and /sys tree. Code that opens, lists or
stats files itself would read the real machine instead, and tests would pass or
fail depending on the machine they run on. So outside fs.py, no module may call
the filesystem directly, except for the uses listed in ALLOWED, each with its
reason.
"""
import ast
import os
import unittest

from fakesys import HERE

SRC = os.path.join(os.path.dirname(HERE), 'src', 'lmon')

# Calls that touch the filesystem by path.
FS_CALLS = {
    'open', 'io.open', 'os.open', 'os.listdir', 'os.scandir', 'os.walk', 'os.stat',
    'os.lstat', 'os.readlink', 'os.access', 'os.remove', 'os.makedirs',
    'os.path.exists', 'os.path.lexists', 'os.path.isfile', 'os.path.isdir',
    'os.path.islink', 'os.path.realpath', 'os.path.getsize', 'glob.glob', 'glob.iglob'}
BANNED_MODULES = {'glob', 'pathlib'}
KERNEL = ('/proc', '/sys', '/dev', '/etc')

# Modules that may use the filesystem directly.
EXEMPT = {
    'fs.py': 'the one place that maps kernel paths onto fs.ROOT',
    'access.py': '--enable-extra writes /etc and checks counter files as root; '
                 'every path it uses goes through fs.path(), so tests still redirect it',
}
# Single calls that don't read the kernel.
ALLOWED = {
    ('cli.py', 'os.path.realpath'): 'resolves sys.argv[0] to re-run lmon through sudo',
    ('nvidia.py', 'os.path.isfile'): 'looks for nvidia-smi on PATH',
    ('nvidia.py', 'os.access'): 'checks that nvidia-smi on PATH is executable',
}


def dotted(node):
    """'os.path.exists' for the expression os.path.exists, else None."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = dotted(node.value)
        return base + '.' + node.attr if base else None
    return None


def kernel_literal(node):
    """True for a path argument that starts as a kernel path literal:
    '/proc/stat', '/proc/%d/stat' % pid, '/sys/' + name."""
    while isinstance(node, ast.BinOp):
        node = node.left
    return (isinstance(node, ast.Constant) and isinstance(node.value, str)
            and node.value.startswith(KERNEL))


def violations(name, text, exempt=False):
    """[(line, what)] that break the rule in one module's source. An exempt module
    may use the filesystem, but never with a kernel path that skips fs.path()."""
    out = []
    for node in ast.walk(ast.parse(text, name)):
        if isinstance(node, ast.Call):
            call = dotted(node.func)
            if call not in FS_CALLS:
                continue
            if node.args and kernel_literal(node.args[0]):
                out.append((node.lineno, '%s() on a kernel path' % call))
            elif not exempt and (name, call) not in ALLOWED:
                out.append((node.lineno, '%s()' % call))
        elif exempt:
            continue
        elif isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split('.')[0] in BANNED_MODULES:
                    out.append((node.lineno, 'import %s' % a.name))
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ''
            if mod.split('.')[0] in BANNED_MODULES:
                out.append((node.lineno, 'from %s import ...' % mod))
            for a in node.names:
                if '%s.%s' % (mod, a.name) in FS_CALLS:
                    out.append((node.lineno, 'from %s import %s' % (mod, a.name)))
    return out


def modules():
    for n in sorted(os.listdir(SRC)):
        if n.endswith('.py'):
            with open(os.path.join(SRC, n), encoding='utf-8') as f:
                yield n, f.read()


class FsRuleTest(unittest.TestCase):
    def test_kernel_reads_go_through_fs(self):
        bad = []
        for name, text in modules():
            if name == 'fs.py':
                continue
            bad += ['%s:%d %s' % (name, ln, what)
                    for ln, what in violations(name, text, exempt=name in EXEMPT)]
        self.assertEqual(bad, [], 'read the kernel through fs.rd, fs.rdb, fs.listdir, '
                                  'fs.readlink and friends (see CLAUDE.md), or add the '
                                  'call to ALLOWED in this file with its reason')

    def test_allowed_entries_are_still_used(self):
        texts = dict(modules())
        for (name, call), reason in ALLOWED.items():
            used = [n for n in ast.walk(ast.parse(texts[name]))
                    if isinstance(n, ast.Call) and dotted(n.func) == call]
            self.assertTrue(used, 'ALLOWED lists %s in %s (%s), but it is gone; remove '
                                  'the entry' % (call, name, reason))

    def test_the_check_catches_direct_reads(self):
        cases = {
            "open('/proc/stat').read()": 'open() on a kernel path',
            "import os\nos.listdir('/sys/class/hwmon')": 'os.listdir() on a kernel path',
            "import os\nos.readlink('/proc/%d/fd/3' % pid)": 'os.readlink() on a kernel path',
            "import os\nos.listdir(d)": 'os.listdir()',
            "import os\nos.path.exists(p)": 'os.path.exists()',
            "from os.path import exists": 'from os.path import exists',
            "from os import listdir": 'from os import listdir',
            "import pathlib": 'import pathlib',
            "import glob": 'import glob',
        }
        for src, what in cases.items():
            self.assertEqual([w for _, w in violations('x.py', src)], [what], src)

    def test_exempt_modules_still_go_through_fs_path(self):
        self.assertEqual(violations('access.py', "open('/etc/sysctl.d/x')", exempt=True),
                         [(1, 'open() on a kernel path')])
        self.assertEqual(violations('access.py', "open(fs.path('/etc/sysctl.d/x'))",
                                    exempt=True), [])
        self.assertEqual(violations('x.py', "fs.rd('/proc/stat')"), [])


if __name__ == '__main__':
    unittest.main()
