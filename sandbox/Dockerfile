# Claude Sandbox - Full Development Environment
FROM ubuntu:22.04

# Prevent interactive prompts during package installation
ENV DEBIAN_FRONTEND=noninteractive
ENV TZ=UTC

# Create non-root user for development
RUN useradd -m -s /bin/bash -G sudo developer && \
    echo "developer ALL=(ALL) NOPASSWD:ALL" >> /etc/sudoers

# Install base dependencies
RUN apt-get update && apt-get install -y \
    # Essential tools
    curl \
    wget \
    git \
    vim \
    nano \
    htop \
    tree \
    jq \
    unzip \
    zip \
    ca-certificates \
    gnupg \
    lsb-release \
    software-properties-common \
    # SSH server
    openssh-server \
    # Build essentials
    build-essential \
    pkg-config \
    libssl-dev \
    # Network tools
    netcat-openbsd \
    net-tools \
    iputils-ping \
    dnsutils \
    # Python dependencies
    python3.11 \
    python3.11-venv \
    python3-pip \
    # Database clients
    postgresql-client \
    redis-tools \
    && rm -rf /var/lib/apt/lists/*

# Make python3.11 the default
RUN update-alternatives --install /usr/bin/python3 python3 /usr/bin/python3.11 1 && \
    update-alternatives --install /usr/bin/python python /usr/bin/python3.11 1

# Install Node.js 20 (ships with a compatible npm; don't upgrade npm to
# latest — npm 12+ requires Node 22+ and breaks this build)
RUN curl -fsSL https://deb.nodesource.com/setup_20.x | bash - && \
    apt-get install -y nodejs && \
    npm install -g pnpm yarn && \
    rm -rf /var/lib/apt/lists/*

# Install Go (same version as the agent container, so binaries built in
# one run identically in the other)
RUN wget -q https://go.dev/dl/go1.23.4.linux-amd64.tar.gz && \
    tar -C /usr/local -xzf go1.23.4.linux-amd64.tar.gz && \
    rm go1.23.4.linux-amd64.tar.gz
ENV PATH="${PATH}:/usr/local/go/bin:/home/developer/go/bin"
ENV GOPATH="/home/developer/go"

# Install Rust system-wide (a per-user /root install would be unusable
# by the 'developer' user, who is who actually logs in)
ENV RUSTUP_HOME=/usr/local/rustup
ENV CARGO_HOME=/usr/local/cargo
RUN curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --no-modify-path --profile minimal && \
    chmod -R a+w /usr/local/rustup /usr/local/cargo
ENV PATH="${PATH}:/usr/local/cargo/bin"

# Install Docker CLI (for Docker-in-Docker)
RUN curl -fsSL https://download.docker.com/linux/ubuntu/gpg | gpg --dearmor -o /usr/share/keyrings/docker-archive-keyring.gpg && \
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/docker-archive-keyring.gpg] https://download.docker.com/linux/ubuntu $(lsb_release -cs) stable" | tee /etc/apt/sources.list.d/docker.list > /dev/null && \
    apt-get update && \
    apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin && \
    usermod -aG docker developer && \
    rm -rf /var/lib/apt/lists/*

# Install GitHub CLI
RUN curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg | dd of=/usr/share/keyrings/githubcli-archive-keyring.gpg && \
    chmod go+r /usr/share/keyrings/githubcli-archive-keyring.gpg && \
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" | tee /etc/apt/sources.list.d/github-cli.list > /dev/null && \
    apt-get update && \
    apt-get install -y gh && \
    rm -rf /var/lib/apt/lists/*

# Install Playwright and dependencies for screenshots.
# Browsers go to a shared path (instead of /root/.cache) so the
# 'developer' user can run them; SSH sessions don't inherit Docker ENV,
# so the path is also set in /etc/environment (read by sshd via PAM).
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN pip3 install playwright && \
    playwright install chromium && \
    playwright install-deps chromium && \
    chmod -R a+rX /ms-playwright && \
    echo "PLAYWRIGHT_BROWSERS_PATH=/ms-playwright" >> /etc/environment

# Voice transcription: Whisper large-v3-turbo (near large-v3 accuracy at
# ~8x the speed). The weights (~1.6GB) are bundled from sandbox/whisper/
# — download them once with scripts/download-whisper-model.py; builds
# never re-download. Stored world-readable because transcription runs as
# the 'developer' user over SSH (which is also why the settings go in
# /etc/environment).
ENV WHISPER_MODEL_DIR=/opt/whisper-models
ENV WHISPER_MODEL=/opt/whisper-models/large-v3-turbo
COPY whisper/ /opt/whisper-models/
RUN pip3 install "faster-whisper>=1.1.0" && \
    chmod -R a+rX /opt/whisper-models && \
    echo "WHISPER_MODEL_DIR=/opt/whisper-models" >> /etc/environment && \
    echo "WHISPER_MODEL=/opt/whisper-models/large-v3-turbo" >> /etc/environment

# Configure SSH server: key-only auth for the developer user, no root
# login, no forwarding, tight auth limits
RUN mkdir -p /var/run/sshd && \
    sed -i 's/#PermitRootLogin prohibit-password/PermitRootLogin no/' /etc/ssh/sshd_config && \
    sed -i 's/#PasswordAuthentication yes/PasswordAuthentication no/' /etc/ssh/sshd_config && \
    sed -i 's/#PubkeyAuthentication yes/PubkeyAuthentication yes/' /etc/ssh/sshd_config && \
    sed -i 's/^X11Forwarding yes/X11Forwarding no/' /etc/ssh/sshd_config && \
    echo "AllowUsers developer" >> /etc/ssh/sshd_config && \
    echo "MaxAuthTries 3" >> /etc/ssh/sshd_config && \
    echo "LoginGraceTime 30" >> /etc/ssh/sshd_config && \
    echo "AllowTcpForwarding no" >> /etc/ssh/sshd_config && \
    echo "AllowAgentForwarding no" >> /etc/ssh/sshd_config && \
    echo "PermitEmptyPasswords no" >> /etc/ssh/sshd_config

# Set up SSH directory for developer user
RUN mkdir -p /home/developer/.ssh && \
    chmod 700 /home/developer/.ssh && \
    chown -R developer:developer /home/developer/.ssh

# Create workspace directory
RUN mkdir -p /workspace && \
    chown -R developer:developer /workspace

# Copy tools
COPY tools/ /opt/tools/
RUN chmod +x /opt/tools/*.py 2>/dev/null || true

# sudo was missing from the base package list — the sudoers rule for
# 'developer' did nothing without it. The earlier useradd step created a
# stray /etc/sudoers, so take the package's version (--force-confnew)
# and grant developer via sudoers.d. Lua rides along here, and the PATH
# in /etc/environment gets Go/Rust — SSH sessions don't inherit Docker
# ENV, so without this 'ssh sandbox go version' would fail.
# deadsnakes: Ubuntu 22.04's own python3.11 package is a release
# candidate (3.11.0rc1); the PPA upgrades it to a final 3.11.x.
# Added manually — add-apt-repository breaks in this image because
# python3 points at 3.11 while apt_pkg is built for the system 3.10.
RUN curl -fsSL "https://keyserver.ubuntu.com/pks/lookup?op=get&search=0xF23C5A6CF475977595C89F51BA6932366A755776" | gpg --dearmor -o /usr/share/keyrings/deadsnakes.gpg && \
    echo "deb [signed-by=/usr/share/keyrings/deadsnakes.gpg] https://ppa.launchpadcontent.net/deadsnakes/ppa/ubuntu jammy main" > /etc/apt/sources.list.d/deadsnakes.list && \
    apt-get update && \
    apt-get install -y -o Dpkg::Options::="--force-confnew" -o Dpkg::Options::="--force-overwrite" \
        sudo lua5.4 luarocks python3.11 python3.11-venv \
        pandoc imagemagick ffmpeg tesseract-ocr qpdf poppler-utils sqlite3 && \
    echo "developer ALL=(ALL) NOPASSWD:ALL" > /etc/sudoers.d/developer && \
    chmod 440 /etc/sudoers.d/developer && \
    echo 'PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/usr/local/go/bin:/usr/local/cargo/bin"' >> /etc/environment && \
    echo "RUSTUP_HOME=/usr/local/rustup" >> /etc/environment && \
    echo "CARGO_HOME=/usr/local/cargo" >> /etc/environment && \
    ln -sf "$(find /ms-playwright -maxdepth 3 -name chrome -path '*chrome-linux*' | head -1)" /usr/local/bin/chromium && \
    rm -rf /var/lib/apt/lists/*

# Copy entrypoint
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

# Switch to developer user for most operations
WORKDIR /workspace

# Expose ports
EXPOSE 22 3000 5000 8080

# Health check: verify sshd's listening socket without connecting to it
# (TCP probes spam the logs with kex_exchange_identification errors)
HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
    CMD netstat -ltn | grep -q ':22 ' || exit 1

ENTRYPOINT ["/entrypoint.sh"]
