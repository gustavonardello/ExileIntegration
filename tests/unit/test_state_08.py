"""Etapa 08: estado consolidado do personagem e build configurada.

Com --real, mostra o contexto desta máquina no terminal, sem gravá-lo.
Com --antes ARQUIVO, confere os campos da versão do game_log.py anterior à Etapa 08.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import support  # noqa: E402  (src/, scripts/ e pastas de testes no sys.path)

import asyncio
import importlib.util
import json
import os
import tempfile
from datetime import datetime, timedelta, timezone

from exileintegration.builds import config as build_config
from exileintegration.integrations.game_logs import client_log as game_log
from exileintegration.character.state import consolidate
from exileintegration.events.model import Area, EventType, GameEvent
from test_game_log_05 import BASE, CLOSE, NEW, Log, area, ask, level, line, login, opening

ORIGINS = {"observed", "configured", "inferred", "unavailable", "unverified"}
BUILD = {"name": "Chaos DoT", "character": "Alfa", "target_ascendancy": "Lich", "main_skills": ["Essence Drain"]}
PLAY = [opening(), login(), *area("10:01:00", "G1_2", 2, "Clearfell"), level("10:02:00", "Alfa", 5),
        line("10:03:00", ": Alfa morreu."), *area("10:04:00", "G1_4", 4, "Bosque")]


class BuildFile:
    """Aponta a configuração para um arquivo temporário; sem conteúdo, para a ausência do padrão."""

    def __init__(self, content=None):
        self.content = content if content is None or isinstance(content, bytes) else json.dumps(content).encode()

    def __enter__(self):
        self.dir, self.keep = tempfile.TemporaryDirectory(), build_config.DEFAULT
        path = Path(self.dir.name) / "build.json"
        if self.content is None:
            build_config.DEFAULT = path
        else:
            path.write_bytes(self.content)
            os.environ["EXILE_BUILD_FILE"] = str(path)
        return path

    def __exit__(self, *exc):
        build_config.DEFAULT = self.keep
        os.environ.pop("EXILE_BUILD_FILE", None)
        self.dir.cleanup()


def context(*lines, character="", build=None):
    with Log(*lines, character=character), BuildFile(build):
        got = json.loads(json.dumps(game_log.character_context()))
    check_origins(got)
    return got


def check_origins(node):
    """Todo campo tem origem conhecida; valor nulo é sempre indisponível, e o resto informa a fonte."""
    if isinstance(node, dict):
        if "value" in node:
            assert node["origin"] in ORIGINS, node
            assert (node["value"] is None) == (node["origin"] == "unavailable"), node
            assert node["value"] is None or node["source"] in ("client_log", "user_configuration"), node
        node = list(node.values())
    if isinstance(node, list):
        for item in node:
            check_origins(item)


def test_pure_state():
    """O estado depende só dos eventos canônicos, de qualquer fonte."""
    now = datetime(2026, 12, 17, tzinfo=timezone.utc)
    here = Area("g1_2", 2)
    events = [GameEvent(EventType.AREA, now, "outra", area=here),
              GameEvent(EventType.DEATH, now + timedelta(minutes=1), "outra", area=here, character="ALFA"),
              GameEvent(EventType.DEATH, now + timedelta(minutes=2), "outra", character="Beta")]
    state = consolidate(events, "Alfa")
    assert state.playing and state.confirmed and len(state.deaths) == 1 and state.others == 1
    assert state.started is None and consolidate([], None).status is None


def test_playing():
    got = context(*PLAY, build=BUILD)
    assert got["status"] == "ok" and got["session"]["value"] == "in_game"
    assert got["session"]["started_at"]["value"] and got["session"]["ended_at"]["value"] is None
    assert got["session"]["deaths"]["value"] == got["deaths_in_window"]["value"] == 1
    assert got["character"]["name"]["origin"] == "inferred" and got["character"]["level"]["origin"] == "observed"
    assert got["current_area"]["value"]["id"] == "g1_4"
    assert [e["area"]["id"] for e in got["area_history"]["value"]] == ["g1_4", "g1_2"]
    assert got["recent_deaths"]["value"][0]["inferred_area"]["id"] == "g1_2"
    assert got["build"]["origin"] == "configured" and got["build"]["value"]["main_skills"] == ["Essence Drain"]
    assert "ascendancy" in got["unavailable"]


def test_unverified():
    """Novo login põe em dúvida o que depende de quem está jogando, até um nível ou morte."""
    again = [*PLAY, login("10:30:00"), *area("10:31:00", "G1_5", 5, "Vale")]

    def origins(got):
        who = got["character"]
        return {who["name"]["origin"], who["class_label"]["origin"], who["level"]["origin"],
                got["deaths_in_window"]["origin"], got["recent_deaths"]["origin"], got["session"]["deaths"]["origin"]}
    got = context(*again)
    assert origins(got) == {"unverified"} and got["character"]["level"]["value"] == 5
    assert got["current_area"]["origin"] == "observed", "a área é de quem estiver jogando"
    assert origins(context(*again, line("10:32:00", ": Alfa morreu."))) == {"inferred", "observed"}
    got = context(*again, character="Alfa")
    assert origins(got) == {"configured", "observed"} and got["character"]["name"]["source"] == "user_configuration"


def test_sessions():
    """Mortes e horários são da sessão atual; com o jogo fechado, da última."""
    got = context(*PLAY, CLOSE)
    assert got["session"]["value"] == "closed" and got["session"]["deaths"]["value"] == 1
    assert got["session"]["ended_at"]["value"] == got["session"]["observed_at"]
    for end in ([CLOSE], []):  # Sem fechamento: queda do jogo.
        got = context(*PLAY, *end, opening("13:00:00"))
        assert got["session"]["value"] == "starting" and got["session"]["deaths"]["value"] == 0
        assert "T13:00:00" in got["session"]["started_at"]["value"] and got["deaths_in_window"]["value"] == 1
    got = context(*PLAY, CLOSE, login("13:00:00"))
    assert got["session"]["started_at"]["value"] is None and got["session"]["deaths"]["value"] is None


def test_limits_and_party():
    places = [text for n in range(25) for text in area(f"10:{n + 10}:00", f"G1_{n}", 3, f"Lugar {n}")]
    deaths = [line(f"11:{n:02}:00", ": Alfa morreu.") for n in range(8)]
    got = context(*PLAY, *places, *deaths, level("11:30:00", "Estranho", 40), line("11:31:00", ": Estranho morreu."))
    assert len(got["area_history"]["value"]) == 10 and got["area_history"]["total_in_window"] == 27
    assert got["area_history"]["value"][0]["area"]["id"] == "g1_24"
    assert len(got["recent_deaths"]["value"]) == 5 and got["deaths_in_window"]["value"] == 9
    assert "Estranho" not in json.dumps(got) and got["character"]["other_characters_in_log"] == 1


def test_build():
    assert context(*PLAY)["build"]["note"] == "Nenhuma build configurada."
    assert context(*PLAY, build=b"\xef\xbb\xbf" + json.dumps(BUILD).encode())["build"]["value"]["name"] == "Chaos DoT"
    assert context(*PLAY, build={"name": "Livre"})["build"]["value"]["main_skills"] == []
    assert context(*PLAY, build={**BUILD, "character": "alfa"})["build"]["origin"] == "configured"
    other = context(*PLAY, build={**BUILD, "character": "Gama"})
    assert other["build"]["value"] is None and "Gama" not in json.dumps(other)
    for bad in (b"{", b"[]", b"\xff", b"[" * 9000, b" " * 20000, {}, {"name": ""}, {"name": 3}, {"name": "a\nb"},
                {"name": "x" * 201}, {"name": "x", "skils": []}, {"name": "x", "main_skills": "Contagion"},
                {"name": "x", "main_skills": ["y"] * 21}, {"name": "x", "main_skills": [None]}):
        got = context(*PLAY, build=bad)
        assert got["build"]["value"] is None and "inválida" in got["build"]["note"], bad
        assert got["character"]["level"]["value"] == 5, "build inválida derrubou o resto"
    with BuildFile(BUILD) as path:
        os.environ["EXILE_BUILD_FILE"] = str(path) + ".ausente"
        got = game_log.build_context("Alfa")
    assert got["value"] is None and "não encontrado" in got["note"] and str(path) not in json.dumps(got)


def test_without_log():
    """Sem log ainda há o que foi configurado."""
    with Log(*PLAY, character="Alfa") as path, BuildFile(BUILD):
        os.environ["EXILE_CLIENT_LOG"] = str(path) + ".ausente"
        got = game_log.character_context()
        check_origins(json.loads(json.dumps(got)))
        assert got["status"] == "partial" and str(path) not in json.dumps(got)
        assert got["character"]["name"]["origin"] == got["build"]["origin"] == "configured"
        assert got["character"]["level"]["value"] is None and got["deaths_in_window"]["value"] is None
        os.environ["EXILE_CHARACTER"] = ""
        assert game_log.character_context()["build"]["value"] is None, "build de personagem não identificado"


async def test_gateway():
    """A ferramenta MCP devolve o contexto consolidado, e o catálogo continua com cinco ferramentas."""
    with Log(*PLAY), BuildFile(BUILD) as path:
        listed, answers = await ask({}, [("get_character_context", {})])
        assert {t.name for t in listed} == BASE | NEW
        got = json.loads(answers[0].content[0].text)
        check_origins(got)
        assert got["build"]["value"]["name"] == "Chaos DoT" and len(got["area_history"]["value"]) == 2
        path.write_text("{", encoding="utf-8")
        _, answers = await ask({}, [("get_character_context", {})])
        got = json.loads(answers[0].content[0].text)
        assert got["build"]["value"] is None and got["character"]["level"]["value"] == 5


def check_before(path):
    """Campos da versão anterior preservados; a origem muda apenas para unverified."""
    spec = importlib.util.spec_from_file_location("game_log_antes", path)
    old_log = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old_log)

    def compare(old, new):
        for key, value in old.items():
            if isinstance(value, dict):
                compare(value, new[key])
            elif key not in ("read_at", "note", "origin", "unavailable"):
                assert new[key] == value, key
        if "origin" in old:
            assert new["origin"] in (old["origin"], "unverified")
    compare(old_log.character_context(), game_log.character_context())
    for lines in (PLAY, [*PLAY, login("10:30:00")], [*PLAY, CLOSE], []):
        with Log(*lines):
            compare(old_log.character_context(), game_log.character_context())
    print("antes: campos anteriores preservados")


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            result = test()
            if asyncio.iscoroutine(result):
                asyncio.run(result)
            print(name, "pass", flush=True)
    if "--real" in sys.argv:
        got = game_log.character_context()
        check_origins(json.loads(json.dumps(got)))
        sys.stdout.reconfigure(encoding="utf-8")
        print(json.dumps(got, ensure_ascii=False, indent=2))
        print(len(json.dumps(got, ensure_ascii=False).encode()), "bytes")
    if "--antes" in sys.argv:
        check_before(sys.argv[sys.argv.index("--antes") + 1])
