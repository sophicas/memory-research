#!/usr/bin/env bash
# Usage from the verified main checkout: bash scripts/stage_national.sh /path/to/live/bundle
# Copies only national data from the audited artifact. Never deploys or edits the live bundle.
set -euo pipefail
umask 077
live=$(realpath -e "${1:?Provide the existing production bundle}")
test "$(git branch --show-current)" = main
git diff --quiet HEAD -- scripts src frontend/dist
test -d "$live/vendor"
for pair in history:v20261231_013205 cn8:v20261231_012929_cn national:v20261231_022622; do
  test "$(cat "$live/data/${pair%:*}/active.txt")" = "${pair#*:}"
done
test -s "$live/data/disclosures/active.json"
test -s "$live/data/snapshots/last_good.pointer"
test -s "$live/data/context/active.txt"
test -s "$live/data/policy/active.txt"
key=${MEMORY_KEY_FILE:-$HOME/.memory-research-artifact-key}
test -s "$key"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
gh run download 52927446283 --repo sophicas/memory-research --name dashboard-data -D "$tmp"
gpg --batch --pinentry-mode loopback --passphrase-file "$key" --output "$tmp/data.tgz" --decrypt "$tmp/ready.tar.gz.gpg"
printf '%s  %s\n' 0e799e8038c2287f7a6996df3c70871d085067b61fadd400340f58b6060384e9 "$tmp/data.tgz" | sha256sum -c - >&2
mkdir "$tmp/source"
git archive HEAD | tar -x -C "$tmp/source"
mkdir "$tmp/source/data"
tar -xzf "$tmp/data.tgz" -C "$tmp/source/data" national/active.txt --wildcards 'national/v*/*'
for part in history cn8 snapshots disclosures context policy; do
  ln -s "$live/data/$part" "$tmp/source/data/$part"
done
python3 "$tmp/source/scripts/prepare_cloud_run_bundle.py" --prepare-history --source "$tmp/source" --output "$tmp/bundle" >&2
python3 "$tmp/source/scripts/verify_national_release.py" "$live/data" "$tmp/bundle/data" >&2
for part in snapshots disclosures context policy cn8; do
  diff -qr "$live/data/$part" "$tmp/bundle/data/$part" >&2
done
diff -qr --exclude=prepared "$live/data/history" "$tmp/bundle/data/history" >&2
cp -a "$live/vendor" "$tmp/bundle/vendor"
out=$(mktemp -d)/bundle
mv "$tmp/bundle" "$out"
printf '%s\n' "$out"
