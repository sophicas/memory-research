#!/usr/bin/env bash
# Run from the populated deployment checkout. Prints a fresh bundle path.
set -euo pipefail
umask 077
run=${1:?Supply a successful release run ID}
[[ "$run" =~ ^[0-9]+$ ]]
repo=sophicas/memory-research
key=${MEMORY_KEY_FILE:-$HOME/.memory-research-artifact-key}
test -s "$key"
test "$(git branch --show-current)" = main
test "$(gh api "repos/$repo/actions/runs/$run" --jq '[.head_branch,.path,.event,.conclusion,.head_sha]|join(" ")')" = "main .github/workflows/data.yml workflow_dispatch success $(git rev-parse HEAD)"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
gh run download "$run" --repo "$repo" --name dashboard-data --dir "$tmp"
gpg --batch --pinentry-mode loopback --passphrase-file "$key" --output "$tmp/data.tgz" --decrypt "$tmp/ready.tar.gz.gpg"
mkdir "$tmp/source"
git archive HEAD | tar -x -C "$tmp/source"
mkdir "$tmp/source/data"
tar -xzf "$tmp/data.tgz" -C "$tmp/source/data"
for part in snapshots history cn8; do
  test -d "data/$part"
  ln -s "$PWD/data/$part" "$tmp/source/data/$part"
done
out=$(mktemp -d)/bundle
python3 "$tmp/source/scripts/prepare_cloud_run_bundle.py" --source "$tmp/source" --output "$out" >&2
cp -a "${MEMORY_VENDOR:-/tmp/memory-intel-cloudrun-bundle/vendor}" "$out/vendor"
printf '%s\n' "$out"
