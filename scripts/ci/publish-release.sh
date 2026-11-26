#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
if [[ $# != 2 ]]; then
    echo "Usage: publish-release.sh TAG ASSET_DIRECTORY" >&2
    exit 2
fi
tag="$1"
assets="$(realpath "$2")"
: "${GH_TOKEN:?The publishing step requires GITHUB_TOKEN through GH_TOKEN}"
: "${GH_REPO:?Set GH_REPO to the owner/repository}"
python3 "$ROOT/scripts/ci/package_release.py" verify "$tag" "$assets"
metadata="$assets/churchpi-$tag-build-info.json"
commit="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["source_commit"])' "$metadata")"
remote_commit="$(gh api "repos/$GH_REPO/commits/$tag" --jq .sha)"
if [[ "$commit" != "$remote_commit" ]]; then
    echo "The remote tag no longer matches the verified source commit." >&2
    exit 1
fi
if state="$(gh release view "$tag" --json isDraft,body \
    --jq '[.isDraft, (.body | contains("<!-- churchpi-managed-release -->"))] | @tsv')"; then
    if [[ "$state" != $'true\ttrue' ]]; then
        echo "Refusing to modify a published release or an unrelated draft." >&2
        exit 1
    fi
else
    flags=()
    [[ "$tag" != *-* ]] || flags+=(--prerelease)
    gh release create "$tag" --verify-tag --draft --title "ChurchPi $tag" \
        --notes-file "$assets/RELEASE_NOTES.md" "${flags[@]}"
fi
# Only workflow-owned drafts can reach this point. Do not publish partial uploads.
gh release upload "$tag" "$assets"/* --clobber
if [[ "$tag" == *-* ]]; then
    gh release edit "$tag" --draft=false --prerelease --latest=false
else
    gh release edit "$tag" --draft=false --latest
fi
