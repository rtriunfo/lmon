#!/bin/sh
# release.sh - cut a new lmon release: bump VERSION in src/lmon/__init__.py,
# update CHANGELOG.md, commit, tag vX.Y.Z and push.
#
#   ./release.sh patch          1.0.0 -> 1.0.1
#   ./release.sh minor          1.0.0 -> 1.1.0
#   ./release.sh major          1.0.0 -> 2.0.0
#   ./release.sh 1.4.0          an exact version
#
# Release notes come from the "## [Unreleased]" section of CHANGELOG.md. If
# that section is empty, the commit subjects since the last tag are used.

usage() {
    cat <<EOF
usage: ./release.sh patch|minor|major|X.Y.Z [--dry-run] [--yes] [--no-push]

  --dry-run  show what would happen and change nothing
  --yes      don't open the editor or ask for confirmation
  --no-push  commit and tag locally, but don't push
EOF
}

die() {
    echo "release.sh: $*" >&2
    exit 1
}

main() {
    set -eu
    bump=
    dry=0
    yes=0
    push=1
    while [ $# -gt 0 ]; do
        case $1 in
            patch|minor|major) bump=$1 ;;
            [0-9]*.[0-9]*.[0-9]*) bump=$1 ;;
            --dry-run) dry=1 ;;
            --yes|-y) yes=1 ;;
            --no-push) push=0 ;;
            -h|--help) usage; exit 0 ;;
            *) usage >&2; exit 2 ;;
        esac
        shift
    done
    [ -n "$bump" ] || { usage >&2; exit 2; }

    cd "$(dirname "$0")"
    git rev-parse --verify -q HEAD >/dev/null || die "not a git checkout with commits"

    # ---- checks
    branch=$(git symbolic-ref --short -q HEAD || true)
    [ "$branch" = main ] || die "releases are cut from main (you are on '${branch:-a detached HEAD}')"
    git diff --quiet && git diff --cached --quiet \
        || die "you have uncommitted changes; commit or stash them first"
    if git rev-parse -q --verify '@{u}' >/dev/null 2>&1; then
        git fetch -q || die "git fetch failed"
        behind=$(git rev-list --count 'HEAD..@{u}')
        [ "$behind" = 0 ] || die "main is $behind commit(s) behind its remote; git pull first"
    fi

    vfile=src/lmon/__init__.py
    cur=$(sed -n "s/^VERSION = '\([0-9]*\.[0-9]*\.[0-9]*\)'.*/\1/p" "$vfile")
    [ -n "$cur" ] || die "no VERSION = 'X.Y.Z' line in $vfile"
    IFS=. read -r ma mi pa <<EOF
$cur
EOF
    case $bump in
        patch) new="$ma.$mi.$((pa + 1))" ;;
        minor) new="$ma.$((mi + 1)).0" ;;
        major) new="$((ma + 1)).0.0" ;;
        *)
            echo "$bump" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || die "'$bump' is not a version like 1.2.3"
            new=$bump
            hi=$(printf '%s\n%s\n' "$cur" "$new" | sort -V | tail -n1)
            [ "$new" != "$cur" ] && [ "$hi" = "$new" ] || die "$new is not newer than the current $cur"
            ;;
    esac
    tag="v$new"
    git rev-parse -q --verify "refs/tags/$tag" >/dev/null && die "tag $tag already exists"
    if git remote get-url origin >/dev/null 2>&1 && \
       [ -n "$(git ls-remote --tags origin "refs/tags/$tag" 2>/dev/null)" ]; then
        die "tag $tag already exists on origin"
    fi

    # ---- release notes
    notes=$(mktemp)
    trap 'rm -f "$notes"' EXIT
    awk '/^## \[Unreleased\]/ {on=1; next} on && /^## \[/ {exit} on {print}' CHANGELOG.md \
        | sed -e '/./,$!d' > "$notes"   # drop leading blank lines
    if ! grep -q '[^[:space:]]' "$notes"; then
        last=$(git describe --tags --abbrev=0 2>/dev/null || true)
        range=${last:+$last..}HEAD
        git log --no-merges --format='- %s' "$range" | grep -v '^- Release ' > "$notes" || true
        grep -q . "$notes" || die "nothing to release: no commits since ${last:-the start} and no Unreleased notes"
        src="commit subjects since ${last:-the first commit}"
    else
        src="the Unreleased section of CHANGELOG.md"
    fi
    # Trim trailing blank lines.
    sed -e ':a' -e '/^[[:space:]]*$/{$d;N;ba' -e '}' "$notes" > "$notes.t" && mv "$notes.t" "$notes"

    date=$(date +%Y-%m-%d)
    echo "Releasing lmon $cur -> $new ($tag), notes from $src:"
    echo
    sed 's/^/    /' "$notes"
    echo
    if [ "$dry" = 1 ]; then
        echo "dry run: nothing changed."
        [ "$push" = 1 ] && echo "would commit 'Release $new', tag $tag and push to origin." \
                        || echo "would commit 'Release $new' and tag $tag locally."
        exit 0
    fi

    # ---- write VERSION and CHANGELOG.md
    url=$(git remote get-url origin 2>/dev/null | sed -e 's#^git@github.com:#https://github.com/#' -e 's#\.git$##' || true)
    sed "s/^VERSION = '[0-9]*\.[0-9]*\.[0-9]*'/VERSION = '$new'/" "$vfile" > "$vfile.tmp"
    cat "$vfile.tmp" > "$vfile" && rm -f "$vfile.tmp"   # keep the file's mode
    awk -v ver="$new" -v date="$date" -v notes="$notes" -v url="$url" '
        function emit_notes(   l) { while ((getline l < notes) > 0) print l; close(notes) }
        /^## \[Unreleased\]/ && !done {
            print; print ""; print "## [" ver "] - " date; print ""; emit_notes(); print ""
            skip = 1; done = 1; next
        }
        skip && /^## \[/ { skip = 0 }
        skip { next }
        /^\[[0-9]+\.[0-9]+\.[0-9]+\]: / && !linked && url != "" {
            print "[" ver "]: " url "/releases/tag/v" ver; linked = 1
        }
        { print }
        END {
            if (!done) exit 3
            if (!linked && url != "") print "[" ver "]: " url "/releases/tag/v" ver
        }' CHANGELOG.md > CHANGELOG.md.tmp \
        || { rm -f CHANGELOG.md.tmp; git checkout -- "$vfile"; die "CHANGELOG.md has no '## [Unreleased]' heading"; }
    mv CHANGELOG.md.tmp CHANGELOG.md

    restore() { git checkout -- "$vfile" CHANGELOG.md; }
    if [ "$yes" = 0 ] && [ -t 0 ]; then
        "${VISUAL:-${EDITOR:-vi}}" CHANGELOG.md || { restore; die "editor failed; nothing released"; }
        printf 'Commit, tag %s%s? [y/N] ' "$tag" "$( [ "$push" = 1 ] && echo ' and push' )"
        read -r answer
        case $answer in
            y|Y|yes) ;;
            *) restore; echo "cancelled; nothing released."; exit 1 ;;
        esac
    fi

    # ---- commit, tag, push
    git add "$vfile" CHANGELOG.md
    git commit -q -m "Release $new"
    { echo "lmon $new"; echo; cat "$notes"; } | git tag -a "$tag" -F -
    echo "committed 'Release $new' and tagged $tag"
    if [ "$push" = 1 ]; then
        git push -q --follow-tags origin main
        echo "pushed to origin"
    else
        echo "not pushed; run: git push --follow-tags"
    fi
    echo "update this machine with: ./install.sh"
}

main "$@"
