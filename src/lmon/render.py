"""Draw a frame into a character canvas: header, panel grid and process table."""
from . import fs
from . import panels as pn
from .fmt import (DASH, FULL, PARTS, clean, cut, cwidth, fmt_bytes, fmt_pct1, fmt_uptime,
                  fmt_watts, swidth)

NO_ATTRS = {'b': 0, 'd': 0, 'g': 0, 'y': 0, 'r': 0}   # plain text, for --dump and tests


class Canvas:
    """Characters plus one attribute per cell; flushed to curses in runs.

    A wide character (CJK, most emoji) fills two cells: itself, then '' in the
    cell its right half covers. Text must be clean()ed, so no character is zero
    width.
    """

    def __init__(self, w, h):
        self.w, self.h = w, h
        self.ch = [[' '] * w for _ in range(h)]
        self.at = [[0] * w for _ in range(h)]
        self.wide = [False] * h   # row holds a wide character

    def put(self, y, x, text, attr=0):
        if y < 0 or y >= self.h:
            return
        rc, ra = self.ch[y], self.at[y]
        if text.isascii() and not self.wide[y]:
            for c in text:
                if 0 <= x < self.w:
                    rc[x] = c
                    ra[x] = attr
                x += 1
            return
        for c in text:
            cw = cwidth(c)
            if cw == 2 and not 0 <= x < self.w - 1:
                c, cw = ' ', 1   # half of it would be off the canvas
            if 0 <= x < self.w:
                self.cell(rc, ra, x, c, attr)
                if cw == 2:
                    self.cell(rc, ra, x + 1, '', attr)
                    self.wide[y] = True
            x += cw

    def cell(self, rc, ra, x, c, attr):
        """Set one cell; a wide character losing half of itself becomes a space."""
        old = rc[x]
        if old == '':
            rc[x - 1] = ' '
        elif x + 1 < self.w and rc[x + 1] == '':
            rc[x + 1] = ' '
        rc[x] = c
        ra[x] = attr

    def text(self):
        return '\n'.join(''.join(r) for r in self.ch)

    def flush(self, scr, prev=None, error=Exception):
        """Write to a curses window, skipping rows unchanged since prev."""
        same = prev is not None and prev.w == self.w and prev.h == self.h
        for y in range(self.h):
            rc, ra = self.ch[y], self.at[y]
            if same and prev.ch[y] == rc and prev.at[y] == ra:
                continue
            x = 0
            while x < self.w:
                a = ra[x]
                x2 = x
                while x2 < self.w and ra[x2] == a:
                    x2 += 1
                try:
                    scr.addstr(y, x, ''.join(rc[x:x2]), a)
                except error:
                    pass  # writing the bottom-right cell raises after drawing it
                x = x2


class Grid:
    """Where the panel boxes go."""

    def __init__(self, per_row, widths, heights, bottom):
        self.per_row, self.widths, self.heights, self.bottom = per_row, widths, heights, bottom

    def rects(self, n):
        """(y, x, h, w) for the first n boxes; a short last row is left-aligned."""
        out, y = [], 1
        for r, h in enumerate(self.heights):
            x = 0
            for c in range(self.per_row):
                if r * self.per_row + c >= n:
                    break
                out.append((y, x, h, self.widths[c]))
                x += self.widths[c]
            y += h
        return out


def grid(W, H, n, procs=True):
    """Lay out n boxes on a W x H screen, or None if it is too small. Without the
    process table the boxes take everything but the header and a hint row."""
    per = 4 if W >= 44 else 2
    nrows = (n + per - 1) // per
    if W < 20 or H < 1 + 3 * nrows:
        return None
    base, extra = divmod(W, per)
    widths = [base + (1 if i < extra else 0) for i in range(per)]
    # The grid gets half the screen. A 4th row of 4 boxes takes two thirds, so the
    # boxes keep their size and the process table gives up the space.
    share = (H - 1) * 2 // 3 if per == 4 and nrows >= 4 else (H - 1) // 2
    if not procs:
        share = H - 2
    gh = max(share, 3 * nrows) if nrows else 0
    heights = []
    if nrows:
        hb, hx = divmod(gh, nrows)
        heights = [hb + (1 if r < hx else 0) for r in range(nrows)]
    return Grid(per, widths, heights, 1 + gh)


def box(cv, y, x, h, w, A):
    d = A['d']
    cv.put(y, x, '╭' + '─' * (w - 2) + '╮', d)
    for i in range(1, h - 1):
        cv.put(y + i, x, '│', d)
        cv.put(y + i, x + w - 1, '│', d)
    cv.put(y + h - 1, x, '╰' + '─' * (w - 2) + '╯', d)


def title(cv, y, x, w, label, value, vattr, A):
    """─ LABEL value ─ on the top border; unpadded past width-5, cut past width-2."""
    text = label + ' ' + value
    if len(text) <= w - 5:
        cx = x + 3
        cv.put(y, cx - 1, ' ', 0)
        cv.put(y, cx + len(text), ' ', 0)
    else:
        cx = x + 1
        text = cut(text, w - 2)
    for i, c in enumerate(text):
        a = A['b'] if i < len(label) else (vattr if i > len(label) else 0)
        cv.put(y, cx + i, c, a)


def bar(value, sc, rows):
    """Cells of one graph column, bottom-up: full blocks then one partial."""
    frac = min(max(value / sc, 0.0), 1.0) if sc > 0 else 0.0
    e = int(round(frac * rows * 8))
    if value > 0 and e == 0:
        e = 1
    cells = []
    while e >= 8 and len(cells) < rows:
        cells.append(FULL)
        e -= 8
    if e > 0 and len(cells) < rows:
        cells.append(PARTS[e - 1])
    return cells


def header(app):
    mt = fmt_bytes(app.memtotal) if app.memtotal else '?'
    up = fs.rd('/proc/uptime')
    try:
        ups = fmt_uptime(float(up.split()[0]))
    except (AttributeError, ValueError, IndexError):
        ups = '?'
    s = ' %s (%d CPU · %s) · up %s' % (app.host, app.ncpu, mt, ups)
    for g in app.gpus:
        if g.vendor == 'nvidia' and g.name:
            words = g.name.split()
            while words and words[0] in ('NVIDIA', 'GeForce'):
                words.pop(0)
            s += ' · ' + ' '.join(words or g.name.split())
            break
    bw = app.vals.get('bat_w')
    if bw:
        s += ' · ' + fmt_watts(bw)
    return s


def render(app, W, H, A=NO_ATTRS):
    cv = Canvas(W, H)
    if W <= 0 or H <= 0:
        return cv
    panels = app.visible_panels(W, H)
    g = grid(W, H, len(panels), app.show_procs)
    if g is None:
        cv.put(0, 0, cut('terminal too small', W))
        return cv
    cv.put(0, 0, cut(clean(header(app)), W), A['b'])
    for p, (y, x, h, w) in zip(panels, g.rects(len(panels))):
        draw_panel(cv, app, p, y, x, h, w, A)
    ph = H - g.bottom
    if not app.show_procs:
        if ph > 0:
            cv.put(H - 1, 0, cut(' q quit │ p processes │ -/+ %dms' % app.interval, W))
    elif ph >= 4:
        draw_procs(cv, app, g.bottom, ph, W, A)
    return cv


def draw_panel(cv, app, p, y, x, h, w, A):
    box(cv, y, x, h, w, A)
    val, col = pn.title_value(p, app.vals, app.ncpu)
    title(cv, y, x, w, p.label, val, A[col], A)
    pad = 1 if w >= 10 else 0
    gw = min(max(w - 2 - 2 * pad, 0), pn.HIST)
    rows = h - 2
    if gw <= 0 or rows <= 0:
        return
    hist = list(p.hist)[-gw:]
    sc = pn.scale(p, hist, app.ncpu)
    gx = x + 1 + pad
    for i, val in enumerate(hist):
        for j, c in enumerate(bar(val, sc, rows)):
            cv.put(y + h - 2 - j, gx + i, c, A['g'])


def proc_rows_visible(app, H, W):
    g = grid(W, H, len(app.visible_panels(W, H)), app.show_procs)
    return max(H - g.bottom - 3, 0) if g else 0


def proc_columns(app, inner):
    """[(heading, width)] after the NAME column, and the NAME width."""
    cols = [('CPU%', 5), ('MEM', 6)]
    if app.gpu_col:
        cols.append(('GMEM' if app.has_nvidia else 'GPU%', 6))

    def fixed(cs):
        return 1 + 7 + 1 + sum(1 + c[1] for c in cs) + 1

    while len(cols) > 1 and inner - fixed(cols) < 4:
        cols.pop()
    return cols, max(inner - fixed(cols), 0)


def draw_procs(cv, app, y, h, W, A):
    rows = app.sorted_rows()
    box(cv, y, 0, h, W, A)
    t = 'proc %d ─ sort %s' % (len(rows), app.sort)
    if app.filter and not app.editing:
        t = 'proc %d/%d ─ sort %s ─ /%s' % (len(rows), len(app.procs.rows), app.sort,
                                            clean(app.filter))
    if swidth(t) <= W - 5:
        cv.put(y, 2, ' ' + t + ' ', 0)
        cv.put(y, 3, 'proc', A['b'])
    else:
        cv.put(y, 1, cut(t, W - 2))
    if app.editing:
        hint = '/%s_ │ Enter keep │ Esc cancel' % clean(app.filter)
    else:
        hint = 'q quit │ s sort │ / filter │ p hide │ -/+ %dms' % app.interval
    if swidth(hint) <= W - 5:
        cv.put(y + h - 1, 2, ' ' + hint + ' ', 0)
    else:
        cv.put(y + h - 1, 1, cut(hint, W - 2), 0)
    inner = W - 2
    cols, namew = proc_columns(app, inner)
    vis = h - 3
    app.clamp_scroll(vis)
    hdr = ' ' + '%7s' % 'PID' + ' ' + 'NAME'.ljust(namew)[:namew]
    for name, wd in cols:
        hdr += ' ' + name.rjust(wd)
    cv.put(y + 1, 1, (hdr + ' ')[:inner], A['b'])
    for i, r in enumerate(rows[app.scroll:app.scroll + vis]):
        yy, x = y + 2 + i, 1
        cv.put(yy, x, ' %7d ' % r[0])
        x += 9
        comm, args = r[1], r[2]
        shown = cut(comm + (' ' + args if args else ''), namew)
        cv.put(yy, x, shown[:len(comm)])
        if len(shown) > len(comm):
            cv.put(yy, x + swidth(shown[:len(comm)]), shown[len(comm):], A['d'])
        x += namew
        vals = [fmt_pct1(r[3]), fmt_bytes(r[4])]
        if app.gpu_col:
            gv = r[5]
            if gv is None:
                vals.append(DASH)
            elif app.has_nvidia:
                vals.append(fmt_bytes(gv))
            else:
                vals.append(fmt_pct1(gv))
        for (name, wd), s in zip(cols, vals):
            cv.put(yy, x, ' ')
            cv.put(yy, x + 1, s.rjust(wd)[-wd:], A['g'])
            x += 1 + wd
