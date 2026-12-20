#!/bin/sh
# release.sh - cut a new lmon release: bump VERSION in src/lmon/__init__.py,
# update CHANGELOG.md, commit, tag vX.Y.Z, push, and publish a GitHub release
# (notes from the changelog, the built lmon attached) when gh is logged in, and
# bump the Homebrew formula when a tap checkout is next to this one.
#
#   ./release.sh patch          1.0.0 -> 1.0.1
#   ./release.sh minor          1.0.0 -> 1.1.0
#   ./release.sh major          1.0.0 -> 2.0.0
#   ./release.sh 1.4.0          an exact version
#   ./release.sh --github v1.2.0  publish the GitHub release for an existing tag
#   ./release.sh --brew v1.2.0    update the Homebrew tap's formula for a tag
#
# Release notes come from the "## [Unreleased]" section of CHANGELOG.md. If
# that section is empty, the commit subjects since the last tag are used.

usage() {
    cat <<EOF
usage: ./release.sh patch|minor|major|X.Y.Z [--dry-run] [--yes] [--no-push]
       ./release.sh --github vX.Y.Z
       ./release.sh --brew vX.Y.Z

  --dry-run  show what would happen and change nothing
  --yes      don't open the editor or ask for confirmation
  --no-push  commit and tag locally, but don't push
  --github   only publish the GitHub release for an already pushed tag,
             with that version's CHANGELOG.md section as notes
  --brew     only point the Homebrew formula in the tap checkout
             (\$LMON_TAP, default ../homebrew-lmon) at an existing tag
EOF
}

die() {
    echo "release.sh: $*" >&2
    exit 1
}

# gh_release TAG VERSION NOTES_FILE - publish a GitHub release for a pushed tag,
# with the built zipapp attached as "lmon". Skipped (with a hint) without gh.
on_github() {
    case $(git remote get-url origin 2>/dev/null) in
        *github.com[:/]*) return 0 ;;
        *) return 1 ;;
    esac
}

gh_release() {
    on_github || { echo "origin is not on GitHub; no GitHub release"; return 0; }
    if ! command -v gh >/dev/null 2>&1 || ! gh auth status >/dev/null 2>&1; then
        echo "gh not installed or not logged in; skipped the GitHub release"
        echo "  (later: gh release create $1 --title 'lmon $2' --notes-file <notes>)"
        return 0
    fi
    rdir=$(mktemp -d)
    commit=$(git rev-parse --short "$1^{commit}")
    git archive "$1" | tar -x -C "$rdir"
    if [ -f "$rdir/build.py" ]; then
        python3 "$rdir/build.py" "$rdir/lmon.out" "$commit" >/dev/null
    else
        cp "$rdir/lmon" "$rdir/lmon.out"   # before 1.1.0 lmon was one script
    fi
    mkdir "$rdir/asset" && mv "$rdir/lmon.out" "$rdir/asset/lmon" && chmod 755 "$rdir/asset/lmon"
    gh release create "$1" "$rdir/asset/lmon" --verify-tag --title "lmon $2" --notes-file "$3" \
        && echo "published GitHub release $1" \
        || echo "gh release create failed; the tag is pushed, retry by hand"
    rm -rf "$rdir"
}

# github_only vX.Y.Z - publish the release for an existing tag.
github_only() {
    set -eu
    cd "$(dirname "$0")"
    tag=$1; ver=${tag#v}
    git rev-parse -q --verify "refs/tags/$tag" >/dev/null || die "no tag $tag"
    notes=$(mktemp)
    trap 'rm -f "$notes"' EXIT
    awk -v h="## [$ver]" 'index($0, h) == 1 {on=1; next} on && /^## \[/ {exit} on {print}' CHANGELOG.md \
        | sed -e '/./,$!d' -e '/^\[[0-9.]*\]: /d' > "$notes"
    grep -q '[^[:space:]]' "$notes" || die "CHANGELOG.md has no notes for $ver"
    gh_release "$tag" "$ver" "$notes"
}

# update_tap TAG VERSION - point the Homebrew formula at the new tag. The tap is
# a checkout of rtriunfo/homebrew-lmon at $LMON_TAP (default ../homebrew-lmon);
# without one this does nothing. LMON_TARBALL_SHA skips the download (tests).
update_tap() {
    tap=${LMON_TAP:-../homebrew-lmon}
    formula=$tap/Formula/lmon.rb
    if [ ! -f "$formula" ]; then
        [ -z "${LMON_TAP:-}" ] || echo "no $formula; skipped the Homebrew formula"
        return 0
    fi
    if git -C "$tap" rev-parse -q --verify '@{u}' >/dev/null 2>&1; then
        git -C "$tap" pull -q --ff-only || { echo "git pull in $tap failed; formula not updated"; return 0; }
    fi
    old=$(sed -n 's/^ *url "\(.*\)"$/\1/p' "$formula")
    case $old in
        */archive/refs/tags/*.tar.gz) url=${old%/*}/$1.tar.gz ;;
        *) echo "no tag tarball url line in $formula; formula not updated"; return 0 ;;
    esac
    sha=${LMON_TARBALL_SHA:-}
    if [ -z "$sha" ]; then
        tgz=$(mktemp)
        if ! curl -fsSL -o "$tgz" "$url"; then
            rm -f "$tgz"; echo "couldn't download $url; formula not updated"; return 0
        fi
        sha=$(sha256sum "$tgz" | cut -d' ' -f1); rm -f "$tgz"
    fi
    # New url and sha256; drop a bottle block that belongs to another version.
    sed -e "s#^\( *url \)\".*\"\$#\1\"$url\"#" -e "s#^\( *sha256 \)\"[0-9a-f]*\"\$#\1\"$sha\"#" "$formula" \
        | awk -v keep="/lmon-$2\"" '
            /^  bottle do$/ { blk = $0 "\n"; inb = 1; next }
            inb { blk = blk $0 "\n"; if ($0 == "  end") { inb = 0; if (index(blk, keep)) printf "%s", blk; else skip = 1 }; next }
            skip && /^$/ { skip = 0; next }
            { skip = 0; print }' > "$formula.tmp" && mv "$formula.tmp" "$formula"
    if git -C "$tap" diff --quiet; then
        echo "Homebrew formula already at $1"; return 0
    fi
    git -C "$tap" commit -q -am "lmon $2" || {
        echo "committing in $tap failed (git identity?); fix it, then: ./release.sh --brew $1"
        git -C "$tap" checkout -q -- Formula/lmon.rb; return 0; }
    if git -C "$tap" rev-parse -q --verify '@{u}' >/dev/null 2>&1; then
        git -C "$tap" push -q && echo "updated the Homebrew formula to $1 and pushed the tap" \
            || echo "updated the Homebrew formula to $1; pushing the tap failed"
    else
        echo "updated the Homebrew formula to $1 (tap has no upstream; not pushed)"
    fi
}

# bottle_tap VERSION - build a bottle of the tap's lmon on this machine, attach it to
# a release lmon-VERSION of the tap repo, and add the bottle block to the formula, so
# `brew install` needs no compiler. lmon is pure Python, so one "all" bottle serves
# every Linux machine. Needs brew and gh; skipped (formula still installs from source)
# without them or when the tap isn't on GitHub.
bottle_tap() {
    tap=${LMON_TAP:-../homebrew-lmon}
    formula=$tap/Formula/lmon.rb
    [ -f "$formula" ] || return 0
    case $(git -C "$tap" remote get-url origin 2>/dev/null) in
        *github.com[:/]*) ;;
        *) return 0 ;;
    esac
    if grep -q "releases/download/lmon-$1\"" "$formula"; then
        echo "Homebrew bottle already published for $1"; return 0
    fi
    if ! command -v brew >/dev/null 2>&1 || ! command -v gh >/dev/null 2>&1; then
        echo "brew or gh missing; no Homebrew bottle (installs will build from source)"; return 0
    fi
    repo=$(git -C "$tap" remote get-url origin | sed -e 's#^git@github.com:##' -e 's#^https://github.com/##' -e 's#\.git$##')
    btap=${repo%%/*}/${repo#*/homebrew-}       # rtriunfo/homebrew-lmon -> rtriunfo/lmon
    export HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_NO_ENV_HINTS=1
    # Without the API, brew clones its own homebrew/core. On GitHub's runners that
    # copy had no python@3.15 (1.3.3 and 1.4.0 bottles failed), so use the API there.
    [ -n "${GITHUB_ACTIONS:-}" ] || export HOMEBREW_NO_INSTALL_FROM_API=1
    brew tap "$btap" >/dev/null 2>&1 || true
    bdir=$(brew --repository "$btap")
    git -C "$bdir" pull -q --ff-only || { echo "couldn't update brew's copy of $btap; no bottle"; return 0; }
    work=$(mktemp -d)
    brew uninstall --ignore-dependencies lmon >/dev/null 2>&1 || true
    if ! brew install --build-bottle "$btap/lmon" </dev/null >"$work/log" 2>&1 \
        || ! (cd "$work" && brew bottle --json --no-rebuild \
                --root-url="https://github.com/$repo/releases/download/lmon-$1" "$btap/lmon" \
                </dev/null >>"$work/log" 2>&1); then
        echo "building the Homebrew bottle failed (log: $work/log); installs will build from source"
        if [ -n "${GITHUB_ACTIONS:-}" ]; then   # the runner's /tmp is gone after the run
            echo "---- last 40 lines of the bottle log:"
            tail -n 40 "$work/log"
        fi
        echo "retry from a machine with brew: ./release.sh --brew v$1"
        return 0
    fi
    built=$(ls "$work"/lmon--"$1".*.bottle.tar.gz)
    asset=$work/lmon-$1.all.bottle.tar.gz
    cp "$built" "$asset"
    bsha=$(sha256sum "$asset" | cut -d' ' -f1)
    cellar=$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(list(d.values())[0]["bottle"].get("cellar") or "any_skip_relocation")' "$work"/*.bottle.json)
    case $cellar in /*) cellar="\"$cellar\"" ;; *) cellar=":$cellar" ;; esac
    if ! gh release create "lmon-$1" "$asset" --repo "$repo" --title "lmon $1 bottle" \
            --notes "Homebrew bottle for lmon $1 (all Linux architectures)." >/dev/null; then
        echo "uploading the bottle to $repo failed; installs will build from source"; return 0
    fi
    awk -v ver="$1" -v repo="$repo" -v sha="$bsha" -v cellar="$cellar" '
        { print }
        /^  license / && !done {
            print ""; print "  bottle do"
            print "    root_url \"https://github.com/" repo "/releases/download/lmon-" ver "\""
            print "    sha256 cellar: " cellar ", all: \"" sha "\""
            print "  end"; done = 1
        }' "$formula" > "$formula.tmp" && mv "$formula.tmp" "$formula"
    git -C "$tap" commit -q -am "lmon $1: bottle" && git -C "$tap" push -q \
        && echo "published the Homebrew bottle for $1" \
        || echo "bottle uploaded, but committing or pushing the formula failed"
    git -C "$bdir" pull -q --ff-only || true
    rm -rf "$work"
}

# brew_only vX.Y.Z - update the Homebrew formula for an existing tag.
brew_only() {
    set -eu
    cd "$(dirname "$0")"
    git rev-parse -q --verify "refs/tags/$1" >/dev/null || die "no tag $1"
    LMON_TAP=${LMON_TAP:-../homebrew-lmon} update_tap "$1" "${1#v}"
    LMON_TAP=${LMON_TAP:-../homebrew-lmon} bottle_tap "${1#v}"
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
            --github)
                [ $# -ge 2 ] || { usage >&2; exit 2; }
                github_only "$2"; exit $? ;;
            --brew)
                [ $# -ge 2 ] || { usage >&2; exit 2; }
                brew_only "$2"; exit $? ;;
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
        gh_release "$tag" "$new" "$notes"
        if on_github; then update_tap "$tag" "$new"; bottle_tap "$new"; fi
    else
        echo "not pushed; run: git push --follow-tags"
    fi
    echo "update this machine with: ./install.sh"
}

main "$@"
