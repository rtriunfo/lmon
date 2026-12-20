"""The TX panel: media transcodes and whether they run on the GPU.

Command lines are world-readable, so this works even when the media server runs
as another user, unless /proc is mounted with hidepid.
"""
from . import fs

MEDIA_SERVERS = ('Plex Media Serv', 'jellyfin', 'EmbyServer')   # comm, cut to 15 chars
TRANSCODERS = ('Plex Transcoder', 'ffmpeg')
HW_TOKENS = ('vaapi', 'qsv', 'nvenc', 'nvdec', 'cuvid', 'cuda', 'amf', 'v4l2m2m', 'rkmpp', 'vulkan')
COPY_TOKENS = ('-c:v copy', '-vcodec copy', '-codec:v copy', '-codec:0 copy', '-c:v:0 copy')


def tx_kind(args):
    """hw, cp (video copied) or sw, from a transcoder's arguments."""
    a = args.lower()
    if any(t in a for t in HW_TOKENS):
        return 'hw'
    if any(t in a for t in COPY_TOKENS):
        return 'cp'
    return 'sw'


def tx_summary(kinds):
    hw, sw = kinds.count('hw'), kinds.count('sw')
    if hw and sw:
        return 'mix'
    if sw:
        return 'sw'
    if hw:
        return 'hw'
    return 'cp' if kinds else ''


def detect_tx(rows, servers_only=False):
    """Describe the media server or transcoder whose command line is readable, else None.

    servers_only: look for a media server alone. lmon uses it while running, so a
    one-off ffmpeg on a desktop doesn't add a TX panel for the rest of the session.
    """
    names = MEDIA_SERVERS if servers_only else MEDIA_SERVERS + TRANSCODERS
    for r in rows:
        if r[1] in names:
            if fs.rdb('/proc/%d/cmdline' % r[0], 64):
                return '%s (pid %d), /proc/<pid>/cmdline' % (r[1], r[0])
    return None


def sample_tx(v, rows):
    kinds = [tx_kind(r[2]) for r in rows if r[1] in TRANSCODERS]
    v['tx'] = len(kinds)
    v['tx_sfx'] = tx_summary(kinds)
