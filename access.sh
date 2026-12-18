#!/bin/sh
# access.sh - let lmon show the power and VID panels without sudo.
#
#   sudo ./access.sh            enable, now and at every boot
#   ./access.sh --status        show what is enabled (no root needed)
#   sudo ./access.sh --remove   undo, restoring the previous settings
#
# Power (CPU W, GPU W, PWR): a udev rule makes the RAPL energy counters
# readable by everyone (/etc/udev/rules.d/90-lmon-rapl.rules).
# VID: kernel.perf_event_paranoid = 0 lets normal users open system-wide perf
# counters such as the i915 video engines (/etc/sysctl.d/90-lmon.conf).
#
# Both are root only by default because they can leak information to other
# local users (power side channel CVE-2020-8694, perf). On a single-user
# machine the risk is small; on a shared machine, think twice.
#
# LMON_ACCESS_ROOT prefixes every path (for tests).

R=${LMON_ACCESS_ROOT:-}
RULE=$R/etc/udev/rules.d/90-lmon-rapl.rules
OLD_RULE=$R/etc/udev/rules.d/90-rapl.rules   # the hand-made rule older READMEs gave
CONF=$R/etc/sysctl.d/90-lmon.conf
PARANOID=$R/proc/sys/kernel/perf_event_paranoid
POWERCAP=$R/sys/class/powercap

die() {
    echo "access.sh: $*" >&2
    exit 1
}

energy_files() {
    for f in "$POWERCAP"/intel-rapl:*/energy_uj "$POWERCAP"/amd-rapl:*/energy_uj; do
        [ -e "$f" ] && echo "$f"
    done
}

drop_old_rule() {
    if [ -f "$OLD_RULE" ] && grep -q 'energy_uj' "$OLD_RULE"; then
        rm -f "$OLD_RULE" && echo "removed the old rule $OLD_RULE"
    fi
}

need_root() {
    [ -n "$R" ] || [ "$(id -u)" = 0 ] || die "run it with sudo: sudo $0 $*"
}

status() {
    n=0; r=0
    for f in $(energy_files); do
        n=$((n + 1))
        [ "$(stat -c %a "$f")" = 444 ] && r=$((r + 1))
    done
    if [ "$n" = 0 ]; then
        echo "power: no RAPL counters on this machine"
    else
        echo "power: $r of $n RAPL counters readable by everyone$( [ -f "$RULE" ] && echo ', udev rule installed' || echo ', no udev rule')"
    fi
    p=$(cat "$PARANOID" 2>/dev/null || echo '?')
    echo "vid:   perf_event_paranoid = $p ($( [ "$p" = 0 ] || [ "$p" = -1 ] && echo 'allowed' || echo 'root only'))$( [ -f "$CONF" ] && echo ', set at boot' || echo '')"
}

enable() {
    need_root
    mkdir -p "$(dirname "$RULE")" "$(dirname "$CONF")"
    drop_old_rule
    printf '%s\n' '# Written by lmon access.sh: RAPL energy counters readable by everyone.' \
        'SUBSYSTEM=="powercap", KERNEL=="intel-rapl:*|amd-rapl:*", RUN+="/bin/chmod 0444 /sys%p/energy_uj"' \
        > "$RULE"
    for f in $(energy_files); do chmod 0444 "$f"; done

    old=$(cat "$PARANOID" 2>/dev/null || echo 2)
    if [ -f "$CONF" ]; then       # keep the value from before the first run
        old=$(sed -n 's/^# previous: \(-*[0-9]*\)$/\1/p' "$CONF")
        [ -n "$old" ] || old=unknown   # a hand-made file: the original value is lost
    fi
    printf '%s\n' '# Written by lmon access.sh: system-wide perf counters for normal users.' \
        "# previous: $old" 'kernel.perf_event_paranoid = 0' > "$CONF"
    echo 0 > "$PARANOID" || die "couldn't set $PARANOID"
    status
    echo "restart lmon to pick up the new panels"
}

remove() {
    need_root
    rm -f "$RULE"
    drop_old_rule
    for f in $(energy_files); do chmod 0400 "$f"; done
    old=
    if [ -f "$CONF" ]; then
        old=$(sed -n 's/^# previous: \(-*[0-9]*\)$/\1/p' "$CONF")
        rm -f "$CONF"
    fi
    if [ -n "$old" ]; then
        echo "$old" > "$PARANOID" || die "couldn't set $PARANOID"
    else
        echo "previous perf_event_paranoid unknown; reboot to return to the system default"
    fi
    status
}

case ${1:-} in
    '') enable ;;
    --status) status ;;
    --remove) remove ;;
    -h|--help) sed -n '2,6p' "$0" | sed 's/^# \{0,1\}//' ;;
    *) sed -n '2,6p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2 ;;
esac
