# ──────────────────────────────────────────────────────────────
# Project Ivy — Fellow Environment Dockerfile
# ──────────────────────────────────────────────────────────────
# This file defines the Docker environment for your task.
#
# HOW TO USE:
#   1. Copy this template:  cp Dockerfile.template Dockerfile
#   2. Add any dependencies your task needs (see examples below)
#   3. Build your image:    docker build -t opencode-task .
#   4. Run as usual:        ./scripts/start.sh
#      (start.sh auto-detects your custom image)
#
# If your task needs NO extra dependencies, just copy the file
# as-is — the base image already has OpenCode + LiteLLM config.
# ──────────────────────────────────────────────────────────────

FROM mohammedmhs/opencode-fellow
# ⚠️ Do NOT change the FROM line above — it includes OpenCode + Ubuntu 22.04.
#    Do NOT add another FROM line. Only add RUN commands below.

# ── Add task-specific dependencies below this line ───────────

RUN apt-get update && apt-get install -y python3 python3-pip git
RUN pip install pytest requests