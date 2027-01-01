#!/usr/bin/env bash
# Verified Eurostat 854232XX extension from Actions 53118916360.
set -euo pipefail
umask 077
out="${1:?new scratch directory required}"
key="${MEMORY_KEY_FILE:-$HOME/.memory-research-artifact-key}"
test -s "$key"
mkdir "$out"
restore() {
  gh api "repos/sophicas/memory-research/actions/artifacts/$1/zip" > "$out/$1.zip"
  printf '%s  %s\n' "$2" "$out/$1.zip" | sha256sum -c -
}
restore 18393750493 9bd742ef2b5e18d52c725b41644dfc761f73e290af146507bbc84505b94a505b
restore 18393735934 f78dc0d9455be16bab09aa6c37e6118df663cb9ee756b72a669de9a544ecdf6b
unzip -p "$out/18393750493.zip" xx-review.json > "$out/xx-review.json"
unzip -p "$out/18393735934.zip" xx.gpg | gpg --batch --pinentry-mode loopback --passphrase-file "$key" --decrypt > "$out/xx.parquet"
