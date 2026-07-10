#!/bin/bash
# Local development setup script
# Run this before first use with docker-compose

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

echo "=== Claude Agent Local Setup ==="
echo ""

cd "$PROJECT_DIR"

# Check for .env file
if [ ! -f ".env" ]; then
    echo "Creating .env from template..."
    cp .env.example .env
    echo ""
    echo "IMPORTANT: Edit .env with your actual values:"
    echo "  - ANTHROPIC_API_KEY"
    echo "  - TELEGRAM_BOT_TOKEN"
    echo "  - TELEGRAM_AUTH_PASSWORD"
    echo ""
    echo "Then run this script again."
    exit 1
fi

# Source .env to check values
set -a
source .env
set +a

# Validate required vars
MISSING=""
[ -z "$ANTHROPIC_API_KEY" ] || [ "$ANTHROPIC_API_KEY" = "sk-ant-api03-xxxxx" ] && MISSING="$MISSING ANTHROPIC_API_KEY"
[ -z "$TELEGRAM_BOT_TOKEN" ] || [ "$TELEGRAM_BOT_TOKEN" = "123456789:ABCdefGHIjklMNOpqrsTUVwxyz" ] && MISSING="$MISSING TELEGRAM_BOT_TOKEN"
[ -z "$TELEGRAM_AUTH_PASSWORD" ] || [ "$TELEGRAM_AUTH_PASSWORD" = "your-secure-password-here" ] && MISSING="$MISSING TELEGRAM_AUTH_PASSWORD"

if [ -n "$MISSING" ]; then
    echo "ERROR: Please set the following in .env:"
    echo "$MISSING"
    exit 1
fi

echo "Environment configuration OK"
echo ""

# Build containers
echo "Building Docker containers..."
docker-compose build

echo ""
echo "=== Setup Complete ==="
echo ""
echo "To start the agent:"
echo "  docker-compose up"
echo ""
echo "To start in background:"
echo "  docker-compose up -d"
echo ""
echo "To view logs:"
echo "  docker-compose logs -f"
echo ""
echo "To stop:"
echo "  docker-compose down"
echo ""
echo "Your Telegram bot is ready to use!"
echo "1. Open Telegram"
echo "2. Find your bot"
echo "3. Send: /auth $TELEGRAM_AUTH_PASSWORD"
echo "4. Start chatting with Claude!"
echo ""
echo "Web UI: http://localhost:8090 (same password)"
