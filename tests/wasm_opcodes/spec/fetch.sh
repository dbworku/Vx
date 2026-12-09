#!/usr/bin/env bash
# Fetch the source snapshots used to generate the inventory and specification cases.
set -euo pipefail
cd "$(dirname "$0")"
fetch_revision() {
  local dir=$1 repo=$2 revision=$3
  if [[ ! -d $dir/.git ]]; then
    git init -q "$dir"
    git -C "$dir" fetch --depth=1 "https://github.com/WebAssembly/$repo.git" "$revision"
    git -C "$dir" checkout --quiet --detach FETCH_HEAD
  fi
  [[ $(git -C "$dir" rev-parse HEAD) == "$revision" ]]
}
fetch_revision standard spec 9d36019973201a19f9c9ebb0f10828b2fe2374aa
fetch_revision testsuite testsuite 9caf65f18b7769027564a44649a3c54ed7488d40
