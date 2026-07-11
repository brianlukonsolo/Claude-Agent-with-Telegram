"""
Telegram command and message handlers.
"""

import asyncio
import io
import os
import re
import time
from functools import wraps
import structlog
from telegram import Update, InputFile
from telegram.ext import ContextTypes
from telegram.constants import ParseMode, ChatAction

from .auth import get_auth
from .claude_bridge import get_bridge, TELEGRAM_MAX_LENGTH
from .formatting import format_telegram_html

logger = structlog.get_logger()


def require_auth(func):
    """Decorator to require authentication for a handler."""
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id
        if not get_auth().is_authenticated(user_id):
            await update.message.reply_text(
                "You need to authenticate first.\n"
                "Use: /auth <password>"
            )
            return
        return await func(update, context)
    return wrapper


async def start_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /start command."""
    await update.message.reply_text(
        "Welcome to Claude Agent!\n\n"
        "This bot lets you interact with Claude Code from anywhere.\n\n"
        "First, authenticate with: /auth <password>\n\n"
        "Then you can:\n"
        "- /claude <message> - Talk to Claude\n"
        "- /c <message> - Shorthand for /claude\n"
        "- Send photos, files, or voice notes directly to Claude\n"
        "- /screenshot <url> - Take a screenshot\n"
        "- /files [path] - List workspace files\n"
        "- /status - Check system status\n"
        "- /reset - Start a new conversation\n"
        "- /help - Show all commands"
    )


async def help_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /help command."""
    help_text = """
<b>Available Commands:</b>

<b>Authentication:</b>
/auth &lt;password&gt; - Authenticate with the bot
/logout - End your session

<b>Claude:</b>
/claude &lt;message&gt; - Send a message to Claude
/c &lt;message&gt; - Shorthand for /claude
/reset - Clear conversation history
/cancel - Cancel current operation

<b>Tools:</b>
/screenshot &lt;url&gt; - Take a screenshot of a URL
/files [path] - List files in workspace
/download &lt;path&gt; - Download a file
/status - Show system status

<b>Media:</b>
- Send a photo and Claude will look at it (caption = instructions)
- Send a voice note and it will be transcribed and answered
- Send a file to save it into the workspace (caption = instructions)
- Ask Claude for screenshots or files — it sends them into this chat

<b>Tips:</b>
- Claude maintains conversation context until you /reset
- You can send messages directly without /claude prefix after authenticating
- Large responses will be split into multiple messages
"""
    await update.message.reply_text(help_text, parse_mode=ParseMode.HTML)


async def auth_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /auth command."""
    user_id = update.effective_user.id
    username = update.effective_user.username

    if not context.args:
        await update.message.reply_text("Usage: /auth <password>")
        return

    password = " ".join(context.args)

    # Delete the message containing the password for security
    try:
        await update.message.delete()
    except Exception:
        pass  # May not have delete permissions

    success, message = get_auth().authenticate(user_id, password, username)
    # Don't reply to the original message — it may have just been deleted
    await update.effective_chat.send_message(message)


async def logout_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /logout command."""
    user_id = update.effective_user.id

    if get_auth().logout(user_id):
        # Also reset Claude session
        await get_bridge().reset_session(user_id)
        await update.message.reply_text("Logged out successfully.")
    else:
        await update.message.reply_text("You were not logged in.")


@require_auth
async def claude_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /claude or /c command."""
    if not context.args:
        await update.message.reply_text(
            "Usage: /claude <your message>\n"
            "Example: /claude Help me write a Python function"
        )
        return

    message = " ".join(context.args)
    await process_claude_message(update, context, message)


@require_auth
async def reset_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /reset command."""
    user_id = update.effective_user.id
    await get_bridge().reset_session(user_id)
    await update.message.reply_text(
        "Conversation reset. Starting fresh!\n"
        "Your next message will begin a new conversation."
    )


@require_auth
async def cancel_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /cancel command."""
    user_id = update.effective_user.id

    if await get_bridge().cancel_current(user_id):
        await update.message.reply_text("Operation cancelled.")
    else:
        await update.message.reply_text("No operation to cancel.")


@require_auth
async def screenshot_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /screenshot command."""
    if not context.args:
        await update.message.reply_text("Usage: /screenshot <url>")
        return

    url = context.args[0]
    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    await update.message.reply_chat_action(ChatAction.UPLOAD_PHOTO)

    status_msg = await update.message.reply_text(f"Taking screenshot of {url}...")

    try:
        image_data = await get_bridge().take_screenshot(url)

        if image_data:
            await update.message.reply_photo(
                photo=InputFile(io.BytesIO(image_data), filename="screenshot.png"),
                caption=f"Screenshot of {url}",
            )
            await status_msg.delete()
        else:
            await status_msg.edit_text("Failed to take screenshot. Check the URL and try again.")
    except Exception as e:
        logger.exception("Screenshot error", error=str(e))
        await status_msg.edit_text(f"Error: {str(e)}")


@require_auth
async def files_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /files command."""
    path = context.args[0] if context.args else ""

    await update.message.reply_chat_action(ChatAction.TYPING)

    files = await get_bridge().list_files(path)
    response = "\n".join(files)

    if len(response) > TELEGRAM_MAX_LENGTH:
        response = response[:TELEGRAM_MAX_LENGTH - 100] + "\n\n... (truncated)"

    import html as html_lib
    await update.message.reply_text(
        f"<pre>{html_lib.escape(response, quote=False)}</pre>",
        parse_mode=ParseMode.HTML,
    )


@require_auth
async def download_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /download command."""
    if not context.args:
        await update.message.reply_text("Usage: /download <file_path>")
        return

    file_path = " ".join(context.args)

    await update.message.reply_chat_action(ChatAction.UPLOAD_DOCUMENT)

    bridge = get_bridge()

    # Read file content via SSH
    returncode, content, stderr = await bridge.execute_ssh_command(
        f"cat '{file_path}' | base64", timeout=30
    )

    if returncode != 0:
        await update.message.reply_text(f"Error: {stderr}")
        return

    import base64
    try:
        file_data = base64.b64decode(content.strip())
        filename = os.path.basename(file_path)

        await update.message.reply_document(
            document=InputFile(io.BytesIO(file_data), filename=filename),
            caption=f"Downloaded: {file_path}",
        )
    except Exception as e:
        await update.message.reply_text(f"Error reading file: {str(e)}")


@require_auth
async def status_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /status command."""
    await update.message.reply_chat_action(ChatAction.TYPING)

    status = await get_bridge().get_status()

    status_text = f"""
<b>System Status:</b>

Sandbox: {"Connected" if status['sandbox_connected'] else "Disconnected"}
Sandbox Host: <code>{status['sandbox_host']}</code>
Workspace: <code>{status['workspace']}</code>
Active Sessions: {status['active_sessions']}
Docker: {status['docker_version']}
"""
    await update.message.reply_text(status_text, parse_mode=ParseMode.HTML)


@require_auth
async def message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle regular messages (non-command) from authenticated users."""
    message = update.message.text
    if message:
        await process_claude_message(update, context, message)


async def process_claude_message(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    message: str,
):
    """Process a message through Claude."""
    user_id = update.effective_user.id
    bridge = get_bridge()

    # Check if already processing
    if bridge.is_busy(user_id):
        await update.message.reply_text(
            "Still processing your previous request...\n"
            "Use /cancel to stop it."
        )
        return

    # Send typing indicator
    await update.message.reply_chat_action(ChatAction.TYPING)

    # Create initial response message
    response_msg = await update.message.reply_text("Thinking...")

    response_buffer = []
    last_update_time = 0
    update_interval = 1.0  # Update message every 1 second

    async def on_chunk(chunk: str):
        """Handle incoming text chunks."""
        nonlocal last_update_time
        response_buffer.append(chunk)

        # Throttle updates to avoid rate limiting
        current_time = asyncio.get_event_loop().time()
        if current_time - last_update_time >= update_interval:
            last_update_time = current_time
            await update_response()

    async def on_tool_use(tool_name: str, status: str):
        """Handle tool usage notifications."""
        if status == "started":
            response_buffer.append(f"\n⚙ Using {tool_name}...\n")

    async def update_response():
        """Update the response message with current buffer."""
        text = "".join(response_buffer)
        if not text.strip():
            return

        # Truncate if too long
        if len(text) > TELEGRAM_MAX_LENGTH - 50:
            text = text[:TELEGRAM_MAX_LENGTH - 100] + "\n\n... (response continues)"

        try:
            await response_msg.edit_text(
                format_telegram_html(text), parse_mode=ParseMode.HTML
            )
        except Exception as e:
            # Fallback to plain text if the converted HTML is rejected —
            # log it so formatting regressions are visible, but ignore
            # the routine "message is not modified" case
            if "not modified" not in str(e).lower():
                logger.warning("HTML formatting rejected", error=str(e))
            try:
                await response_msg.edit_text(text)
            except Exception as e2:
                if "not modified" not in str(e2).lower():
                    logger.warning("Failed to update message", error=str(e2))

    try:
        # Process the message through Claude
        async for chunk in bridge.send_message(
            user_id,
            message,
            on_chunk=on_chunk,
            on_tool_use=on_tool_use,
        ):
            pass  # Chunks are handled via callback

        # Final update
        await update_response()

        # If response is very long, send continuation messages.
        # update_response() truncates at MAX - 100 whenever the text exceeds
        # MAX - 50, so the continuation must use the same thresholds.
        full_response = "".join(response_buffer)
        if len(full_response) > TELEGRAM_MAX_LENGTH - 50:
            # Already sent truncated version, send the rest — splitting at
            # paragraph/line boundaries so markdown pairs aren't cut in half
            remaining = full_response[TELEGRAM_MAX_LENGTH - 100:]
            while remaining:
                chunk = remaining[:TELEGRAM_MAX_LENGTH]
                if len(remaining) > TELEGRAM_MAX_LENGTH:
                    cut = max(chunk.rfind("\n\n"), chunk.rfind("\n"))
                    if cut > TELEGRAM_MAX_LENGTH // 2:
                        chunk = chunk[:cut]
                remaining = remaining[len(chunk):]
                try:
                    await update.message.reply_text(
                        format_telegram_html(chunk), parse_mode=ParseMode.HTML
                    )
                except Exception:
                    await update.message.reply_text(chunk)

        # Deliver any files Claude placed in the outbox
        await _drain_outbox(update)

    except Exception as e:
        logger.exception("Error processing Claude message", error=str(e))
        await response_msg.edit_text(f"Error: {str(e)}")


# Files Claude drops here get sent to the Telegram chat after each reply
OUTBOX_DIRNAME = "outbox"
PHOTO_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp"}


async def _drain_outbox(update: Update) -> None:
    """Send every file in /workspace/outbox to the chat, then remove it."""
    outbox = get_bridge().workspace_path / OUTBOX_DIRNAME
    if not outbox.is_dir():
        return
    for path in sorted(p for p in outbox.iterdir() if p.is_file()):
        try:
            size = path.stat().st_size
            if size == 0 or size > 50 * 1024 * 1024:
                reason = "empty" if size == 0 else "over Telegram's 50MB limit"
                await update.message.reply_text(f"(outbox: skipped {path.name} — {reason})")
                continue
            data = io.BytesIO(path.read_bytes())
            # Telegram caps photos at 10MB; larger images go as documents
            if path.suffix.lower() in PHOTO_EXTENSIONS and size <= 10 * 1024 * 1024:
                await update.message.reply_photo(
                    photo=InputFile(data, filename=path.name), caption=path.name
                )
            else:
                await update.message.reply_document(
                    document=InputFile(data, filename=path.name), caption=path.name
                )
            path.unlink()
            logger.info("Outbox file delivered", file=path.name, size=size)
        except Exception as e:
            logger.warning("Outbox delivery failed", file=path.name, error=str(e))


def _sanitize_filename(name: str) -> str:
    """Reduce a Telegram-supplied file name to a safe basename."""
    name = os.path.basename(name or "")
    name = re.sub(r"[^\w.\-]", "_", name)
    return name or f"file_{int(time.time())}"


def _save_to_workspace(data: bytes, filename: str, subdir: str = "uploads") -> str:
    """
    Save bytes into the shared /workspace volume (mounted in both the
    agent and sandbox containers) and return the absolute path.
    """
    dest_dir = get_bridge().workspace_path / subdir
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / filename
    dest.write_bytes(data)
    return str(dest)


async def _download_media(media) -> bytes:
    """Download a Telegram media object (bot API limit: 20MB)."""
    file = await media.get_file()
    return bytes(await file.download_as_bytearray())


async def upload_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle document uploads: save to the workspace, and if the file has
    a caption, hand it straight to Claude as instructions."""
    if not get_auth().is_authenticated(update.effective_user.id):
        await update.message.reply_text("Please authenticate first with /auth <password>")
        return

    message = update.message
    media = message.document or message.video or message.video_note
    if not media:
        await update.message.reply_text(
            "Send a file (as an attachment) to save it into the workspace.\n"
            "Add a caption to have Claude act on it right away."
        )
        return

    try:
        file_data = await _download_media(media)
    except Exception as e:
        await update.message.reply_text(f"Could not download file: {e}")
        return

    filename = getattr(media, "file_name", None) or f"video_{int(time.time())}.mp4"
    path = _save_to_workspace(file_data, _sanitize_filename(filename))
    logger.info("File uploaded", path=path, size=len(file_data))

    caption = (update.message.caption or "").strip()
    if caption:
        prompt = f"The user sent a file via Telegram; it is saved at {path}. {caption}"
        await process_claude_message(update, context, prompt)
    else:
        await update.message.reply_text(
            f"File saved to: {path}\n"
            "Mention it in your next message, or resend with a caption "
            "to have Claude act on it immediately."
        )


@require_auth
async def photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle photos: save to the workspace and hand off to Claude, which
    can view images with its Read tool."""
    photo = update.message.photo[-1]  # largest available resolution

    try:
        file_data = await _download_media(photo)
    except Exception as e:
        await update.message.reply_text(f"Could not download photo: {e}")
        return

    path = _save_to_workspace(file_data, f"photo_{int(time.time())}.jpg")
    logger.info("Photo received", path=path, size=len(file_data))

    caption = (update.message.caption or "").strip()
    instruction = caption or "Look at it and describe what you see, noting anything important."
    prompt = f"The user sent an image via Telegram; it is saved at {path}. {instruction}"
    await process_claude_message(update, context, prompt)


@require_auth
async def voice_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle voice notes and audio files: transcribe in the sandbox with
    Whisper, echo the transcript, then process it like a typed message."""
    media = update.message.voice or update.message.audio
    if not media:
        return

    status_msg = await update.message.reply_text("Transcribing voice note...")

    try:
        file_data = await _download_media(media)
    except Exception as e:
        await status_msg.edit_text(f"Could not download audio: {e}")
        return

    path = _save_to_workspace(file_data, f"voice_{int(time.time())}.oga", subdir=".voice")

    # Generous ceiling so long recordings can finish on CPU
    returncode, stdout, stderr = await get_bridge().execute_ssh_command(
        f"python3 /opt/tools/transcribe.py '{path}'",
        timeout=600,
    )

    try:
        os.remove(path)
    except OSError:
        pass

    transcript = stdout.strip()
    if returncode != 0 or not transcript:
        logger.error("Transcription failed", stderr=stderr[-500:])
        await status_msg.edit_text("Sorry, I couldn't transcribe that voice note.")
        return

    await status_msg.edit_text(f'\U0001F3A4 "{transcript}"')
    await process_claude_message(update, context, transcript)
