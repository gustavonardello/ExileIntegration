"""Etapa 15: ponte da interface gráfica com o núcleo, com logs, builds e históricos temporários.

Não abre janela: testa a classe Api que a página chama e confere que a página só usa funções dela
e nenhum endereço da internet.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import support  # noqa: E402  (src/, scripts/ e pastas de testes no sys.path)

import json
import os
import re

from exileintegration.builds import pob as pob_plan
from exileintegration.desktop import api as desktop
from exileintegration.desktop.api import Api
from exileintegration.integrations.game_logs import client_log as game_log
from test_game_log_05 import Log, level
from test_history_12 import History
from test_pob_13_2 import XML, code
from test_state_08 import BUILD, PLAY, BuildFile

WEB = support.ROOT / "src" / "exileintegration" / "desktop" / "web"


def fresh():
    game_log.monitor = game_log.LogMonitor()


def roundtrip(data: dict) -> dict:
    """A página recebe JSON: tudo precisa ser serializável."""
    return json.loads(json.dumps(data, ensure_ascii=False))


def test_without_log():
    fresh()
    os.environ["EXILE_CLIENT_LOG"] = str(support.ROOT / "nao-existe" / "Client.txt")
    try:
        got = roundtrip(Api().overview())
    finally:
        os.environ.pop("EXILE_CLIENT_LOG")
    assert got["log"]["found"] is False
    assert got["history"] == {"enabled": False, "available": False, "note": got["history"]["note"]}
    assert got["campaign"]["status"] == "unavailable" and got["build"]["status"] == "unavailable"
    assert got["character"]["character"]["name"]["origin"] == "unavailable"
    assert got["data"]["current_patch_compatibility"] == "unverified"


def test_playing():
    with Log(*PLAY), BuildFile(BUILD):
        fresh()
        api = Api()
        got = roundtrip(api.overview())
        assert got["log"]["found"] and got["character"]["status"] == "ok"
        assert got["character"]["character"]["name"]["value"] == "Alfa"
        assert got["character"]["character"]["level"] == got["character"]["character"]["level"] | {"value": 5}
        assert got["build"]["build"]["value"]["name"] == BUILD["name"]
        deaths = roundtrip(api.events("death", 10))["events"]
        assert [e["type"] for e in deaths] == ["death"]
        assert len(api.events("all", 500)["events"]) <= desktop.MAX_EVENTS
        assert api.events("chat")["status"] == "error" and api.events("all", "x")["status"] == "error"


def test_save_build():
    with BuildFile(BUILD) as path:
        api = Api()
        assert api.settings()["build"] == {"status": "ok", "value": BUILD}
        res = api.save_build({"name": " Nova ", "character": "", "target_ascendancy": "Lich",
                              "reference": "", "main_skills": "Essence Drain, Contagion,", "extra": "ignorado"})
        assert res["status"] == "ok" and Path(res["backup"]).is_file()
        assert json.loads(path.read_text(encoding="utf-8")) == {
            "name": "Nova", "target_ascendancy": "Lich", "main_skills": ["Essence Drain", "Contagion"]}
        assert json.loads(Path(res["backup"]).read_text(encoding="utf-8")) == BUILD
        before = path.read_bytes()
        for bad in ({"name": ""}, {"name": "x", "main_skills": ["a"] * 21}, {"name": "duas\nlinhas"}, "texto"):
            assert api.save_build(bad)["status"] == "error", bad
        assert path.read_bytes() == before, "um pedido recusado alterou o arquivo"


def test_import_pob():
    with BuildFile(BUILD) as path:
        api = Api()
        out = path.with_name(pob_plan.FILE)
        assert api.import_pob("")["status"] == "error" and not out.exists()
        assert api.import_pob("lixo")["status"] == "error" and not out.exists()
        res = api.import_pob(code(XML), "Minha build")
        assert res["status"] == "ok" and res["name"] == "Minha build" and res["backup"] is None
        assert api.settings()["pob_exists"]
        assert api.import_pob(code(XML))["status"] == "exists"
        again = api.import_pob(code(XML), "", True)
        assert again["status"] == "ok" and Path(again["backup"]).is_file()
        assert json.loads(out.read_text(encoding="utf-8"))["name"] == "Build do Path of Building"


def test_history():
    with History(*PLAY, on=False):
        fresh()
        api = Api()
        assert api.settings()["history"]["enabled"] is False
        assert api.history_on(999)["status"] == "error"
        on = api.history_on(6)
        assert on["status"] == "ok" and on["history"]["enabled"] and on["history"]["months"] == 6
        assert on["history"]["total"] > 0
        with open(os.environ["EXILE_CLIENT_LOG"], "a", encoding="utf-8", newline="") as log:
            log.write(level("10:05:00", "Alfa", 6) + "\r\n")
        assert api.overview()["history"]["total"] == on["history"]["total"] + 1, "o Painel mostrou o total de antes da leitura"
        assert api.history_erase()["history"]["total"] == 0
        off = api.history_off()
        assert off["status"] == "ok" and off["history"]["enabled"] is False


def test_page():
    """A página só chama funções da Api e não carrega nada de fora do computador."""
    page = {p.name: p.read_text(encoding="utf-8") for p in WEB.iterdir()}
    assert {"index.html", "app.css", "app.js"} <= set(page)
    assert not any(re.search(r"(src|href)=\"https?:", text) or "@import" in text for text in page.values())
    assert "default-src 'none'" in page["index.html"]
    public = {name for name in dir(Api) if not name.startswith("_")}
    called = set(re.findall(r"call\(\"(\w+)\"", page["app.js"]))
    called |= set(re.findall(r"historyAction\(\"(\w+)\"", page["app.js"]))
    assert called and called <= public, called - public
    assert "innerHTML" not in page["app.js"], "texto do log precisa entrar como texto, não como HTML"


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print(name, "pass", flush=True)
