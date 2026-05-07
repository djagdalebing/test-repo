#!/bin/bash
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

echo "Cleaning workspace..."
rm -rf "$REPO_ROOT/workspace"
mkdir -p "$REPO_ROOT/workspace"

# Re-seed if a seed directory exists
if [ -d "$REPO_ROOT/seed" ]; then
  cp -a "$REPO_ROOT/seed/." "$REPO_ROOT/workspace/"
  echo "Seeded workspace from seed/ directory."
fi

# Always start with a fresh git repo so every model run shows only its own changes
rm -rf "$REPO_ROOT/workspace/.git"
git -C "$REPO_ROOT/workspace" init -q
git -C "$REPO_ROOT/workspace" add -A
git -C "$REPO_ROOT/workspace" commit -q -m "initial state" --allow-empty
echo "Git tracking initialized in workspace/."

echo "Workspace is clean and ready for a new model run."
