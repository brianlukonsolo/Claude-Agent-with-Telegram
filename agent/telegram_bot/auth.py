"""
Authentication module for Telegram bot access control.
Supports password-based authentication with session persistence.
"""

import hmac
import json
import os
import time
import hashlib
from pathlib import Path
from typing import Optional, Set
from dataclasses import dataclass
import structlog

logger = structlog.get_logger()


@dataclass
class AuthSession:
    """Represents an authenticated user session."""
    user_id: int
    username: Optional[str]
    authenticated_at: float
    expires_at: Optional[float] = None  # None = never expires


class AuthManager:
    """Manages user authentication and sessions."""

    def __init__(
        self,
        auth_password: str,
        session_timeout: Optional[int] = None,  # None = sessions never expire
        max_failed_attempts: int = 5,
        lockout_duration: int = 300,  # 5 minutes
        persist_path: Optional[str] = None,  # survive container restarts
    ):
        self._password_hash = self._hash_password(auth_password)
        self._session_timeout = session_timeout
        self._max_failed_attempts = max_failed_attempts
        self._lockout_duration = lockout_duration
        self._persist_path = Path(persist_path) if persist_path else None

        # Active sessions: user_id -> AuthSession
        self._sessions: dict[int, AuthSession] = {}
        self._load_sessions()

        # Failed attempts tracking: user_id -> (count, first_attempt_time)
        self._failed_attempts: dict[int, tuple[int, float]] = {}

        # Locked out users: user_id -> lockout_end_time
        self._lockouts: dict[int, float] = {}

        logger.info("AuthManager initialized", session_timeout=session_timeout)

    @staticmethod
    def _hash_password(password: str) -> str:
        """Hash password for secure comparison."""
        return hashlib.sha256(password.encode()).hexdigest()

    def _load_sessions(self) -> None:
        """Restore persisted sessions (dropping any that expired)."""
        if not self._persist_path or not self._persist_path.exists():
            return
        try:
            data = json.loads(self._persist_path.read_text(encoding="utf-8"))
            now = time.time()
            for uid_str, s in data.items():
                expires_at = s.get("expires_at")
                if expires_at and now > expires_at:
                    continue
                user_id = int(uid_str)
                self._sessions[user_id] = AuthSession(
                    user_id=user_id,
                    username=s.get("username"),
                    authenticated_at=s.get("authenticated_at", now),
                    expires_at=expires_at,
                )
            if self._sessions:
                logger.info("Restored auth sessions", count=len(self._sessions))
        except Exception as e:
            logger.warning("Could not load persisted sessions", error=str(e))

    def _save_sessions(self) -> None:
        if not self._persist_path:
            return
        try:
            data = {
                str(uid): {
                    "username": s.username,
                    "authenticated_at": s.authenticated_at,
                    "expires_at": s.expires_at,
                }
                for uid, s in self._sessions.items()
            }
            self._persist_path.parent.mkdir(parents=True, exist_ok=True)
            self._persist_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
            os.chmod(self._persist_path, 0o600)
        except Exception as e:
            logger.warning("Could not persist sessions", error=str(e))

    def verify_password(self, password: str) -> bool:
        """Constant-time password check (also used by the web UI login)."""
        return hmac.compare_digest(self._hash_password(password), self._password_hash)

    def set_password(self, password: str) -> None:
        """Change the auth password at runtime. Existing sessions persist."""
        self._password_hash = self._hash_password(password)
        logger.info("Auth password updated")

    def configure(
        self,
        session_timeout: Optional[int],
        max_failed_attempts: int,
        lockout_duration: int,
    ) -> None:
        """Update auth policy at runtime; applies to future sessions/attempts."""
        self._session_timeout = session_timeout
        self._max_failed_attempts = max_failed_attempts
        self._lockout_duration = lockout_duration
        logger.info(
            "Auth policy updated",
            session_timeout=session_timeout,
            max_failed_attempts=max_failed_attempts,
            lockout_duration=lockout_duration,
        )

    def is_locked_out(self, user_id: int) -> bool:
        """Check if a user is currently locked out."""
        if user_id not in self._lockouts:
            return False

        lockout_end = self._lockouts[user_id]
        if time.time() > lockout_end:
            # Lockout expired
            del self._lockouts[user_id]
            self._failed_attempts.pop(user_id, None)
            return False

        return True

    def get_lockout_remaining(self, user_id: int) -> int:
        """Get remaining lockout time in seconds."""
        if user_id not in self._lockouts:
            return 0
        remaining = self._lockouts[user_id] - time.time()
        return max(0, int(remaining))

    def _record_failed_attempt(self, user_id: int) -> None:
        """Record a failed authentication attempt."""
        current_time = time.time()

        if user_id in self._failed_attempts:
            count, first_attempt = self._failed_attempts[user_id]
            # Reset if more than lockout_duration has passed
            if current_time - first_attempt > self._lockout_duration:
                count = 0
                first_attempt = current_time
            count += 1
            self._failed_attempts[user_id] = (count, first_attempt)
        else:
            count = 1
            self._failed_attempts[user_id] = (count, current_time)

        # Check if should lock out
        if count >= self._max_failed_attempts:
            self._lockouts[user_id] = current_time + self._lockout_duration
            logger.warning(
                "User locked out due to failed attempts",
                user_id=user_id,
                duration=self._lockout_duration,
            )

    def authenticate(
        self, user_id: int, password: str, username: Optional[str] = None
    ) -> tuple[bool, str]:
        """
        Attempt to authenticate a user.

        Returns:
            (success, message) tuple
        """
        # Check lockout
        if self.is_locked_out(user_id):
            remaining = self.get_lockout_remaining(user_id)
            return False, f"Too many failed attempts. Try again in {remaining} seconds."

        # Verify password (constant-time comparison to avoid timing attacks)
        if not self.verify_password(password):
            self._record_failed_attempt(user_id)
            attempts_left = self._max_failed_attempts - self._failed_attempts.get(
                user_id, (0, 0)
            )[0]
            logger.warning("Failed authentication attempt", user_id=user_id)
            return False, f"Invalid password. {max(0, attempts_left)} attempts remaining."

        # Authentication successful
        current_time = time.time()
        expires_at = None
        if self._session_timeout:
            expires_at = current_time + self._session_timeout

        self._sessions[user_id] = AuthSession(
            user_id=user_id,
            username=username,
            authenticated_at=current_time,
            expires_at=expires_at,
        )

        # Clear failed attempts
        self._failed_attempts.pop(user_id, None)
        self._save_sessions()

        logger.info("User authenticated successfully", user_id=user_id, username=username)
        return True, "Authentication successful! You can now use Claude."

    def is_authenticated(self, user_id: int) -> bool:
        """Check if a user has an active session."""
        if user_id not in self._sessions:
            return False

        session = self._sessions[user_id]

        # Check expiration
        if session.expires_at and time.time() > session.expires_at:
            del self._sessions[user_id]
            return False

        return True

    def logout(self, user_id: int) -> bool:
        """End a user's session."""
        if user_id in self._sessions:
            del self._sessions[user_id]
            self._save_sessions()
            logger.info("User logged out", user_id=user_id)
            return True
        return False

    def get_session(self, user_id: int) -> Optional[AuthSession]:
        """Get a user's session if authenticated."""
        if self.is_authenticated(user_id):
            return self._sessions.get(user_id)
        return None

    def get_authenticated_users(self) -> Set[int]:
        """Get set of currently authenticated user IDs."""
        # Clean up expired sessions first
        current_time = time.time()
        expired = [
            uid
            for uid, session in self._sessions.items()
            if session.expires_at and current_time > session.expires_at
        ]
        for uid in expired:
            del self._sessions[uid]

        return set(self._sessions.keys())


# Global auth manager instance (initialized in bot.py)
auth_manager: Optional[AuthManager] = None


def init_auth(password: str, **kwargs) -> AuthManager:
    """Initialize the global auth manager."""
    global auth_manager
    auth_manager = AuthManager(password, **kwargs)
    return auth_manager


def get_auth() -> AuthManager:
    """Get the global auth manager."""
    if auth_manager is None:
        raise RuntimeError("Auth manager not initialized. Call init_auth() first.")
    return auth_manager
