r"""Monta o instalador Windows em build/. Usa a internet para baixar o Python e os pacotes fixados, e o Inno Setup 6.

Uso, da raiz do projeto:  .\.venv\Scripts\python.exe scripts\build_installer.py [--sem-compilar]
Entram só os arquivos de src/ que o .gitignore deixa publicar, conferidos pelo check_publication.py. O POE2-MCP
(AGPL) não entra: o instalador o baixa no computador de quem instala. Para depois se o conteúdo tiver algo proibido.
"""
import hashlib
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from email.parser import HeaderParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
import check_publication as publication  # noqa: E402

from exileintegration import __version__  # noqa: E402

# Última versão 3.13 com binários oficiais para Windows; as seguintes saem só em código-fonte.
PYTHON_VERSION = "3.13.17"
PYTHON_URL = f"https://www.python.org/ftp/python/{PYTHON_VERSION}/python-{PYTHON_VERSION}-embed-amd64.zip"
PYTHON_SHA256 = "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38"
# Com este arquivo o Python ignora PYTHONPATH, o registro e os pacotes de outros Pythons da máquina. A pasta do
# POE2-MCP está na lista porque, neste modo, o Python também não procura na pasta atual.
PTH = "python313.zip\n.\nLib\\site-packages\n..\\src\n..\\poe2-mcp\\runtime\nimport site\n"
EXTRA = ("LICENSE", "THIRD_PARTY_NOTICES.md", "requirements/windows-py313.txt", "docs/PRIVACIDADE.md")
BUILD = ROOT / "build"
STAGE = BUILD / "stage"
CACHE = BUILD / "cache"
COMPILERS = (Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"), Path.home() / r"AppData\Local\Programs\Inno Setup 6\ISCC.exe")


def fetch_python() -> Path:
    path = CACHE / PYTHON_URL.rsplit("/", 1)[1]
    if not path.is_file():
        with urllib.request.urlopen(PYTHON_URL, timeout=60) as source:
            path.write_bytes(source.read())
    if hashlib.sha256(path.read_bytes()).hexdigest() != PYTHON_SHA256:
        path.unlink()
        raise SystemExit("O Python baixado não confere com o hash fixado.")
    return path


def stage_python():
    folder = STAGE / "python"
    with zipfile.ZipFile(fetch_python()) as package:
        package.extractall(folder)
    (folder / "python313._pth").write_text(PTH, encoding="ascii", newline="\r\n")
    packages = folder / "Lib" / "site-packages"
    lock = ROOT / "requirements" / "windows-py313.txt"
    # A mesma lista fixada dá os mesmos pacotes: só baixa de novo quando ela muda.
    ready = CACHE / f"pacotes-{hashlib.sha256(lock.read_bytes()).hexdigest()[:16]}"
    if not ready.is_dir():
        partial = CACHE / "pacotes-parcial"
        shutil.rmtree(partial, ignore_errors=True)
        subprocess.run([sys.executable, "-m", "pip", "install", "--require-hashes", "--no-deps", "--no-compile",
                        "--disable-pip-version-check", "--quiet", "--cache-dir", str(CACHE / "pip"),
                        "--target", str(partial), "-r", str(lock)], check=True)
        # Atalhos .exe do pip guardam o caminho desta máquina e não são usados.
        shutil.rmtree(partial / "bin", ignore_errors=True)
        partial.rename(ready)
    shutil.copytree(ready, packages)


def stage_source() -> list[str]:
    files = [f for f in publication.published(ROOT) if f.startswith("src/") or f in EXTRA]
    for name in files:
        (STAGE / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, STAGE / name)
    return files


def missing_licenses() -> list[str]:
    """Pacotes sem nenhum texto de licença dentro do próprio pacote."""
    out = []
    for folder in sorted((STAGE / "python/Lib/site-packages").glob("*.dist-info")):
        if not any(re.search(r"licen[cs]e|copying|notice", p.name, re.I) for p in folder.rglob("*") if p.is_file()):
            out.append(HeaderParser().parsestr((folder / "METADATA").read_text(encoding="utf-8"))["Name"])
    return out


def problems(files: list[str]) -> list[str]:
    """Nomes privados só se procuram nos arquivos do projeto; os pacotes são públicos e conferidos por hash."""
    names = publication.private_names(ROOT)
    found = [p for p in publication.problems(STAGE, files, names) if "falta este arquivo" not in p and "link para" not in p]
    here = [str(ROOT), str(ROOT).replace("\\", "/"), str(Path.home()), str(Path.home()).replace("\\", "/")]
    needles = [n.lower().encode() for n in here] + [n.lower().encode("utf-16-le") for n in here]
    for path in STAGE.rglob("*"):
        if not path.is_file():
            continue
        name = path.relative_to(STAGE).as_posix()
        if name not in files and not name.startswith("python/"):
            found.append(f"{name}: arquivo inesperado")
        if name.startswith("src/") and publication.FORBIDDEN.search(name):
            found.append(f"{name}: não pode ir no pacote")
        if "poe2-mcp" in name.lower():
            found.append(f"{name}: o POE2-MCP não vai no pacote")
        content = path.read_bytes()
        if any(n in content.lower() for n in needles):
            found.append(f"{name}: contém um caminho desta máquina")
    return found


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    shutil.rmtree(STAGE, ignore_errors=True)
    for folder in (STAGE, CACHE):
        folder.mkdir(parents=True, exist_ok=True)
    stage_python()
    files = stage_source()
    if lacking := missing_licenses():
        print(f"Sem texto de licença no pacote: {', '.join(lacking)}")
    if found := problems(files):
        print("\n".join(found), file=sys.stderr)
        return 1
    size = sum(p.stat().st_size for p in STAGE.rglob("*") if p.is_file())
    print(f"Conteúdo conferido: {len(files)} arquivos do projeto, {size / 1e6:.0f} MB no total.")
    if "--sem-compilar" in sys.argv:
        return 0
    compiler = next((c for c in COMPILERS if c.is_file()), None)
    if not compiler:
        print("Inno Setup 6 não encontrado.", file=sys.stderr)
        return 2
    subprocess.run([str(compiler), "/Qp", f"/DVersion={__version__}",
                    f"/DNumericVersion={__version__.split('-')[0]}", f"/DStage={STAGE}", f"/DOutput={BUILD}",
                    str(ROOT / "installer" / "ExileIntegration.iss")], check=True)
    result = BUILD / f"ExileIntegration-{__version__}-instalador.exe"
    print(f"{result}\n{result.stat().st_size / 1e6:.1f} MB, sha256 {hashlib.sha256(result.read_bytes()).hexdigest()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
