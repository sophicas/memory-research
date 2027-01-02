#!/usr/bin/env bash
# Run on the deployment VM. Produces a fresh bundle only, never changes live state.
set -euo pipefail
umask 077
live=$(realpath -e "${1:?Path of the retained 00044 bundle}")
commit=${2:?Full reviewed commit required}
test "$(git branch --show-current)" = main
test "$(git rev-parse HEAD)" = "$commit"
test -d "$live/vendor"
for pair in history:v20261231_013205 cn8:v20270101_084147_cn national:v20261231_075853; do
  test "$(cat "$live/data/${pair%:*}/active.txt")" = "${pair#*:}"
done
key=${MEMORY_KEY_FILE:-$HOME/.memory-research-artifact-key}
test -s "$key"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
mkdir "$tmp/source"
git archive "$commit" | tar -x -C "$tmp/source"
gh api repos/sophicas/memory-research/actions/artifacts/18395829438/zip > "$tmp/jp.zip"
echo "a7dbe3e8416777e41574ca0d90442bf0025b98c4976533f82239bc9212215d1f  $tmp/jp.zip" | sha256sum -c - >&2
unzip -p "$tmp/jp.zip" extension.tgz.gpg | gpg --batch --pinentry-mode loopback \
  --passphrase-file "$key" --decrypt | tar -xzf - -C "$tmp"
bash "$tmp/source/scripts/restore_xx.sh" "$tmp/xx" >&2
(
  cd "$tmp/source"
  export PYTHONPATH="$PWD/src"
  python3 -m scripts.stage_japan "$live/data" "$tmp/extension" "$tmp/staged"
  mv "$tmp/staged" "$PWD/data"
  for part in cn8 snapshots disclosures context policy; do
    ln -s "$live/data/$part" "data/$part"
  done
  python3 scripts/prepare_cloud_run_bundle.py --source "$PWD" --output "$tmp/bundle" --prepare-history
  python3 -m scripts.stage_xx "$tmp/bundle/data" "$tmp/xx"
  mv "$tmp/bundle/data/cn8/v20270101_084147_cn" "$tmp/retained-cn8"
  python3 -c 'from scripts.prepare_cloud_run_bundle import refresh_bundle_overview, Path; import sys; refresh_bundle_overview(Path(sys.argv[1]))' "$tmp/bundle"
  python3 -c 'from scripts.stage_japan import smoke, Path, sys; smoke(Path(sys.argv[1]), combined=True)' "$tmp/bundle/data"
  python3 -c 'from scripts.prepare_cloud_run_bundle import verify_staged_bundle, Path; import sys; verify_staged_bundle(Path(sys.argv[1]), require_overview=True)' "$tmp/bundle"
) >&2
for part in snapshots disclosures context policy; do
  diff -qr "$live/data/$part" "$tmp/bundle/data/$part" >&2
done
diff -qr --exclude=prepared "$live/data/history" "$tmp/bundle/data/history" >&2
cp -a "$live/vendor" "$tmp/bundle/vendor"
out=$(mktemp -d)/bundle
mv "$tmp/bundle" "$out"
printf '%s\n' "$out"
