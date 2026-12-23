"""Read explicit judge API settings as data, never as shell commands or environment assignments."""
from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import stat

LIMIT = 65536
FIELDS = {"P2P_PROVIDER", "P2P_MODEL", "P2P_API_KEY", "P2P_SEND_EXCERPTS"}
PROVIDERS = {"openai", "anthropic", "google"}


@dataclass(frozen=True)
class Config:
    provider: str
    model: str
    key: str = field(repr=False)


def _read(path):
    """Return bounded text from a regular file, rejecting symlinks and special files."""
    try:
        first = path.lstat()
    except FileNotFoundError:
        return None
    except OSError:
        raise ValueError("Cannot read .env.") from None
    if not stat.S_ISREG(first.st_mode) or first.st_size > LIMIT:
        raise ValueError(".env must be a regular file (not a symlink), at most 64 KiB.")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    try:
        with os.fdopen(os.open(path, flags), "rb") as f:
            current = os.fstat(f.fileno())
            if not stat.S_ISREG(current.st_mode) or (current.st_dev, current.st_ino) != (first.st_dev, first.st_ino):
                raise ValueError(".env changed while opening.")
            raw = f.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError(".env exceeds 64 KiB.")
        return raw.decode("utf-8-sig")
    except (OSError, UnicodeError):
        raise ValueError("Cannot read .env as UTF-8.") from None


def load(path):
    """Return None for absent/offline settings; reject malformed or unconsented cloud settings.

    Values are restricted literals. Comments occupy their own line; quotes simply
    delimit a value. No substitutions, multiline strings or escape syntax are supported.
    No key is copied into the environment.
    """
    text = _read(Path(path))
    if text is None:
        return None
    values = {}
    if any(ord(c) < 32 and c not in "\r\n\t" or 127 <= ord(c) <= 159 for c in text):
        raise ValueError(".env contains invalid control characters.")
    for line in text.split("\n"):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, sep, value = line.partition("=")
        name, value = name.strip(), value.strip()
        if not sep or name not in FIELDS or name in values:
            raise ValueError(".env has an unknown, duplicate or malformed setting.")
        if value.startswith(("'", '"')):
            if len(value) < 2 or value[0] != value[-1]:
                raise ValueError(".env has an unterminated quoted value.")
            value = value[1:-1]
        if not re.fullmatch(r"[A-Za-z0-9._-]*", value):
            raise ValueError(".env values must be literal tokens; shell syntax is not supported.")
        values[name] = value

    provider = values.get("P2P_PROVIDER", "offline")
    model = values.get("P2P_MODEL", "")
    key = values.get("P2P_API_KEY", "")
    consent = values.get("P2P_SEND_EXCERPTS", "no")
    if provider == "offline":
        if model or key or consent != "no":
            raise ValueError("Offline .env must leave model and key blank and excerpt sharing set to no.")
        return None
    if provider not in PROVIDERS:
        raise ValueError("Choose offline, openai, anthropic or google.")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", model) or model.lower() in {"model", "your-model", "your-model-here", "replace-me", "example-model"}:
        raise ValueError("Set a valid provider model ID in .env.")
    if not re.fullmatch(r"[A-Za-z0-9._-]{12,2048}", key) or re.search(r"(?:your[-_]?api[-_]?key|replace[-_]|insert[-_]|paste[-_]|example[-_]?key|placeholder)", key, re.I):
        raise ValueError("Set your own API key in .env.")
    if consent != "yes":
        raise ValueError("Cloud providers require P2P_SEND_EXCERPTS=yes.")
    return Config(provider, model, key)
