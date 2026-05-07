#!/bin/bash
set -e

# Prevent Git Bash (MSYS2) on Windows from converting Unix paths in Docker volume mounts
export MSYS_NO_PATHCONV=1

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
VERSION=$(cat "$REPO_ROOT/VERSION" 2>/dev/null || echo "unknown")
echo "OpenCode Setup v${VERSION}"

# Windows (Git Bash) typically has "python" not "python3"
if command -v python3 >/dev/null 2>&1; then
  PYTHON=python3
elif command -v python >/dev/null 2>&1; then
  PYTHON=python
else
  echo "Error: Python is not installed or not on PATH."
  echo "Install Python 3 from https://www.python.org/downloads/"
  exit 1
fi

TMPDIR="$(mktemp -d)"
trap 'rm -rf "$TMPDIR"' EXIT

mkdir -p "$TMPDIR/.local/share/opencode"

docker run --rm \
  -v opencode-data:/data \
  -v "$TMPDIR/.local/share/opencode:/out" \
  ubuntu:latest \
  sh -c 'cp /data/opencode.db /out/opencode.db 2>/dev/null || { echo "Error: No OpenCode database found in the Docker volume."; exit 1; }; cp /data/opencode.db-wal /out/opencode.db-wal 2>/dev/null; cp /data/opencode.db-shm /out/opencode.db-shm 2>/dev/null; true'

HOME="$TMPDIR" $PYTHON "$SCRIPT_DIR/export_sessions.py"
