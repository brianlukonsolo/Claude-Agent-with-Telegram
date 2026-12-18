<p align="center"><img src="docs/site/logo.svg" width="90" alt="Claude Agent with Telegram project mark"></p>

<p align="center">🌐 <strong><a href="https://brianlukonsolo.github.io/Claude-Agent-with-Telegram/">Open the live project page →</a></strong></p>

<p align="center"><img src="docs/site/preview.gif" width="800" alt="Recorded browser companion preview for Claude Agent with Telegram; no backend execution is implied"></p>

# 🤖 Claude Agent with Telegram

Your own always-on **Claude Code agent**, reachable from anywhere via **Telegram** 📱 or a built-in **web UI** 🖥️ — with a full Linux development sandbox it can hack on, screenshot from, and run Docker inside.

> 💬 Chat with Claude on the go &nbsp;·&nbsp; 🎙️ Send voice notes &nbsp;·&nbsp; 📸 Send photos &nbsp;·&nbsp; 📂 Share files &nbsp;·&nbsp; 🧑‍💻 Watch it work in a live terminal

---

## ✨ Features

| | |
|---|---|
| 💬 **Chat from anywhere** | Talk to Claude Code via Telegram or the web UI — conversations persist until you `/reset` |
| 🎙️ **Voice notes** | Transcribed locally with **Whisper large-v3-turbo** (no extra API keys), then answered by Claude |
| 📸 **Photos & files** | Send images or attachments — Claude can look at them and work on them; captions become instructions |
| 🖥️ **Web UI** | Chat, file browser with previews & uploads, live terminal, and runtime settings at `http://localhost:42001` |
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
│  │ • Web UI :42001 │         │ • Docker-in-Docker   │ │
│  │ • runs as node  │         │ • Playwright 📷      │ │
│  │   (non-root) 🔒 │         │ • Whisper 🎙️        │ │
│  └────────┬────────┘         └──────────┬───────────┘ │
│           └───────── /workspace ────────┘             │
└──────────────────────────────────────────────────────┘
            ▲                        ▲
            │ Telegram API           │ http://localhost:42001
        📱 Your phone            🖥️ Your browser
```

- 🧠 The **agent** runs the Telegram bot, the web UI, and the Claude Code CLI itself.
- 🏝️ The **sandbox** is where heavy tools live (browsers, Whisper, Docker) — the agent reaches it over key-only SSH.
- 📂 Both share `/workspace`, which is bind-mounted from `./workspace` in this repo — so everything Claude creates is visible right on your machine 👀 (and files you drop there are instantly visible to Claude).
- 📜 A `CLAUDE.md` is auto-created in the workspace briefing Claude on its powers: passwordless sudo, `ssh sandbox` for Docker/Go/Rust work, and which ports the human can see.

---

## 🚀 Quick Start

Already have your tokens? The short version:

```bash
cp .env.example .env    # fill in your API key, bot token, and a password
python scripts/download-whisper-model.py   # one-time: bundle the ~1.6GB Whisper model
docker-compose build    # first build still downloads dev toolchains + browsers ☕
docker-compose up -d
```

Then `/auth your-password` on Telegram, or open **http://localhost:42001** 🖥️.

First time? Follow the full walkthrough below. 👇

---

## 🧭 First-Time Setup — Step by Step

### 1️⃣ Install the prerequisites

- 🐳 [Docker Desktop](https://docs.docker.com/get-docker/) (or Docker Engine + Compose on Linux) — verify with `docker --version`
- 📱 The Telegram app on your phone or desktop

### 2️⃣ Get an Anthropic API key

1. Sign in at the [Anthropic Console](https://console.anthropic.com/) 🔑
2. Go to **API Keys** → **Create Key**, give it a name (e.g. `claude-agent`)
3. Copy the key (starts with `sk-ant-`) — it's shown **only once**, so copy it now 📋

> 💳 API usage is billed per token — set a spending limit in the console if this is your first key.

### 3️⃣ Create your Telegram bot

1. In Telegram, open a chat with [@BotFather](https://t.me/botfather) 🤵
2. Send `/newbot`
3. Pick a **display name** (e.g. `My Claude Agent`)
4. Pick a **username** ending in `bot` (e.g. `my_claude_agent_bot`)
5. BotFather replies with your **bot token** (looks like `123456789:AAExAmPlE...`) — copy it 📋

> 🔒 Optional but recommended: send BotFather `/setjoingroups` → **Disable**, so your bot can't be added to group chats.

### 4️⃣ Invent your access password

There's no password to "get" — **you make one up**. 🎲 It guards both the Telegram bot and the web UI, and anyone who has it can run commands through Claude, so make it long and random:

```bash
# Generates a strong random password for you:
openssl rand -base64 24
```

Prefer it done for you? 🤝 Run `./scripts/local-setup.sh` after step 5️⃣ — it offers to generate one and writes it into `.env` automatically (then builds the containers too). And later, the web UI's ⚙️ Settings tab has a 🎲 button for rotating it.

Save it somewhere safe (password manager 🗝️).

### 5️⃣ Configure the environment

```bash
git clone https://github.com/brianlukonsolo/Claude-Agent-with-Telegram.git
cd Claude-Agent-with-Telegram
cp .env.example .env
```

Open `.env` in any editor and fill in the three required values from steps 2–4:

```ini
ANTHROPIC_API_KEY=sk-ant-...           # from step 2️⃣
TELEGRAM_BOT_TOKEN=123456789:AAE...    # from step 3️⃣
TELEGRAM_AUTH_PASSWORD=your-password   # from step 4️⃣
```

`GITHUB_TOKEN` is optional (private repo access) — leave the rest as-is.

> ⚠️ **The `.env` file is required** — without it, `docker-compose` prints `"variable is not set"` warnings and the agent container exits immediately. It's gitignored (it holds your secrets), so every fresh clone needs this step.

### 6️⃣ Build and start

```bash
# One-time: download the Whisper voice model (~1.6GB) so it gets bundled
# into the image — rebuilds never re-download it 🎙️
python scripts/download-whisper-model.py

docker-compose build   # ☕ 10–30 min the first time: dev toolchains, browsers
docker-compose up -d   # 🚀 start in the background
```

> ⏭️ Skipped the model download? Voice notes still work — the sandbox fetches the model itself on the first transcription instead.

Check that both containers are happy:

```bash
docker-compose ps              # both should be "running (healthy)" within ~1 min
docker-compose logs -f agent   # look for "Bot username: @your_bot" ✅  (Ctrl+C to stop)
```

### 7️⃣ Say hello on Telegram

1. In Telegram, search for your bot's username from step 3️⃣ and open the chat
2. Send `/start` — you'll get the welcome message 👋
3. Send `/auth your-password` 🔑 (the message is auto-deleted afterwards)
4. Send `Hello! What can you do?` — Claude replies 🎉

From here you can just chat, or send a 🎙️ voice note, 📸 photo, or 📎 file.

### 8️⃣ Open the web UI

1. Browse to **http://localhost:42001** 🖥️
2. Log in with the **same password**
3. You get four tabs: 💬 Chat · 📂 Files · 🧑‍💻 Terminal · ⚙️ Settings

### 9️⃣ (Optional) Expose it beyond this machine

Localhost not enough? Start the bundled Kong TLS proxy — see [🦍 Exposing the Web UI with Kong](#-exposing-the-web-ui-with-kong-tls):

```bash
docker compose --profile proxy up -d    # then browse https://<your-host>:42443 🔒
```

### 🔟 Everyday operations

```bash
docker-compose logs -f agent    # 📜 watch the bot's logs
docker-compose restart          # 🔄 restart everything
docker-compose down             # ⏹️ stop (workspace & config volumes survive)
docker-compose pull && docker-compose build && docker-compose up -d   # ⬆️ update
```

> 🔁 **Changing the password later:** web UI → ⚙️ Settings → *Auth password* (applies instantly, persists across restarts). Forgot the changed one? Delete `agent-settings.json` from the `claude-config` volume and it falls back to the `.env` value.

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

- **Voice note** → transcribed with Whisper large-v3-turbo, echoed back as 🎤 *"your words"*, then answered by Claude. Typically ~5–15 s of processing per 30 s of audio on CPU. ⚡
- **Photo** → saved to `/workspace/uploads/`, Claude looks at it. The caption is the instruction ("what's wrong with this screenshot?").
- **File attachment** → saved to `/workspace/uploads/`. With a caption, Claude gets to work immediately; without one, you get the path back. (Telegram bots can download files up to 20 MB.)

---

## 🖥️ Web UI

Open **http://localhost:42001** and log in with your auth password:

- 💬 **Chat** — live-streaming conversation with tool-use indicators, cancel & reset. Independent session from your Telegram chat.
- 📂 **Files** — browse `/workspace`, preview text files, download anything, upload with a click.
- 🧑‍💻 **Terminal** — run commands in the sandbox with live output and a kill button. Each command is a fresh shell starting in `/workspace` (chain with `cd dir && ...`).
- ⚙️ **Settings** — applied instantly, persisted across restarts:
  - 🧠 *Claude*: model override (e.g. `claude-sonnet-5`), appended system prompt
  - 🔐 *Telegram*: auth password, session timeout, lockout policy

> 💡 Settings live in `agent-settings.json` inside the `claude-config` volume and override `.env` on boot. Changed the password and forgot it? Delete that file and it falls back to `TELEGRAM_AUTH_PASSWORD`.

---

## 🦍 Exposing the Web UI with Kong (TLS)

Out of the box the web UI is **localhost-only**. To reach it from other devices (LAN, VPN, or beyond), an optional **Kong** gateway ships in the compose file behind the `proxy` profile:

```bash
# Optionally set the certificate hostname in .env first:
#   KONG_CERT_HOSTNAME=my-server.local
docker compose --profile proxy up -d
```

Then browse to **https://\<your-host\>:42443** 🔒

How it works:

- 🐣 A **transient `cert-init` container** generates a self-signed certificate into the `kong-certs` volume and exits — it's skipped on later starts while the cert is valid, and auto-regenerates within 30 days of expiry. No cert tooling needed on your machine.
- 🦍 **Kong (DB-less)** terminates TLS on host port `42443` and proxies to the agent over the internal Docker network — the agent's own port stays bound to localhost. Config is one declarative file: [`proxy/kong.yml`](proxy/kong.yml).
- 🚦 A **rate-limiting plugin** (120 req/min per IP) shields the login endpoint; an `ip-restriction` example is included, commented out — recommended if you're on a LAN/VPN.
- 🔇 Kong's **admin API is disabled** (`KONG_ADMIN_LISTEN=off`) — the mounted file is the only configuration surface.
- 🍪 Session cookies are automatically marked `Secure` when served via TLS.

> ⚠️ Your browser will warn about the self-signed certificate the first time — expected. Either trust the cert, or drop a real `kong.crt`/`kong.key` pair into the `kong-certs` volume (e.g. from Let's Encrypt) and restart Kong. For true internet exposure, prefer real certificates.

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
| `WEB_HOST` / `WEB_PORT` | ➖ | Web UI bind *inside the container* (defaults: `0.0.0.0` / `8090`) — the host port (`42001`) is set in `docker-compose.yml` |

---

## 🔐 Security Model

**The password is the front door — make it a strong one.** 🗝️ Anyone who authenticates gets an agent with unrestricted shell access inside the containers (that's the point!), so the containers themselves are the blast radius:

- 🧍 **Non-root agent, sudo by choice** — the bot and Claude run as the unprivileged `node` user, but `node` has **passwordless sudo** so Claude can install whatever a task needs (freedom-over-lockdown, deliberately). To revoke: delete `/etc/sudoers.d/node` in `agent/Dockerfile` and re-add `no-new-privileges` + `cap_drop` to the agent service in `docker-compose.yml`.
- 🏠 **Localhost-only, uncommon ports** — the web UI (42001) and sandbox dev ports (42003/42005/42008) bind to `127.0.0.1` on a `42xxx` block that won't clash with typical dev stacks. To expose the web UI further, use the bundled Kong TLS proxy on 42443 (see [above](#-exposing-the-web-ui-with-kong-tls)). 🚧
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
| ⚠️ `"variable is not set"` warnings / agent exits instantly | You haven't created `.env` — run `cp .env.example .env` and fill in the three required values (step 5️⃣) |
| 🤐 Bot doesn't answer | `docker-compose logs -f agent` — bad token and missing env vars are logged at startup |
| 🔌 "sandbox offline" in web UI | `docker-compose logs sandbox` — SSH key exchange happens in the first ~10 s |
| 📷 Screenshots fail | Chromium errors in sandbox logs; try `docker-compose restart sandbox` |
| 🎙️ Transcription slow | Give the sandbox more CPUs, or set `WHISPER_MODEL=medium` (or `small`) in the sandbox's `/etc/environment` for speed over accuracy |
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

## 🌐 GitHub Pages

The [live project page](https://brianlukonsolo.github.io/Claude-Agent-with-Telegram/) publishes from **`main` → `/docs`**. Its browser companion is static; use the original application instructions for backend, model, database or compiler execution. Edit `docs/index.html` and `docs/site/` to update the site. The project logo and GIF above preview the browser page.
