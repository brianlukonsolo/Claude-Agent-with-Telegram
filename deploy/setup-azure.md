# ☁️ Azure Deployment Guide

Deploy the Claude Agent to **Azure Container Instances** and chat with it from anywhere. 🌍

## ✅ Prerequisites

1. 🛠️ **Azure CLI** — [Install Azure CLI](https://docs.microsoft.com/en-us/cli/azure/install-azure-cli)
2. 🐳 **Docker** — [Install Docker](https://docs.docker.com/get-docker/)
3. 🤖 **Telegram Bot Token** — create one with [@BotFather](https://t.me/botfather)
4. 🔑 **Anthropic API Key** — from the [Anthropic Console](https://console.anthropic.com/)

## 🚀 Quick Start

### 1️⃣ Configure Environment

```bash
# Copy the example environment file
cp .env.example .env

# Edit with your values
nano .env  # or use your preferred editor
```

Required variables:
- `ANTHROPIC_API_KEY` — your Anthropic API key
- `TELEGRAM_BOT_TOKEN` — your Telegram bot token
- `TELEGRAM_AUTH_PASSWORD` — password users need to authenticate

### 2️⃣ Deploy to Azure

```bash
cd deploy
chmod +x azure-deploy.sh
./azure-deploy.sh deploy
```

This will:
1. 📦 Create an Azure resource group
2. 💾 Create a storage account with file shares
3. 🗃️ Create a container registry
4. 🏗️ Build and push Docker images — ⏳ *the sandbox image is large (browsers + the ~1.6 GB Whisper model), so the first push takes a while*
5. 🚢 Deploy the container group

### 3️⃣ Start Using

1. 📱 Open Telegram and find your bot
2. Send `/start` to see available commands
3. Send `/auth your-password` to authenticate 🔑
4. Send `/claude Hello!` — or just chat, send photos 📸, files 📎, and voice notes 🎙️

## 🎛️ Commands Reference

After deployment, you can manage your containers:

```bash
# 📊 View container status
./azure-deploy.sh status

# 📜 Stream logs from agent
./azure-deploy.sh logs agent

# 📜 Stream logs from sandbox
./azure-deploy.sh logs sandbox

# 🔄 Restart containers
./azure-deploy.sh restart

# 🗑️ Delete everything (careful!)
./azure-deploy.sh delete
```

## 🎨 Customization

### 🏷️ Change Resource Names

Edit the variables at the top of `azure-deploy.sh`:

```bash
RESOURCE_GROUP="my-custom-rg"
LOCATION="westeurope"  # Change region
STORAGE_ACCOUNT="mystorageaccount"
CONTAINER_GROUP="my-claude-agent"
ACR_NAME="mycontainerregistry"
```

### 📐 Adjust Resources

Edit `azure-deploy.sh` and modify the container resources:

```yaml
resources:
  requests:
    cpu: 2.0         # Increase CPU (faster voice transcription!)
    memoryInGb: 8.0  # Whisper turbo needs ~2 GB; 6 GB works if you want to save cost
```

### 🧩 Add Custom Tools

1. Add scripts to `sandbox/tools/`
2. Rebuild: `./azure-deploy.sh build`
3. Restart: `./azure-deploy.sh restart`

## ⚠️ Platform Limitations on ACI

- 🐳 **No Docker-in-Docker** — ACI doesn't support privileged containers, so Docker inside the sandbox won't work there (everything else does). Use the local Docker Compose setup if you need it.
- 🖥️ **Web UI not public by default** — the container group has no public IP configured, which is the safe default. To expose the web UI (port 8090), add an `ipAddress` section to the group in `azure-deploy.sh` — and put TLS in front, since logins are password-only. 🚧
- 🔐 **Azure Files permissions** — if SSH between agent and sandbox fails, note that Azure File shares don't preserve POSIX permissions the way local volumes do, and `sshd` may reject `authorized_keys` it considers too open.

## 💰 Cost Estimation

Azure Container Instances pricing (approximate, varies by region):
- Sandbox (2 vCPU, 8 GB): ~$0.10/hour
- Agent (1 vCPU, 2 GB): ~$0.04/hour
- Storage account: ~$0.02/GB/month
- Container registry (Basic): ~$5/month

**Monthly estimate for always-on deployment**: ~$70–100/month 💸

To reduce costs:
- ⏸️ Stop containers when not in use (`az container stop ...`)
- 📉 Shrink the sandbox if you don't use voice notes (4 GB is fine without Whisper)
- ♻️ Consider Azure Container Apps with scale-to-zero

## 🧰 Troubleshooting

### 🤐 Bot not responding

1. Check container logs:
   ```bash
   ./azure-deploy.sh logs agent
   ```
2. Verify environment variables are set correctly
3. Ensure the Telegram bot token is valid

### 🔌 SSH connection failing

1. Check sandbox logs:
   ```bash
   ./azure-deploy.sh logs sandbox
   ```
2. Verify SSH keys were generated and mounted (see the Azure Files note above)

### 📷 Screenshots not working

1. Check sandbox logs for Chromium errors
2. Try restarting the sandbox container

### 🎙️ Voice notes slow or failing

1. Transcription with Whisper large-v3-turbo on CPU takes ~5–15 s per 30 s of audio; long recordings take proportionally longer
2. If it fails outright, check the sandbox has ≥6 GB memory
3. For more speed, set `WHISPER_MODEL=medium` (or `small`) in the sandbox's `/etc/environment`

## 🏗️ Architecture

```
┌─────────────────────────────────────────────┐
│           Azure Container Group              │
│                                              │
│  ┌──────────────┐    ┌──────────────────┐  │
│  │    Agent     │    │     Sandbox      │  │
│  │              │SSH │                  │  │
│  │ Claude CLI   │────│ Node/Python/Go   │  │
│  │ Telegram Bot │    │ Playwright 📷    │  │
│  │ Web UI :8090 │    │ Whisper 🎙️      │  │
│  └──────────────┘    └──────────────────┘  │
│         │                     │            │
│  ┌──────┴─────────────────────┴──────┐    │
│  │        Azure File Shares           │    │
│  │  workspace / ssh-keys / config     │    │
│  └────────────────────────────────────┘    │
└─────────────────────────────────────────────┘
              │
              │ Telegram API
              ▼
      ┌───────────────┐
      │  Your Phone 📱 │
      │   Telegram    │
      └───────────────┘
```

## 🔐 Security Best Practices

1. 🗝️ **Use a strong authentication password** — it guards both Telegram and the web UI
2. 🔄 **Rotate credentials regularly** — update API keys and passwords (the password can be changed live in the web UI ⚙️)
3. 👀 **Monitor usage** — check the Anthropic console for API usage
4. 🏦 **Use Azure Key Vault** — for production, store secrets in Key Vault
5. 🚨 **Enable Azure monitoring** — set up alerts for unusual activity
