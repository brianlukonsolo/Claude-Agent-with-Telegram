"""
Main Telegram bot entry point.
"""

import asyncio
import os
import sys
import structlog
import uvicorn
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    filters,
)

from .auth import init_auth
from .claude_bridge import init_bridge
from .runtime_config import get_config
from . import handlers

# Configure structured logging
structlog.configure(
    processors=[
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
        structlog.dev.ConsoleRenderer(),
    ],
    wrapper_class=structlog.stdlib.BoundLogger,
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    cache_logger_on_first_use=True,
)

logger = structlog.get_logger()


def get_required_env(name: str) -> str:
    """Get a required environment variable or exit."""
    value = os.environ.get(name)
    if not value:
        logger.error(f"Missing required environment variable: {name}")
        sys.exit(1)
    return value


async def post_init(application: Application) -> None:
    """Post-initialization hook."""
    logger.info("Bot initialized successfully")

    # Log bot info
    bot = application.bot
    me = await bot.get_me()
    logger.info(f"Bot username: @{me.username}")


async def error_handler(update: Update, context) -> None:
    """Handle errors in the bot."""
    logger.error("Exception while handling an update", exc_info=context.error)

    if update and update.effective_message:
        await update.effective_message.reply_text(
            "An error occurred while processing your request. Please try again."
        )


def main():
    """Main entry point."""
    logger.info("Starting Claude Agent Telegram Bot...")

    # Load configuration from environment
    bot_token = get_required_env("TELEGRAM_BOT_TOKEN")
    auth_password = get_required_env("TELEGRAM_AUTH_PASSWORD")
    workspace_path = os.environ.get("WORKSPACE_PATH", "/workspace")
    sandbox_host = os.environ.get("SANDBOX_HOST", "sandbox")

    # Runtime settings (web UI) override environment defaults
    config = get_config()
    effective_password = config.get("telegram", "auth_password") or auth_password
    timeout_minutes = int(config.get("telegram", "session_timeout_minutes") or 0)

    # Initialize authentication (sessions persist across restarts in the
    # claude-config volume)
    init_auth(
        password=effective_password,
        session_timeout=timeout_minutes * 60 if timeout_minutes else None,
        max_failed_attempts=int(config.get("telegram", "max_failed_attempts")),
        lockout_duration=int(config.get("telegram", "lockout_duration_seconds")),
        persist_path=os.path.expanduser("~/.claude/auth-sessions.json"),
    )
    logger.info("Authentication initialized")

    # Initialize Claude bridge
    init_bridge(
        workspace_path=workspace_path,
        sandbox_host=sandbox_host,
    )
    logger.info("Claude bridge initialized")

    # Create the Application
    application = (
        Application.builder()
        .token(bot_token)
        .post_init(post_init)
        .build()
    )

    # Register command handlers
    application.add_handler(CommandHandler("start", handlers.start_handler))
    application.add_handler(CommandHandler("help", handlers.help_handler))
    application.add_handler(CommandHandler("auth", handlers.auth_handler))
    application.add_handler(CommandHandler("logout", handlers.logout_handler))
    application.add_handler(CommandHandler("claude", handlers.claude_handler))
    application.add_handler(CommandHandler("c", handlers.claude_handler))  # Shorthand
    application.add_handler(CommandHandler("reset", handlers.reset_handler))
    application.add_handler(CommandHandler("cancel", handlers.cancel_handler))
    application.add_handler(CommandHandler("screenshot", handlers.screenshot_handler))
    application.add_handler(CommandHandler("files", handlers.files_handler))
    application.add_handler(CommandHandler("download", handlers.download_handler))
    application.add_handler(CommandHandler("upload", handlers.upload_handler))
    application.add_handler(CommandHandler("status", handlers.status_handler))

    # Handle regular messages (for authenticated users to chat without /claude prefix)
    application.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handlers.message_handler,
        )
    )

    # Handle media: documents, photos, and voice notes / audio
    application.add_handler(
        MessageHandler(
            filters.Document.ALL | filters.VIDEO | filters.VIDEO_NOTE,
            handlers.upload_handler,
        )
    )
    application.add_handler(
        MessageHandler(
            filters.PHOTO,
            handlers.photo_handler,
        )
    )
    application.add_handler(
        MessageHandler(
            filters.VOICE | filters.AUDIO,
            handlers.voice_handler,
        )
    )

    # Register error handler
    application.add_error_handler(error_handler)

    web_host = os.environ.get("WEB_HOST", "0.0.0.0")
    web_port = int(os.environ.get("WEB_PORT", "8090"))

    logger.info("Starting bot and web UI...", web_port=web_port)
    asyncio.run(run_bot_and_web(application, web_host, web_port))


async def run_bot_and_web(application: Application, host: str, port: int) -> None:
    """Run Telegram polling and the web UI on the same event loop."""
    # Imported here so the telegram_bot package stays importable on its own
    from webui.server import create_app

    server = uvicorn.Server(
        uvicorn.Config(
            create_app(),
            host=host,
            port=port,
            log_level="warning",
            access_log=False,
        )
    )

    async with application:  # initialize() / shutdown()
        await application.start()
        await application.updater.start_polling(
            allowed_updates=Update.ALL_TYPES,
            drop_pending_updates=True,
        )
        logger.info("Web UI listening", host=host, port=port)
        try:
            # serve() handles SIGINT/SIGTERM and returns on shutdown
            await server.serve()
        finally:
            await application.updater.stop()
            await application.stop()


if __name__ == "__main__":
    main()
