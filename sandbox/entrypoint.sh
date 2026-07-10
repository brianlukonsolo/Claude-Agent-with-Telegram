#!/bin/bash
set -e

echo "=== Claude Sandbox Starting ==="

# Ensure .ssh directory exists with correct permissions
mkdir -p /home/developer/.ssh
chmod 700 /home/developer/.ssh
touch /home/developer/.ssh/authorized_keys
chmod 600 /home/developer/.ssh/authorized_keys
chown -R developer:developer /home/developer/.ssh

# Start a background watcher to pick up agent's SSH key when available
(
    while true; do
        if [ -f /agent-pubkey/authorized_keys ]; then
            # Check if key has changed
            if ! diff -q /agent-pubkey/authorized_keys /home/developer/.ssh/authorized_keys &>/dev/null; then
                echo "Updating SSH authorized_keys from agent..."
                cp /agent-pubkey/authorized_keys /home/developer/.ssh/authorized_keys
                chmod 600 /home/developer/.ssh/authorized_keys
                chown developer:developer /home/developer/.ssh/authorized_keys
            fi
        fi
        sleep 5
    done
) &

# Set up GitHub CLI authentication if token provided
if [ -n "$GITHUB_TOKEN" ]; then
    echo "Configuring GitHub CLI..."
    su - developer -c "echo '$GITHUB_TOKEN' | gh auth login --with-token" || true
fi

# Docker: prefer a mounted host socket; otherwise start our own daemon.
# The docker CLI only looks at /var/run/docker.sock, so link the host
# socket there when it's mounted at /var/run/docker-host.sock.
if [ -S /var/run/docker-host.sock ]; then
    echo "Using host Docker socket"
    ln -sf /var/run/docker-host.sock /var/run/docker.sock
elif [ -S /var/run/docker.sock ]; then
    echo "Docker socket available"
else
    echo "Starting Docker daemon..."
    dockerd &
    # Wait for Docker to be ready
    for i in {1..30}; do
        if docker info &>/dev/null; then
            echo "Docker daemon is ready"
            break
        fi
        sleep 1
    done
fi

# Ensure workspace permissions
chown -R developer:developer /workspace

# Generate SSH host keys if not present
if [ ! -f /etc/ssh/ssh_host_rsa_key ]; then
    echo "Generating SSH host keys..."
    ssh-keygen -A
fi

echo "Starting SSH server..."
exec /usr/sbin/sshd -D -e
