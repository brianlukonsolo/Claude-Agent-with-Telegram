# Claude Agent - Telegram Bot + Claude Code CLI
FROM node:20-bookworm

# Prevent interactive prompts
ENV DEBIAN_FRONTEND=noninteractive

# Install Python and system dependencies
RUN apt-get update && apt-get install -y \
    python3.11 \
    python3.11-venv \
    python3-pip \
    openssh-client \
    git \
    curl \
    jq \
    netcat-openbsd \
    gosu \
    && rm -rf /var/lib/apt/lists/*

# Make python3.11 the default
RUN update-alternatives --install /usr/bin/python3 python3 /usr/bin/python3.11 1 && \
    update-alternatives --install /usr/bin/python python /usr/bin/python3.11 1

# Install Claude Code CLI globally
RUN npm install -g @anthropic-ai/claude-code

# Create app directory
WORKDIR /app

# Copy requirements first for caching
COPY requirements.txt .
# --break-system-packages: Debian bookworm marks the system Python as
# externally managed (PEP 668) and pip refuses to install without it
RUN pip3 install --no-cache-dir --break-system-packages -r requirements.txt

# Copy application code
COPY telegram_bot/ ./telegram_bot/
COPY webui/ ./webui/
COPY config/ ./config/
COPY entrypoint.sh .

# Make entrypoint executable
RUN chmod +x entrypoint.sh

# The bot runs as the unprivileged 'node' user (uid 1000, same as the
# sandbox's 'developer' user so /workspace ownership stays consistent).
# The entrypoint starts as root only to fix volume ownership, then drops
# privileges with gosu.
RUN mkdir -p /home/node/.ssh /home/node/.claude && \
    chown -R node:node /home/node

# Environment variables
ENV PYTHONUNBUFFERED=1
ENV WORKSPACE_PATH=/workspace

# Web UI
EXPOSE 8090

ENTRYPOINT ["./entrypoint.sh"]
