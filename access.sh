#!/bin/sh
# access.sh - kept for older instructions; the work is done by lmon itself.
#
#   sudo ./access.sh            same as: lmon --enable-extra
#   ./access.sh --status        same as: lmon --extra-status
#   sudo ./access.sh --remove   same as: lmon --disable-extra
lmon="$(dirname "$0")/lmon"
case ${1:-} in
    '') exec python3 "$lmon" --enable-extra ;;
    --status) exec python3 "$lmon" --extra-status ;;
    --remove) exec python3 "$lmon" --disable-extra ;;
    *) sed -n '4,6p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2 ;;
esac
