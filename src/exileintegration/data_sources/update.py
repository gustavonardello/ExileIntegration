"""Atualização da rota da campanha, com conferência, cópia da anterior e restauração.

Cada base nova é montada numa pasta temporária e conferida antes de trocar a atual, que é copiada
para data/base-backups. A rede só é usada por fetch_guide. Nada aqui é chamado pelo Gateway nem pela interface.
"""
import json
import os
import re
import shutil
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from exileintegration.campaign import progress
from exileintegration.configuration import paths
from exileintegration.data_sources import DataError, guide, registry

REPOSITORY = "zahduk/guia-do-exilado"
COMMIT_API = f"https://api.github.com/repos/{REPOSITORY}/commits/"
RAW = f"https://raw.githubusercontent.com/{REPOSITORY}/"
MAX_DOWNLOAD = 5_000_000
ATTEMPTS = 5


@dataclass(frozen=True, slots=True)
class Base:
    path: Path
    validate: Callable
    changes: Callable
    reload: Callable  # Lê o arquivo gravado como o Gateway lê; levanta exceção se ele não servir.


def _reload_guide():
    progress.load_guide.cache_clear()
    progress.load_guide()


BASES = {"guia": Base(guide.OUT, guide.validate, guide.changes, _reload_guide)}


# ---------- gravação ----------
def replace(base: str, content: bytes) -> Path | None:
    """Troca o arquivo da base de uma vez e devolve a cópia do anterior. Em falha, o anterior volta."""
    target = BASES[base].path
    copy = None
    if target.is_file():
        paths.BASE_BACKUPS.mkdir(parents=True, exist_ok=True)
        copy = paths.BASE_BACKUPS / f"{target.stem}-{datetime.now():%Y%m%d-%H%M%S-%f}.json"
        shutil.copy2(target, copy)
    new = target.with_name(target.name + ".new")
    try:
        new.write_bytes(content)
        os.replace(new, target)
        BASES[base].reload()
    except Exception as exc:
        new.unlink(missing_ok=True)
        if copy:
            shutil.copy2(copy, target)
            BASES[base].reload()
        raise DataError(f"a base nova não pôde ser usada e a anterior foi mantida ({type(exc).__name__}: {exc})") from exc
    return copy


def prepare(base: str, new: dict) -> list[str]:
    """Confere a base nova e devolve o que muda em relação à atual."""
    old = registry.read_json(BASES[base].path)
    BASES[base].validate(new, old)
    return BASES[base].changes(new, old)


def save(base: str, new: dict) -> Path | None:
    prepare(base, new)
    return replace(base, (json.dumps(new, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))


def backups(base: str) -> list[Path]:
    return sorted(paths.BASE_BACKUPS.glob(f"{BASES[base].path.stem}-*.json"))


def restore(base: str) -> tuple[Path, Path | None]:
    """Volta à cópia mais recente. A base atual também vira cópia: repetir desfaz a volta."""
    found = backups(base)
    if not found:
        raise DataError("não há cópia anterior desta base")
    return found[-1], replace(base, found[-1].read_bytes())


# ---------- rota, pelo GitHub ----------
def download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "python-urllib"})
    for attempt in range(ATTEMPTS):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                body = response.read(MAX_DOWNLOAD + 1)
            if len(body) > MAX_DOWNLOAD:
                raise DataError("arquivo maior que o esperado")
            return body
        except urllib.error.HTTPError as exc:
            raise DataError(f"o GitHub respondeu {exc.code}") from exc
        except OSError as exc:  # Inclui URLError e conexão cortada no meio.
            if attempt == ATTEMPTS - 1:
                raise DataError(f"sem acesso ao GitHub ({exc})") from exc
            time.sleep(attempt + 1)


def fetch_guide(commit: str | None = None) -> dict:
    """Rota de um commit do Guia do Exilado; sem commit, o mais recente."""
    if commit and not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise DataError("informe o commit completo, com 40 dígitos")
    try:
        info = json.loads(download(COMMIT_API + (commit or "main")))
        sha, published = info["sha"], info["commit"]["committer"]["date"]
    except (ValueError, KeyError, TypeError) as exc:
        raise DataError("resposta inesperada do GitHub") from exc
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise DataError("resposta inesperada do GitHub")
    with tempfile.TemporaryDirectory(prefix="exile-guia-") as folder:
        root = Path(folder)
        for name in guide.FILES:
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes(download(f"{RAW}{sha}/{name}"))
        new = guide.build(root)
    new["source"] = {"repository": REPOSITORY, "commit": sha, "published_at": published,
                     "updated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat()}
    return new
