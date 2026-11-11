#!/bin/sh
# Stages an eval fixture repo in a scratch directory.
#
# Fixtures store agent guidance files under a ".fixture" suffix (for example
# AGENTS.md.fixture) because their contents are deliberately wrong, and agents
# working in agent-skills must not auto-load them. This copies the fixture,
# restores the real file names, and commits the result so graders can diff
# what a run changed.
#
# Usage: sh stage-fixture.sh <fixture-name> <dest-dir>
set -eu

if [ "$#" -ne 2 ]; then
  echo "usage: $0 <fixture-name> <dest-dir>" >&2
  exit 2
fi

case "$1" in
  "" | */* | *..* | .*)
    echo "invalid fixture name: $1" >&2
    exit 2
    ;;
esac

script_dir="$(cd "$(dirname "$0")" && pwd -P)"
src="$script_dir/$1"
dest="$2"

if [ ! -d "$src" ]; then
  echo "fixture not found: $src" >&2
  exit 1
fi
src="$(realpath "$src")"
case "$src" in
  "$script_dir"/*) ;;
  *)
    echo "fixture resolves outside $script_dir: $src" >&2
    exit 1
    ;;
esac
if [ -e "$dest" ] && [ -n "$(ls -A "$dest")" ]; then
  echo "destination is not empty: $dest" >&2
  exit 1
fi

mkdir -p "$dest"
cp -R "$src/." "$dest/"

find "$dest" -name '*.fixture' | while read -r file; do
  mv "$file" "${file%.fixture}"
done

cd "$dest"
git init -q
git add -A
git -c user.name=eval-fixture -c user.email=eval-fixture@example.invalid commit -qm "Initial fixture"
echo "Staged $1 at $dest"
