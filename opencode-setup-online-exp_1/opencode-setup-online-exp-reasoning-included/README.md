# Fellow Setup Guide

This guide gets you up and running with OpenCode for the model-blind evaluation. The recommended approach uses Docker so you don't need to install any dependencies on your machine.

## Prerequisites

- **Docker Desktop** installed and running ([download here](https://www.docker.com/products/docker-desktop/))
- **Python 3** (needed for exporting sessions — macOS and most Linux distros include it; Windows users can [download here](https://www.python.org/downloads/))
- A **virtual key** (`sk-...`) provided by the operator
- One of: **macOS**, **Linux**, or **Windows 10/11**

> **Windows users:** Use **Git Bash** (included with [Git for Windows](https://gitforwindows.org/)) for all commands in this guide. CMD and PowerShell are not supported.

## Quick Start

### 1. Pull the base Docker image

You only need to do this once:

```bash
docker pull mohammedmhs/opencode-fellow
```

### 2. Build your environment (Dockerfile)

Copy the provided template and add any dependencies your task needs:

```bash
cp Dockerfile.template Dockerfile
```

Edit the `Dockerfile` to add task-specific packages. For example, if your task needs Python and pytest:

```dockerfile
FROM mohammedmhs/opencode-fellow
RUN apt-get update && apt-get install -y python3 python3-pip git
RUN pip install pytest requests
```

If your task needs **no extra dependencies**, copy the template as-is — no edits required.

Then build your custom image:

```bash
docker build -t opencode-task .
```

> **Note:** You only need to rebuild if you change the Dockerfile. The scripts auto-detect your custom image and use it instead of the base image.

### 3. Add your API key

Copy the example env file and fill in your key:

```bash
cp .env.example .env
```

Then open `.env` and replace `sk-paste-your-key-here` with the key you were given:

```
LITELLM_API_KEY=sk-your-actual-key
```

This is the **only file you need to edit**. When you receive a new key for a new task, update it here.

### 4. Start a task

Open your terminal, `cd` into the project you want to work on, and run:

```bash
./scripts/start.sh
```

> **Windows / permission error?** Run `bash scripts/start.sh` instead.

OpenCode works inside an isolated `workspace/` folder — all files it creates or modifies go there. If your task involves an existing codebase, place those files in a `seed/` folder first — they will be copied into `workspace/` automatically each time you start. The first time you run OpenCode, you'll see a one-time database migration message — this is normal.

If everything is set up correctly, you should see a TUI that looks like this:

![OpenCode TUI](opencode-tui.png)

### 5. Work in your IDE alongside OpenCode

Files created or modified by OpenCode appear in the `workspace/` folder in real time:

1. Open the `workspace/` folder in your IDE (VS Code, Cursor, etc.)
2. You'll see all files that OpenCode creates or modifies as they happen
3. Use your IDE normally to browse, search, and review code

**Testing code while the session is running:** Open a second terminal, `cd` into the `workspace/` folder, and run commands there (e.g., `python tictactoe.py`, `open index.html`). Keep the OpenCode session running in the first terminal — there is no need to exit and restart just to test.

**Reviewing model changes:** The `workspace/` folder has its own git repo initialized automatically. After a model finishes (or while it's working), `cd` into `workspace/` and use standard git commands to see what changed:

```bash
cd workspace
git status          # new / modified / deleted files
git diff            # line-by-line changes
git diff --stat     # quick summary
```

### 6. Export sessions when done

After finishing a task, export your trajectories:

```bash
./scripts/export.sh
```

> **Windows / permission error?** Run `bash scripts/export.sh` instead.

The exporter is interactive: you'll see a numbered list of sessions, then enter `1,3` style selections or `all`.

Output location: `trajectories/opencode-trajectories/`

## Seeding a Starting Codebase

If your task involves working on an existing codebase (e.g., fixing a bug or adding a feature), place those files in a `seed/` folder before you start:

```bash
# Example: clone a repo as your seed
git clone https://github.com/example/repo.git seed

# Or copy files manually
mkdir seed
cp -r /path/to/starter/files/* seed/
```

Every time `./scripts/start.sh` runs, `seed/` is copied into `workspace/` after the wipe. This guarantees both models start from the exact same baseline. The `seed/` folder itself is never modified.

If your task is "build from scratch" (no starting code), you don't need a `seed/` folder — just skip this step.

## Switching Models

You have access to two model aliases. You will **not** know which real model is behind each one.

| Alias     | Display Name in OpenCode |
| --------- | ------------------------ |
| `model_A` | Model A (default)        |
| `model_B` | Model B                  |

Use `/models` within the OpenCode TUI to switch between them.

## Resetting Between Model Runs

The `workspace/` folder is **automatically wiped** each time you run `./scripts/start.sh`. Any files created by a previous model run are removed so the next model starts from a clean slate. If you have a `seed/` folder, its contents are copied back in after the wipe. Git tracking is re-initialized so you can always see what the new model changed. Your `.env`, `Dockerfile`, `seed/`, scripts, and exported trajectories are never touched.

A typical workflow looks like:

```bash
# 1. Work with Model A
./scripts/start.sh
# ... complete the task ...
./scripts/export.sh

# 2. No manual cleanup needed — start.sh handles it automatically

# 3. Work with Model B
./scripts/start.sh
# ... complete the task ...
./scripts/export.sh
```

If you need to resume a previous session without cleaning (keeps all existing files in `workspace/` and skips re-seeding):

```bash
./scripts/start.sh --no-clean
```

You can also clean manually at any time:

```bash
./scripts/clean.sh
```

## Exiting and Restarting

- To exit OpenCode, type `/quit` or press Ctrl+C
- To **continue where you left off** with the same model, restart with the `--no-clean` flag — this preserves all files in `workspace/` and skips re-seeding:

```bash
./scripts/start.sh --no-clean
```

- To start a **fresh run** (e.g., switching to a different model), just run `./scripts/start.sh` normally — the workspace is wiped automatically

## Troubleshooting

| Problem | Fix |
| --- | --- |
| `permission denied: ./scripts/start.sh` | Run `bash scripts/start.sh` instead |
| `permission denied: ./scripts/export.sh` | Run `bash scripts/export.sh` instead |
| `Error: Update your API key` | Edit `.env` with your actual key |
| `command not found: docker` | Install [Docker Desktop](https://www.docker.com/products/docker-desktop/) and make sure it's running |
| 401 error when using OpenCode | Your key is invalid or expired — contact the operator for a new one |

## Rules

- **Do not** attempt to identify which real model is behind each alias.
- **Do not** share your key with other fellows.
- You will receive a **new key** for each task.
