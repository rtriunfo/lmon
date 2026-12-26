"""Command line: argument parsing, --list-panels, --dump and the live curses view."""
import locale
import os
import sys
import time

from . import BUILD, VERSION
from .panels import GPU_IDS, PANEL_IDS, UnknownPanel
from .render import NO_ATTRS, proc_rows_visible, render

USAGE = '''usage: lmon [--interval MS] [--panels a,b,c] [--list-panels] [--dump WxH] [--version]
       lmon --enable-extra | --disable-extra | --extra-status

  --interval MS   starting sample interval (250-5000, default 1000)
  --panels a,b,c  fixed panel list and order (ids: %s, net, disk)
  --list-panels   print the detected panels with their sources and exit
  --dump WxH      sample twice 1 s apart, print one frame as plain text and exit
  --version       print the version and exit

  --enable-extra  let normal users read power and video-engine counters, now and
                  at boot, so the CPU W, GPU W, PWR and VID panels show without
                  sudo (asks for your sudo password once)
  --disable-extra undo --enable-extra
  --extra-status  show whether those counters are open
''' % ', '.join(PANEL_IDS)

INTERVAL_MIN, INTERVAL_MAX, INTERVAL_STEP = 250, 5000, 250


class Options:
    interval = 1000
    panels = None
    list_panels = False
    dump = None       # (width, height)
    version = False
    help = False
    extra = None      # 'enable', 'disable' or 'status'


class UsageError(Exception):
    pass


def version_string():
    return 'lmon %s%s' % (VERSION, ' (%s)' % BUILD if BUILD else '')


def parse_args(argv):
    """Options from argv; raises UsageError."""
    o = Options()
    i = 0
    while i < len(argv):
        a, val = argv[i], None
        if a.startswith('--') and '=' in a:
            a, val = a.split('=', 1)
        if a in ('--interval', '--panels', '--dump') and val is None:
            i += 1
            if i >= len(argv):
                raise UsageError('%s needs a value' % a)
            val = argv[i]
        if a == '--interval':
            try:
                o.interval = min(max(int(val), INTERVAL_MIN), INTERVAL_MAX)
            except ValueError:
                raise UsageError('bad --interval %r' % val)
        elif a == '--panels':
            o.panels = val
        elif a == '--dump':
            try:
                w, h = val.lower().split('x')
                o.dump = (int(w), int(h))
            except ValueError:
                raise UsageError('bad --dump %r, expected WxH' % val)
        elif a == '--list-panels':
            o.list_panels = True
        elif a == '--version':
            o.version = True
        elif a in ('--enable-extra', '--disable-extra', '--extra-status'):
            o.extra = {'--enable-extra': 'enable', '--disable-extra': 'disable',
                       '--extra-status': 'status'}[a]
        elif a in ('-h', '--help'):
            o.help = True
        else:
            raise UsageError('unknown option %r' % a)
        i += 1
    return o


def list_panels(app):
    shown = app.fixed if app.fixed is not None else app.panels
    lines = []
    for p in shown:
        pid = p.id + (str(p.gi) if len(app.gpus) > 1 and p.id in GPU_IDS else '')
        lines.append('%-8s %-10s %s' % (pid, p.label, p.source))
    return lines


def self_command():
    """The command that runs this lmon again: the interpreter plus the zipapp or
    ./lmon launcher, by absolute path (sudo has its own PATH)."""
    return [sys.executable, os.path.realpath(sys.argv[0])]


def extra(action, out, err, uid=None, sudo=None):
    """--enable-extra / --disable-extra / --extra-status. As a normal user, enable and
    disable re-run this lmon through sudo, which asks for the password."""
    from . import access, fs
    if action == 'status':
        for ln in access.status():
            out.write(ln + '\n')
        return 0
    uid = os.geteuid() if uid is None else uid
    if uid != 0 and not fs.ROOT:
        cmd = ['sudo'] + self_command() + ['--%s-extra' % action]
        err.write('lmon: %s extra counters needs root; running: sudo lmon --%s-extra\n'
                  % (action, action))
        if sudo is None:
            import subprocess
            sudo = subprocess.call
        try:
            return sudo(cmd)
        except OSError as e:
            err.write('lmon: could not run sudo (%s)\n' % e)
            return 1
    say = lambda ln: out.write(ln + '\n')
    try:
        (access.enable if action == 'enable' else access.disable)(say)
    except OSError as e:
        err.write('lmon: %s\n' % e)
        return 1
    return 0


def main(argv=None, out=None, err=None, app_factory=None, uid=None, sudo=None):
    argv = sys.argv[1:] if argv is None else argv
    out = out or sys.stdout
    err = err or sys.stderr
    try:
        o = parse_args(argv)
    except UsageError as e:
        err.write('lmon: %s\n' % e)
        err.write(USAGE)
        return 2
    if o.help:
        out.write(USAGE)
        return 0
    if o.version:
        out.write(version_string() + '\n')
        return 0
    if o.extra:
        return extra(o.extra, out, err, uid, sudo)

    locale.setlocale(locale.LC_ALL, '')
    if app_factory is None:
        from .app import App
        app_factory = App
    app = app_factory(o.interval)
    if o.panels is not None:
        try:
            for w in app.set_fixed(o.panels):
                err.write('lmon: %s\n' % w)
        except UnknownPanel as e:
            err.write('lmon: unknown panel id %r\nvalid ids: %s, net, disk '
                      '(gpu ids take an optional index: gpu0, vram1, ...)\n'
                      % (str(e), ', '.join(PANEL_IDS)))
            return 2

    if o.list_panels:
        for ln in list_panels(app):
            out.write(ln + '\n')
        from . import access
        tip = access.hint(os.geteuid() if uid is None else uid)
        if tip:
            err.write('lmon: %s\n' % tip)
        return 0

    if o.dump:
        time.sleep(1.0)
        if app.smi is not None:
            app.smi.ready.wait(2.0)
        app.tick()
        out.write(render(app, o.dump[0], o.dump[1]).text() + '\n')
        return 0

    import curses
    os.environ.setdefault('ESCDELAY', '25')
    try:
        curses.wrapper(live, app)
    except KeyboardInterrupt:
        pass
    return 0


def run():
    sys.exit(main())


# ---------------------------------------------------------------- live view

def attrs(curses, color):
    A = {'b': curses.A_BOLD, 'd': curses.A_DIM, 'g': 0, 'y': 0, 'r': 0}
    if color:
        for n, k in enumerate(('g', 'y', 'r'), 1):
            A[k] = curses.color_pair(n)
    return A


def init_colors(curses):
    if not curses.has_colors():
        return False
    try:
        curses.start_color()
        try:
            curses.use_default_colors()
            bg = -1
        except curses.error:
            bg = curses.COLOR_BLACK
        curses.init_pair(1, curses.COLOR_GREEN, bg)
        curses.init_pair(2, curses.COLOR_YELLOW, bg)
        curses.init_pair(3, curses.COLOR_RED, bg)
        return True
    except curses.error:
        return False


ENTER_KEYS = (10, 13)
BACKSPACE_KEYS = (8, 127)


def edit_filter(app, k, curses):
    """A key typed after /. Returns False when the key is not text editing, so
    scrolling keys keep working while typing."""
    if k == 27:                                    # Esc: back to the filter before /
        app.editing, app.pending = False, b''
        app.set_filter(app.saved_filter)
    elif k in ENTER_KEYS or k == getattr(curses, 'KEY_ENTER', None):
        app.editing, app.pending = False, b''
    elif k in BACKSPACE_KEYS or k == getattr(curses, 'KEY_BACKSPACE', None):
        app.pending = b''
        app.set_filter(app.filter[:-1])
    elif k == 21:                                  # Ctrl-U: clear the line
        app.set_filter('')
    elif 32 <= k < 127:
        app.set_filter(app.filter + chr(k))
    elif 128 <= k < 256:                           # one byte of a UTF-8 character
        app.pending += bytes([k])
        try:
            c = app.pending.decode('utf-8')
        except UnicodeDecodeError:
            if len(app.pending) >= 4:
                app.pending = b''
            return True
        app.pending = b''
        if c.isprintable():
            app.set_filter(app.filter + c)
    else:
        return False
    return True


def handle_key(app, k, curses, visible_rows):
    """Apply a key press. Returns False to quit."""
    if app.editing and edit_filter(app, k, curses):
        app.clamp_scroll(visible_rows)
        return True
    if k == 27 and app.filter and app.show_procs:  # Esc clears a filter before it quits
        app.set_filter('')
        return True
    if k in (ord('q'), ord('Q'), 27):
        return False
    if k == ord('/'):
        app.show_procs = True                      # never type into a hidden list
        app.editing, app.saved_filter = True, app.filter
    elif k in (ord('p'), ord('P')):
        app.show_procs = not app.show_procs
    elif k in (ord('+'), ord('=')):
        app.interval = min(app.interval + INTERVAL_STEP, INTERVAL_MAX)
    elif k == ord('-'):
        app.interval = max(app.interval - INTERVAL_STEP, INTERVAL_MIN)
    elif not app.show_procs:
        return True                                # the rest act on the process list
    elif k == ord('s'):
        app.cycle_sort()
    elif k in (curses.KEY_DOWN, ord('j')):
        app.scroll += 1
    elif k in (curses.KEY_UP, ord('k')):
        app.scroll -= 1
    elif k == curses.KEY_NPAGE:
        app.scroll += 10
    elif k == curses.KEY_PPAGE:
        app.scroll -= 10
    elif k in (ord('g'), getattr(curses, 'KEY_HOME', None)):
        app.scroll = 0
    elif k in (ord('G'), getattr(curses, 'KEY_END', None)):
        app.scroll = len(app.procs.rows)   # clamped below: the last row at the bottom
    app.clamp_scroll(visible_rows)
    return True


def live(scr, app):
    import curses
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    scr.keypad(True)
    A = attrs(curses, init_colors(curses))
    nxt = time.monotonic() + app.interval / 1000.0
    dirty, prev = True, None
    while True:
        if dirty:
            H, W = scr.getmaxyx()
            cv = render(app, W, H, A)
            cv.flush(scr, prev, curses.error)
            prev = cv
            scr.noutrefresh()
            curses.doupdate()
            dirty = False
        scr.timeout(int(max(0.0, nxt - time.monotonic()) * 1000))
        k = scr.getch()
        if k == -1:
            if time.monotonic() >= nxt:
                app.tick()
                nxt += app.interval / 1000.0
                if nxt < time.monotonic():
                    nxt = time.monotonic() + app.interval / 1000.0
                dirty = True
            continue
        if k == curses.KEY_RESIZE:
            try:
                curses.update_lines_cols()
            except AttributeError:
                pass
            scr.clear()
            prev = None
        H, W = scr.getmaxyx()
        if not handle_key(app, k, curses, proc_rows_visible(app, H, W)):
            return
        dirty = True
