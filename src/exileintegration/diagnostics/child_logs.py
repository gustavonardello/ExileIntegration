"""Logs de diagnóstico do processo filho do POE2-MCP: limitados, sanitizados e com retenção."""
import os
import re
import secrets
from contextlib import contextmanager, suppress
from pathlib import Path

from exileintegration.configuration import paths

CHILD_LOG_LIMIT = 256 * 1024
CHILD_LOG_KEEP = 8


def child_log_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") if os.name == "nt" else os.environ.get("XDG_STATE_HOME")
    if not base:
        base = str(Path.home() / ("AppData/Local" if os.name == "nt" else ".local/state"))
    # Instalado, fica junto dos outros dados: em AppData, um cliente empacotado pode ver uma cópia só dele.
    folders = ((paths.DATA_DIR / "logs",) if paths.INSTALLED else
               (Path(base) / "ExileIntegration" / "logs", paths.EVIDENCE_DIR / "gateway-logs"))
    for directory in folders:
        try:
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            return directory
        except PermissionError:
            continue
    raise PermissionError("diretório de diagnóstico do POE2-MCP indisponível")


def finish_child_log(path: Path):
    # Keep a bounded, sanitized tail after the child has released its handle.
    with path.open("rb") as source:
        source.seek(0, os.SEEK_END)
        source.seek(max(0, source.tell() - CHILD_LOG_LIMIT))
        tail = source.read().decode("utf-8", errors="replace")
    sanitized = clean(tail, max_length=CHILD_LOG_LIMIT).encode("utf-8")[-CHILD_LOG_LIMIT:]
    replacement = path.with_suffix(".tmp")
    with replacement.open("wb") as output:
        output.write(sanitized)
    os.replace(replacement, path.with_suffix(".log"))
    path.unlink()
    for old in sorted(path.parent.glob("child-*.log"), key=lambda item: item.stat().st_mtime,
                      reverse=True)[CHILD_LOG_KEEP:]:
        with suppress(OSError):
            old.unlink()


def recover_child_logs(directory: Path):
    """Sanitize raw logs left by a gateway that was killed before closing its child."""
    if os.name != "nt":
        return  # Only Windows refuses to rename a file that another process has open.
    for raw in directory.glob("child-*.raw"):
        stale = raw.with_suffix(".stale")
        with suppress(OSError):
            os.rename(raw, stale)
    for stale in directory.glob("child-*.stale"):
        with suppress(OSError):
            finish_child_log(stale)


@contextmanager
def child_stderr_log():
    directory = child_log_dir()
    recover_child_logs(directory)
    path = directory / f"child-{os.getpid()}-{secrets.token_hex(12)}.raw"
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    output = os.fdopen(descriptor, "wb")
    try:
        yield output
    finally:
        output.close()
        with suppress(OSError):
            finish_child_log(path)


def clean(value: str, max_length: int = 24000) -> str:
    # Pastas com espaço ("Program Files (x86)") e barras normais ou dobradas também contam.
    value = re.sub(r"(?i)\b[a-z]:[\\/]+(?:[^\\/:*?\"<>|\r\n]+[\\/]+)*[^\\/\s:*?\"<>|]*", "<path>", value)
    value = re.sub(r"(?i)\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?\b", "<address>", value)
    value = re.sub(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]+=*", "<secret>", value)
    value = re.sub(r"(?i)(?:bearer|poesessid|api[_-]?key|password|passwd|secret|token)\s*[:=]\s*\S+", "<secret>", value)
    return value[:max_length]

