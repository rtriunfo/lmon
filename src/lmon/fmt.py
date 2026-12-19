"""Number and text formatting shared by panels and the process table."""
import unicodedata

DASH = '–'   # – shown for a missing value
ELL = '…'    # … marks cut text
PARTS = '▁▂▃▄▅▆▇'  # ▁▂▃▄▅▆▇, 1 to 7 eighths
FULL = '█'   # █

CTRL = {i: ' ' for i in list(range(32)) + [127]}


def fmt_bytes(n):
    """1024 steps; B/K/M as integers, G/T with one decimal under 100 (711M, 12.3G)."""
    if n is None:
        return DASH
    n = float(max(n, 0))
    i = 0
    while n >= 1024 and i < 4:
        n /= 1024
        i += 1
    u = 'BKMGT'[i]
    if i < 3:
        return '%d%s' % (int(n), u)
    return '%.1f%s' % (n, u) if n < 99.95 else '%d%s' % (int(n), u)


def fmt_watts(w):
    """One decimal under 100 W (12.4W), integer above (180W)."""
    return '%.1fW' % w if w < 99.95 else '%dW' % round(w)


def fmt_pct1(v):
    """One decimal under 100, integer from 100 up (process CPU% and GPU%)."""
    return '%.1f' % v if v < 99.95 else '%d' % round(v)


def fmt_uptime(s):
    """Xd Yh, or Xh Ym under a day."""
    s = int(s)
    d, r = divmod(s, 86400)
    h, r = divmod(r, 3600)
    return '%dd %dh' % (d, h) if d else '%dh %dm' % (h, r // 60)


ZERO_WIDTH = ('Mn', 'Me', 'Cf')   # combining marks; format characters such as ZWJ and bidi


def clean(s):
    """Text safe to draw: control characters (newlines in argv, escapes in comm)
    become spaces, and characters that take no cell (combining marks, ZWJ, bidi
    controls) are dropped, so every character left is 1 or 2 cells wide."""
    if s.isascii():
        return s if s.isprintable() else s.translate(CTRL)
    out = []
    for c in unicodedata.normalize('NFC', s):
        if unicodedata.category(c) in ZERO_WIDTH:
            continue
        out.append(c if c.isprintable() else ' ')
    return ''.join(out)


def cwidth(c):
    """Terminal cells for one cleaned character: 2 for East Asian wide and
    fullwidth, else 1 (ambiguous width such as · ° … counts as 1)."""
    return 2 if c >= '\u1100' and unicodedata.east_asian_width(c) in ('W', 'F') else 1


def swidth(s):
    """Terminal cells for a cleaned string."""
    return len(s) if s.isascii() else sum(cwidth(c) for c in s)


def cut(text, width):
    """Cut text to width cells, ending in … when it was too long."""
    if width <= 0:
        return ''
    if text.isascii():
        return text if len(text) <= width else text[:width - 1] + ELL
    if swidth(text) <= width:
        return text
    out, used = [], 0
    for c in text:
        cw = cwidth(c)
        if used + cw > width - 1:
            break
        out.append(c)
        used += cw
    return ''.join(out) + ELL
