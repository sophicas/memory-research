#!/usr/bin/env bash
# Restore both approved archive digests into a new, private scratch directory.
set -euo pipefail
umask 077
out="${1:?new scratch path required}"
key="${MEMORY_KEY_FILE:-$HOME/.memory-research-artifact-key}"
test -s "$key"
mkdir "$out"
restore() {
  local dir="$out/$1"
  mkdir "$dir"
  gh api "repos/sophicas/memory-research/actions/artifacts/$2/zip" > "$dir/archive.zip"
  printf '%s  %s\n' "$3" "$dir/archive.zip" | sha256sum -c -
  unzip -p "$dir/archive.zip" cn.tgz.gpg | gpg --batch --pinentry-mode loopback \
    --passphrase-file "$key" --decrypt | tar -xzf - -C "$dir"
}
restore 2010 18389158704 59593dc4674b0dbf53c1c819e91af61280a9ca5a8876485e5f7cbbdbca4b6142
restore 2017 18389454845 6e4af60e3511e53eb4c14124eddc2c2701afa96b52d5b5babd709f58839d8bae
