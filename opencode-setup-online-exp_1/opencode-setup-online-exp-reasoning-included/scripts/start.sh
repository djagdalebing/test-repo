#!/bin/bash
set -e

# Prevent Git Bash (MSYS2) on Windows from converting Unix paths in Docker volume mounts
export MSYS_NO_PATHCONV=1

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
VERSION=$(cat "$REPO_ROOT/VERSION" 2>/dev/null || echo "unknown")
echo "OpenCode Setup v${VERSION}"
source "$REPO_ROOT/.env"

if [ -z "$LITELLM_API_KEY" ]; then
  echo "Error: Update your API key in .env first."
  exit 1
fi

# Clean workspace to prevent cross-model contamination
if [ "$1" = "--no-clean" ]; then
  echo "Skipping workspace clean (--no-clean flag)."
else
  bash "$SCRIPT_DIR/clean.sh"
fi
mkdir -p "$REPO_ROOT/workspace"

# Strip UTF-8 BOM from opencode.json if present (Windows editors add this silently)
CONFIG="$REPO_ROOT/opencode.json"
if [ -f "$CONFIG" ] && [ "$(head -c3 "$CONFIG" | od -An -tx1 | tr -d ' ')" = "efbbbf" ]; then
  echo "Warning: BOM detected in opencode.json — stripping it."
  tail -c +4 "$CONFIG" > "$CONFIG.tmp" && mv "$CONFIG.tmp" "$CONFIG"
fi

# Use custom image if it exists, otherwise fall back to base image
if docker image inspect opencode-task >/dev/null 2>&1; then
  IMAGE="opencode-task"
  echo "Using custom image: opencode-task"
elif docker image inspect my-task-image >/dev/null 2>&1; then
  IMAGE="my-task-image"
  echo "Using custom image: my-task-image"
else
  IMAGE="mohammedmhs/opencode-fellow"
  echo "Using base image: mohammedmhs/opencode-fellow"
fi

docker run --rm -it \
  -e LITELLM_API_KEY="$LITELLM_API_KEY" \
  -v "$REPO_ROOT/workspace:/workspace" \
  -v "$REPO_ROOT/opencode.json:/workspace/opencode.json:ro" \
  -v opencode-data:/root/.local/share/opencode \
  "$IMAGE"
