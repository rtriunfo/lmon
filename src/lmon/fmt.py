"""Number and text formatting shared by panels and the process table."""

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


def clean(s):
    """Replace control characters (newlines in argv, escapes in comm) with spaces."""
    return s if s.isprintable() else s.translate(CTRL)


def cut(text, width):
    """Cut text to width, ending in … when it was too long."""
    if width <= 0:
        return ''
    return text if len(text) <= width else text[:width - 1] + ELL
