"""python -m exileintegration.diagnostics.environment [--json]: confere o que o projeto precisa, sem mudar nada.

Verifica o Python, os pacotes fixados em requirements/, o WebView2 e a integridade da cópia do POE2-MCP.
Não usa a rede nem dependências de terceiros, para funcionar mesmo num ambiente incompleto.
Código de saída: 0 sem erros (pode haver avisos), 1 com erro.
"""
import argparse
import hashlib
import json
import re
import sys
from importlib import metadata
from pathlib import Path

from exileintegration.configuration import paths

PYTHON = (3, 13)  # A lista fixada traz pacotes compilados para esta versão.
REQUIREMENTS = paths.ROOT / "requirements" / "windows-py313.txt"
MANIFEST = Path(__file__).resolve().parents[1] / "integrations" / "poe2_mcp" / "manifest.json"
WEBVIEW2 = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
SHOWN = 5


def _result(name: str, state: str, detail: str) -> dict:
    return {"name": name, "state": state, "detail": detail}


def _some(items: list[str]) -> str:
    return ", ".join(items[:SHOWN]) + (f" e mais {len(items) - SHOWN}" if len(items) > SHOWN else "")


def pinned(path: Path) -> dict[str, str]:
    """Nome e versão de cada linha nome==versão da lista fixada."""
    return dict(re.findall(r"^([A-Za-z0-9._-]+)==([^\s\\;]+)", path.read_text(encoding="utf-8"), re.MULTILINE))


def runtime_files(runtime: Path) -> dict[str, Path]:
    """Arquivos da cópia que não mudam com o uso: código, dados e licença."""
    found = {}
    for folder in ("src", "data"):
        for path in (runtime / folder).rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts and ".db" not in path.name:
                found[path.relative_to(runtime).as_posix()] = path
    for name in ("LICENSE", "NOTICE", "pyproject.toml", "config.yaml"):
        if (runtime / name).is_file():
            found[name] = runtime / name
    return found


def digest(path: Path) -> str:
    # O git do Windows pode trocar as quebras de linha ao baixar; isso não é uma modificação.
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def check_python() -> dict:
    version = ".".join(map(str, sys.version_info[:3]))
    if sys.version_info[:2] != PYTHON or sys.maxsize < 2**32:
        return _result("Python", "error", f"{version}; é preciso o {PYTHON[0]}.{PYTHON[1]} de 64 bits")
    return _result("Python", "ok", version)


def check_packages(requirements: Path = REQUIREMENTS) -> dict:
    name = "Pacotes"
    try:
        wanted = pinned(requirements)
    except OSError:
        wanted = {}
    if not wanted:
        return _result(name, "error", f"lista de versões ausente ou vazia: {requirements.name}")
    missing, different = [], []
    for package, version in wanted.items():
        try:
            found = metadata.version(package)
        except metadata.PackageNotFoundError:
            missing.append(package)
            continue
        if found != version:
            different.append(f"{package} {found} (esperado {version})")
    if missing:
        return _result(name, "error", f"faltam {len(missing)}: {_some(missing)}")
    if different:
        return _result(name, "warning", f"versões diferentes das testadas: {_some(different)}")
    return _result(name, "ok", f"{len(wanted)} pacotes nas versões testadas")


def webview2_version() -> str | None:
    try:
        import winreg
    except ImportError:
        return None
    for root, key in ((winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\" + WEBVIEW2),
                      (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\" + WEBVIEW2),
                      (winreg.HKEY_CURRENT_USER, "Software\\" + WEBVIEW2)):
        try:
            with winreg.OpenKey(root, key) as handle:
                version = winreg.QueryValueEx(handle, "pv")[0]
        except OSError:
            continue
        if version and version != "0.0.0.0":
            return version
    return None


def check_webview2() -> dict:
    version = webview2_version()
    return (_result("WebView2", "ok", version) if version else
            _result("WebView2", "warning", "não encontrado; só a interface gráfica precisa dele"))


def check_poe2(runtime: Path = paths.POE2_RUNTIME, manifest: Path = MANIFEST) -> dict:
    name = "POE2-MCP"
    if not runtime.is_dir():
        return _result(name, "error", "cópia ausente")
    try:
        expected = json.loads(manifest.read_text(encoding="utf-8"))
        files = expected["files"]
        present = runtime_files(runtime)
        missing = sorted(set(files) - set(present))
        changed = sorted(n for n in set(files) & set(present) if digest(present[n]) != files[n])
        extra = sorted(set(present) - set(files))
    except (OSError, ValueError, KeyError) as exc:
        return _result(name, "error", f"não foi possível conferir: {type(exc).__name__}")
    if missing or changed:
        parts = [f"{label} {len(items)} ({_some(items)})"
                 for label, items in (("faltam", missing), ("alterados", changed)) if items]
        return _result(name, "error", "; ".join(parts))
    if extra:
        return _result(name, "warning", f"arquivos a mais: {_some(extra)}")
    return _result(name, "ok", f"{len(files)} arquivos íntegros, dados {expected.get('data_release')}")


def check() -> list[dict]:
    return [check_python(), check_packages(), check_webview2(), check_poe2()]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m exileintegration.diagnostics.environment",
                                     description="Confere o ambiente do ExileIntegration, sem mudar nada.")
    parser.add_argument("--json", action="store_true", help="saída em JSON, para o instalador")
    args = parser.parse_args(argv)
    results = check()
    failed = any(r["state"] == "error" for r in results)
    if args.json:
        print(json.dumps({"status": "error" if failed else "ok", "checks": results}))
    else:
        labels = {"ok": "ok", "warning": "AVISO", "error": "ERRO"}
        for r in results:
            print(f"{r['name']:<10} {labels[r['state']]:<6} {r['detail']}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
