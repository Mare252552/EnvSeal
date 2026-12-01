"""Parse and validate EnvSeal case definitions."""

from __future__ import annotations

import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

SEED_MAX = 2**32 - 1
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}")
_WINDOWS_DEVICE = re.compile(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]", re.IGNORECASE)
_ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_SOURCES = {"stdout", "stderr", "exit_code", "file", "metadata"}
_FIELDS = {"size", "mtime_ns", "mode"}
_RESERVED_ENV = {"ENVSEAL_SECRET", "ENVSEAL_SEED", "PYTHONHASHSEED", "PYTHONIOENCODING"}


class ConfigError(ValueError):
    """The case could not be loaded or validated."""


@dataclass(frozen=True)
class Channel:
    name: str
    source: str
    path: PurePosixPath | None
    format: str
    masks: tuple[re.Pattern[str], ...]
    fields: tuple[str, ...]


@dataclass(frozen=True)
class Case:
    name: str
    command: tuple[str, ...]
    secrets: tuple[str, str]
    channels: tuple[Channel, ...]
    environment: dict[str, str]
    mode: str
    pairs: int
    seed: int
    timeout_seconds: float
    max_bytes: int
    alpha: float
    min_effect: float
    permutations: int


def _keys(data: object, allowed: set[str], label: str) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ConfigError(f"{label} must be a table")
    unknown = sorted(data.keys() - allowed)
    if unknown:
        raise ConfigError(f"unknown {label} option {unknown[0]!r}")
    return data


def _text(value: object, label: str, *, empty: bool = False) -> str:
    if not isinstance(value, str) or "\0" in value or (not empty and not value):
        raise ConfigError(f"{label} must be a valid string")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ConfigError(f"{label} must be valid UTF-8") from None
    return value


def _strings(value: object, label: str) -> list[str]:
    if not isinstance(value, list):
        raise ConfigError(f"{label} must be an array of strings")
    return [_text(item, label) for item in value]


def _name(value: object, label: str) -> str:
    name = _text(value, label)
    if not _NAME.fullmatch(name):
        raise ConfigError(f"{label} must use 1–80 ASCII letters, digits, dots, underscores or hyphens")
    return name


def _choice(value: object, options: set[str], label: str) -> str:
    choice = _text(value, label)
    if choice not in options:
        raise ConfigError(f"{label} must be one of {', '.join(sorted(options))}")
    return choice


def _int(value: object, minimum: int, maximum: int, label: str) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise ConfigError(f"{label} must be an integer from {minimum} to {maximum}")
    return value


def _number(value: object, minimum: float, maximum: float, label: str) -> float:
    if type(value) not in (int, float) or not minimum <= value <= maximum:
        raise ConfigError(f"{label} must be a number from {minimum} to {maximum}")
    return float(value)


def _path(value: object, label: str) -> PurePosixPath:
    raw = _text(value, label)
    path = PurePosixPath(raw)
    windows = PureWindowsPath(raw)
    if (
        path.is_absolute() or windows.drive or "\\" in raw or ":" in raw
        or any(part in ("", ".", "..") or part.endswith((" ", ".")) for part in raw.split("/"))
        or any(ord(ch) < 32 or ch in '*?<>|"' for ch in raw)
        or any(_WINDOWS_DEVICE.fullmatch(part.split('.')[0].rstrip()) for part in path.parts)
    ):
        raise ConfigError(f"{label} must be a portable relative file path")
    return path


def _channel(value: object) -> Channel:
    data = _keys(value, {"name", "source", "path", "format", "masks", "fields"}, "channel")
    name = _name(data.get("name"), "channel name")
    source = _choice(data.get("source"), _SOURCES, f"{name}.source")
    path = _path(data.get("path"), f"{name}.path") if source in {"file", "metadata"} else None
    if path is None and "path" in data:
        raise ConfigError(f"{name}.path requires a file or metadata channel")

    fmt = _choice(data.get("format", "bytes"), {"bytes", "text", "json"}, f"{name}.format")
    if source in {"exit_code", "metadata"} and "format" in data:
        raise ConfigError(f"{name}.format requires a stream or file channel")

    masks = _strings(data.get("masks", []), f"{name}.masks")
    if masks and fmt != "text":
        raise ConfigError(f"{name}.masks requires text format")
    try:
        compiled = tuple(re.compile(mask) for mask in masks)
    except re.error:
        raise ConfigError(f"{name}.masks contains an invalid regex") from None

    fields: list[str] = []
    if source == "metadata":
        fields = _strings(data.get("fields", ["size"]), f"{name}.fields")
        if not fields or set(fields) - _FIELDS or len(set(fields)) != len(fields):
            raise ConfigError(f"{name}.fields must select unique values from {', '.join(sorted(_FIELDS))}")
    elif "fields" in data:
        raise ConfigError(f"{name}.fields requires a metadata channel")
    return Channel(name, source, path, fmt, compiled, tuple(fields))


def load_case(path: Path) -> Case:
    try:
        source = path.resolve()
        with source.open("rb") as stream:
            data = tomllib.load(stream)
    except (OSError, ValueError, RuntimeError) as exc:
        line = getattr(exc, "lineno", None)
        where = f" near line {line}" if line else ""
        raise ConfigError(f"could not read case TOML{where}") from None

    _keys(data, {
        "name", "command", "secret_a", "secret_b", "mode", "pairs", "seed",
        "timeout_seconds", "max_bytes", "alpha", "min_effect", "permutations",
        "channels", "environment",
    }, "case")
    first = _text(data.get("secret_a"), "secret_a", empty=True)
    second = _text(data.get("secret_b"), "secret_b", empty=True)
    if first == second:
        raise ConfigError("secret_a and secret_b must differ")
    raw_command = data.get("command")
    if not isinstance(raw_command, list) or not raw_command:
        raise ConfigError("command must contain an executable")
    argv = [_text(arg, "command argument", empty=index != 0)
            for index, arg in enumerate(raw_command)]
    command = tuple(
        sys.executable if arg == "{python}" else
        str(source.parent) + arg[len("{config_dir}"):] if arg.startswith("{config_dir}") else arg
        for arg in argv
    )

    raw_channels = data.get("channels")
    if not isinstance(raw_channels, list) or not 1 <= len(raw_channels) <= 64:
        raise ConfigError("configure between 1 and 64 [[channels]]")
    channels = tuple(_channel(item) for item in raw_channels)
    if len({item.name for item in channels}) != len(channels):
        raise ConfigError("channel names must be unique")

    raw_env = data.get("environment", {})
    if not isinstance(raw_env, dict):
        raise ConfigError("environment must be a table")
    environment: dict[str, str] = {}
    seen: set[str] = set()
    for key, value in raw_env.items():
        if not _ENV_NAME.fullmatch(key) or key.upper() in _RESERVED_ENV | seen:
            raise ConfigError(f"invalid, reserved or duplicate environment variable {key!r}")
        seen.add(key.upper())
        environment[key] = _text(value, "environment value", empty=True)

    mode = _choice(data.get("mode", "deterministic"), {"deterministic", "statistical"}, "mode")
    if mode == "deterministic" and {"alpha", "min_effect", "permutations"} & data.keys():
        raise ConfigError("alpha, min_effect and permutations require statistical mode")
    return Case(
        name=_name(data.get("name"), "case name"),
        command=command,
        secrets=(first, second),
        channels=channels,
        environment=environment,
        mode=mode,
        pairs=_int(data.get("pairs", 4 if mode == "deterministic" else 32),
                   2 if mode == "deterministic" else 6, 512, "pairs"),
        seed=_int(data.get("seed", 1729), 0, SEED_MAX, "seed"),
        timeout_seconds=_number(data.get("timeout_seconds", 10), 0.01, 3600, "timeout_seconds"),
        max_bytes=_int(data.get("max_bytes", 1_048_576), 1, 16_777_216, "max_bytes"),
        alpha=_number(data.get("alpha", 0.05), 0.0001, 0.2, "alpha"),
        min_effect=_number(data.get("min_effect", 0.2), 0.0, 1.0, "min_effect"),
        permutations=_int(data.get("permutations", 1999), 99, 9999, "permutations"),
    )

