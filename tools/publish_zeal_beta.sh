#!/usr/bin/env bash
# Run from a Zeal Git checkout. Only standard archive and fingerprint manifest
# are sent to GitHub. The private archive is never an upload argument.
set -euo pipefail
if [[ $# -ne 3 ]]; then
    echo "Usage: $0 <beta-tag> <standard.zip> <private.zip>" >&2
    exit 2
fi
tag=$1
standard=$(realpath "$2")
private=$(realpath "$3")
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
generator="$script_dir/quarmplus_beta.py"
if [[ ! -f "$generator" ]]; then generator="$script_dir/../quarmplus_beta.py"; fi
test -f "$generator"
git rev-parse --is-inside-work-tree >/dev/null
if ! git diff --quiet || ! git diff --cached --quiet; then
    echo "Commit and push the source changes used for this build first." >&2
    exit 1
fi
target=$(git rev-parse HEAD)
# Verify the requested tag doesn't already exist and avoid publishing a new
# release against a pre-existing tag pointing at a different commit.
existing=$(git ls-remote --tags https://github.com/AnarKyx01/Zeal.git "refs/tags/$tag")
if [[ -n "$existing" ]]; then
    echo "Tag $tag already exists. Use a new beta tag or manage that release explicitly." >&2
    exit 1
fi
manifest="$(dirname "$standard")/zeal-builds.json"
python3 "$generator" --tag "$tag" --standard "$standard" --private "$private" --output "$manifest"
gh release create "$tag" "$standard" "$manifest" \
    --repo AnarKyx01/Zeal --target "$target" --prerelease \
    --title "Anarky Zeal $tag" --notes "Standard compiled beta. Private-build fingerprint included for detection; no private archive distributed."
