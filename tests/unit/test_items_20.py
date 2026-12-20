"""Itens do personagem: equipados pelo código do PoB2, colados por Ctrl+C, e get_character_items.

Com --real ARQUIVO, mostra os itens de um XML ou código de verdade, sem gravá-los.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import support  # noqa: E402  (src/, scripts/ e pastas de testes no sys.path)

import asyncio
import json

from exileintegration.builds import pob
from exileintegration.desktop.api import Api
from exileintegration.items import store
from exileintegration.items.pasted import ItemInvalid, parse
from exileintegration.items.pob_items import parse_equipment
from test_game_log_05 import BASE, NEW, Log, ask, opening
from test_pob_13_2 import code
from test_state_08 import BUILD, BuildFile

UID = "Unique ID: " + "ab" * 32
WAND = f"""Rarity: RARE
Dire Spell
Attuned Wand
{UID}
Item Level: 33
Quality: 0
Sockets: S S
Rune: Mana Drain
Rune: None
LevelReq: 12
Implicits: 1
Grants Skill: Level 9 Mana Drain
{{fractured}}+2 to Level of all Chaos Spell Skills
{{tags:mana}}{{crafted}}+19 to maximum Mana
Corrupted
<ModRange id="1" range="0.5"/>"""
FLASK = "Rarity: MAGIC\nDense Medium Mana Flask\nQuality: 10\nImplicits: 0\n43% increased Recovery rate"
RING = ("Rarity: UNIQUE\nAnel &amp; Teste\nRuby Ring\nVariant: Antiga\nVariant: Atual\nSelected Variant: 2\nImplicits: 0\n"
        "{variant:1}velho\n{variant:2}novo")


def build(items=(WAND, FLASK, RING), slots='<Slot name="Weapon 1" itemId="1"/><Slot name="Flask 1" itemId="2"/>'
          '<Slot name="Ring 1" itemId="0"/><Slot name="Ring 2" itemId="99"/>'):
    body = "".join(f'<Item id="{n}">\n{text}\n</Item>' for n, text in enumerate(items, 1))
    return (f'<PathOfBuilding2><Build className="Witch" level="16" ascendClassName="None"/><Items activeItemSet="2">{body}'
            f'<ItemSet id="1"><Slot name="Belt" itemId="2"/></ItemSet><ItemSet id="2">{slots}</ItemSet></Items>'
            '<Tree activeSpec="1"><Spec><Sockets><Socket nodeId="5" itemId="3"/><Socket nodeId="6" itemId="0"/></Sockets>'
            '</Spec></Tree></PathOfBuilding2>')


ITEM_PT = """Classe do Item: Anéis
Raridade: Raro
Laço Sombrio
Anel de Rubi
--------
Requisitos:
Nível: 12
--------
Nível do Item: 20
--------
+20% de Resistência a Fogo (implicit)
--------
+30 de Vida máxima
"""


def test_equipment():
    got = parse_equipment(code(build()))
    assert got["character"] == {"class": "Witch", "level": 16, "ascendancy": None} and got["imported_from_account"]
    wand, flask, jewel = got["items"]
    assert [i["slot"] for i in got["items"]] == ["Weapon 1", "Flask 1", "Jewel"]
    assert (wand["rarity"], wand["name"], wand["base"]) == ("rare", "Dire Spell", "Attuned Wand")
    assert wand["item_level"] == 33 and wand["level_required"] == 12 and "quality" not in wand
    assert wand["sockets"] == 2 and wand["runes"] == ["Mana Drain"] and wand["flags"] == ["corrupted"]
    assert wand["implicits"] == ["Grants Skill: Level 9 Mana Drain"]
    assert wand["modifiers"] == ["+2 to Level of all Chaos Spell Skills (fractured)", "+19 to maximum Mana (crafted)"]
    assert flask["base"] is None and flask["quality"] == 10 and flask["modifiers"] == ["43% increased Recovery rate"]
    assert jewel["name"] == "Anel & Teste" and jewel["modifiers"] == ["novo"]
    assert "abab" not in json.dumps(got), "o identificador do item foi guardado"
    assert not parse_equipment(build(items=(FLASK,) * 3))["imported_from_account"]


def test_equipment_refused():
    bomb = '<!DOCTYPE x [<!ENTITY a "aaaa">]>' + build()
    for bad in ("lixo!", bomb, "<Outra/>", "<PathOfBuilding2/>", "<PathOfBuilding2><Items/></PathOfBuilding2>",
                build(items=("sem raridade",) * 3)):
        try:
            parse_equipment(bad)
        except pob.PobInvalid:
            continue
        raise AssertionError(bad[:60])


def test_pasted():
    got = parse(ITEM_PT.replace("\n", "\r\n") + "\x07")
    assert got["name"] == "Laço Sombrio" and got["base"] == "Anel de Rubi" and "\x07" not in got["text"]
    assert parse("Item Class: Life Flasks\nRarity: Normal\nLesser Life Flask\n--------\nx")["base"] is None
    for bad in ("", None, "oi", "--------", "a\nb\n--------\nc", "x" * 9000, ITEM_PT + "\n" + "a\n" * 200):
        try:
            parse(bad)
        except ItemInvalid:
            continue
        raise AssertionError(repr(bad)[:60])


def test_store_and_window():
    with BuildFile(BUILD) as path:
        api = Api()
        empty = api.items()
        assert empty["equipped"]["origin"] == empty["pasted_items"]["origin"] == "unavailable"
        assert api.import_equipment("lixo!")["status"] == "error" and not path.with_name(store.EQUIPPED).exists()
        assert api.import_equipment(code(build())) == {"status": "ok", "count": 3, "imported_from_account": True,
                                                       "class": "Witch", "level": 16, "ascendancy": None}
        assert not path.with_name(pob.FILE).exists(), "a build planejada não pode mudar"
        assert api.import_equipment("lixo!")["status"] == "error"
        assert api.add_item("oi")["status"] == "error"
        for n in range(store.MAX_PASTED + 2):
            assert api.add_item(ITEM_PT.replace("+30", f"+{n}"))["status"] == "ok"
        api.add_item(ITEM_PT.replace("+30", "+5"))  # Repetido: volta ao topo, sem duplicar.
        got = json.loads(json.dumps(api.items()))
        assert got["equipped"]["origin"] == "imported" and "não é em tempo real" in got["equipped"]["note"]
        assert len(got["equipped"]["value"]["items"]) == 3 and got["unavailable"] == ["inventory", "stash"]
        pasted = got["pasted_items"]["value"]
        assert len(pasted) == store.MAX_PASTED and "+5 de Vida" in pasted[0]["text"]
        assert api.remove_item(pasted[0]["id"])["status"] == "ok" and api.remove_item(pasted[0]["id"])["status"] == "error"
        assert len(api.items()["pasted_items"]["value"]) == store.MAX_PASTED - 1
        assert not list(path.parent.glob("*.tmp"))
        guide = api.import_equipment(build(items=(FLASK,) * 3))
        assert not guide["imported_from_account"] and "guia" in api.items()["equipped"]["note"]
        path.with_name(store.EQUIPPED).write_text("{", encoding="utf-8")
        assert api.items()["equipped"]["value"] is None and api.items()["pasted_items"]["value"]


async def test_gateway():
    with Log(opening()), BuildFile(BUILD) as path:
        store.save_equipment(code(build()))
        store.add_pasted(ITEM_PT)
        before = {p.name: p.read_bytes() for p in path.parent.iterdir()}
        listed, answers = await ask({"EXILE_BUILD_FILE": str(path)}, [("get_character_items", {})])
        assert {t.name for t in listed} == BASE | NEW and all(t.annotations.readOnlyHint for t in listed)
        got = json.loads(answers[0].content[0].text)
        assert got["equipped"]["value"]["items"][0]["name"] == "Dire Spell"
        assert got["pasted_items"]["value"][0]["name"] == "Laço Sombrio"
        assert before == {p.name: p.read_bytes() for p in path.parent.iterdir()}


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            result = test()
            if asyncio.iscoroutine(result):
                asyncio.run(result)
            print(name, "pass", flush=True)
    if "--real" in sys.argv:
        sys.stdout.reconfigure(encoding="utf-8")
        source = Path(sys.argv[sys.argv.index("--real") + 1]).read_text(encoding="utf-8")
        print(json.dumps(parse_equipment(source), ensure_ascii=False, indent=1))
