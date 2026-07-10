#!/bin/bash
# Generate SSH keys for Claude Agent <-> Sandbox communication
# Run this before first deployment

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
KEYS_DIR="$PROJECT_DIR/.ssh-keys"

echo "=== SSH Key Generator for Claude Agent ==="
echo ""

# Create keys directory
mkdir -p "$KEYS_DIR"

# Generate key pair
KEY_FILE="$KEYS_DIR/claude_agent_key"

if [ -f "$KEY_FILE" ]; then
    echo "SSH keys already exist at: $KEY_FILE"
    read -p "Regenerate? This will invalidate existing deployments. (y/N) " -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        echo "Keeping existing keys."
        exit 0
    fi
    rm -f "$KEY_FILE" "$KEY_FILE.pub"
fi

echo "Generating Ed25519 key pair..."
ssh-keygen -t ed25519 -f "$KEY_FILE" -N "" -C "claude-agent-$(date +%Y%m%d)"

# Set permissions
chmod 600 "$KEY_FILE"
chmod 644 "$KEY_FILE.pub"

# Create authorized_keys file for sandbox
cp "$KEY_FILE.pub" "$KEYS_DIR/authorized_keys"
chmod 644 "$KEYS_DIR/authorized_keys"

echo ""
echo "=== SSH Keys Generated ==="
echo ""
echo "Private key: $KEY_FILE"
echo "Public key:  $KEY_FILE.pub"
echo "Authorized keys: $KEYS_DIR/authorized_keys"
echo ""
echo "For local Docker development:"
echo "  Keys are automatically mounted via docker-compose volumes"
echo ""
echo "For Azure deployment:"
echo "  Upload these files to Azure File Share 'ssh-keys'"
echo "  Or run: ./deploy/azure-deploy.sh deploy"
echo ""

# Add to gitignore if not already there
GITIGNORE="$PROJECT_DIR/.gitignore"
if ! grep -q ".ssh-keys" "$GITIGNORE" 2>/dev/null; then
    echo "" >> "$GITIGNORE"
    echo "# Generated SSH keys" >> "$GITIGNORE"
    echo ".ssh-keys/" >> "$GITIGNORE"
    echo "Added .ssh-keys/ to .gitignore"
fi

echo "Done!"
