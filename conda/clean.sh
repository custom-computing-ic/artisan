#!/usr/bin/env bash
set -euo pipefail

repo=$(git -C "$(dirname "${BASH_SOURCE[0]}")" rev-parse --show-toplevel)
cd "$repo"

echo "Tracked changes to discard:"
git status --short --untracked-files=no
echo "Untracked and ignored files to remove:"
git clean -ndx -e /.env
echo
read -r -p "Type CLEAN to reset to HEAD and remove these files: " answer
if [[ "$answer" != CLEAN ]]; then
    echo "Cleanup cancelled."
    exit 1
fi

git reset --hard HEAD
git clean -fdx -e /.env
