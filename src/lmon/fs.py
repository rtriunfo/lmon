"""Filesystem access for every kernel interface lmon reads.

All callers pass absolute paths such as /proc/stat or /sys/class/hwmon. Tests set
ROOT to a temporary directory holding a fake /proc and /sys tree, so the same code
runs against made-up machines.
"""
import os

ROOT = ''


def path(p):
    """Map an absolute kernel path to the real path under ROOT."""
    return ROOT + p if ROOT else p


def rdb(p, size=65536):
    """Read up to size bytes, or None if the file can't be read."""
    try:
        fd = os.open(path(p), os.O_RDONLY)
        try:
            return os.read(fd, size)
        finally:
            os.close(fd)
    except OSError:
        return None


def rd(p):
    """Read a file as text, or None."""
    b = rdb(p)
    return None if b is None else b.decode('utf-8', 'replace')


def rnum(p):
    """Read a file holding one number (int or float), or None."""
    s = rd(p)
    if s is None:
        return None
    s = s.strip()
    try:
        return int(s)
    except ValueError:
        try:
            return float(s)
        except ValueError:
            return None


def listdir(p):
    try:
        return os.listdir(path(p))
    except OSError:
        return []


def exists(p):
    return os.path.exists(path(p))


def readable(p):
    return os.access(path(p), os.R_OK)


def realname(p):
    """Basename of the resolved path, e.g. the PCI address behind a device symlink."""
    return os.path.basename(os.path.realpath(path(p)))


def readlink(p):
    """Target of a symlink, as stored. Raises OSError."""
    return os.readlink(path(p))


def owner(p):
    """Owning uid. Raises OSError."""
    return os.stat(path(p)).st_uid
