"""Etapa 16: cadastro assistido nos clientes de IA, sempre em configurações temporárias.

Usa os comandos reais do Claude Code e do Codex quando instalados, apontados para pastas temporárias por
CLAUDE_CONFIG_DIR e CODEX_HOME. As falhas no meio da troca são simuladas. Cada teste confere que os
cadastros reais não mudaram.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import support  # noqa: E402,F401  (src/, scripts/ e pastas de testes no sys.path)

import contextlib
import io
import json
import os
import tempfile
import tomllib

from exileintegration.clients import __main__ as cli
from exileintegration.clients import desktop_app, setup
from exileintegration.desktop.api import Api

OLD = {"command": str(setup.python_path()), "args": ["C:\\antigo\\server.py", "--transport", "stdio"]}
CODEX_OLD = r"""# comentário do usuário
model = "exemplo"

[mcp_servers.outro]
command = 'x'
env = { SEGREDO = 'valor-secreto' }

[mcp_servers.exileintegration]
enabled = true
command = 'C:\antigo\python.exe'
args = ['C:\antigo\server.py', '--transport', 'stdio']
cwd = 'C:\antigo'
startup_timeout_sec = 45
tool_timeout_sec = 120

[mcp_servers.exileintegration.env]
EXILE_TESTE = "valor-secreto"

[outra_secao]
valor = 3
"""


def real_entries():
    return {c: setup._entries(c) for c in setup.CLIENTS}


@contextlib.contextmanager
def sandbox():
    """Configurações temporárias dos dois clientes, com uma pasta de projeto para o escopo local."""
    real = real_entries()
    saved = {k: os.environ.get(k) for k in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", desktop_app.OVERRIDE)}
    with tempfile.TemporaryDirectory(prefix="exile16-", ignore_cleanup_errors=True) as folder:
        base = Path(folder).resolve()
        for name in ("claude", "codex", "desktop", "projeto"):
            (base / name).mkdir()
        os.environ.update(CLAUDE_CONFIG_DIR=str(base / "claude"), CODEX_HOME=str(base / "codex"))
        os.environ[desktop_app.OVERRIDE] = str(base / "desktop")
        try:
            yield base
        finally:
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key)
                else:
                    os.environ[key] = value
    assert real_entries() == real, "um teste alterou o cadastro real"


@contextlib.contextmanager
def patched(**changes):
    saved = {k: getattr(setup, k) for k in changes}
    for key, value in changes.items():
        setattr(setup, key, value)
    try:
        yield
    finally:
        for key, value in saved.items():
            setattr(setup, key, value)


def installed(client):
    if setup.executable(client):
        return True
    print(f"  {setup.CLIENTS[client]} não instalado: parte com o comando real NÃO executada", flush=True)
    return False


def fail_on(number):
    """_run real que falha na chamada de número dado (a partir de 1)."""
    original, calls = setup._run, []

    def run(client, args, cwd=None):
        calls.append(args)
        if len(calls) == number:
            raise setup.SetupError("falha simulada")
        return original(client, args, cwd)
    return run


def test_not_installed():
    with sandbox(), patched(executable=lambda client: None):
        for client in setup.CLIENTS:
            assert setup.status(client)["state"] == "not_installed"
            assert setup.plan(client, "configure")["status"] == "error"
            assert setup.apply(client, "configure")["status"] == "error"


def test_claude():
    if not installed("claude"):
        return
    with sandbox() as base:
        project = str(base / "projeto")
        assert setup.status("claude")["state"] == "not_registered"
        assert setup.test("claude")["status"] == "error"
        setup._run("claude", ["mcp", "add", "--scope", "user", "outro", "--", "x"])
        setup._claude_add("local", project, {**OLD, "env": {"EXILE_TESTE": "valor-secreto"}})
        before = setup._claude_entries()
        assert setup.status("claude")["state"] == "outdated"
        planned = setup.plan("claude", "configure")
        assert planned["changes"] and len(planned["removes"]) == 1 and "EXILE_TESTE" in planned["adds"][0]
        assert "valor-secreto" not in json.dumps([planned, setup.status("claude")])
        assert setup._claude_entries() == before, "o plano gravou algo"
        # Falha ao remover o local, com o novo já gravado: volta ao anterior.
        with patched(_run=fail_on(2)):
            assert "foi mantido" in setup.apply("claude", "configure")["error"]
        assert setup._claude_entries() == before
        assert setup.apply("claude", "configure")["status"] == "ok"
        (entry,) = setup._claude_entries()
        assert entry["scope"] == "user" and entry["entry"]["env"] == {"EXILE_TESTE": "valor-secreto"}
        assert setup.status("claude")["state"] == "ready"
        assert "já está" in setup.apply("claude", "configure")["message"]
        # Cadastro antigo no mesmo escopo: se o novo falhar depois da remoção, o antigo é refeito.
        setup._claude_remove("user", None)
        setup._claude_add("user", None, OLD)
        before = setup._claude_entries()
        with patched(_run=fail_on(2)):
            assert setup.apply("claude", "configure")["status"] == "error"
        assert setup._claude_entries() == before
        assert setup.apply("claude", "remove")["status"] == "ok"
        assert setup.status("claude")["state"] == "not_registered"
        assert "outro" in json.loads(setup.claude_file().read_text(encoding="utf-8"))["mcpServers"]


def test_codex():
    if not installed("codex"):
        return
    with sandbox():
        path = setup.codex_file()
        done = setup.apply("codex", "configure")
        assert done["status"] == "ok", done
        assert setup.status("codex")["state"] == "ready"
        assert setup._entries("codex")[0]["entry"]["startup_timeout_sec"] == 20
        path.write_text(CODEX_OLD, encoding="utf-8")
        original = path.read_bytes()
        assert setup.status("codex")["state"] == "outdated"
        assert "valor-secreto" not in json.dumps([setup.plan("codex", "configure"), setup.status("codex")])
        assert path.read_bytes() == original, "o plano gravou algo"

        def broken(values):
            raise setup.SetupError("falha simulada")
        with patched(_codex_timeouts=broken):
            assert "restaurada" in setup.apply("codex", "configure")["error"]
        assert path.read_bytes() == original
        done = setup.apply("codex", "configure")
        assert done["status"] == "ok" and Path(done["backup"]).read_bytes() == original, done
        entry = setup._entries("codex")[0]["entry"]
        assert entry["args"] == setup.ARGS and "cwd" not in entry and entry["env"] == {"EXILE_TESTE": "valor-secreto"}
        assert (entry["startup_timeout_sec"], entry["tool_timeout_sec"]) == (45, 120), "limites do usuário mantidos"
        text = path.read_text(encoding="utf-8")
        data = tomllib.loads(text)
        assert "# comentário do usuário" in text and data["outra_secao"] == {"valor": 3}
        assert data["mcp_servers"]["outro"] == {"command": "x", "env": {"SEGREDO": "valor-secreto"}}
        assert setup.apply("codex", "remove")["status"] == "ok"
        assert list(tomllib.loads(path.read_text(encoding="utf-8"))["mcp_servers"]) == ["outro"]
        path.write_text("isto não é toml [", encoding="utf-8")
        assert setup.status("codex")["state"] == "error"
        assert setup.apply("codex", "configure")["status"] == "error"
        assert path.read_text(encoding="utf-8") == "isto não é toml ["


def test_unsafe_path():
    """Caracteres que o cmd.exe interpreta são recusados antes de executar qualquer coisa."""
    for bad in ("C:\\a&calc\\python.exe", "%PATH%", 'x"y'):
        try:
            setup._run("claude", ["mcp", "add", bad])
        except setup.SetupError as exc:
            assert "caracteres" in str(exc)
        else:
            raise AssertionError(bad)


def test_gateway_check():
    entry = {"command": str(setup.python_path()), "args": setup.ARGS}
    with patched(_entries=lambda client: [{"scope": "user", "project": None, "entry": entry}]):
        got = setup.test("claude")
        assert got["status"] == "ok", got
        entry["args"] = ["-c", "pass"]
        assert setup.test("claude")["status"] == "error"


def test_cli_and_api():
    def forbidden(*args, **kwargs):
        raise AssertionError("nada deveria ser gravado aqui")
    with sandbox(), patched(executable=lambda client: "x", _run=forbidden):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            assert cli.main(["configurar"]) == 0
            assert cli.main(["status"]) == 0
        assert "Nada foi gravado" in out.getvalue() and "não cadastrado" in out.getvalue()
        api = Api()
        got = json.loads(json.dumps(api.clients_status()))
        assert [c["state"] for c in got["clients"]] == ["not_registered"] * 3
        assert api.client_plan("claude", "configure")["changes"]
        assert api.client_plan("outro", "configure")["status"] == "error"
        assert api.client_apply("claude", "apagar")["status"] == "error"
        assert api.client_test("outro")["status"] == "error"


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print(name, "pass", flush=True)
