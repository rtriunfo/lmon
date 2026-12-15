#!/usr/bin/env python3
"""Bundle src/lmon into one executable file (a Python zipapp).

    python3 build.py OUTPUT [BUILD]

BUILD is written into lmon.BUILD, so `lmon --version` shows it (install.sh passes
the git commit). The output is reproducible: the same sources and BUILD give the
same bytes, which lets install.sh tell when nothing has changed.
"""
import os
import re
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, 'src')
MAIN = 'from lmon.cli import run\nrun()\n'
STAMP = (1980, 1, 1, 0, 0, 0)


def sources():
    """(archive name, path) for every .py file in the package, sorted."""
    out = []
    for d, dirs, files in os.walk(os.path.join(SRC, 'lmon')):
        dirs[:] = sorted(x for x in dirs if x != '__pycache__')
        for f in sorted(files):
            if f.endswith('.py'):
                path = os.path.join(d, f)
                out.append((os.path.relpath(path, SRC).replace(os.sep, '/'), path))
    return sorted(out)


def add(z, name, data):
    info = zipfile.ZipInfo(name, date_time=STAMP)
    info.external_attr = 0o644 << 16
    info.compress_type = zipfile.ZIP_DEFLATED
    z.writestr(info, data)


def build(output, build_id=''):
    with open(output, 'wb') as f:
        f.write(b'#!/usr/bin/env python3\n')
        with zipfile.ZipFile(f, 'w') as z:
            add(z, '__main__.py', MAIN)
            for name, path in sources():
                with open(path, encoding='utf-8') as src:
                    data = src.read()
                if name == 'lmon/__init__.py':
                    data, n = re.subn(r"(?m)^BUILD = '[^']*'", "BUILD = %r" % build_id, data)
                    if n != 1:
                        raise SystemExit('build.py: no BUILD line in lmon/__init__.py')
                add(z, name, data)
    os.chmod(output, 0o755)


if __name__ == '__main__':
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__.strip().split('\n\n')[1])
    build(sys.argv[1], sys.argv[2] if len(sys.argv) == 3 else '')
