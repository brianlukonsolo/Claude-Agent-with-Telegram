# 🤖 Claude Agent with Telegram

Your own always-on **Claude Code agent**, reachable from anywhere via **Telegram** 📱 or a built-in **web UI** 🖥️ — with a full Linux development sandbox it can hack on, screenshot from, and run Docker inside.

> 💬 Chat with Claude on the go &nbsp;·&nbsp; 🎙️ Send voice notes &nbsp;·&nbsp; 📸 Send photos &nbsp;·&nbsp; 📂 Share files &nbsp;·&nbsp; 🧑‍💻 Watch it work in a live terminal

---

## ✨ Features

| | |
|---|---|
| 💬 **Chat from anywhere** | Talk to Claude Code via Telegram or the web UI — conversations persist until you `/reset` |
| 🎙️ **Voice notes** | Transcribed locally with **Whisper large-v3** (no extra API keys), then answered by Claude |
| 📸 **Photos & files** | Send images or attachments — Claude can look at them and work on them; captions become instructions |
| 🖥️ **Web UI** | Chat, file browser with previews & uploads, live terminal, and runtime settings at `http://localhost:8090` |
| 🧰 **Full dev sandbox** | Ubuntu with Python, Node, Go, Rust, Docker-in-Docker, GitHub CLI, and Playwright |
| 📷 **Screenshots** | `/screenshot <url>` renders any page headlessly and sends you the PNG |
| ⚙️ **Runtime settings** | Change the Claude model, system prompt, and auth policy live — no restart needed |
| 🔐 **Hardened by default** | Password auth with lockouts, non-root containers, dropped capabilities, localhost-only ports |

---

## 🏗️ Architecture

Two containers, one shared workspace:

```
┌──────────────────────────────────────────────────────┐
│                    Docker network                     │
│                                                       │
│  ┌────────────────┐   SSH    ┌─────────────────────┐ │
│  │     agent       │────────▶│      sandbox         │ │
│  │                 │         │                      │ │
│  │ • Telegram bot  │         │ • Ubuntu dev env     │ │
│  │ • Claude Code   │         │ • Node/Python/Go/Rust│ │
│  │ • Web UI :8090  │         │ • Docker-in-Docker   │ │
│  │ • runs as node  │         │ • Playwright 📷      │ │
│  │   (non-root) 🔒 │         │ • Whisper 🎙️        │ │
│  └────────┬────────┘         └──────────┬───────────┘ │
│           └───────── /workspace ────────┘             │
└──────────────────────────────────────────────────────┘
            ▲                        ▲
            │ Telegram API           │ http://localhost:8090
        📱 Your phone            🖥️ Your browser
```

- 🧠 The **agent** runs the Telegram bot, the web UI, and the Claude Code CLI itself.
- 🏝️ The **sandbox** is where heavy tools live (browsers, Whisper, Docker) — the agent reaches it over key-only SSH.
- 📂 Both share the `/workspace` volume, so files you upload are instantly visible to Claude.

---

## 🚀 Quick Start

**Prerequisites:** Docker + Docker Compose, a Telegram bot token from [@BotFather](https://t.me/botfather), and an [Anthropic API key](https://console.anthropic.com/).

```bash
# 1️⃣ Configure
cp .env.example .env
#    ...edit .env with your API key, bot token, and a strong password

# 2️⃣ Build (the first sandbox build downloads browsers + the ~3GB Whisper model — grab a coffee ☕)
docker-compose build

# 3️⃣ Run
docker-compose up -d
```

Then open Telegram, find your bot, and:

```
/auth your-password     🔑 authenticate
Hello Claude!           💬 just start chatting
```

And open the web UI at **http://localhost:8090** 🖥️ (same password).

---

## 💬 Telegram Commands

| Command | What it does |
|---|---|
| 🔑 `/auth <password>` | Authenticate (the message is deleted afterwards) |
| 💬 `/claude <msg>` or `/c <msg>` | Talk to Claude — or just send plain text, no prefix needed |
| 🔄 `/reset` | Start a fresh conversation |
| ⏹️ `/cancel` | Stop the current operation |
| 📷 `/screenshot <url>` | Screenshot any web page |
| 📂 `/files [path]` | List workspace files |
| ⬇️ `/download <path>` | Fetch a file from the workspace |
| 📊 `/status` | Sandbox connectivity, sessions, Docker version |
| 🚪 `/logout` | End your session |
| ❓ `/help` | Full command list |

### 🎙️📸📎 Just send media — no commands needed

- **Voice note** → transcribed with Whisper large-v3, echoed back as 🎤 *"your words"*, then answered by Claude. Expect ~1–2 min of processing per 30 s of audio on CPU. ⏳
- **Photo** → saved to `/workspace/uploads/`, Claude looks at it. The caption is the instruction ("what's wrong with this screenshot?").
- **File attachment** → saved to `/workspace/uploads/`. With a caption, Claude gets to work immediately; without one, you get the path back. (Telegram bots can download files up to 20 MB.)

---

## 🖥️ Web UI

Open **http://localhost:8090** and log in with your auth password:

- 💬 **Chat** — live-streaming conversation with tool-use indicators, cancel & reset. Independent session from your Telegram chat.
- 📂 **Files** — browse `/workspace`, preview text files, download anything, upload with a click.
- 🧑‍💻 **Terminal** — run commands in the sandbox with live output and a kill button. Each command is a fresh shell starting in `/workspace` (chain with `cd dir && ...`).
- ⚙️ **Settings** — applied instantly, persisted across restarts:
  - 🧠 *Claude*: model override (e.g. `claude-sonnet-5`), appended system prompt
  - 🔐 *Telegram*: auth password, session timeout, lockout policy

> 💡 Settings live in `agent-settings.json` inside the `claude-config` volume and override `.env` on boot. Changed the password and forgot it? Delete that file and it falls back to `TELEGRAM_AUTH_PASSWORD`.

---

## ⚙️ Configuration

All environment variables (set in `.env`):

| Variable | Required | Purpose |
|---|:---:|---|
| `ANTHROPIC_API_KEY` | ✅ | Claude API access |
| `TELEGRAM_BOT_TOKEN` | ✅ | Your bot, from @BotFather |
| `TELEGRAM_AUTH_PASSWORD` | ✅ | Auth for Telegram **and** the web UI |
| `GITHUB_TOKEN` | ➖ | Private repo access via `gh` in the sandbox |
| `SANDBOX_HOST` / `SANDBOX_SSH_PORT` | ➖ | Sandbox address (defaults: `sandbox` / `22`) |
| `WORKSPACE_PATH` | ➖ | Shared workspace (default `/workspace`) |
| `WEB_HOST` / `WEB_PORT` | ➖ | Web UI bind (defaults: `0.0.0.0` / `8090`) |

---

## 🔐 Security Model

**The password is the front door — make it a strong one.** 🗝️ Anyone who authenticates gets an agent with unrestricted shell access inside the containers (that's the point!), so the containers themselves are the blast radius:

- 🧍 **Non-root agent** — the bot and Claude run as the unprivileged `node` user; the entrypoint drops privileges with `gosu` after fixing volume ownership.
- 🧢 **Dropped capabilities** — the agent container runs with `cap_drop: ALL` (plus the five caps the entrypoint needs) and `no-new-privileges`.
- 🏠 **Localhost-only ports** — the web UI (8090) and sandbox dev ports (3000/5000/8080) bind to `127.0.0.1`. Put TLS and a reverse proxy in front before exposing them further. 🚧
- 🔑 **Key-only SSH** — ed25519 keys generated at first boot; sshd allows only `developer`, no root login, no password auth, no TCP/X11/agent forwarding, max 3 auth tries.
- 🐳 **No host Docker socket** — Docker-in-Docker runs an *isolated* daemon inside the sandbox (this is why it's `privileged`). Your host's Docker is never mounted. Remove `privileged: true` from `docker-compose.yml` if you don't need Docker in the sandbox.
- ⏱️ **Auth hygiene** — constant-time password comparison, per-user lockouts on Telegram, per-IP rate limiting on web logins, `/auth` messages deleted after reading.
- 📉 **Resource limits** — memory, CPU, and PID caps on both containers.

**Deliberate trade-offs** ⚠️: Claude runs with `--dangerously-skip-permissions` (no confirmation prompts — the container is the boundary), and `developer` has passwordless sudo inside the sandbox (it's a dev environment). Your API keys are in the agent's environment, so anyone authenticated could extract them — don't share the password with people you wouldn't hand your keys to.

---

## ☁️ Deploying to Azure

See **[deploy/setup-azure.md](deploy/setup-azure.md)** 📘 for the full guide:

```bash
cd deploy && ./azure-deploy.sh deploy
```

---

## 🧰 Troubleshooting

| Symptom | Check |
|---|---|
| 🤐 Bot doesn't answer | `docker-compose logs -f agent` — bad token and missing env vars are logged at startup |
| 🔌 "sandbox offline" in web UI | `docker-compose logs sandbox` — SSH key exchange happens in the first ~10 s |
| 📷 Screenshots fail | Chromium errors in sandbox logs; try `docker-compose restart sandbox` |
| 🎙️ Transcription slow | Normal on CPU — switch `"large-v3"` to `"distil-large-v3"` in `sandbox/tools/transcribe.py` for ~4× speed |
| 🔒 Locked out of web UI | Wait 5 minutes (rate limit), or restart the agent to clear sessions |
| 🔑 Forgot a changed password | Delete `agent-settings.json` from the `claude-config` volume → falls back to `.env` |

---

## 📁 Project Structure

```
├── agent/                  🤖 Telegram bot + Claude Code + web UI
│   ├── telegram_bot/          bot, handlers, auth, Claude bridge, runtime config
│   ├── webui/                 FastAPI backend + single-page frontend
│   └── config/                default Claude Code permissions
├── sandbox/                🏝️ Ubuntu dev environment (SSH server)
│   └── tools/                 screenshot.py, transcribe.py
├── deploy/                 ☁️ Azure Container Instances deployment
├── scripts/                🔧 local setup + SSH key helpers
└── docker-compose.yml      🐳 hardened two-container setup
```
