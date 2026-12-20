"""Etapa 20: Claude Desktop, pacote .mcpb, download do POE2-MCP e conteúdo do instalador. Nada real é alterado."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import support  # noqa: E402

import contextlib
import io
import json
import os
import re
import tempfile
import tomllib
import zipfile
from unittest import mock

from exileintegration import __version__
from exileintegration.clients import __main__ as cli
from exileintegration.clients import desktop_app, extension, setup
from exileintegration.configuration import paths
from exileintegration.diagnostics import environment
from exileintegration.integrations.poe2_mcp import download

NAME = setup.NAME


@contextlib.contextmanager
def temporary(**env):
    with tempfile.TemporaryDirectory(prefix="exile20-") as folder:
        base = Path(folder).resolve()
        with mock.patch.dict(os.environ, {k: str(base / v) for k, v in env.items()}):
            yield base


def test_folder():
    """A pasta nova vale antes da antiga, e a antiga com o marcador de mudança é ignorada."""
    with temporary(LOCALAPPDATA="l", APPDATA="r") as base:
        os.environ.pop(desktop_app.OVERRIDE, None)
        assert desktop_app.folder() is None
        old = base / "r" / "Claude"
        old.mkdir(parents=True)
        assert desktop_app.folder() == old
        (old / ".user-data-left.claude_x").write_text("{}", encoding="utf-8")
        assert desktop_app.folder() is None
        new = base / "l" / "Claude-Data" / "claude_x"
        new.mkdir(parents=True)
        assert desktop_app.folder() == new


def test_running():
    app = r"C:\Program Files\WindowsApps\Claude_1.2.3.0_x64__abc\app\claude.exe"
    code = r"C:\Users\ana\.local\bin\claude.exe"
    inside = r"C:\Users\ana\AppData\Roaming\Claude\claude-code\1.0\claude.exe"
    with mock.patch.dict(os.environ):
        os.environ.pop(desktop_app.OVERRIDE, None)
        for found, expected in (([app], True), ([code, inside], False)):
            with mock.patch.object(desktop_app, "_process_paths", lambda found=found: found):
                assert desktop_app.running() is expected
        assert any(p.lower().endswith("python.exe") for p in desktop_app._process_paths())


def test_claude_desktop():
    with temporary(EXILE_CLAUDE_DESKTOP_DIR="d") as base:
        assert setup.status("claude-desktop")["state"] == "not_installed"
        path = base / "d" / desktop_app.FILE
        path.parent.mkdir()
        assert setup.apply("claude-desktop", "configure")["status"] == "ok"  # Sem arquivo anterior.
        before = {"mcpServers": {"outro": {"command": "x", "env": {"SEGREDO": "valor-secreto"}},
                                 NAME: {"command": "antigo", "args": [], "env": {"EXILE_TESTE": "valor-secreto"}}},
                  "preferences": {"á": [1, 2.5, None]}}
        path.write_text(json.dumps(before), encoding="utf-8")
        raw = path.read_bytes()
        planned = setup.plan("claude-desktop", "configure")
        assert planned["changes"] and "valor-secreto" not in json.dumps([planned, setup.status("claude-desktop")])
        assert path.read_bytes() == raw, "o plano gravou algo"
        with mock.patch.object(desktop_app, "running", lambda: True):
            assert "está aberto" in setup.apply("claude-desktop", "configure")["error"]
            with contextlib.redirect_stdout(io.StringIO()):
                assert cli.main(["configurar", "claude-desktop", "--aplicar"]) == 3
        assert path.read_bytes() == raw
        done = setup.apply("claude-desktop", "configure")
        assert done["status"] == "ok" and Path(done["backup"]).read_bytes() == raw, done
        after = json.loads(path.read_text(encoding="utf-8"))
        assert after["mcpServers"].pop(NAME) == {"command": str(setup.python_path()), "args": setup.ARGS,
                                                 "env": {"EXILE_TESTE": "valor-secreto"}}
        before["mcpServers"].pop(NAME)
        assert after == before, "outra configuração mudou"
        assert setup.status("claude-desktop")["state"] == "ready"
        assert setup.apply("claude-desktop", "remove")["status"] == "ok"
        assert json.loads(path.read_text(encoding="utf-8")) == before
        for bad in ("{quebrado", "[]", '{"mcpServers": []' + "}"):
            path.write_text(bad, encoding="utf-8")
            if bad != '{"mcpServers": []}':  # Lista vazia equivale a nenhum servidor.
                assert setup.apply("claude-desktop", "configure")["status"] == "error"
                assert path.read_text(encoding="utf-8") == bad


def test_remove_own():
    """O desinstalador não toca num cadastro que aponta para outra instalação."""
    own, other = str(setup.python_path()), r"C:\outra\python.exe"
    entries = {"claude-desktop": [own], "claude": [own, other], "codex": [other]}
    removed = []
    with mock.patch.object(setup, "executable", lambda client: "x"), \
            mock.patch.object(setup, "_entries", lambda client: [{"entry": {"command": c}} for c in entries[client]]), \
            mock.patch.object(setup, "apply", lambda client, action: removed.append((client, action)) or {"status": "ok"}):
        setup.remove_own()
    assert removed == [("claude-desktop", "remove")]


def test_extension():
    with temporary() as base, zipfile.ZipFile(extension.build(base / extension.FILE)) as package:
        assert set(package.namelist()) == {"manifest.json", extension.ENTRY}
        got = json.loads(package.read("manifest.json"))
        assert got["server"]["mcp_config"]["command"] == str(paths.PYTHON)
        assert {"manifest_version", "name", "version", "description", "author", "server"} <= set(got)
        compile(package.read(extension.ENTRY), extension.ENTRY, "exec")


def test_download():
    with temporary() as base:
        files = {"src/a.py": b"1\n", "data/b.json": b"{}", "LICENSE": b"AGPL"}
        source, manifest, runtime = base / "copia", base / "manifest.json", base / "poe2" / "runtime"
        for name, content in files.items():
            (source / name).parent.mkdir(parents=True, exist_ok=True)
            (source / name).write_bytes(content)
        hashes = {n: environment.digest(p) for n, p in environment.runtime_files(source).items()}
        manifest.write_text(json.dumps({"files": hashes}), encoding="utf-8")

        def package(name, **changes):
            with zipfile.ZipFile(base / name, "w") as output:
                for inner, content in {**files, "tests/c.py": b"x", "../fora.txt": b"x", **changes}.items():
                    output.writestr("poe2-mcp-abc/" + inner, content)
            return (base / name).as_uri()

        bad = package("ruim.zip", **{"src/a.py": b"outro"})
        assert "não confere" in download.install(runtime, bad, manifest)["error"] and not runtime.exists()
        assert download.install(runtime, (base / "nada.zip").as_uri(), manifest)["status"] == "error"
        assert download.install(runtime, package("bom.zip"), manifest)["status"] == "ok"
        assert set(environment.runtime_files(runtime)) == set(files) and not (runtime / "tests").exists()
        assert not list(base.rglob("fora.txt")) and [p.name for p in runtime.parent.iterdir()] == ["runtime"]
        (runtime / "src/a.py").write_bytes(b"estragado")
        assert download.install(runtime, bad, manifest)["status"] == "error"
        assert (runtime / "src/a.py").read_bytes() == b"estragado", "a cópia anterior devia continuar"
        assert download.install(runtime, package("bom.zip"), manifest)["status"] == "ok"
    guide = (support.ROOT / "docs/INSTALACAO.md").read_text(encoding="utf-8")
    assert download.COMMIT in guide and download.COMMIT in download.URL


def test_script():
    """O instalador continua sem administrador, sem PATH e fora de AppData."""
    text = (support.ROOT / "installer/ExileIntegration.iss").read_text(encoding="utf-8-sig")
    assert "PrivilegesRequired=lowest" in text and r"DefaultDirName={%USERPROFILE}\ExileIntegration" in text
    assert "VersionInfoVersion={#NumericVersion}" in text
    assert not re.search(r"^\[(Registry|INI)\]|ChangesEnvironment", text, re.M)


def test_version():
    """Uma versão só, no formato do SemVer; o instalador usa a parte numérica."""
    project = tomllib.loads((support.ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["version"] == __version__ and re.fullmatch(r"\d+\.\d+\.\d+(-beta\.\d+)?", __version__)


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print(name, "pass", flush=True)
