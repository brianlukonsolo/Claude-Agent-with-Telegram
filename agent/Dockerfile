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
    sudo \
    build-essential \
    pkg-config \
    && rm -rf /var/lib/apt/lists/*

# GitHub CLI (Claude is instructed to use gh for GitHub operations)
RUN curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg -o /usr/share/keyrings/githubcli-archive-keyring.gpg && \
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" > /etc/apt/sources.list.d/github-cli.list && \
    apt-get update && apt-get install -y gh && \
    rm -rf /var/lib/apt/lists/*

# Claude (running as 'node') gets passwordless sudo so it can install
# whatever a task needs — a deliberate freedom-over-lockdown choice for
# this personal agent. Remove this file to revoke.
RUN echo "node ALL=(ALL) NOPASSWD:ALL" > /etc/sudoers.d/node && \
    chmod 440 /etc/sudoers.d/node

# Language toolchains for Claude's own shell (C/C++ come from
# build-essential above; Node/React ships with the base image)
RUN apt-get update && apt-get install -y lua5.4 luarocks && \
    rm -rf /var/lib/apt/lists/*

# Document/media toolbox (requested by the resident Claude): document
# conversion, image/video processing, OCR, PDF surgery, local database
RUN apt-get update && apt-get install -y \
    pandoc \
    imagemagick \
    ffmpeg \
    tesseract-ocr \
    qpdf \
    poppler-utils \
    sqlite3 \
    && rm -rf /var/lib/apt/lists/*

# Go
RUN curl -fsSL https://go.dev/dl/go1.23.4.linux-amd64.tar.gz | tar -C /usr/local -xz
ENV PATH="/usr/local/go/bin:${PATH}"

# Rust — system-wide so the unprivileged 'node' user can use it
ENV RUSTUP_HOME=/usr/local/rustup
ENV CARGO_HOME=/usr/local/cargo
RUN curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --no-modify-path --profile minimal && \
    chmod -R a+w /usr/local/rustup /usr/local/cargo && \
    echo 'export PATH="/usr/local/go/bin:/usr/local/cargo/bin:$PATH" RUSTUP_HOME=/usr/local/rustup CARGO_HOME=/usr/local/cargo' > /etc/profile.d/toolchains.sh
ENV PATH="/usr/local/cargo/bin:${PATH}"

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
# User-level installs (pip install --user, cargo, etc.) land here
ENV PATH="/home/node/.local/bin:${PATH}"

# Web UI
EXPOSE 8090

ENTRYPOINT ["./entrypoint.sh"]
