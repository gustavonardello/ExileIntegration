"""Etapa 05: leitura do Client.txt com logs sintéticos, e as ferramentas via MCP STDIO.

Com --real, também confere o Client.txt desta máquina, sem gravar seu conteúdo.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import support  # noqa: E402  (src/, scripts/ e pastas de testes no sys.path)

import asyncio
import json
import os
import tempfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from exileintegration.integrations.game_logs import client_log as game_log

HERE = support.ROOT
BASE = {"get_game_data_version", "get_integration_status", "get_skill_details"}
NEW = {"get_build_progress", "get_campaign_progress", "get_character_context", "get_character_items",
       "get_recent_game_events",
       "get_support_details", "get_item_details", "get_passive_details", "get_ascendancy_details"}


def line(clock, body, day="2026/12/16"):
    return f"{day} {clock} 100 abc [INFO Client 1] {body}"


def opening(clock="10:00:00"):
    return f"2026/12/16 {clock} ***** LOG FILE OPENING *****"


def login(clock="10:00:10"):
    return line(clock, "Connected to sao.login.pathofexile2.com in 31ms.")


def area(clock, code, level=7, name=None):
    lines = [line(clock, f'Generating level {level} area "{code}" with seed 987654')]
    return lines + ([line(clock, "[SCENE] Set Source [(null)]"), line(clock, f"[SCENE] Set Source [{name}]")] if name else [])


def level(clock, who, number, tail="chegou ao nível"):
    return line(clock, f": {who} (Bruxa) {tail} {number}")


CLOSE = line("12:00:00", "Closing game gracefully")


class Log:
    """Aponta o adapter para um log temporário."""

    def __init__(self, *lines, character="", raw=None):
        self.data = raw if raw is not None else ("\r\n".join(lines) + "\r\n").encode()
        self.character = character

    def __enter__(self):
        self.dir = tempfile.TemporaryDirectory()
        path = Path(self.dir.name) / "Client.txt"
        path.write_bytes(self.data)
        os.environ.update(EXILE_CLIENT_LOG=str(path), EXILE_CHARACTER=self.character)
        return path

    def __exit__(self, *exc):
        self.dir.cleanup()
        for key in ("EXILE_CLIENT_LOG", "EXILE_CHARACTER"):
            os.environ.pop(key, None)


def test_playing():
    lines = [opening(), login(), *area("10:01:00", "G1_town", 15, "Acampamento Clearfell"),
             line("10:02:00", "[SCENE] Set Source [Ato 1]"),
             *area("10:03:00", "C_G1_7", 7, "O Cemitério dos Eternos"), level("10:04:00", "Alfa", 9),
             line("10:05:00", ": Alfa morreu.")]
    with Log(*lines) as path:
        before = (path.read_bytes(), path.stat().st_mtime_ns)
        got = game_log.character_context()
        assert (path.read_bytes(), path.stat().st_mtime_ns) == before, "o log foi alterado"
        assert got["session"]["value"] == "in_game" and got["session"]["origin"] == "inferred"
        assert got["character"]["name"] | {"note": 0} == {"value": "Alfa", "origin": "inferred", "note": 0,
                                                              "source": "client_log"}
        assert got["character"]["level"]["value"] == 9 and got["character"]["level"]["origin"] == "observed"
        assert got["character"]["seen_since_last_login"]
        assert got["current_area"]["value"] == {"id": "g1_7", "name": "O Cemitério dos Eternos", "level": 7}
        assert got["deaths_in_window"]["value"] == 1
        events = game_log.recent_events()
        assert [e["type"] for e in events["events"]] == ["death", "level", "area", "area", "login", "game_opened"]
        assert events["events"][0]["inferred_area"]["id"] == "g1_7"
        assert events["events"][3]["area"]["name"] == "Acampamento Clearfell"
        assert game_log.recent_events("area", 1)["total_in_window"] == 2
        assert "987654" not in json.dumps([got, events]) and str(path) not in json.dumps([got, events])


def test_closed_and_relogin():
    """Fechado ou na tela de login não há área atual, e um novo login retira a confirmação."""
    start = [opening(), login(), *area("10:01:00", "G1_2", 2, "Clearfell"), level("10:02:00", "Alfa", 5)]
    with Log(*start, CLOSE):
        got = game_log.character_context()
        assert got["session"]["value"] == "closed" and got["session"]["origin"] == "observed"
        assert got["current_area"]["value"] is None and got["current_area"]["origin"] == "unavailable"
        assert got["last_area"]["value"]["name"] == "Clearfell"
    with Log(*start, login("10:30:00")):
        got = game_log.character_context()
        assert got["session"]["value"] == "login_screen" and got["current_area"]["value"] is None
        assert not got["character"]["seen_since_last_login"]


def test_party():
    """Nível e morte de outro jogador não são atribuídos ao personagem, nem seu nome é exposto."""
    lines = [opening(), login(), level("10:01:00", "Alfa", 9), level("10:02:00", "Estranho", 40),
             line("10:03:00", ": Estranho morreu."), line("10:04:00", ": Alfa has been slain.")]
    with Log(*lines):
        got, events = game_log.character_context(), game_log.recent_events()
        assert got["character"]["level"]["value"] == 9 and got["deaths_in_window"]["value"] == 1
        assert got["character"]["other_characters_in_log"] == 1 and events["omitted_other_characters"] == 2
        assert "Estranho" not in json.dumps([got, events])
    with Log(*lines, character="estranho"):
        got = game_log.character_context()
        assert got["character"]["name"]["origin"] == "configured" and got["character"]["level"]["value"] == 40
    with Log(*lines, character="Ausente"):
        got = game_log.character_context()
        assert got["character"]["name"]["value"] == "Ausente"
        assert got["character"]["level"]["origin"] == "unavailable" and got["deaths_in_window"]["value"] == 0


def test_switch():
    """Troca real: personagem novo, ou duas subidas seguidas depois do login."""
    first = level("10:00:00", "Alfa", 20)
    for extra, expected in (([level("10:01:00", "Beta", 2)], "Beta"), ([level("10:01:00", "Beta", 30)] * 2, "Alfa"),
                            ([login(), level("10:01:00", "Beta", 30)], "Alfa"),
                            ([login(), level("10:01:00", "Beta", 30), level("10:02:00", "Beta", 31)], "Beta")):
        with Log(first, *extra):
            assert game_log.character_context()["character"]["name"]["value"] == expected, extra


def test_hostile_chat():
    """Mensagem de chat que imita eventos não vira evento."""
    fakes = ('] Generating level 99 area "falsa"', "] : Alfa (Bruxa) chegou ao nível 99", "] : Alfa morreu.",
             "] Closing game gracefully", "] [SCENE] Set Source [Falsa]", "] connected to x.login.y")
    with Log(level("10:00:00", "Alfa", 9), *[line("10:01:00", f"#Fulano: {t}") for t in fakes],
             line("10:01:00", "Fulano: Alfa morreu."), level("10:02:00", "Alfa", 101)):
        events = game_log.recent_events()["events"]
        assert len(events) == 1 and events[0]["level"] == 9, events


def test_languages():
    for tail in ("is now level", "chegou ao nível", "es ahora nivel", "ist jetzt Stufe", "現在等級"):
        with Log(level("10:00:00", "Alfa", 33, tail)):
            assert game_log.character_context()["character"]["level"]["value"] == 33, tail


def test_files():
    with Log(raw=b""):
        got = game_log.character_context()
        assert got["session"]["origin"] == got["character"]["name"]["origin"] == "unavailable"
        assert got["deaths_in_window"]["value"] is None and game_log.recent_events()["events"] == []
    partial = (level("10:00:00", "Alfa", 9) + "\r\n" + level("10:01:00", "Alfa", 10)).encode()
    with Log(raw=partial):
        assert game_log.character_context()["character"]["level"]["value"] == 9, "linha incompleta foi lida"
    keep, game_log.WINDOW_BYTES = game_log.WINDOW_BYTES, 300
    try:
        with Log(*[level("10:00:00", "Alfa", n) for n in range(1, 21)]):
            got = game_log.character_context()
            assert got["log_window"]["truncated"] and got["character"]["level"]["value"] == 20
    finally:
        game_log.WINDOW_BYTES = keep


async def ask(env, calls):
    params = StdioServerParameters(command=sys.executable, args=support.STDIO,
                                   cwd=str(HERE), env={**os.environ, **env})
    with open(os.devnull, "w") as quiet:
        async with stdio_client(params, errlog=quiet) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                listed = (await session.list_tools()).tools
                return listed, [await session.call_tool(*call) for call in calls]


async def test_gateway():
    with Log(level("10:00:00", "Alfa", 9)) as path:
        calls = [("get_character_context", {}), ("get_recent_game_events", {"event_type": "level", "limit": 5}),
                 ("get_recent_game_events", {"limit": 101}), ("get_recent_game_events", {"event_type": "chat"})]
        listed, answers = await ask({}, calls)
        assert {t.name for t in listed} == BASE | NEW and all(t.annotations.readOnlyHint for t in listed)
        assert json.loads(answers[0].content[0].text)["character"]["level"]["value"] == 9
        assert json.loads(answers[1].content[0].text)["total_in_window"] == 1
        assert answers[2].isError and answers[3].isError
        missing = str(path) + ".ausente"
        _, answers = await ask({"EXILE_CLIENT_LOG": missing}, calls[:2])
        for answer, status in zip(answers, ("partial", "unavailable")):
            assert json.loads(answer.content[0].text)["status"] == status and missing not in answer.content[0].text


def check_real():
    events = game_log.Snapshot().events
    names = {}
    for event in events:
        if event["type"] == "area":
            names.setdefault(event["area_id"], set()).add(event["area_name"])
    assert all(len(found) == 1 for found in names.values()), names
    print("real:", {kind: sum(e["type"] == kind for e in events) for kind in ("area", "level", "death")},
          "| áreas distintas:", len(names), "| sem nome:", sum(None in found for found in names.values()))


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            result = test()
            if asyncio.iscoroutine(result):
                asyncio.run(result)
            print(name, "pass", flush=True)
    if "--real" in sys.argv:
        check_real()
