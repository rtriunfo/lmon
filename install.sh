#!/bin/sh
# install.sh - install or update lmon from this checkout.
#
# It bundles the package in src/lmon into one executable file (build.py) and
# installs that file as lmon.
#
#   ./install.sh            install or update ~/.local/bin/lmon
#   ./install.sh --pull     git pull first, then install
#   ./install.sh --uninstall
#
# The body runs inside main() so the shell has read the whole script before it
# starts: --pull may replace this file while it is running.

usage() {
    cat <<EOF
usage: ./install.sh [--pull] [--dir DIR] [--uninstall]

  --pull       run 'git pull --ff-only' in this checkout before installing
  --dir DIR    install into DIR (default: \$LMON_DIR, else ~/.local/bin)
  --uninstall  remove the installed lmon and exit
EOF
}

die() {
    echo "install.sh: $*" >&2
    exit 1
}

main() {
    set -eu
    here=$(cd "$(dirname "$0")" && pwd)
    dir=${LMON_DIR:-$HOME/.local/bin}
    pull=0
    uninstall=0
    while [ $# -gt 0 ]; do
        case $1 in
            --pull) pull=1 ;;
            --dir) [ $# -ge 2 ] || { usage >&2; exit 2; }; dir=$2; shift ;;
            --dir=*) dir=${1#--dir=} ;;
            --uninstall) uninstall=1 ;;
            -h|--help) usage; exit 0 ;;
            *) usage >&2; exit 2 ;;
        esac
        shift
    done
    dest=$dir/lmon

    if [ "$uninstall" = 1 ]; then
        if [ -e "$dest" ]; then
            rm -f "$dest"
            echo "removed $dest"
        else
            echo "lmon is not installed in $dir"
        fi
        exit 0
    fi

    command -v python3 >/dev/null 2>&1 || die "python3 not found"
    python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' \
        || die "lmon needs Python 3.8 or newer"

    isgit=0
    if command -v git >/dev/null 2>&1 && git -C "$here" rev-parse --verify -q HEAD >/dev/null 2>&1; then
        isgit=1
    fi
    if [ "$pull" = 1 ]; then
        [ "$isgit" = 1 ] || die "--pull needs a git checkout"
        git -C "$here" pull --ff-only
    fi

    # Stamp the commit into the installed copy, so 'lmon --version' says what is installed.
    build=
    if [ "$isgit" = 1 ]; then
        build=$(git -C "$here" rev-parse --short HEAD)
        [ -z "$(git -C "$here" status --porcelain -- src build.py)" ] || build="$build-dirty"
    fi

    # Bundle src/lmon into one executable file (see build.py).
    mkdir -p "$dir"
    tmp=$(mktemp "$dir/.lmon.XXXXXX")
    trap 'rm -f "$tmp"' EXIT
    python3 "$here/build.py" "$tmp" "$build" || die "build failed"

    # Smoke test before replacing anything.
    new=$("$tmp" --version) || die "the new lmon failed to start"
    "$tmp" --dump 54x20 >/dev/null || die "the new lmon failed to render a frame"

    old=
    if [ -e "$dest" ]; then
        if cmp -s "$tmp" "$dest"; then
            echo "$new is already installed in $dir"
            exit 0
        fi
        old=$("$dest" --version 2>/dev/null) || old="lmon (version unknown)"
    fi

    mv -f "$tmp" "$dest"   # atomic replace; a running lmon keeps its old copy
    trap - EXIT
    if [ -n "$old" ]; then
        echo "updated $old -> $new"
    else
        echo "installed $new"
    fi
    echo "  $dest"

    case ":$PATH:" in
        *":$dir:"*) ;;
        *) echo "note: $dir is not on your PATH; add it in your shell profile:"
           echo "  export PATH=\"$dir:\$PATH\"" ;;
    esac
}

main "$@"
