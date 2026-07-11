#!/bin/bash
set -e

echo "=== Claude Agent Starting ==="

# Check required environment variables
for var in ANTHROPIC_API_KEY TELEGRAM_BOT_TOKEN TELEGRAM_AUTH_PASSWORD; do
    if [ -z "${!var}" ]; then
        echo "ERROR: $var is not set"
        exit 1
    fi
done

# The bot runs as the unprivileged 'node' user. This entrypoint starts as
# root only to prepare mounted volumes, then drops privileges via gosu.
APP_USER=node
APP_HOME=/home/node

SSH_DIR="$APP_HOME/.ssh"
SSH_KEY_PATH="$SSH_DIR/id_ed25519"
CLAUDE_DIR="$APP_HOME/.claude"
mkdir -p "$SSH_DIR" "$CLAUDE_DIR"

# Set up SSH keys for sandbox access
if [ ! -f "$SSH_KEY_PATH" ]; then
    echo "Generating SSH keys for sandbox access..."
    ssh-keygen -t ed25519 -f "$SSH_KEY_PATH" -N "" -C "claude-agent"
fi

# Always copy public key to shared volume for sandbox to read
echo "Sharing public key with sandbox..."
cp "$SSH_KEY_PATH.pub" /sandbox-ssh/authorized_keys
chmod 644 /sandbox-ssh/authorized_keys

# Set up SSH config for sandbox
cat > "$SSH_DIR/config" << EOF
Host sandbox
    HostName ${SANDBOX_HOST:-sandbox}
    Port ${SANDBOX_SSH_PORT:-22}
    User developer
    IdentityFile $SSH_KEY_PATH
    StrictHostKeyChecking no
    UserKnownHostsFile /dev/null
    LogLevel ERROR
EOF

# Set up Claude settings
if [ ! -f "$CLAUDE_DIR/settings.json" ]; then
    echo "Creating Claude settings..."
    cp /app/config/settings.json "$CLAUDE_DIR/settings.json" 2>/dev/null || \
    cat > "$CLAUDE_DIR/settings.json" << 'SETTINGS'
{
  "permissions": {
    "allow": [
      "Bash(*)",
      "Read(*)",
      "Write(*)",
      "Edit(*)",
      "Glob(*)",
      "Grep(*)",
      "LS(*)",
      "WebFetch(*)"
    ],
    "deny": []
  },
  "env": {
    "CLAUDE_CODE_ENTRYPOINT": "telegram-agent"
  }
}
SETTINGS
fi

# Environment briefing for Claude — read automatically by Claude Code
# from its working directory at the start of every session
if [ ! -f /workspace/CLAUDE.md ]; then
    cat > /workspace/CLAUDE.md << 'CLAUDEMD'
# Your environment

You are Claude, running inside the **agent** container of a personal
Telegram/web bot stack. The human talks to you via Telegram or a web UI.

- You run as user `node` and have **passwordless sudo** — `sudo apt-get
  update && sudo apt-get install -y <pkg>` anything you need. Installs
  are ephemeral (lost when the container is rebuilt); suggest adding
  frequently-needed tools to `agent/Dockerfile` permanently.
- Preinstalled toolchains: C/C++ (gcc/g++/make), Go, Rust (cargo),
  Lua (lua5.4 + luarocks), Node 20 + npm (React etc.), Python 3.11,
  git, gh, jq. The sandbox has the same plus Docker and Playwright.
- Preinstalled media/document toolbox (both containers): pandoc,
  imagemagick, ffmpeg, tesseract-ocr (OCR), qpdf + poppler-utils (PDF
  surgery), sqlite3. For markdown -> PDF, render HTML with pandoc then
  `ssh sandbox 'chromium --headless --no-sandbox --print-to-pdf=... file'`
  (no LaTeX is installed).
- `~/.local/bin` is on PATH for user-level installs.
- `/workspace` (your cwd) is shared three ways: with the human's machine
  (they see it as `./workspace` in their project folder) and with the
  `sandbox` container. Put deliverables here so the human can see them.
- A **full dev sandbox is one SSH hop away**: `ssh sandbox '<command>'`
  runs as `developer` (also passwordless sudo) with Docker-in-Docker,
  Go, Rust, Playwright, and headless Chromium (`chromium --headless ...`,
  plus `python3 /opt/tools/screenshot.py <url> <out.png>`). Use it for
  anything needing Docker or a browser. Chromium always needs
  `--no-sandbox` inside the container (its own sandbox can't run
  unprivileged there; screenshot.py passes it already).
- Dev servers the human can open in a browser must run **in the sandbox**
  (only its ports are published): host localhost:42003 -> sandbox:3000,
  42005 -> :5000, 42008 -> :8080. Example:
  `ssh sandbox 'cd /workspace/myapp && npx serve -l 3000'`
- `gh` is installed and authenticates via the GITHUB_TOKEN env var.
- **To send the human a file on Telegram** (screenshots, images, any
  document): put it in `/workspace/outbox/`. Everything there is
  delivered to the chat as soon as you finish your reply, then removed.
  Example: `ssh sandbox 'python3 /opt/tools/screenshot.py
  https://example.com /workspace/outbox/example.png'`
- **Files the human sends you arrive in `/workspace/uploads/`** —
  photos, documents, and videos they attach in chat are saved there
  automatically, and the message you receive includes the exact path.
  (Voice notes are different: they arrive as transcribed text.)
CLAUDEMD
    chown "$APP_USER:$APP_USER" /workspace/CLAUDE.md 2>/dev/null || true
fi

# Mounted volumes may be root-owned (fresh volumes or ones created by
# older versions of this image) — hand them to the app user
chown -R "$APP_USER:$APP_USER" "$SSH_DIR" "$CLAUDE_DIR"
chmod 700 "$SSH_DIR"
chmod 600 "$SSH_KEY_PATH" "$SSH_DIR/config"

# Wait for sandbox to be ready
echo "Waiting for sandbox SSH to be ready..."
SANDBOX_HOST="${SANDBOX_HOST:-sandbox}"
SANDBOX_SSH_PORT="${SANDBOX_SSH_PORT:-22}"

for i in {1..60}; do
    if nc -z "$SANDBOX_HOST" "$SANDBOX_SSH_PORT" 2>/dev/null; then
        echo "Sandbox SSH is ready!"
        break
    fi
    echo "Waiting for sandbox... ($i/60)"
    sleep 2
done

# Give sandbox a moment to pick up the SSH key
sleep 2
echo "SSH key setup complete"

# gosu switches uid/gid but not the environment
export HOME="$APP_HOME"
export USER="$APP_USER"

echo "Starting Telegram Bot as '$APP_USER'..."
exec gosu "$APP_USER" python3 -m telegram_bot.bot
