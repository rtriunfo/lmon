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


def detect_tx(rows):
    """Describe the media server or transcoder whose command line is readable, else None."""
    for r in rows:
        if r[1] in MEDIA_SERVERS or r[1] in TRANSCODERS:
            if fs.rdb('/proc/%d/cmdline' % r[0], 64):
                return '%s (pid %d), /proc/<pid>/cmdline' % (r[1], r[0])
    return None


def sample_tx(v, rows):
    kinds = [tx_kind(r[2]) for r in rows if r[1] in TRANSCODERS]
    v['tx'] = len(kinds)
    v['tx_sfx'] = tx_summary(kinds)
