"""Cadastro no Claude Desktop do Windows, pelo claude_desktop_config.json.

O aplicativo não tem comando para cadastrar servidores e regrava esse arquivo enquanto roda: a troca exige que ele
esteja fechado. A pasta mudou com as versões, então é procurada, da mais nova para a mais antiga. Só a entrada
pedida muda; o resto do arquivo volta igual, e nada dele é devolvido ou mostrado.
"""
import ctypes
import json
import os
import re
import shutil
from datetime import datetime
from pathlib import Path

from exileintegration.clients.errors import SetupError

FILE = "claude_desktop_config.json"
OVERRIDE = "EXILE_CLAUDE_DESKTOP_DIR"  # Outra pasta, para testes.
MOVED = ".user-data-left*"  # Marcador que o aplicativo deixa na pasta antiga ao mudar os dados de lugar.
CLOSE = ("O Claude Desktop está aberto e regravaria o arquivo: antes de gravar, feche-o por completo "
         "(ícone perto do relógio, Sair) e depois tente de novo.")
# O claude.exe do Claude Code tem o mesmo nome; a pasta é que distingue o aplicativo.
APP = re.compile(r"\\(?:WindowsApps\\Claude_[^\\]+|AnthropicClaude)\\.*\\?claude\.exe$", re.I)


def folder() -> Path | None:
    """Pasta de dados que o Claude Desktop lê, ou None se ele não parece instalado."""
    if os.environ.get(OVERRIDE):
        path = Path(os.environ[OVERRIDE])
        return path if path.is_dir() else None
    local, roaming = os.environ.get("LOCALAPPDATA"), os.environ.get("APPDATA")
    found = []
    if local:
        found += sorted(Path(local, "Claude-Data").glob("claude_*"), key=lambda p: not (p / FILE).is_file())
        found += Path(local, "Packages").glob("Claude_*/LocalCache/Roaming/Claude")
    if roaming:
        found.append(Path(roaming, "Claude"))
    return next((p for p in found if p.is_dir() and not any(p.glob(MOVED))), None)


def _process_paths() -> list[str]:
    """Caminhos dos programas abertos que este usuário pode consultar."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.OpenProcess.argtypes = (ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32)
    kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
    kernel.QueryFullProcessImageNameW.argtypes = (ctypes.c_void_p, ctypes.c_uint32, ctypes.c_wchar_p,
                                                  ctypes.POINTER(ctypes.c_uint32))
    ids, used = (ctypes.c_uint32 * 16384)(), ctypes.c_uint32()
    if not kernel.K32EnumProcesses(ids, ctypes.sizeof(ids), ctypes.byref(used)):
        return []
    found = []
    for pid in ids[:used.value // 4]:
        handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            continue
        text, size = ctypes.create_unicode_buffer(32768), ctypes.c_uint32(32768)
        if kernel.QueryFullProcessImageNameW(handle, 0, text, ctypes.byref(size)):
            found.append(text.value)
        kernel.CloseHandle(handle)
    return found


def running() -> bool:
    if os.environ.get(OVERRIDE) or os.name != "nt":
        return False
    return any(APP.search(path) for path in _process_paths())


def _read(path: Path) -> tuple[bytes | None, dict]:
    try:
        raw = path.read_bytes()
        data = json.loads(raw.decode("utf-8-sig")) if raw.strip() else {}
    except FileNotFoundError:
        return None, {}
    except (OSError, ValueError):
        raise SetupError("a configuração do Claude Desktop não pôde ser lida") from None
    if not isinstance(data, dict) or not isinstance(data.get("mcpServers") or {}, dict):
        raise SetupError("a configuração do Claude Desktop não tem o formato esperado")
    return raw, data


def entry(name: str) -> dict | None:
    place = folder()
    found = (_read(place / FILE)[1].get("mcpServers") or {}).get(name) if place else None
    if found is not None and not isinstance(found, dict):
        raise SetupError("o cadastro atual no Claude Desktop não tem o formato esperado")
    return found


def change(name: str, new: dict | None) -> Path | None:
    """Grava a entrada, ou a remove com None. Devolve a cópia do arquivo anterior."""
    place = folder()
    if not place:
        raise SetupError("Claude Desktop não encontrado neste computador")
    if running():
        raise SetupError(CLOSE)
    path = place / FILE
    raw, data = _read(path)
    servers = dict(data.get("mcpServers") or {})
    if new is None:
        servers.pop(name, None)
    else:
        servers[name] = new
    data["mcpServers"] = servers
    copy = None
    partial = path.with_name(f"{FILE}.exile-tmp")
    try:
        if raw is not None:
            copy = path.with_name(f"{FILE}.bak-{datetime.now():%Y%m%d-%H%M%S-%f}")
            shutil.copy2(path, copy)
        partial.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if _read(path)[0] != raw:
            raise SetupError("a configuração do Claude Desktop mudou durante a gravação; tente de novo")
        os.replace(partial, path)
    except OSError as exc:
        raise SetupError(f"não foi possível gravar a configuração do Claude Desktop ({type(exc).__name__})") from None
    finally:
        partial.unlink(missing_ok=True)
    return copy
