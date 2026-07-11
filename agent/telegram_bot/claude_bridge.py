"""
Claude Code CLI Bridge - Manages Claude sessions and communication.
Handles persistent sessions, message streaming, and multi-message responses.
"""

import asyncio
import base64
import json
import os
import shlex
import time
from dataclasses import dataclass, field
from typing import AsyncIterator, Optional, Callable, Awaitable
from pathlib import Path
import structlog

from .runtime_config import get_config

logger = structlog.get_logger()

# Maximum message length for Telegram
TELEGRAM_MAX_LENGTH = 4096


@dataclass
class ClaudeSession:
    """Represents an active Claude conversation session."""
    user_id: int
    session_id: Optional[str] = None
    process: Optional[asyncio.subprocess.Process] = None
    created_at: float = field(default_factory=time.time)
    last_activity: float = field(default_factory=time.time)
    is_busy: bool = False
    current_task: Optional[str] = None


class ClaudeBridge:
    """Bridge between Telegram and Claude Code CLI."""

    def __init__(
        self,
        workspace_path: str = "/workspace",
        sandbox_host: str = "sandbox",
    ):
        self.workspace_path = Path(workspace_path)
        self.sandbox_host = sandbox_host

        # Active sessions per user
        self._sessions: dict[int, ClaudeSession] = {}

        # Session ID storage for resume functionality — persisted so
        # conversations survive container restarts (Claude's own history
        # lives in ~/.claude, which is already a persistent volume)
        self._session_ids: dict[int, str] = {}
        self._session_ids_path = Path(
            os.path.expanduser("~/.claude/claude-session-ids.json")
        )
        self._load_session_ids()

        # Activity feed subscribers (web UI): queues receiving all events
        self._subscribers: set[asyncio.Queue] = set()

        logger.info(
            "ClaudeBridge initialized",
            workspace=str(self.workspace_path),
            sandbox=sandbox_host,
        )

    def _load_session_ids(self) -> None:
        try:
            if self._session_ids_path.exists():
                data = json.loads(self._session_ids_path.read_text(encoding="utf-8"))
                self._session_ids = {int(k): v for k, v in data.items()}
                if self._session_ids:
                    logger.info(
                        "Restored Claude conversations", count=len(self._session_ids)
                    )
        except Exception as e:
            logger.warning("Could not load session ids", error=str(e))

    def _save_session_ids(self) -> None:
        try:
            self._session_ids_path.parent.mkdir(parents=True, exist_ok=True)
            self._session_ids_path.write_text(
                json.dumps({str(k): v for k, v in self._session_ids.items()}),
                encoding="utf-8",
            )
        except Exception as e:
            logger.warning("Could not persist session ids", error=str(e))

    def subscribe(self) -> asyncio.Queue:
        """Subscribe to the live activity feed (all users' events)."""
        queue: asyncio.Queue = asyncio.Queue(maxsize=1000)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self._subscribers.discard(queue)

    def _publish(self, user_id: int, event_type: str, **data) -> None:
        """Push an event to all activity subscribers (drops if a
        subscriber's queue is full — the feed is best-effort)."""
        if not self._subscribers:
            return
        event = {
            "user": user_id,
            "source": "web" if user_id == 0 else "telegram",
            "type": event_type,
            "ts": time.time(),
            **data,
        }
        for queue in list(self._subscribers):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                pass

    def get_session(self, user_id: int) -> Optional[ClaudeSession]:
        """Get an existing session for a user."""
        return self._sessions.get(user_id)

    def is_busy(self, user_id: int) -> bool:
        """Check if user's session is currently processing."""
        session = self._sessions.get(user_id)
        return session.is_busy if session else False

    async def reset_session(self, user_id: int) -> bool:
        """Reset a user's Claude session (clear conversation history)."""
        if user_id in self._sessions:
            session = self._sessions[user_id]
            # Kill any running process
            if session.process and session.process.returncode is None:
                try:
                    session.process.terminate()
                    await asyncio.wait_for(session.process.wait(), timeout=5.0)
                except Exception as e:
                    logger.warning("Error terminating session process", error=str(e))
                    session.process.kill()

            del self._sessions[user_id]

        # Clear stored session ID
        self._session_ids.pop(user_id, None)
        self._save_session_ids()

        logger.info("Session reset", user_id=user_id)
        return True

    async def cancel_current(self, user_id: int) -> bool:
        """Cancel the current Claude operation for a user."""
        session = self._sessions.get(user_id)
        if not session or not session.is_busy:
            return False

        if session.process and session.process.returncode is None:
            try:
                session.process.terminate()
                await asyncio.wait_for(session.process.wait(), timeout=5.0)
            except asyncio.TimeoutError:
                session.process.kill()
            except Exception as e:
                logger.warning("Error cancelling operation", error=str(e))

        session.is_busy = False
        session.current_task = None
        logger.info("Operation cancelled", user_id=user_id)
        return True

    def _build_claude_command(
        self,
        message: str,
        user_id: int,
        resume: bool = True,
    ) -> list[str]:
        """Build the Claude CLI command."""
        cmd = [
            "claude",
            "--dangerously-skip-permissions",  # Bypass permission prompts
            "--output-format", "stream-json",  # JSON streaming for parsing
            "--verbose",  # Required by the CLI when combining --print with stream-json
        ]

        # Runtime-configurable options (web UI settings)
        config = get_config()
        model = config.get("claude", "model")
        if model:
            cmd.extend(["--model", model])
        system_prompt = config.get("claude", "append_system_prompt")
        if system_prompt:
            cmd.extend(["--append-system-prompt", system_prompt])

        # Resume existing session if available
        session_id = self._session_ids.get(user_id)
        if resume and session_id:
            cmd.extend(["--resume", session_id])

        # Add the message as a prompt
        cmd.extend(["--print", message])

        return cmd

    async def send_message(
        self,
        user_id: int,
        message: str,
        on_chunk: Optional[Callable[[str], Awaitable[None]]] = None,
        on_tool_use: Optional[Callable[[str, str], Awaitable[None]]] = None,
    ) -> AsyncIterator[str]:
        """
        Send a message to Claude and stream the response.

        Args:
            user_id: Telegram user ID
            message: Message to send to Claude
            on_chunk: Callback for text chunks
            on_tool_use: Callback for tool usage (tool_name, status)

        Yields:
            Response text chunks
        """
        # Create or get session
        if user_id not in self._sessions:
            self._sessions[user_id] = ClaudeSession(user_id=user_id)

        session = self._sessions[user_id]

        if session.is_busy:
            yield "Claude is still processing your previous request. Use /cancel to stop it."
            return

        session.is_busy = True
        session.current_task = message[:50] + "..." if len(message) > 50 else message
        session.last_activity = time.time()
        self._publish(user_id, "prompt", text=message[:1000])

        try:
            cmd = self._build_claude_command(message, user_id)
            logger.info("Executing Claude command", user_id=user_id, cmd=cmd[:3])

            # Start the process. Large tool results arrive as single JSON
            # lines that can exceed the 64KB default StreamReader limit.
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(self.workspace_path),
                env={**os.environ, "TERM": "dumb"},
                limit=10 * 1024 * 1024,
            )
            session.process = process

            response_buffer = []
            current_text = ""

            # Read output line by line
            async for line in self._read_stream(process.stdout):
                line = line.strip()
                if not line:
                    continue

                try:
                    # Parse JSON streaming output
                    data = json.loads(line)
                    event_type = data.get("type")

                    if event_type == "assistant":
                        # Extract content from the assistant message. A run can
                        # contain several assistant messages (one per turn when
                        # tools are used), so only diff against the previous
                        # text when it is actually a re-emission of the same
                        # message; otherwise treat it as a new message.
                        content = data.get("message", {}).get("content", [])
                        for block in content:
                            block_type = block.get("type")
                            if block_type == "tool_use":
                                self._publish(
                                    user_id, "tool", name=block.get("name", "unknown")
                                )
                                if on_tool_use:
                                    await on_tool_use(block.get("name", "unknown"), "started")
                            elif block_type == "text":
                                text = block.get("text", "")
                                if not text or text == current_text:
                                    continue
                                if current_text and text.startswith(current_text):
                                    new_text = text[len(current_text):]
                                elif current_text:
                                    new_text = "\n\n" + text
                                else:
                                    new_text = text
                                current_text = text
                                if new_text:
                                    response_buffer.append(new_text)
                                    self._publish(user_id, "chunk", text=new_text)
                                    if on_chunk:
                                        await on_chunk(new_text)
                                    yield new_text

                    elif event_type == "content_block_delta":
                        # Streaming text delta
                        delta = data.get("delta", {})
                        if delta.get("type") == "text_delta":
                            text = delta.get("text", "")
                            if text:
                                response_buffer.append(text)
                                if on_chunk:
                                    await on_chunk(text)
                                yield text

                    elif event_type == "tool_use":
                        # Tool being used
                        tool_name = data.get("name", "unknown")
                        if on_tool_use:
                            await on_tool_use(tool_name, "started")

                    elif event_type == "tool_result":
                        # Tool completed
                        if on_tool_use:
                            await on_tool_use(data.get("name", "unknown"), "completed")

                    elif event_type == "result":
                        # Final result - extract session ID for resume
                        session_id = data.get("session_id")
                        if session_id:
                            self._session_ids[user_id] = session_id
                            self._save_session_ids()
                            logger.info(
                                "Session ID stored",
                                user_id=user_id,
                                session_id=session_id[:20] + "...",
                            )

                        # Get final text if not already yielded
                        result_text = data.get("result", "")
                        if result_text and not response_buffer:
                            yield result_text

                    elif event_type == "error":
                        error_msg = data.get("error", {}).get("message", "Unknown error")
                        logger.error("Claude error", error=error_msg)
                        yield f"\n\nError: {error_msg}"

                except json.JSONDecodeError:
                    # Not JSON, might be raw output
                    if line and not line.startswith("{"):
                        response_buffer.append(line)
                        yield line

            # Wait for process to complete
            await process.wait()

            # Check for errors
            if process.returncode != 0:
                stderr = await process.stderr.read()
                if stderr:
                    error_text = stderr.decode().strip()
                    logger.error("Claude process error", error=error_text)
                    yield f"\n\nError: {error_text}"

        except asyncio.CancelledError:
            logger.info("Claude operation cancelled", user_id=user_id)
            yield "\n\nOperation cancelled."
        except Exception as e:
            logger.exception("Error in Claude bridge", error=str(e))
            yield f"\n\nError communicating with Claude: {str(e)}"
        finally:
            session.is_busy = False
            session.current_task = None
            session.process = None
            self._publish(user_id, "done")

    async def _read_stream(
        self, stream: asyncio.StreamReader
    ) -> AsyncIterator[str]:
        """Read lines from a stream asynchronously."""
        while True:
            line = await stream.readline()
            if not line:
                break
            yield line.decode("utf-8", errors="replace")

    async def execute_ssh_command(
        self, command: str, timeout: int = 60
    ) -> tuple[int, str, str]:
        """
        Execute a command on the sandbox via SSH.

        Returns:
            (return_code, stdout, stderr)
        """
        ssh_cmd = [
            "ssh",
            "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null",
            "-o", "LogLevel=ERROR",
            f"developer@{self.sandbox_host}",
            command,
        ]

        try:
            process = await asyncio.create_subprocess_exec(
                *ssh_cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            stdout, stderr = await asyncio.wait_for(
                process.communicate(), timeout=timeout
            )

            return (
                process.returncode,
                stdout.decode("utf-8", errors="replace"),
                stderr.decode("utf-8", errors="replace"),
            )
        except asyncio.TimeoutError:
            process.kill()
            return -1, "", "Command timed out"
        except Exception as e:
            return -1, "", str(e)

    async def create_ssh_process(self, command: str) -> asyncio.subprocess.Process:
        """
        Start a command on the sandbox via SSH with stdout/stderr merged,
        for live streaming (used by the web terminal). Caller reads
        process.stdout and is responsible for killing the process.
        """
        wrapped = f"cd {shlex.quote(str(self.workspace_path))} 2>/dev/null; {command}"
        ssh_cmd = [
            "ssh",
            "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null",
            "-o", "LogLevel=ERROR",
            f"developer@{self.sandbox_host}",
            wrapped,
        ]
        return await asyncio.create_subprocess_exec(
            *ssh_cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            limit=1024 * 1024,
        )

    async def take_screenshot(self, url: str) -> Optional[bytes]:
        """
        Take a screenshot of a URL using the sandbox.

        Returns:
            PNG image bytes or None on error
        """
        # Use the screenshot tool on the sandbox
        screenshot_path = f"/tmp/screenshot_{int(time.time())}.png"

        cmd = f"python3 /opt/tools/screenshot.py '{url}' '{screenshot_path}'"
        returncode, stdout, stderr = await self.execute_ssh_command(cmd, timeout=30)

        if returncode != 0:
            logger.error("Screenshot failed", error=stderr)
            return None

        # Read the screenshot file
        cat_code, image_data, _ = await self.execute_ssh_command(
            f"cat {screenshot_path} | base64", timeout=10
        )

        if cat_code != 0:
            return None

        # Clean up
        await self.execute_ssh_command(f"rm -f {screenshot_path}", timeout=5)

        try:
            return base64.b64decode(image_data.strip())
        except Exception:
            return None

    async def list_files(self, path: str = "") -> list[str]:
        """List files in the workspace."""
        full_path = str(self.workspace_path / path) if path else str(self.workspace_path)
        cmd = f"ls -la {full_path}"
        returncode, stdout, stderr = await self.execute_ssh_command(cmd, timeout=10)

        if returncode != 0:
            return [f"Error: {stderr}"]

        return stdout.strip().split("\n")

    async def get_status(self) -> dict:
        """Get status of the Claude bridge and sandbox."""
        # Check sandbox connectivity
        returncode, stdout, stderr = await self.execute_ssh_command(
            "echo 'ok'", timeout=5
        )
        sandbox_ok = returncode == 0

        # Check Docker in sandbox
        docker_code, docker_out, _ = await self.execute_ssh_command(
            "docker info --format '{{.ServerVersion}}' 2>/dev/null || echo 'unavailable'",
            timeout=10,
        )

        return {
            "sandbox_connected": sandbox_ok,
            "sandbox_host": self.sandbox_host,
            "workspace": str(self.workspace_path),
            "active_sessions": len(self._sessions),
            "docker_version": docker_out.strip() if docker_code == 0 else "unavailable",
        }


# Global bridge instance
_bridge: Optional[ClaudeBridge] = None


def init_bridge(**kwargs) -> ClaudeBridge:
    """Initialize the global Claude bridge."""
    global _bridge
    _bridge = ClaudeBridge(**kwargs)
    return _bridge


def get_bridge() -> ClaudeBridge:
    """Get the global Claude bridge."""
    if _bridge is None:
        raise RuntimeError("Claude bridge not initialized. Call init_bridge() first.")
    return _bridge
