"""Etapa 09: progresso da campanha deduzido do log.

Com --real, mostra o progresso desta máquina no terminal, sem gravá-lo.
Com --guia PASTA, confere que campaign_guide.json corresponde aos fontes do Guia do Exilado.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import support  # noqa: E402  (src/, scripts/ e pastas de testes no sys.path)

import asyncio
import json

import build_campaign_guide  # scripts/
from exileintegration.integrations.game_logs import client_log as game_log
from exileintegration.campaign.progress import ENDGAME_TOWN, act_of, load_guide
from test_game_log_05 import BASE, CLOSE, NEW, Log, area, ask, level, line, login, opening

ORIGINS = {"observed", "configured", "inferred", "imported", "unavailable", "unverified"}


def go(clock, code, name=None):
    return area(clock, code, 5, name)


def progress(*lines, character=""):
    with Log(*lines, character=character):
        got = json.loads(json.dumps(game_log.campaign_progress()))
    check(got)
    return got


def check(node):
    if isinstance(node, dict):
        if "value" in node:
            assert node["origin"] in ORIGINS, node
            assert (node["value"] is None) == (node["origin"] == "unavailable"), node
        node = list(node.values())
    if isinstance(node, list):
        for item in node:
            check(item)


def steps(got):
    return [(o["reason"], o["step"]) for o in got["objectives"]["value"] or []]


def position(got):
    return got["route_position"]["value"] and got["route_position"]["value"]["step"]


def test_guide_data():
    """Dados coerentes e sem os campos que o Guia obteve do poe2db."""
    guide = load_guide()
    ids = [s.id for s in guide.steps]
    assert len(set(ids)) == len(ids) and guide.license == "MIT" and guide.acts == [1, 2, 3, 4, 5, 6]
    areas = {s.area for s in guide.steps}
    assert all(act_of(s.area) == s.act for s in guide.steps)
    assert all(s.target in areas or s.target == ENDGAME_TOWN for s in guide.steps if s.target)
    assert all(act_of(r.area) == r.act for r in guide.rewards)
    raw = json.loads(build_campaign_guide.OUT.read_text(encoding="utf-8"))
    assert all(set(s) == {"id", "act", "area", "target", "title", "notes"} for s in raw["steps"])


def test_route():
    start = [opening(), login(), *go("10:01:00", "G1_1"), level("10:02:00", "Alfa", 2),
             *go("10:03:00", "G1_town"), *go("10:04:00", "G1_2", "Clearfell")]
    got = progress(*start)
    assert got["act"]["value"] == 1 and got["act"]["origin"] == "inferred"
    assert position(got) == "a1-05" and steps(got)[0] == ("last_area", "a1-05")
    # Voltar à cidade não avança nem conclui nada.
    assert position(progress(*start, *go("10:05:00", "G1_town"))) == "a1-05"
    # O cemitério aparece em vários passos: vale o primeiro com destino ainda não visitado.
    tombs = [*start, *go("10:06:00", "G1_7"), *go("10:07:00", "G1_9"), *go("10:08:00", "G1_7")]
    got = progress(*tombs)
    assert steps(got)[0] == ("last_area", "a1-14") and position(got) == "a1-13"
    assert [s["area"]["id"] for s in got["route_areas_without_visit"]["value"]] == ["g1_4", "g1_5", "g1_6"]
    got = progress(*tombs, *go("10:09:00", "G1_8"), *go("10:10:00", "G1_7"))
    assert steps(got)[0] == ("last_area", "a1-16")


def test_back_to_earlier_area():
    """Com área posterior já visitada, o passo da área em que se está continua aparecendo."""
    got = progress(login(), *go("10:01:00", "G1_12"), *go("10:02:00", "G1_13_1"), *go("10:03:00", "G1_12"),
                   level("10:04:00", "Alfa", 12), CLOSE)
    assert steps(got)[:2] == [("last_area", "a1-19"), ("route_position", "a1-20")]


def test_rewards():
    got = progress(login(), *go("10:01:00", "G1_11", "Campos de Caça"), level("10:02:00", "Alfa", 10))
    rewards = got["rewards"]["value"]
    assert got["rewards"]["origin"] == "imported" and {r["act"] for r in rewards} == {1}
    assert [r["area"]["id"] for r in rewards if r["area_visited"]] == ["g1_11"]
    assert "collected_rewards" in got["unavailable"]


def test_side_areas():
    got = progress(login(), *go("10:01:00", "G2_2"), *go("10:02:00", "conquerors_village_offense"),
                   *go("10:03:00", "hideoutfelled"), level("10:04:00", "Alfa", 18))
    assert got["act"]["value"] == 2 and position(got) == "a2-06"
    assert [v["area"]["id"] for v in got["visited_areas"]["value"]] == ["g2_2"]


def test_whose_areas():
    mine = [opening(), login(), *go("10:01:00", "G1_2"), level("10:02:00", "Alfa", 5)]
    # Trecho sem nível ou morte: conta, mas como não verificado.
    got = progress(*mine, login("11:00:00"), *go("11:01:00", "G1_4"))
    assert position(got) == "a1-06" and got["route_position"]["origin"] == got["act"]["origin"] == "unverified"
    assert [v["origin"] for v in got["visited_areas"]["value"]] == ["observed", "unverified"]
    got = progress(*mine, login("11:00:00"), *go("11:01:00", "G1_4"), line("11:02:00", ": Alfa morreu."))
    assert got["route_position"]["origin"] == "inferred"
    # Com o nome configurado, o usuário responde por qual personagem é.
    got = progress(*mine, login("11:00:00"), *go("11:01:00", "G1_4"), character="Alfa")
    assert got["route_position"]["origin"] == "inferred" and got["character"]["name"]["origin"] == "configured"
    # Trecho só com eventos de outro personagem é descartado; com os dois, é grupo.
    other = [login("11:00:00"), *go("11:01:00", "G3_3"), level("11:02:00", "Beta", 30)]
    assert position(progress(*mine, *other)) == "a1-05"
    assert position(progress(*mine, *other, level("11:03:00", "Alfa", 6))) == "a3-03"


def test_new_character():
    """O progresso do personagem anterior não passa para o recém-criado, nem o contrário."""
    old = [opening(), login(), *go("10:01:00", "G3_3"), level("10:02:00", "Alfa", 30),
           login("10:30:00"), *go("10:31:00", "G3_5")]
    new = [login("11:00:00"), *go("11:01:00", "G1_1"), level("11:02:00", "Beta", 2)]
    got = progress(*old, *new)
    assert got["character"]["name"]["value"] == "Beta" and position(got) == "a1-01"
    assert position(progress(*old, *new, character="Alfa")) == "a3-06"


def test_beyond_guide():
    for code in ("G7_1", "G_Endgame_Town"):
        got = progress(login(), *go("10:01:00", "G6_6_2"), *go("10:02:00", code), level("10:03:00", "Alfa", 66))
        assert position(got) is None and not steps(got) and "ato 6" in got["route_position"]["note"]
    last = progress(login(), *go("10:01:00", "G6_6_2"), level("10:03:00", "Alfa", 65))
    assert position(last) == "a6-05" and len(steps(last)) == 1


def test_acts_5_and_6():
    got = progress(login(), *go("10:01:00", "G4_11_2"), *go("10:02:00", "G5_1"), level("10:03:00", "Alfa", 52))
    assert got["act"]["value"] == 5 and position(got) == "a5-01"
    assert steps(got) == [("last_area", "a5-01"), ("following", "a5-02"), ("following", "a5-03")]
    assert {r["act"] for r in got["rewards"]["value"]} == {5}


def test_empty():
    for lines in ([opening()], [login(), *go("10:01:00", "hideoutfelled")]):
        got = progress(*lines)
        assert all(got[k]["value"] is None for k in ("act", "route_position", "objectives", "rewards", "visited_areas"))


async def test_gateway():
    """A ferramenta real, por MCP STDIO, com e sem log."""
    call = [("get_campaign_progress", {})]
    with Log(login(), *go("10:01:00", "G1_12", "Freythorn"), level("10:02:00", "Alfa", 12)) as path:
        listed, answers = await ask({}, call)
        assert {t.name for t in listed} == BASE | NEW and all(t.annotations.readOnlyHint for t in listed)
        got = json.loads(answers[0].content[0].text)
        check(got)
        assert not answers[0].isError and position(got) == "a1-19"
        missing = str(path) + ".ausente"
        _, answers = await ask({"EXILE_CLIENT_LOG": missing}, call)
        text = answers[0].content[0].text
        assert json.loads(text)["status"] == "unavailable" and missing not in text


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            result = test()
            if asyncio.iscoroutine(result):
                asyncio.run(result)
            print(name, "pass", flush=True)
    if "--guia" in sys.argv:
        root = Path(sys.argv[sys.argv.index("--guia") + 1])
        saved = json.loads(build_campaign_guide.OUT.read_text(encoding="utf-8"))
        assert build_campaign_guide.build(root) == {k: v for k, v in saved.items() if k != "source"}
        print("campaign_guide.json igual aos fontes")
    if "--real" in sys.argv:
        got = game_log.campaign_progress()
        check(json.loads(json.dumps(got)))
        sys.stdout.reconfigure(encoding="utf-8")
        print(json.dumps(got, ensure_ascii=False, indent=2))
        print(len(json.dumps(got, ensure_ascii=False).encode()), "bytes")
