"""--enable-extra / --disable-extra / --extra-status: the power and VID panels without root.

Power (CPU W, GPU W, PWR) needs the RAPL energy counters, root only since 5.10. A udev
rule makes them readable by everyone at boot, and enabling also chmods them now.
VID needs system-wide perf counters, which kernel.perf_event_paranoid = 0 allows;
a sysctl.d file sets it at boot and enabling also writes it now. Disabling undoes both
and restores the paranoid value from before the first enable.

Every path goes through fs.path, so tests run this against a fake root.
"""
import glob
import os
import re
import stat

from . import fs

RULE = '/etc/udev/rules.d/90-lmon-rapl.rules'
OLD_RULE = '/etc/udev/rules.d/90-rapl.rules'   # the hand-made rule older READMEs gave
CONF = '/etc/sysctl.d/90-lmon.conf'
PARANOID = '/proc/sys/kernel/perf_event_paranoid'
POWERCAP = '/sys/class/powercap'
PMU = '/sys/bus/event_source/devices'

RULE_TEXT = ('# Written by lmon --enable-extra: RAPL energy counters readable by everyone.\n'
             'SUBSYSTEM=="powercap", KERNEL=="intel-rapl:*|amd-rapl:*", '
             'RUN+="/bin/chmod 0444 /sys%p/energy_uj"\n')
CONF_TEXT = ('# Written by lmon --enable-extra: system-wide perf counters for normal users.\n'
             '# previous: %s\n'
             'kernel.perf_event_paranoid = 0\n')


def energy_files():
    out = []
    for pat in ('intel-rapl:*', 'amd-rapl:*'):
        out += glob.glob(os.path.join(fs.path(POWERCAP), pat, 'energy_uj'))
    return sorted(out)


def _read(p):
    try:
        with open(fs.path(p)) as f:
            return f.read()
    except OSError:
        return None


def _write(p, text):
    real = fs.path(p)
    d = os.path.dirname(real)
    if not os.path.isdir(d):
        os.makedirs(d)
    with open(real, 'w') as f:
        f.write(text)


def _remove(p):
    try:
        os.remove(fs.path(p))
        return True
    except OSError:
        return False


def paranoid():
    v = _read(PARANOID)
    try:
        return int(v.strip())
    except (AttributeError, ValueError):
        return None


def previous_paranoid():
    """The paranoid value recorded in CONF: an int, 'unknown' (a hand-made file
    with no record), or None when there is no CONF."""
    text = _read(CONF)
    if text is None:
        return None
    m = re.search(r'(?m)^# previous: (-?\d+)$', text)
    return int(m.group(1)) if m else 'unknown'


def _drop_old_rule(say):
    text = _read(OLD_RULE)
    if text is not None and 'energy_uj' in text and _remove(OLD_RULE):
        say('removed the old rule %s' % OLD_RULE)


def _public(f):
    """Readable by everyone (the counters are root-owned, so that is what matters)."""
    try:
        return bool(os.stat(f).st_mode & stat.S_IROTH)
    except OSError:
        return False


def status():
    files = energy_files()
    lines = []
    if not files:
        lines.append('power: no RAPL counters on this machine')
    else:
        public = sum(1 for f in files if _public(f))
        lines.append('power: %d of %d RAPL counters readable by everyone, %s'
                     % (public, len(files),
                        'udev rule installed' if os.path.exists(fs.path(RULE)) else 'no udev rule'))
    p = paranoid()
    lines.append('vid:   perf_event_paranoid = %s (%s)%s'
                 % ('?' if p is None else p,
                    'allowed' if p is not None and p <= 0 else 'root only',
                    ', set at boot' if os.path.exists(fs.path(CONF)) else ''))
    return lines


def enable(say=print):
    _drop_old_rule(say)
    _write(RULE, RULE_TEXT)
    for f in energy_files():
        os.chmod(f, 0o444)
    old = previous_paranoid()            # keep the value from before the first enable
    if old is None:
        old = paranoid()
        old = 2 if old is None else old
    _write(CONF, CONF_TEXT % old)
    _write(PARANOID, '0\n')
    for ln in status():
        say(ln)
    say('restart lmon to pick up the new panels')


def disable(say=print):
    _remove(RULE)
    _drop_old_rule(say)
    for f in energy_files():
        os.chmod(f, 0o400)
    old = previous_paranoid()
    _remove(CONF)
    if isinstance(old, int):
        _write(PARANOID, '%d\n' % old)
    elif old == 'unknown':
        say('previous perf_event_paranoid unknown; reboot to return to the system default')
    for ln in status():
        say(ln)


def hint(uid):
    """A one-line tip for --list-panels when power or VID is blocked only by access."""
    if uid == 0:
        return None
    blocked = []
    files = energy_files()
    if files and not any(_public(f) for f in files):
        blocked.append('power')
    p = paranoid()
    if p is not None and p > 0 and any(
            d == 'i915' or d.startswith('i915_') for d in fs.listdir(PMU) or []):
        blocked.append('VID')
    if not blocked:
        return None
    return '%s: root only on this machine; run `lmon --enable-extra` once to show %s' % (
        ' and '.join(blocked), 'them' if len(blocked) > 1 else 'it')
