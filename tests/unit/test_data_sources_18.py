"""Etapa 18: origem, versão, conferência e atualização das bases, com arquivos e jogo de mentira.

Não usa a rede nem altera as bases do projeto.
A leitura dos arquivos do jogo tem uma suíte própria, que não é publicada. Com --real, mostra a situação desta máquina.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import support  # noqa: E402  (src/, scripts/ e pastas de testes no sys.path)

import contextlib
import copy
import dataclasses
import io
import json
import tempfile
import urllib.error
from unittest import mock

from exileintegration.campaign import progress
from exileintegration.catalog import names as game_names
from exileintegration.configuration import paths
from exileintegration.data_sources import DataError, __main__ as command, guide, registry, update
from exileintegration.desktop.api import Api

CURRENT_GUIDE = json.loads(progress.GUIDE.read_text(encoding="utf-8"))
SHA = "a" * 40


def refuses(call, *args, text=""):
    try:
        call(*args)
    except DataError as exc:
        assert text in str(exc), exc
        return
    raise AssertionError(f"não recusou: {text}")


@contextlib.contextmanager
def sandbox(build="200", flags="4", updated="1797571162"):
    """Steam, jogo, bases e cópias numa pasta temporária."""
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "steamapps").mkdir()
        manifest = root / "steamapps/appmanifest_2694490.acf"
        manifest.write_text(f'"AppState"\n{{\n\t"appid"\t\t"2694490"\n\t"StateFlags"\t\t"{flags}"\n\t"installdir"\t\t"Jogo"\n'
                            f'\t"LastUpdated"\t\t"{updated}"\n\t"buildid"\t\t"{build}"\n}}\n', encoding="utf-8")
        guide_file, names_file = root / "campaign_guide.json", root / "game_names.json"
        guide_file.write_bytes(progress.GUIDE.read_bytes())
        if game_names.NAMES.is_file():  # Não é publicado.
            names_file.write_bytes(game_names.NAMES.read_bytes())
        files = {"guia": guide_file, "nomes": names_file}
        bases = {key: dataclasses.replace(base, path=files[key]) for key, base in update.BASES.items()}
        with mock.patch.object(registry, "steam_roots", lambda: [root / "outra", root]), \
                mock.patch.object(registry, "GUIDE", guide_file), mock.patch.object(registry, "NAMES", names_file), \
                mock.patch.object(progress, "GUIDE", guide_file), mock.patch.object(game_names, "NAMES", names_file), \
                mock.patch.object(update, "BASES", bases), \
                mock.patch.object(paths, "BASE_BACKUPS", root / "copias"), \
                mock.patch.object(paths, "BASE_CHECK", root / "check.json"):
            try:
                yield root
            finally:
                for cached in (progress.load_guide, game_names.load, game_names._compiled):
                    cached.cache_clear()


def run(*args) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = command.main(list(args))
    return code, out.getvalue()


def test_installed_game():
    with sandbox() as root:
        game = registry.installed_game()
        assert game["steam_build_id"] == "200" and game["origin"] == "observed" and not game["update_pending"]
        assert game["updated_at"] == "2026-12-18T05:19:22+00:00"
        assert str(root) not in json.dumps(registry.report()), "a resposta não deve trazer caminhos locais"
    with sandbox(flags="1026"):
        assert registry.installed_game()["update_pending"]
    with mock.patch.object(registry, "steam_roots", lambda: []):
        got = registry.report()
        assert got["installed_game"]["status"] == "unavailable"
        assert all(s["state"] == "unverified" for s in got["sources"])


def test_names_state():
    with sandbox() as root:
        path = root / "game_names.json"
        def state(**fields):
            path.write_text(json.dumps({"extracted_at": "x", **fields}), encoding="utf-8")
            return registry.names(registry.installed_game())["state"]
        assert state(steam_build_id="199") == "outdated"
        assert state(steam_build_id="200", guide_sha256=registry.guide_digest()) == "current"
        assert state(steam_build_id="200", guide_sha256="outra rota") == "outdated"
        path.write_text("{", encoding="utf-8")
        assert registry.names(registry.installed_game())["state"] == "unverified"


def test_catalog_state():
    """Só a conferência das tabelas muda a situação, e só para o build em que foi feita."""
    with sandbox():
        game = registry.installed_game()
        revision = registry.read_json(paths.POE2_VERSION).get("released_as")
        assert registry.catalog(game)["state"] == "unverified" and "depois da extração" in registry.catalog(game)["detail"]
        for changed, state in (([], "current"), (["mods"], "outdated")):
            paths.BASE_CHECK.write_text(json.dumps({"steam_build_id": "200", "revision": revision, "tables": 17,
                                                    "changed": changed}), encoding="utf-8")
            assert registry.catalog(game)["state"] == state
        assert registry.catalog({**game, "steam_build_id": "201"})["state"] == "unverified"


def test_guide_validation():
    def changed(change):
        new = copy.deepcopy(CURRENT_GUIDE)
        change(new)
        return new
    guide.validate(CURRENT_GUIDE, CURRENT_GUIDE)
    assert guide.changes(CURRENT_GUIDE, CURRENT_GUIDE) == []
    for text, change in (
            ("repetidos", lambda g: g["steps"].append(g["steps"][0])),
            ("ato diferente", lambda g: g["steps"][0].update(act=2)),
            ("fora da rota", lambda g: g["steps"][0].update(target="g9_9")),
            ("menos atos", lambda g: g.update(steps=[s for s in g["steps"] if s["act"] > 1])),
            ("perdeu mais", lambda g: g.update(rewards=g["rewards"][:3])),
            ("longo demais", lambda g: g["steps"][0].update(title="x" * 601)),
            ("controle", lambda g: g["steps"][0].update(title="a\nb")),
            ("campo ausente", lambda g: g["steps"][0].update(title=None)),
            ("lista de textos", lambda g: g["steps"][0].update(notes=[1]))):
        refuses(guide.validate, changed(change), CURRENT_GUIDE, text=text)
    lines = guide.changes(changed(lambda g: g["steps"][0].update(title="Outro")), CURRENT_GUIDE)
    assert len(lines) == 1 and "Outro" in lines[0]


def guide_files(license_text="MIT License\n", declared="MIT") -> dict[str, bytes]:
    acts = {}
    for s in CURRENT_GUIDE["steps"]:
        acts.setdefault(s["act"], []).append({**s, "kind": "quest", "rewards": ["do poe2db"], "optionals": ["idem"]})
    bonuses = [{**r, "cat": r["kind"], "warn": r["warning"]} for r in CURRENT_GUIDE["rewards"]]
    return {"LICENSE": license_text.encode(),
            "guide.json": json.dumps({"meta": {"name": "Guia", "version": "9", "license": declared},
                                      "acts": [{"act": a, "steps": s} for a, s in acts.items()]}).encode(),
            "campaign-bonuses.json": json.dumps({"bonuses": bonuses}).encode(),
            "main": json.dumps({"sha": SHA, "commit": {"committer": {"date": "2026-12-19T00:00:00Z"}}}).encode()}


def test_fetch_guide():
    files, asked = guide_files(), []
    def fake(url):
        asked.append(url)
        return files[url.rsplit("/", 1)[1]]
    with mock.patch.object(update, "download", fake):
        new = update.fetch_guide()
        assert new["source"]["commit"] == SHA and all(SHA in url for url in asked[1:])
        assert new["steps"] == CURRENT_GUIDE["steps"] and new["rewards"] == CURRENT_GUIDE["rewards"]
        assert "poe2db" not in json.dumps(new)
        refuses(update.fetch_guide, "main", text="40 dígitos")
        for other in (guide_files(license_text="GNU AFFERO"), guide_files(declared="CC BY-NC")):
            files.update(other)
            refuses(update.fetch_guide, text="licença")


def test_download():
    """Conexão cortada é repetida; resposta de erro, não."""
    class Reply(io.BytesIO):
        pass
    with mock.patch.object(update.time, "sleep"):
        with mock.patch("urllib.request.urlopen", side_effect=[ConnectionResetError("cortada"), Reply(b"ok")]):
            assert update.download("https://exemplo.test") == b"ok"
        with mock.patch("urllib.request.urlopen", side_effect=ConnectionResetError("cortada")) as opened:
            refuses(update.download, "https://exemplo.test", text="sem acesso")
            assert opened.call_count == update.ATTEMPTS
        error = urllib.error.HTTPError("https://exemplo.test", 404, "x", {}, None)
        with mock.patch("urllib.request.urlopen", side_effect=error) as opened:
            refuses(update.download, "https://exemplo.test", text="404")
            assert opened.call_count == 1


def test_save_and_restore():
    with sandbox() as root:
        path, before = root / "campaign_guide.json", (root / "campaign_guide.json").read_bytes()
        new = copy.deepcopy(CURRENT_GUIDE)
        new["steps"][0]["title"] = "Título novo"
        with mock.patch.object(update, "fetch_guide", return_value={**new, "source": {"commit": SHA, "published_at": "x"}}):
            code, text = run("atualizar", "guia")
            assert code == 0 and "Título novo" in text and f"--commit {SHA} --aplicar" in text
            assert path.read_bytes() == before and not update.backups("guia"), "a prévia gravou"
            code, text = run("atualizar", "guia", "--aplicar")
            assert code == 0 and progress.load_guide().steps[0].title == "Título novo"
        assert [p.read_bytes() for p in update.backups("guia")] == [before]
        assert run("restaurar", "guia")[0] == 0 and path.read_bytes() != before
        assert run("restaurar", "guia", "--aplicar")[0] == 0 and path.read_bytes() == before
        assert run("restaurar", "guia", "--aplicar")[0] == 0 and path.read_bytes() != before, "repetir desfaz a volta"
    with sandbox():
        code, text = run("restaurar", "guia", "--aplicar")
        assert code == 1 and "não há cópia" in text


def test_failed_save():
    """Base recusada, ou ilegível depois de gravada, deixa a anterior no lugar."""
    with sandbox() as root:
        path, before = root / "campaign_guide.json", (root / "campaign_guide.json").read_bytes()
        refuses(update.save, "guia", {**CURRENT_GUIDE, "steps": []}, text="ausentes")
        assert path.read_bytes() == before and not update.backups("guia")
        refuses(update.replace, "guia", b"{", text="anterior foi mantida")
        with mock.patch.object(update.os, "replace", side_effect=PermissionError("em uso")):
            refuses(update.replace, "guia", before, text="anterior foi mantida")
        assert path.read_bytes() == before and not list(root.glob("*.new"))


def test_command_and_window():
    with sandbox():
        code, text = run("status")
        assert code == 0 and "build 200" in text and "Rota da campanha" in text
        got = json.loads(json.dumps(Api().data_sources()))
        assert got["status"] == "ok" and {"catalog", "names", "guide"} <= {s["id"] for s in got["sources"]}
        assert all(s["state"] in command.STATES and s["origin"] == "imported" for s in got["sources"])


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print(name, "pass", flush=True)
    if "--real" in sys.argv:
        command.main(["status"])
