"""
Web UI backend: chat with Claude, browse workspace files, run commands
in the sandbox with live output, and edit runtime settings.

Runs on the same asyncio loop as the Telegram bot and shares its
AuthManager, ClaudeBridge, and RuntimeConfig singletons.
"""

import asyncio
import os
import re
import secrets
import time
from pathlib import Path
from typing import Optional

import structlog
from fastapi import (
    Cookie,
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import FileResponse, JSONResponse

from telegram_bot.auth import get_auth
from telegram_bot.claude_bridge import get_bridge
from telegram_bot.runtime_config import get_config

logger = structlog.get_logger()

# Claude sessions are keyed by Telegram user id; the web UI uses this
# reserved id (real Telegram ids are always positive)
WEB_USER_ID = 0

STATIC_DIR = Path(__file__).parent / "static"

SESSION_COOKIE = "webui_session"

# Active browser session tokens (in-memory; log in again after a restart)
_tokens: set[str] = set()

# Login rate limiting: ip -> (failure_count, first_failure_time)
_login_failures: dict[str, tuple[int, float]] = {}
LOGIN_MAX_FAILURES = 10
LOGIN_LOCKOUT_SECONDS = 300

MAX_PREVIEW_BYTES = 256 * 1024


def _require_token(
    session: Optional[str] = Cookie(default=None, alias=SESSION_COOKIE),
) -> None:
    if not session or session not in _tokens:
        raise HTTPException(status_code=401, detail="Not authenticated")


def _ws_authenticated(websocket: WebSocket) -> bool:
    token = websocket.cookies.get(SESSION_COOKIE)
    return bool(token and token in _tokens)


def _resolve_workspace_path(rel_path: str) -> Path:
    """Resolve a request path inside the workspace, rejecting escapes."""
    base = get_bridge().workspace_path.resolve()
    target = (base / rel_path.lstrip("/")).resolve()
    if target != base and base not in target.parents:
        raise HTTPException(status_code=400, detail="Path escapes the workspace")
    return target


def _sanitize_filename(name: str) -> str:
    name = os.path.basename(name or "")
    name = re.sub(r"[^\w.\-]", "_", name)
    return name or f"file_{int(time.time())}"


def create_app() -> FastAPI:
    app = FastAPI(title="Claude Agent", docs_url=None, redoc_url=None)

    # ---- Authentication -------------------------------------------------

    @app.post("/api/login")
    async def login(request: Request):
        ip = request.client.host if request.client else "unknown"
        now = time.time()
        count, first = _login_failures.get(ip, (0, now))
        if now - first > LOGIN_LOCKOUT_SECONDS:
            count, first = 0, now
        if count >= LOGIN_MAX_FAILURES:
            raise HTTPException(429, "Too many failed attempts. Try again later.")

        body = await request.json()
        password = str(body.get("password", ""))
        if not password or not get_auth().verify_password(password):
            _login_failures[ip] = (count + 1, first)
            logger.warning("Web UI login failed", ip=ip)
            raise HTTPException(401, "Invalid password")

        _login_failures.pop(ip, None)
        token = secrets.token_urlsafe(32)
        _tokens.add(token)
        logger.info("Web UI login", ip=ip)

        # Mark the cookie Secure when served over TLS (directly or via a
        # reverse proxy such as Kong, which sets X-Forwarded-Proto)
        scheme = request.headers.get("x-forwarded-proto", request.url.scheme)
        response = JSONResponse({"ok": True})
        response.set_cookie(
            SESSION_COOKIE,
            token,
            httponly=True,
            samesite="strict",
            secure=scheme == "https",
            max_age=30 * 24 * 3600,
        )
        return response

    @app.post("/api/logout")
    async def logout(
        session: Optional[str] = Cookie(default=None, alias=SESSION_COOKIE),
    ):
        if session:
            _tokens.discard(session)
        response = JSONResponse({"ok": True})
        response.delete_cookie(SESSION_COOKIE)
        return response

    @app.get("/api/me", dependencies=[Depends(_require_token)])
    async def me():
        return {"ok": True}

    # ---- Status ----------------------------------------------------------

    @app.get("/api/status", dependencies=[Depends(_require_token)])
    async def status():
        return await get_bridge().get_status()

    # ---- Files -----------------------------------------------------------

    @app.get("/api/files", dependencies=[Depends(_require_token)])
    async def list_files(path: str = ""):
        target = _resolve_workspace_path(path)
        if not target.is_dir():
            raise HTTPException(404, "Directory not found")
        entries = []
        for child in sorted(
            target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())
        ):
            try:
                stat = child.stat()
            except OSError:
                continue
            entries.append(
                {
                    "name": child.name,
                    "is_dir": child.is_dir(),
                    "size": stat.st_size,
                    "mtime": int(stat.st_mtime),
                }
            )
        return {"path": path, "entries": entries}

    @app.get("/api/file", dependencies=[Depends(_require_token)])
    async def read_file(path: str):
        target = _resolve_workspace_path(path)
        if not target.is_file():
            raise HTTPException(404, "File not found")
        with target.open("rb") as f:
            data = f.read(MAX_PREVIEW_BYTES + 1)
        truncated = len(data) > MAX_PREVIEW_BYTES
        data = data[:MAX_PREVIEW_BYTES]
        try:
            content = data.decode("utf-8")
        except UnicodeDecodeError:
            return {"binary": True, "size": target.stat().st_size}
        return {"binary": False, "content": content, "truncated": truncated}

    @app.get("/api/download", dependencies=[Depends(_require_token)])
    async def download(path: str):
        target = _resolve_workspace_path(path)
        if not target.is_file():
            raise HTTPException(404, "File not found")
        return FileResponse(target, filename=target.name)

    @app.post("/api/upload", dependencies=[Depends(_require_token)])
    async def upload(path: str = Form(""), file: UploadFile = File(...)):
        target_dir = _resolve_workspace_path(path)
        if not target_dir.is_dir():
            raise HTTPException(404, "Directory not found")
        dest = target_dir / _sanitize_filename(file.filename)
        dest.write_bytes(await file.read())
        logger.info("Web UI upload", path=str(dest))
        return {"ok": True, "name": dest.name}

    # ---- Settings ----------------------------------------------------------

    @app.get("/api/settings", dependencies=[Depends(_require_token)])
    async def get_settings():
        values = get_config().as_dict()
        # Never send the password to the browser
        values["telegram"]["auth_password"] = ""
        return values

    @app.put("/api/settings", dependencies=[Depends(_require_token)])
    async def update_settings(request: Request):
        changes = await request.json()
        # An empty password field means "leave unchanged"
        telegram = changes.get("telegram")
        if isinstance(telegram, dict) and not telegram.get("auth_password"):
            telegram.pop("auth_password", None)

        config = get_config()
        try:
            config.update(changes)
        except (ValueError, TypeError) as e:
            raise HTTPException(400, str(e))

        # Apply immediately to the running bot
        auth = get_auth()
        password = config.get("telegram", "auth_password")
        if password:
            auth.set_password(password)
        timeout_minutes = int(config.get("telegram", "session_timeout_minutes") or 0)
        auth.configure(
            session_timeout=timeout_minutes * 60 if timeout_minutes else None,
            max_failed_attempts=int(config.get("telegram", "max_failed_attempts")),
            lockout_duration=int(config.get("telegram", "lockout_duration_seconds")),
        )
        # Claude settings are read by the bridge on each message; no push needed
        return {"ok": True}

    # ---- Chat (WebSocket) --------------------------------------------------

    @app.websocket("/ws/chat")
    async def ws_chat(websocket: WebSocket):
        if not _ws_authenticated(websocket):
            await websocket.close(code=4401)
            return
        await websocket.accept()
        bridge = get_bridge()
        chat_task: Optional[asyncio.Task] = None

        async def run_message(text: str):
            try:
                async def on_tool_use(tool_name: str, tool_status: str):
                    if tool_status == "started":
                        await websocket.send_json({"type": "tool", "name": tool_name})

                async for chunk in bridge.send_message(
                    WEB_USER_ID, text, on_tool_use=on_tool_use
                ):
                    await websocket.send_json({"type": "chunk", "text": chunk})
                await websocket.send_json({"type": "done"})
            except (WebSocketDisconnect, asyncio.CancelledError):
                pass
            except Exception as e:
                logger.exception("Web chat error", error=str(e))
                try:
                    await websocket.send_json({"type": "error", "message": str(e)})
                except Exception:
                    pass

        try:
            while True:
                raw = await websocket.receive_json()
                msg_type = raw.get("type")
                if msg_type == "message":
                    text = (raw.get("text") or "").strip()
                    if not text:
                        continue
                    if bridge.is_busy(WEB_USER_ID):
                        await websocket.send_json(
                            {"type": "error", "message": "Claude is busy. Cancel first."}
                        )
                        continue
                    chat_task = asyncio.create_task(run_message(text))
                elif msg_type == "cancel":
                    await bridge.cancel_current(WEB_USER_ID)
                elif msg_type == "reset":
                    await bridge.reset_session(WEB_USER_ID)
                    await websocket.send_json({"type": "reset"})
        except WebSocketDisconnect:
            pass
        finally:
            if chat_task and not chat_task.done():
                chat_task.cancel()

    # ---- Activity feed (WebSocket) -------------------------------------------
    # Live view of everything Claude is doing, across Telegram and web
    # sessions: prompts, streamed responses, and tool use.

    @app.websocket("/ws/activity")
    async def ws_activity(websocket: WebSocket):
        if not _ws_authenticated(websocket):
            await websocket.close(code=4401)
            return
        await websocket.accept()
        bridge = get_bridge()
        queue = bridge.subscribe()
        try:
            while True:
                event = await queue.get()
                await websocket.send_json(event)
        except WebSocketDisconnect:
            pass
        finally:
            bridge.unsubscribe(queue)

    # ---- Terminal (WebSocket) ------------------------------------------------

    @app.websocket("/ws/terminal")
    async def ws_terminal(websocket: WebSocket):
        if not _ws_authenticated(websocket):
            await websocket.close(code=4401)
            return
        await websocket.accept()
        bridge = get_bridge()
        proc: Optional[asyncio.subprocess.Process] = None
        pump: Optional[asyncio.Task] = None

        async def pump_output(p: asyncio.subprocess.Process):
            try:
                while True:
                    data = await p.stdout.read(4096)
                    if not data:
                        break
                    await websocket.send_json(
                        {"type": "output", "data": data.decode("utf-8", errors="replace")}
                    )
                code = await p.wait()
                await websocket.send_json({"type": "exit", "code": code})
            except (WebSocketDisconnect, asyncio.CancelledError):
                pass
            except Exception as e:
                logger.warning("Terminal stream error", error=str(e))

        try:
            while True:
                raw = await websocket.receive_json()
                msg_type = raw.get("type")
                if msg_type == "run":
                    if proc and proc.returncode is None:
                        await websocket.send_json(
                            {
                                "type": "error",
                                "message": "A command is already running (kill it first).",
                            }
                        )
                        continue
                    command = (raw.get("command") or "").strip()
                    if not command:
                        continue
                    proc = await bridge.create_ssh_process(command)
                    pump = asyncio.create_task(pump_output(proc))
                elif msg_type == "kill":
                    if proc and proc.returncode is None:
                        proc.kill()
        except WebSocketDisconnect:
            pass
        finally:
            if proc and proc.returncode is None:
                proc.kill()
            if pump and not pump.done():
                pump.cancel()

    # ---- Frontend --------------------------------------------------------------

    @app.get("/")
    async def index():
        return FileResponse(STATIC_DIR / "index.html")

    return app
