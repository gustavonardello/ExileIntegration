"""Etapa 10: etapas da build comparadas com o nível e o ato do log.

Com --real, mostra o resultado desta máquina no terminal, sem gravá-lo.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import support  # noqa: E402  (src/, scripts/ e pastas de testes no sys.path)

import asyncio
import json

from exileintegration.builds import config as build_config
from exileintegration.integrations.game_logs import client_log as game_log
from exileintegration.builds import import_build as import_build
from exileintegration.builds.plan import FILE
from test_campaign_09 import check, go
from test_game_log_05 import BASE, NEW, Log, ask, level, login
from test_state_08 import BUILD, BuildFile

PLAN = {"name": "Plano", "stages": [
    {"title": "Ato 1", "act": 1, "skills": [{"name": "Unearth"}, {"name": "Contagion", "supports": ["Unleash"]}],
     "notables": ["A", "B"]},
    {"title": "Nível 20", "level": 20, "skills": [{"name": "Contagion", "supports": ["Decay"]}, {"name": "Despair"}],
     "notables": ["B", "C"], "ascendancy": ["Eternal Life"]},
    {"title": "Ato 3 no 30", "act": 3, "level": 30}, {"title": "Mapas", "endgame": True}, {"title": "Troca opcional"}]}
IMPORTED = {"source": "pob", "at": "2026-12-16T00:00:00+00:00"}


def run(*lines, plan=PLAN, build=BUILD, character=""):
    with Log(*lines, character=character), BuildFile(build) as path:
        if plan is not None:
            path.with_name(FILE).write_bytes(plan if isinstance(plan, bytes) else json.dumps(plan).encode())
        got = json.loads(json.dumps(game_log.build_progress()))
    check(got)
    return got


def played(code, number):
    return [login(), *go("10:01:00", code), level("10:02:00", "Alfa", number)]


def titles(got):
    return [got[k]["value"] and got[k]["value"]["title"] for k in ("current_stage", "next_stage")]


def test_choice():
    for code, number, expected in (("G1_2", 5, ["Ato 1", "Nível 20"]), ("G2_2", 19, ["Ato 1", "Nível 20"]),
                                   ("G2_2", 20, ["Nível 20", "Ato 3 no 30"]), ("G3_3", 29, ["Nível 20", "Ato 3 no 30"]),
                                   ("G2_2", 40, ["Nível 20", "Ato 3 no 30"]), ("G3_3", 30, ["Ato 3 no 30", "Mapas"]),
                                   ("G_Endgame_Town", 60, ["Mapas", "Troca opcional"]),
                                   ("MapCrypt", 70, ["Mapas", "Troca opcional"])):
        got = run(*played(code, number))
        assert titles(got) == expected, (code, number)
        assert got["current_stage"]["origin"] == "inferred"
    assert got["next_stage"]["value"]["starts_at"] is None and "escolha do jogador" in got["next_stage"]["note"]
    # Voltar a um ato anterior não volta a etapa.
    assert titles(run(*played("G3_3", 30), *go("10:05:00", "G1_town")))[0] == "Ato 3 no 30"
    last = {**PLAN, "stages": PLAN["stages"][:1]}
    assert titles(run(*played("G1_2", 5), plan=last)) == ["Ato 1", None]
    later = {**PLAN, "stages": PLAN["stages"][1:]}
    got = run(*played("G1_2", 5), plan=later)
    assert titles(got) == [None, "Nível 20"] and got["next_stage"]["value"]["recommended"]["skills"]


def test_changes():
    value = run(*played("G1_2", 5))["next_stage"]["value"]["recommended_changes"]
    assert value == {"add_skills": [{"name": "Despair", "supports": []}], "remove_skills": ["Unearth"],
                     "change_supports": [{"skill": "Contagion", "add": ["Decay"], "remove": ["Unleash"]}],
                     "add_notables": ["C"], "remove_notables": ["A"], "add_ascendancy": ["Eternal Life"],
                     "origin": "configured"}


def test_origin():
    got = run(*played("G1_2", 5), plan={**PLAN, "imported": IMPORTED})
    assert got["plan"]["origin"] == got["stages"]["origin"] == "imported"
    assert got["current_stage"]["value"]["recommended"]["origin"] == "imported"
    again = [*played("G1_2", 25), login("11:00:00"), *go("11:01:00", "G1_4")]
    assert run(*again)["current_stage"]["origin"] == "unverified", "o nível pode ser de outro personagem"
    assert run(*again, character="Alfa")["current_stage"]["origin"] == "inferred"
    doubtful = run(*played("G1_2", 5), login("11:00:00"), *go("11:01:00", "G4_2"),
                   plan={"name": "x", "stages": [{"title": "Ato 4", "act": 4}]})
    assert doubtful["current_stage"]["origin"] == doubtful["character"]["furthest_act"]["origin"] == "unverified"


def test_missing_and_invalid():
    assert "Nenhuma etapa" in run(*played("G1_2", 5), plan=None)["plan"]["note"]
    assert "Nenhuma build" in run(*played("G1_2", 5), plan=None, build=None)["plan"]["note"]
    assert "outro personagem" in run(*played("G1_2", 5), build={**BUILD, "character": "Gama"})["plan"]["note"]
    stage = {"title": "x"}
    for bad in (b"{", b" " * 70000, {"name": "x"}, {"name": "x", "stages": []}, {"name": "x", "stages": [3]},
                {"name": "x", "stages": [{}]}, {"name": "x", "stages": [stage] * 21}, {**PLAN, "extra": 1},
                {**PLAN, "imported": "pob"}, {**PLAN, "imported": {}}, *(
                    {"name": "x", "stages": [{**stage, **change}]} for change in (
                        {"level": 0}, {"level": True}, {"level": "5"}, {"level": 101}, {"act": 11}, {"endgame": 1},
                        {"skils": []}, {"skills": ["Contagion"]}, {"skills": [{}]}, {"notables": "A"},
                        {"skills": [{"name": "x", "supports": [None]}]}, {"notables": ["a\nb"]}))):
        got = run(*played("G1_2", 5), plan=bad)
        assert got["plan"]["value"] is None and "inválidas" in got["plan"]["note"], bad
        assert got["character"]["level"]["value"] == 5


def test_import():
    """Formato do Guia: etapas puladas e grupos desligados saem; o nível do usuário prevalece."""
    gem = lambda name, support=False: {"name": name, "support": support}
    stage = lambda title, **more: {"title": title, "level": None, "act": None, "userLevel": None, "skipped": False,
                                   "groups": [], "tree": None, "items": [], "notes": "texto do autor", **more}
    groups = [{"enabled": True, "gems": [gem("Blasphemy"), gem("Temporal Chains"), gem("Magnified Area I", True)]},
              {"enabled": False, "gems": [gem("Volcano")]}]
    source = {"format": 1, "name": "B", "importedAt": 1797428274306, "source": {"kind": "pob", "url": ""}, "stages": [
        stage("ACT 1", act=1, groups=groups, tree={"nodes": [1, 2, 3, 99]}), stage("Level 15", level=15, userLevel=18),
        stage("Fora", skipped=True), stage("Early Endgame"), stage("Endgame 2")]}
    node = lambda n, name, notable=True, asc="": {"node_id": n, "name": name, "is_notable": notable,
                                                  "is_keystone": False, "ascendancy_id": asc}
    tree = {"nodes": {"a": node(1, "Void"), "b": node(2, "Attribute", False), "c": node(3, "Eternal Life", asc="W3")}}
    got = import_build.convert(source, import_build.passive_names(tree))
    import_build.parse_plan(got)
    assert got["stages"] == [
        {"title": "ACT 1", "act": 1, "skills": [{"name": "Blasphemy + Temporal Chains", "supports": ["Magnified Area I"]}],
         "notables": ["Void"], "ascendancy": ["Eternal Life"]},
        {"title": "Level 15", "level": 18, "skills": [], "notables": [], "ascendancy": []},
        {"title": "Early Endgame", "endgame": True, "skills": [], "notables": [], "ascendancy": []},
        {"title": "Endgame 2", "skills": [], "notables": [], "ascendancy": []}]
    assert "texto do autor" not in json.dumps(got) and got["imported"]["source"].startswith("pob")


async def test_gateway():
    """A ferramenta real, por MCP STDIO, com e sem log."""
    call = [("get_build_progress", {})]
    with Log(*played("G1_2", 5)) as log, BuildFile(BUILD) as path:
        path.with_name(FILE).write_text(json.dumps(PLAN), encoding="utf-8")
        listed, answers = await ask({}, call)
        assert {t.name for t in listed} == BASE | NEW and all(t.annotations.readOnlyHint for t in listed)
        got = json.loads(answers[0].content[0].text)
        check(got)
        assert not answers[0].isError and titles(got) == ["Ato 1", "Nível 20"]
        missing = str(log) + ".ausente"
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
    if "--real" in sys.argv:
        assert build_config.build_path().with_name(FILE).exists(), "sem etapas configuradas"
        got = game_log.build_progress()
        check(json.loads(json.dumps(got)))
        sys.stdout.reconfigure(encoding="utf-8")
        print(json.dumps(got, ensure_ascii=False, indent=1))
        print(len(json.dumps(got, ensure_ascii=False).encode()), "bytes")
