"""Etapa 19: filtro de saída, proteção do HTTP, transporte padrão, avisos e verificador de publicação."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import support  # noqa: E402  (src/, scripts/ e pastas de testes no sys.path)

import asyncio
import tempfile
from unittest import mock

import check_publication as publication  # scripts/
from exileintegration.diagnostics.child_logs import clean
from exileintegration.mcp.server import app
from exileintegration.mcp.transports.http import LocalGuard

TOKEN = "á" + "x" * 40


def test_clean():
    for path in (r"C:\Program Files (x86)\Steam\logs\Client.txt", r"C:\Users\Ana Souza\docs\a.json",
                 "C:/Users/ana/x.json", r"C:\\Users\\ana\\x.json", r"C:\a.txt"):
        assert clean(f"erro em {path}: falhou") == "erro em <path>: falhou", path
    assert clean("token=abcdef123 fim") == "<secret> fim" and "abc" not in clean("POESESSID=abc")
    for text in ("Dano 10/20: 5% mais", "Ver https://exemplo.test/a/b", "Tags: Spell, AoE\nCusto: 12/15"):
        assert clean(text) == text


def ask(scope: dict) -> tuple[list, bool]:
    sent, reached = [], []

    async def inner(scope, receive, send):
        reached.append(True)

    async def send(message):
        sent.append(message)

    asyncio.run(LocalGuard(inner, TOKEN)(scope, None, send))
    return sent, bool(reached)


def test_guard():
    def http(auth: bytes, **extra):
        headers = [(b"host", b"127.0.0.1:8765"), (b"authorization", auth)]
        return ask({"type": "http", "headers": headers + [(k.encode(), v) for k, v in extra.items()]})
    good = ("Bearer " + TOKEN).encode()
    assert http(good) == ([], True)
    for auth in (b"", b"Bearer x", "Bearer é".encode(), b"\xff\xfe"):
        sent, reached = http(auth)
        assert sent[0]["status"] == 401 and not reached
    sent, reached = http(good, origin=b"https://exemplo.test")
    assert sent[0]["status"] == 403 and not reached
    sent, reached = ask({"type": "websocket", "headers": []})
    assert sent == [{"type": "websocket.close", "code": 1008}] and not reached
    assert ask({"type": "lifespan"})[1]


def test_default_transport():
    with mock.patch.object(sys, "argv", ["exileintegration"]), mock.patch.object(app.anyio, "run") as run, \
            mock.patch.object(app.uvicorn, "run") as http:
        app.main()
        assert run.call_args.args == (app.serve_stdio,) and not http.called


def test_notices():
    notice = "isn't affiliated with or endorsed by Grinding Gear Games"
    for name in ("README.md", "THIRD_PARTY_NOTICES.md", "docs/PRIVACIDADE.md", "src/exileintegration/desktop/web/index.html"):
        assert notice in (support.ROOT / name).read_text(encoding="utf-8"), name
    assert (support.ROOT / "LICENSE").read_text(encoding="utf-8").startswith("MIT License")


def test_publication_checker():
    user = "C:" + r"\Users" + r"\fulano\x"
    bad = {"a.md": f"pasta {user}", "b.py": "x = '" + "gh" + "p_" + "a" * 36 + "'", "c.txt": "Oi, Heroi!",
           "d.md": "[x](docs/nao.md)", "config/build.json": "{}", "x/game_names.json": "{}", "e.txt": "eu@" + "dominio.com.br"}
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for name, text in {**bad, **{n: "ok" for n in publication.REQUIRED}, "ignorado.log": "x", ".gitignore": "*.log\n"}.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text, encoding="utf-8")
        files = publication.published(root)
        assert "ignorado.log" not in files and not (root / ".git").exists()
        found = publication.problems(root, files, {"Heroi"})
        assert {line.split(":")[0] for line in found} == set(bad), found
        assert not any("Heroi" in line or "fulano" in line for line in found), "o relatório mostrou o dado"
        (root / "LICENSE").unlink()
        assert any("LICENSE" in line for line in publication.problems(root, publication.published(root), set()))


def test_project_is_publishable():
    """O próprio projeto, com os nomes privados desta máquina."""
    files = publication.published(support.ROOT)
    found = publication.problems(support.ROOT, files, publication.private_names(support.ROOT))
    assert not found, "\n".join(found)


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print(name, "pass", flush=True)
