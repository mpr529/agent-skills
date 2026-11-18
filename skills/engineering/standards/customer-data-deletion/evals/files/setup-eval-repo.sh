#!/usr/bin/env bash
# Check out a repo at the parent commit of a reference PR so an eval run starts
# from the same state the original author did.
#
# Usage: setup-eval-repo.sh <owner/repo> <base_sha> <dest_dir>
#
# The remote is removed after checkout so the run can't read the merged answer
# from origin.
set -euo pipefail

if [[ $# -ne 3 ]]; then
  echo "usage: $0 <owner/repo> <base_sha> <dest_dir>" >&2
  exit 2
fi

repo="$1"
sha="$2"
dest="$3"

if [[ -e "$dest" ]]; then
  echo "error: $dest already exists" >&2
  exit 1
fi

mkdir -p "$dest"
git -C "$dest" init -q
git -C "$dest" remote add origin "git@github.com:${repo}.git"
git -C "$dest" fetch -q --depth 1 origin "$sha"
git -C "$dest" checkout -q --detach FETCH_HEAD
git -C "$dest" remote remove origin
echo "checked out ${repo}@${sha} into ${dest}"
