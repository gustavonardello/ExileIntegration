"""Cadastra, confere, testa e remove o Gateway no Claude Desktop, no Claude Code e no Codex CLI.

No Claude Code e no Codex grava pelos comandos oficiais (claude mcp, codex mcp); no Claude Desktop, que não tem
um, troca a entrada no claude_desktop_config.json (ver desktop_app.py). Sempre só a entrada exileintegration.
A leitura dos arquivos de configuração também se limita a essa entrada: nada das outras é devolvido,
e das variáveis de ambiente só os nomes aparecem. Nada daqui é exposto como ferramenta MCP.
"""
import json
import os
import re
import shutil
import subprocess
import tomllib
from datetime import datetime
from pathlib import Path

from exileintegration.clients import desktop_app
from exileintegration.clients.errors import SetupError
from exileintegration.configuration import paths

NAME = "exileintegration"
CLIENTS = {"claude-desktop": "Claude Desktop", "claude": "Claude Code", "codex": "Codex CLI"}
ARGS = ["-m", "exileintegration", "--transport", "stdio"]
TIMEOUTS = {"startup_timeout_sec": 20, "tool_timeout_sec": 120}
CODEX_KNOWN = {"command", "args", "env", "cwd", "enabled", *TIMEOUTS}
COMMAND_TIMEOUT = 60
TEST_TIMEOUT = 40
TOOLS = {"get_ascendancy_details", "get_build_progress", "get_campaign_progress", "get_character_context", "get_character_items",
         "get_game_data_version", "get_integration_status", "get_item_details", "get_passive_details",
         "get_recent_game_events", "get_skill_details", "get_support_details"}
RESTART = ("Reinicie as sessões abertas do cliente. Ao abrir, espere uns 10 segundos antes do primeiro pedido: "
           "o Gateway leva alguns segundos para conectar.")


# ---------- ambiente ----------
def python_path() -> Path:
    return paths.PYTHON


def executable(client: str) -> str | None:
    """Caminho do cliente; para o Claude Desktop, a pasta de dados dele. None se não estiver instalado."""
    if client == "claude-desktop":
        folder = desktop_app.folder()
        return str(folder) if folder else None
    # Nunca o .ps1: a política de scripts do PowerShell costuma bloqueá-lo.
    return shutil.which(f"{client}.exe") or shutil.which(f"{client}.cmd")


def claude_file() -> Path:
    folder = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(folder) if folder else Path.home()) / ".claude.json"


def codex_file() -> Path:
    folder = os.environ.get("CODEX_HOME")
    return (Path(folder) if folder else Path.home() / ".codex") / "config.toml"


def _check_safe(args: list[str]):
    """Os lançadores .cmd passam pelo cmd.exe, que interpreta estes caracteres mesmo vindos de uma lista."""
    if any(re.search(r'[&|<>^%!"\r\n]', a) for a in args):
        raise SetupError("o cadastro contém caracteres que o lançador .cmd não aceita com segurança; "
                         "faça este cadastro à mão (docs/CLIENTES.md)")


def _run(client: str, args: list[str], cwd: str | None = None):
    _check_safe(args)
    exe = executable(client)
    if not exe:
        raise SetupError(f"{CLIENTS[client]} não encontrado neste computador")
    try:
        done = subprocess.run([exe, *args], cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=COMMAND_TIMEOUT,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise SetupError(f"{CLIENTS[client]} não respondeu em {COMMAND_TIMEOUT} s") from None
    except OSError as exc:
        raise SetupError(f"não foi possível executar o {CLIENTS[client]}: {exc}") from None
    if done.returncode:
        # Só o nome da ação: a saída do cliente pode repetir valores de variáveis de ambiente.
        raise SetupError(f"o comando \"{client} {' '.join(args[:2])}\" falhou (código {done.returncode})")


# ---------- leitura ----------
def _claude_entries() -> list[dict]:
    """Entradas exileintegration: [{scope, project, entry}], a local antes da de usuário (ordem de prioridade)."""
    try:
        data = json.loads(claude_file().read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        raise SetupError("a configuração do Claude Code não pôde ser lida") from None
    found = []
    for project, value in (data.get("projects") or {}).items():
        entry = ((value or {}).get("mcpServers") or {}).get(NAME)
        if entry:
            found.append({"scope": "local", "project": project, "entry": entry})
    entry = (data.get("mcpServers") or {}).get(NAME)
    if entry:
        found.append({"scope": "user", "project": None, "entry": entry})
    return found


def _codex_data() -> dict:
    try:
        return tomllib.loads(codex_file().read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        raise SetupError("o config.toml do Codex não pôde ser lido") from None


def _entries(client: str) -> list[dict]:
    if client == "claude-desktop":
        entry = desktop_app.entry(NAME)
        return [{"scope": "user", "project": None, "entry": entry}] if entry else []
    if client == "claude":
        return _claude_entries()
    entry = (_codex_data().get("mcp_servers") or {}).get(NAME)
    return [{"scope": "user", "project": None, "entry": entry}] if entry else []


def _same_command(entry: dict) -> bool:
    command = os.path.normcase(os.path.normpath(str(entry.get("command") or "")))
    return command == os.path.normcase(str(python_path())) and entry.get("args") == ARGS


def _ready(client: str, entries: list[dict]) -> bool:
    if len(entries) != 1 or entries[0]["scope"] != "user" or not _same_command(entries[0]["entry"]):
        return False
    entry = entries[0]["entry"]
    return client != "codex" or (entry.get("enabled", True) is True and all(k in entry for k in TIMEOUTS))


def _describe(found: dict) -> str:
    entry = found["entry"]
    where = f"só na pasta {found['project']}" if found["scope"] == "local" else "em qualquer pasta"
    text = " ".join([str(entry.get("command") or "servidor remoto (URL)"), *map(str, entry.get("args") or [])])
    env = f"; variáveis: {', '.join(sorted(entry['env']))}" if entry.get("env") else ""
    return f"{text} ({where}{env})"


def status(client: str) -> dict:
    base = {"client": client, "name": CLIENTS[client]}
    if not executable(client):
        return {**base, "state": "not_installed", "entries": []}
    try:
        entries = _entries(client)
    except SetupError as exc:
        return {**base, "state": "error", "detail": str(exc), "entries": []}
    state = "not_registered" if not entries else "ready" if _ready(client, entries) else "outdated"
    return {**base, "state": state, "entries": [_describe(e) for e in entries]}


# ---------- plano ----------
def _kept_env(entries: list[dict]) -> dict:
    """Variáveis do cadastro que vale hoje (a local tem prioridade), para não se perderem na troca."""
    return dict(entries[0]["entry"].get("env") or {}) if entries else {}


def plan(client: str, action: str) -> dict:
    """O que configure ou remove fariam, sem gravar nada."""
    try:
        if client not in CLIENTS or action not in ("configure", "remove"):
            raise SetupError("pedido desconhecido")
        if not executable(client):
            raise SetupError(f"{CLIENTS[client]} não encontrado neste computador")
        entries = _entries(client)
        result = {"status": "ok", "client": client, "name": CLIENTS[client], "action": action,
                  "changes": bool(entries), "removes": [_describe(e) for e in entries], "adds": [], "notes": []}
        if action == "remove":
            if not entries:
                result["notes"].append("Não há cadastro para remover.")
        else:
            if not python_path().is_file():
                raise SetupError(f"Python do projeto não encontrado em {python_path()}")
            if _ready(client, entries):
                return {**result, "changes": False, "removes": [], "notes": ["O cadastro já está atualizado."]}
            if any("command" not in e["entry"] for e in entries):
                raise SetupError("o cadastro atual aponta para um servidor remoto; remova-o antes de configurar")
            new = {"command": str(python_path()), "args": ARGS, "env": _kept_env(entries)}
            result.update(changes=True, adds=[_describe({"scope": "user", "project": None, "entry": new})])
            lost = sorted(set(entries[0]["entry"]) - CODEX_KNOWN) if client == "codex" and entries else []
            if lost:
                result["notes"].append(f"Opções do cadastro atual que se perdem: {', '.join(lost)}.")
        if client == "claude-desktop" and result["changes"]:
            result["notes"].append("O claude_desktop_config.json atual ganha uma cópia ao lado antes da mudança.")
            if desktop_app.running():
                result["notes"].append(desktop_app.CLOSE)
        if client == "codex" and result["changes"] and codex_file().is_file():
            result["notes"].append("O config.toml atual ganha uma cópia ao lado antes da mudança.")
        return result
    except SetupError as exc:
        return {"status": "error", "error": str(exc)}


# ---------- Claude Code ----------
def _claude_add(scope: str, project: str | None, entry: dict):
    env = [part for key, value in (entry.get("env") or {}).items() for part in ("-e", f"{key}={value}")]
    _run("claude", ["mcp", "add", *env, "--scope", scope, "--transport", "stdio", NAME, "--",
                    entry["command"], *(entry.get("args") or [])], cwd=project)


def _claude_remove(scope: str, project: str | None):
    _run("claude", ["mcp", "remove", NAME, "-s", scope], cwd=project)


def _claude_restore(before: list[dict]):
    """Leva os cadastros de volta ao que eram, sem tocar nos que não mudaram."""
    now = _claude_entries()
    for item in now:
        if item not in before:
            _claude_remove(item["scope"], item["project"])
    for item in before:
        if item not in now:
            _claude_add(item["scope"], item["project"], item["entry"])


def _claude_change(action: str, before: list[dict]):
    for item in before:
        # Confere antes de mexer que cada cadastro poderia ser refeito.
        entry = item["entry"]
        if "command" not in entry:
            raise SetupError("o cadastro atual aponta para um servidor remoto; remova-o pelo próprio Claude Code")
        _check_safe([entry["command"], *(entry.get("args") or []),
                     *(f"{k}={v}" for k, v in (entry.get("env") or {}).items())])
        if item["project"] and not Path(item["project"]).is_dir():
            raise SetupError(f"a pasta {item['project']} do cadastro local não existe mais")
    try:
        removing = before
        if action == "configure":
            if any(i["scope"] == "user" for i in before):
                _claude_remove("user", None)
            _claude_add("user", None, {"command": str(python_path()), "args": ARGS, "env": _kept_env(before)})
            # O local só sai depois que o novo existe.
            removing = [i for i in before if i["scope"] == "local"]
        for item in removing:
            _claude_remove(item["scope"], item["project"])
        after = _claude_entries()
        if after if action == "remove" else not _ready("claude", after):
            raise SetupError("o Claude Code não gravou o cadastro como esperado")
    except SetupError as exc:
        try:
            _claude_restore(before)
        except SetupError as again:
            raise SetupError(f"{exc}; e o cadastro anterior não pôde ser refeito por inteiro: {again}") from None
        raise SetupError(f"{exc}; o cadastro anterior foi mantido") from None


# ---------- Codex ----------
def _codex_timeouts(values: dict):
    """codex mcp add descarta os limites de tempo: regrava-os logo abaixo do cabeçalho da entrada."""
    path = codex_file()
    text = path.read_bytes().decode("utf-8")
    header = re.search(rf'^[ \t]*\[mcp_servers\.(?:{NAME}|"{NAME}")\][^\r\n]*(\r?\n)', text, re.M)
    if not header:
        raise SetupError("a entrada gravada pelo Codex não foi reconhecida")
    lines = "".join(f"{key} = {value}{header.group(1)}" for key, value in values.items())
    path.write_bytes((text[:header.end()] + lines + text[header.end():]).encode("utf-8"))


def _without_entry(data: dict) -> dict:
    servers = {k: v for k, v in (data.get("mcp_servers") or {}).items() if k != NAME}
    return {**data, "mcp_servers": servers}


def _codex_change(action: str, before: list[dict]) -> Path | None:
    path, data, copy = codex_file(), _codex_data(), None
    old = before[0]["entry"] if before else {}
    if path.is_file():
        copy = path.with_name(f"{path.name}.bak-{datetime.now():%Y%m%d-%H%M%S-%f}")
        shutil.copy2(path, copy)
    try:
        if action == "remove":
            _run("codex", ["mcp", "remove", NAME])
        else:
            env = [part for k, v in _kept_env(before).items() for part in ("--env", f"{k}={v}")]
            _run("codex", ["mcp", "add", NAME, *env, "--", str(python_path()), *ARGS])
            _codex_timeouts({k: old[k] if type(old.get(k)) in (int, float) else v for k, v in TIMEOUTS.items()})
        after = _entries("codex")
        if after if action == "remove" else not _ready("codex", after):
            raise SetupError("o Codex não gravou o cadastro como esperado")
        if _without_entry(_codex_data()) != _without_entry(data):
            raise SetupError("a mudança afetaria outras configurações do Codex")
    except (SetupError, OSError, ValueError) as exc:
        try:
            if copy:
                shutil.copy2(copy, path)
            else:
                path.unlink(missing_ok=True)
        except OSError as again:
            raise SetupError(f"{exc}; a configuração anterior não pôde ser restaurada ({again}); "
                             f"a cópia está em {copy}") from None
        raise SetupError(f"{exc}; a configuração anterior foi restaurada") from None
    return copy


def apply(client: str, action: str) -> dict:
    """Executa o plano. Em falha, devolve o cadastro anterior e explica."""
    planned = plan(client, action)
    if planned["status"] != "ok":
        return planned
    if not planned["changes"]:
        return {"status": "ok", "message": planned["notes"][0], "backup": None}
    copy = None
    try:
        before = _entries(client)
        if client == "claude-desktop":
            new = {"command": str(python_path()), "args": ARGS}
            if env := _kept_env(before):
                new["env"] = env
            copy = desktop_app.change(NAME, new if action == "configure" else None)
        elif client == "claude":
            _claude_change(action, before)
        else:
            copy = _codex_change(action, before)
    except (SetupError, OSError) as exc:
        return {"status": "error", "error": str(exc)}
    done = "Cadastro gravado." if action == "configure" else "Cadastro removido."
    return {"status": "ok", "message": f"{done} {RESTART}", "backup": str(copy) if copy else None}


def remove_own() -> list[dict]:
    """Para o desinstalador: remove só os cadastros que usam o Python desta instalação."""
    results = []
    for client in CLIENTS:
        try:
            entries = _entries(client) if executable(client) else []
        except SetupError as exc:
            results.append({"client": client, "status": "error", "error": str(exc)})
            continue
        own = os.path.normcase(str(python_path()))
        if entries and all(os.path.normcase(os.path.normpath(str(e["entry"].get("command") or ""))) == own
                           for e in entries):
            results.append({"client": client, **apply(client, "remove")})
    return results


# ---------- teste ----------
async def _list_tools(entry: dict) -> set[str]:
    import anyio
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(command=entry["command"], args=entry.get("args") or [],
                                   env=entry.get("env") or None, cwd=entry.get("cwd"))
    with open(os.devnull, "w", encoding="utf-8") as quiet, anyio.fail_after(TEST_TIMEOUT):
        async with stdio_client(params, errlog=quiet) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            return {tool.name for tool in (await session.list_tools()).tools}


def test(client: str) -> dict:
    """Inicia o Gateway com o comando cadastrado e confere as ferramentas. Não prova que uma conversa já as vê."""
    import anyio

    try:
        if client not in CLIENTS:
            raise SetupError("cliente desconhecido")
        entries = _entries(client)
        if not entries:
            raise SetupError("ainda não há cadastro para testar")
        if "command" not in entries[0]["entry"]:
            raise SetupError("o cadastro atual aponta para um servidor remoto")
        names = anyio.run(_list_tools, entries[0]["entry"])
    except SetupError as exc:
        return {"status": "error", "error": str(exc)}
    except Exception as exc:  # Processo que não inicia, protocolo quebrado ou tempo esgotado.
        return {"status": "error", "error": f"o comando cadastrado não respondeu como Gateway ({type(exc).__name__})"}
    if names != TOOLS:
        return {"status": "error",
                "error": f"o Gateway respondeu com {len(names)} ferramentas, diferentes das {len(TOOLS)} esperadas"}
    return {"status": "ok", "message": f"O Gateway iniciou com o comando cadastrado e mostrou as {len(names)} ferramentas."}
