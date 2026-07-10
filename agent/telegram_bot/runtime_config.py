"""
Runtime-adjustable configuration, persisted as JSON.

Values here can be changed at runtime from the web UI and override the
environment defaults. The file lives in the claude-config volume by
default so changes survive container restarts; delete the file to fall
back to environment values.
"""

import copy
import json
import os
import threading
from pathlib import Path
from typing import Optional
import structlog

logger = structlog.get_logger()

# Lives alongside Claude's own settings in the claude-config volume
DEFAULT_CONFIG_PATH = os.path.expanduser("~/.claude/agent-settings.json")

DEFAULTS: dict = {
    "telegram": {
        # None/empty = keep the password from TELEGRAM_AUTH_PASSWORD
        "auth_password": None,
        # 0 = sessions never expire
        "session_timeout_minutes": 0,
        "max_failed_attempts": 5,
        "lockout_duration_seconds": 300,
    },
    "claude": {
        # "" = the CLI's default model
        "model": "",
        # Extra instructions appended to Claude's system prompt
        "append_system_prompt": "",
    },
}


class RuntimeConfig:
    """Thread-safe settings store backed by a JSON file."""

    def __init__(self, path: str):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._values = copy.deepcopy(DEFAULTS)
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            for section, values in data.items():
                if section in self._values and isinstance(values, dict):
                    for key, value in values.items():
                        if key in self._values[section]:
                            self._values[section][key] = value
            logger.info("Runtime config loaded", path=str(self.path))
        except Exception as e:
            logger.warning(
                "Failed to load runtime config, using defaults", error=str(e)
            )

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(self._values, indent=2), encoding="utf-8"
        )
        try:
            os.chmod(self.path, 0o600)  # may contain the auth password
        except OSError:
            pass

    def get(self, section: str, key: str):
        with self._lock:
            return self._values[section][key]

    def as_dict(self) -> dict:
        with self._lock:
            return copy.deepcopy(self._values)

    def update(self, changes: dict) -> None:
        """Apply and persist changes; unknown sections/keys are rejected."""
        with self._lock:
            for section, values in changes.items():
                if section not in self._values:
                    raise ValueError(f"Unknown settings section: {section}")
                if not isinstance(values, dict):
                    raise ValueError(f"Settings section must be an object: {section}")
                for key, value in values.items():
                    if key not in self._values[section]:
                        raise ValueError(f"Unknown setting: {section}.{key}")
                    current = DEFAULTS[section][key]
                    if isinstance(current, int) and not isinstance(current, bool):
                        value = int(value)
                    self._values[section][key] = value
            self._save()
        logger.info("Runtime config updated", sections=list(changes.keys()))


# Global instance, lazily created so any module can read settings
_config: Optional[RuntimeConfig] = None


def get_config() -> RuntimeConfig:
    """Get (or lazily create) the global runtime config."""
    global _config
    if _config is None:
        _config = RuntimeConfig(
            os.environ.get("AGENT_CONFIG_PATH", DEFAULT_CONFIG_PATH)
        )
    return _config
