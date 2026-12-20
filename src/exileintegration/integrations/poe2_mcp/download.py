"""python -m exileintegration.integrations.poe2_mcp.download: baixa a cópia do POE2-MCP, à parte deste projeto.

O POE2-MCP é um programa separado, sob AGPL-3.0, obtido do repositório original num commit fixo. Cada arquivo é
conferido com o manifesto antes de a cópia entrar no lugar; só entram os arquivos que o manifesto conhece.
Código de saída: 0 se a cópia está íntegra, 1 se não foi possível obtê-la.
"""
import json
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from exileintegration.configuration import paths
from exileintegration.diagnostics import environment

COMMIT = "cff04516ea181b0890df363a7e96c9e267ca2a9e"
URL = f"https://codeload.github.com/HivemindOverlord/poe2-mcp/zip/{COMMIT}"
MAX_ZIP = 200 * 1024 * 1024
MAX_FILE = 100 * 1024 * 1024
TIMEOUT = 60


class DownloadError(Exception):
    """Mensagem pronta para o usuário."""


def _fetch(url: str, target: Path):
    request = urllib.request.Request(url, headers={"User-Agent": "ExileIntegration"})
    size = 0
    with urllib.request.urlopen(request, timeout=TIMEOUT) as source, target.open("wb") as output:
        while block := source.read(1 << 20):
            size += len(block)
            if size > MAX_ZIP:
                raise DownloadError("o arquivo baixado é maior que o esperado")
            output.write(block)


def _extract(archive: Path, target: Path, wanted: set[str]):
    """Extrai só os nomes do manifesto, sem a pasta raiz que o GitHub acrescenta."""
    with zipfile.ZipFile(archive) as package:
        for info in package.infolist():
            name = info.filename.partition("/")[2]
            if name not in wanted:
                continue
            if info.file_size > MAX_FILE:
                raise DownloadError(f"arquivo grande demais: {name}")
            path = target / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with package.open(info) as source, path.open("wb") as output:
                shutil.copyfileobj(source, output)


def install(runtime: Path = paths.POE2_RUNTIME, url: str = URL, manifest: Path = environment.MANIFEST) -> dict:
    """Baixa, confere e só então troca a cópia. Em falha, o que havia antes continua no lugar."""
    if environment.check_poe2(runtime, manifest)["state"] == "ok":
        return {"status": "ok", "message": "A cópia do POE2-MCP já está completa e íntegra."}
    try:
        wanted = set(json.loads(manifest.read_text(encoding="utf-8"))["files"])
        runtime.parent.mkdir(parents=True, exist_ok=True)
        # Na mesma pasta do destino, para a troca ser só uma renomeação.
        with tempfile.TemporaryDirectory(prefix="baixando-", dir=runtime.parent, ignore_cleanup_errors=True) as folder:
            archive, fresh, old = Path(folder) / "poe2-mcp.zip", Path(folder) / "novo", Path(folder) / "anterior"
            _fetch(url, archive)
            _extract(archive, fresh, wanted)
            checked = environment.check_poe2(fresh, manifest)
            if checked["state"] != "ok":
                raise DownloadError(f"o conteúdo baixado não confere com o esperado: {checked['detail']}")
            if runtime.exists():
                runtime.rename(old)
            try:
                fresh.rename(runtime)
            except OSError:
                if old.exists():
                    old.rename(runtime)
                raise
    except DownloadError as exc:
        return {"status": "error", "error": str(exc)}
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:  # URLError também é OSError.
        return {"status": "error", "error": f"não foi possível baixar o POE2-MCP ({type(exc).__name__}). "
                                            "Confira a internet, feche os clientes de IA e tente de novo."}
    return {"status": "ok", "message": f"POE2-MCP baixado e conferido: {checked['detail']}. "
                                       "Reinicie os clientes de IA que já estavam abertos."}


def main() -> int:
    print(f"POE2-MCP: {URL}", flush=True)
    result = install()
    print(result.get("message") or f"Erro: {result['error']}")
    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
