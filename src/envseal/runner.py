"""Run a trusted adapter and collect its explicitly selected observations."""

from __future__ import annotations

import hashlib
import json
import os
import stat
import subprocess
import tempfile
from pathlib import Path
from typing import BinaryIO, NoReturn

from .config import Case, Channel

Observation = bytes | None
_HOST_ENV = {"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC"}


class RunError(RuntimeError):
    """An invocation or observation could not be completed."""


def _bounded(stream: BinaryIO, limit: int) -> bytes:
    result = stream.read(limit + 1)
    if len(result) > limit:
        raise RunError("observation exceeds max_bytes")
    return result


def _reject_json_constant(_: str) -> NoReturn:
    raise ValueError("non-finite JSON number")


def _unique_json_keys(items: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def _normalize(raw: bytes, channel: Channel, limit: int) -> bytes:
    try:
        if channel.format == "text":
            value = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
            for mask in channel.masks:
                value = mask.sub("[MASKED]", value)
            raw = value.encode("utf-8")
        elif channel.format == "json":
            value = json.loads(raw.decode("utf-8"), parse_constant=_reject_json_constant,
                               object_pairs_hook=_unique_json_keys)
            raw = json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False,
                             separators=(",", ":")).encode("ascii")
    except (ValueError, RecursionError):
        raise RunError(f"invalid UTF-8 {channel.format} observation") from None
    if len(raw) > limit:
        raise RunError("normalized observation exceeds max_bytes")
    return raw


def _file(root: Path, channel: Channel, limit: int) -> bytes | None:
    assert channel.path is not None
    target = root
    info = None
    for part in channel.path.parts:
        target /= part
        try:
            info = target.lstat()
        except (FileNotFoundError, NotADirectoryError):
            return None
        reparse = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        if stat.S_ISLNK(info.st_mode) or reparse:
            raise RunError("links and reparse points are unsupported in observed paths")
    assert info is not None
    if not stat.S_ISREG(info.st_mode):
        raise RunError("observed path is not a regular file")
    if channel.source == "metadata":
        fields = {"size": info.st_size, "mtime_ns": info.st_mtime_ns,
                  "mode": stat.S_IMODE(info.st_mode)}
        return ",".join(str(fields[field]) for field in channel.fields).encode("ascii")
    with target.open("rb") as stream:
        return _bounded(stream, limit)


def _observations(
    case: Case, root: Path, streams: dict[str, BinaryIO], exit_code: int
) -> dict[str, Observation]:
    output: dict[str, Observation] = {}
    for channel in case.channels:
        try:
            if channel.source in streams:
                stream = streams[channel.source]
                stream.seek(0)
                raw: bytes | None = _bounded(stream, case.max_bytes)
            elif channel.source == "exit_code":
                raw = str(exit_code).encode("ascii")
            else:
                raw = _file(root, channel, case.max_bytes)
            if raw is not None and channel.source in {"stdout", "stderr", "file"}:
                raw = _normalize(raw, channel, case.max_bytes)
            output[channel.name] = None if raw is None else hashlib.sha256(raw).digest()
        except RunError as exc:
            raise RunError(f"channel {channel.name}: {exc}") from None
        except OSError:
            raise RunError(f"channel {channel.name}: could not read observation") from None
    return output


def run_once(case: Case, arm: int, seed: int) -> dict[str, Observation]:
    """Collect one run. Child output and raw secrets are absent from errors."""
    enabled = {channel.source for channel in case.channels}
    try:
        with tempfile.TemporaryDirectory(prefix="envseal-", ignore_cleanup_errors=True) as directory:
            scratch = Path(directory)
            workspace = scratch / "workspace"
            workspace.mkdir()
            temp = workspace / "tmp"
            temp.mkdir()
            env = {key: value for key, value in os.environ.items() if key.upper() in _HOST_ENV}
            env.update({key: str(temp) for key in ("TMP", "TEMP", "TMPDIR")})
            for key, value in case.environment.items():
                previous = next((name for name in env if name.upper() == key.upper()), None)
                if previous is not None:
                    del env[previous]
                env[key.upper() if os.name == "nt" else key] = value
            env.update(
                ENVSEAL_SECRET=case.secrets[arm], ENVSEAL_SEED=str(seed),
                PYTHONHASHSEED=str(seed), PYTHONIOENCODING="utf-8",
            )
            with (scratch / "stdout").open("w+b") as stdout, (scratch / "stderr").open("w+b") as stderr:
                result = subprocess.run(
                    case.command, cwd=workspace, env=env, stdin=subprocess.DEVNULL,
                    stdout=stdout if "stdout" in enabled else subprocess.DEVNULL,
                    stderr=stderr if "stderr" in enabled else subprocess.DEVNULL,
                    timeout=case.timeout_seconds, check=False,
                )
                if result.returncode != 0 and not enabled.intersection({"exit_code", "stderr"}):
                    raise RunError("adapter exited unsuccessfully without an exit_code or stderr channel")
                return _observations(case, workspace, {"stdout": stdout, "stderr": stderr},
                                     result.returncode)
    except subprocess.TimeoutExpired:
        raise RunError("adapter timed out") from None
    except (OSError, ValueError):
        raise RunError("could not start adapter or prepare its workspace") from None

