"""Etapa 11: catálogo de suportes, itens, passivas e ascendências.

Com --real, confere também se os nomes da build desta máquina existem no catálogo, sem gravar nada.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import support  # noqa: E402  (src/, scripts/ e pastas de testes no sys.path)

import asyncio
import json

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from exileintegration.catalog import details as catalog
from exileintegration.builds.plan import load_plan
from test_game_log_05 import BASE, NEW
from test_stdio import HERE, SERVER, variant

TOOLS = {"get_support_details", "get_item_details", "get_passive_details", "get_ascendancy_details"}
LOADERS = (catalog.supports, catalog.items, catalog.passives, catalog.ascendancies)
GATEWAY = support.STDIO


def one(load, name):
    got = catalog.lookup(load, name)
    assert got["status"] == "ok" and len(got["matches"]) == 1, got
    return got["matches"][0]


def test_origin():
    for load, name in zip(LOADERS, ("Unleash", "Ornate Plate", "Void", "Lich")):
        got = catalog.lookup(load, name)
        assert got["origin"] == "imported" and got["current_patch_compatibility"] == "unverified"
        assert got["revision"] == "data-v1.0.0-1" and got["source"]


def test_support():
    gem = one(catalog.supports, "unleash")
    assert gem["cost_multiplier_percent"] == 150 and gem["family"] == ["Seal"] and gem["raw_effects"]
    assert catalog.lookup(catalog.supports, "Magnified Area")["suggestions"] == ["Magnified Area I", "Magnified Area II"]


def test_item():
    base = one(catalog.items, "Ornate Plate")
    assert base["kind"] == "base" and base["requirements"] == {"str": 121}
    assert base["raw_implicits"][0]["stats"] == [{"stat": "life_regeneration_rate_per_minute_%", "min": 90, "max": 150}]
    unique = one(catalog.items, "marohi erqi")
    assert unique["kind"] == "unique" and unique["implicit_mods"] == ["Crushes Enemies on Hit"]
    assert "não traz" in one(catalog.items, "Abyssus")["note"], "único sem modificadores precisa avisar"
    assert catalog.lookup(catalog.items, "Unleash")["status"] == "not_found", "gema não é item"


def test_passive():
    assert one(catalog.passives, "Chaos Inoculation")["kind"] == "keystone"
    assert one(catalog.passives, "Eternal Life")["ascendancy"] == "Lich"
    same = catalog.lookup(catalog.passives, "Devastation")["matches"]
    assert len(same) == 2 and same[0]["stats"] != same[1]["stats"], "nome repetido traz todos os nós"
    assert len(one(catalog.passives, "Infernal Covenant")["options"]) == 3


def test_ascendancy():
    assert len(catalog.ascendancies()) == 27
    lich, abyssal = one(catalog.ascendancies, "Lich"), one(catalog.ascendancies, "Abyssal Lich")
    names = lambda a: {n["name"] for n in a["nodes"]}
    assert lich["class"] == "Witch" and abyssal["variant_of"] == "Lich" and len(lich["nodes"]) == len(abyssal["nodes"])
    assert "Price of Power" in names(lich) - names(abyssal) and "Steward of Kulemak" in names(abyssal) - names(lich)


def test_bad_input():
    for load in LOADERS:
        for bad in ("", "   ", "../", "x" * 81, "a\nb", "a\0", None, 5):
            assert catalog.lookup(load, bad)["status"] == "invalid_input", bad
        got = catalog.lookup(load, "zzqq")
        assert got["status"] == "not_found" and "matches" not in got


def test_size():
    """Nenhuma resposta do catálogo pode ser grande demais para o cliente."""
    for load in LOADERS:
        size, name = max((len(json.dumps(catalog.lookup(load, entries[0]["name"]), ensure_ascii=False).encode()),
                          entries[0]["name"]) for entries in load().values())
        print(" ", load.__name__, "maior resposta:", size, "bytes,", name)
        assert size < 24000, name


def test_missing_data():
    """Base ausente ou corrompida vira unavailable, sem expor caminho."""
    original = catalog.DATA
    for load in (*LOADERS, catalog.revision):
        load.cache_clear()
    catalog.DATA = original / "ausente"
    try:
        for load in LOADERS:
            assert catalog.lookup(load, "Void") == {"status": "unavailable", "error": "FileNotFoundError"}
    finally:
        catalog.DATA = original
    assert one(catalog.passives, "Void"), "volta sozinho quando a base reaparece"


def test_verdict():
    skill = "\n\nActive skill Arc (ArcPlayer, skill_gems.json)\n  Skill types: Spell\n  Supported by: "
    assert catalog.verdict("Valid combination: A" + skill + "A")["applies_to"] == ["Arc"]
    assert catalog.verdict("Valid combination: A" + skill + "none")["value"] is None
    for text in ("", "outra coisa", "Invalid combination"):
        assert catalog.verdict(text)["value"] is None


async def ask(args, calls):
    params = StdioServerParameters(command=sys.executable, args=args, cwd=str(HERE))
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        listed = (await session.list_tools()).tools
        answers = []
        for name, arguments in calls:
            response = await asyncio.wait_for(session.call_tool(name, arguments), 120)
            assert not response.isError, response
            answers.append(json.loads(response.content[0].text))
        return listed, answers


async def test_gateway():
    """As quatro ferramentas por MCP STDIO, com o validador interno de verdade."""
    support = lambda name, skill: ("get_support_details", {"support": name, "skill": skill})
    listed, got = await ask(GATEWAY, [
        ("get_item_details", {"item": "Marohi Erqi"}), ("get_passive_details", {"passive": "Void"}),
        ("get_ascendancy_details", {"ascendancy": "Lich"}), ("get_support_details", {"support": "Unleash"}),
        ("get_integration_status", {}),
        support("Unleash", "Contagion"), support("Wildshards I", "Contagion"), support("Unleash", "Nope"),
        support("Magnified Area II", "Blasphemy + Temporal Chains"), support("Nope", "Contagion"),
        support("Unleash", "a\nb"), support("Controlled Destruction", "Dark Effigy"),
        support("Wildshards I", "Dark Effigy"), support("Wildshards I", "Skeletal Sniper"),
        support("Feeding Frenzy I", "Skeletal Sniper"), support("Unleash", "Skeletal Sniper"), ("get_skill_details", {"skill": "Contagion"})])
    assert {t.name for t in listed} == BASE | NEW and TOOLS <= NEW and all(t.annotations.readOnlyHint for t in listed)
    assert [a["status"] for a in got] == ["ok"] * 4 + ["running"] + ["ok"] * 4 + ["not_found", "invalid_input"] + ["ok"] * 6
    assert "works_with_skill" not in got[3] and got[4]["poe2_mcp_session_active"] is False, "sem skill, não inicia o POE2-MCP"
    yes, no, unknown, pair = (a["works_with_skill"] for a in got[5:9])
    assert yes["value"] is True and yes["origin"] == "inferred"
    assert no["value"] is False and "require_skill_types" in no["reasons"][0]
    assert unknown["value"] is None and unknown["origin"] == "unavailable"
    assert pair["value"] is True and yes["applies_to"] == ["Contagion"] and no["applies_to"] == []
    totem, refused = got[11]["works_with_skill"], got[12]["works_with_skill"]
    assert totem["value"] is True and totem["applies_to"] == ["Vile Effusion"], "o suporte age na habilidade do totem"
    assert refused["value"] is False
    doubt, minion, partial = (a["works_with_skill"] for a in got[13:16])
    assert doubt["value"] is None and "lacaios" in doubt["note"], "sem dados, não afirma que funciona"
    assert partial["value"] is None and "não pôde ser avaliada" in partial["note"], "nem que não funciona"
    assert minion["value"] is True


async def test_backend_down():
    args = variant("m.RUNTIME=ROOT/'absent-runtime'")
    _, (got,) = await ask(args, [("get_support_details", {"support": "Unleash", "skill": "Contagion"})])
    assert got["status"] == "ok" and got["works_with_skill"]["value"] is None
    assert got["works_with_skill"]["origin"] == "unavailable"


def real():
    plan = load_plan()
    assert plan, "sem etapas configuradas"
    wanted = {(catalog.supports, n) for s in plan.stages for k in s.skills for n in k.supports}
    wanted |= {(catalog.passives, n) for s in plan.stages for n in (*s.notables, *s.ascendancy)}
    missing = [n for load, n in wanted if catalog.lookup(load, n)["status"] != "ok"]
    print("nomes da build no catálogo:", len(wanted) - len(missing), "de", len(wanted), missing)


async def real_supports():
    pairs = sorted({(s, k.name) for st in load_plan().stages for k in st.skills for s in k.supports})
    _, got = await ask(GATEWAY, [("get_support_details", {"support": s, "skill": k}) for s, k in pairs])
    values = [a.get("works_with_skill", {}).get("value") for a in got]
    print("pares suporte/habilidade da build:", {str(v): values.count(v) for v in (True, False, None)})
    for (s, k), a in zip(pairs, got):
        if a.get("works_with_skill", {}).get("value") is not True:
            print(" ", s, "+", k, a.get("works_with_skill"))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            result = test()
            if asyncio.iscoroutine(result):
                asyncio.run(result)
            print(name, "pass", flush=True)
    if "--real" in sys.argv:
        real()
        asyncio.run(real_supports())
