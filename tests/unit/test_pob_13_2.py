"""Etapa 13.2: plano exportado do Path of Building em get_build_progress.

Com --real, mostra o campo pob desta máquina no terminal, sem gravá-lo.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import support  # noqa: E402  (src/, scripts/ e pastas de testes no sys.path)

import asyncio
import base64
import json
import os
import subprocess
import zlib

from exileintegration.integrations.game_logs import client_log as game_log
from exileintegration.builds import pob as pob_plan
from test_build_10 import PLAN, played
from test_campaign_09 import check
from test_game_log_05 import BASE, NEW, Log, ask
from test_state_08 import BUILD, BuildFile

XML = """<?xml version="1.0" encoding="UTF-8"?>
<PathOfBuilding2>
 <Build level="62" targetVersion="0_1" className="Witch" ascendClassName="Lich"/>
 <Skills activeSkillSet="2">
  <SkillSet id="1" title="Campanha">
   <Skill enabled="true" slot="Weapon 1"><Gem nameSpec="Contagion" skillId="Contagion" gemId="Metadata/Items/Gems/SkillGemContagion" level="5" quality="0" enabled="true"/></Skill>
  </SkillSet>
  <SkillSet id="2" title="Mapas &amp; fim de jogo">
   <Skill enabled="true" label="Principal" slot="Body Armour">
    <Gem nameSpec="Essence Drain" skillId="EssenceDrain" gemId="Metadata/Items/Gems/SkillGemEssenceDrain" level="20" quality="20" enabled="true"/>
    <Gem nameSpec="Chain II" skillId="SupportChainPlayerTwo" gemId="Metadata/Items/Gems/SupportGemChainTwo" level="1" enabled="true"/>
    <Gem nameSpec="Zenith I" skillId="SupportZenithPlayer" gemId="Metadata/Items/Gems/SupportGemZenith" level="1" enabled="false"/>
   </Skill>
   <Skill enabled="false" source="Item:3"><Gem nameSpec="Lightning Bolt" skillId="LightningBolt" gemId="" level="10" enabled="true"/></Skill>
   <Skill enabled="true"/>
  </SkillSet>
 </Skills>
 <Tree activeSpec="1">
  <Spec title="Final" treeVersion="0_1" classId="3" ascendClassId="1" nodes="54447,51184,3492,44017,3251,11184,28431,999999">
   <WeaponSet1 nodes="3492"/>
  </Spec>
  <Spec title="Nível 30" nodes="51184"/>
 </Tree>
</PathOfBuilding2>
"""


def code(xml: str) -> str:
    return base64.urlsafe_b64encode(zlib.compress(xml.encode())).decode()


def plan(xml=XML):
    return pob_plan.convert(code(xml), pob_plan.load_tree(), {"source": "Path of Building 2", "at": "x"})


def run(pob, *lines, build=BUILD):
    with Log(*lines), BuildFile(build) as path:
        path.with_name("build_stages.json").write_text(json.dumps(PLAN), encoding="utf-8")
        if pob is not None:
            path.with_name(pob_plan.FILE).write_bytes(pob if isinstance(pob, bytes) else json.dumps(pob).encode())
        got = json.loads(json.dumps(game_log.build_progress()))
    check(got)
    return got


def test_decode():
    """Código com ou sem padding, com quebras de linha, ou o XML direto."""
    c = code(XML)
    for text in (c, c.rstrip("="), "\n".join(c[i:i + 60] for i in range(0, len(c), 60)), XML, "\ufeff" + XML):
        assert pob_plan.decode(text).strip().endswith("</PathOfBuilding2>")
    for bad in ("", "não é código!", code("x")[:10], base64.b64encode(b"sem zlib").decode()):
        try:
            pob_plan.parse(pob_plan.decode(bad))
        except pob_plan.PobInvalid:
            continue
        raise AssertionError(bad)


def test_unsafe_xml():
    """DOCTYPE, entidades, raiz errada e build vazia são recusados."""
    bomb = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><PathOfBuilding2>&a;</PathOfBuilding2>'
    for bad in (bomb, "<Outra/>", "<PathOfBuilding2><Build/></PathOfBuilding2>", "<PathOfBuilding2>"):
        try:
            pob_plan.parse(bad)
        except pob_plan.PobInvalid:
            continue
        raise AssertionError(bad)


def test_convert():
    got = plan()
    assert got["meta"] == {"class": "Witch", "ascendancy": "Lich", "level": 62, "target_version": "0_1"}
    first, second = got["skill_sets"]
    assert not first["active"] and second["active"] and second["title"] == "Mapas & fim de jogo"
    main, from_item = second["groups"]  # O grupo sem gemas some.
    assert main == {"skills": ["Essence Drain"], "supports": ["Chain II", "Zenith I"], "slot": "Body Armour",
                    "label": "Principal", "enabled": True, "from_item_or_passive": False, "disabled_gems": ["Zenith I"]}
    assert from_item["from_item_or_passive"] and not from_item["enabled"]
    tree = got["trees"][0]
    assert tree["active"] and tree["keystones"] == ["Resolute Technique"] and tree["ascendancy"] == ["Eternal Life"]
    assert set(tree["notables"]) == {"Raw Power", "Void"} and tree["jewel_sockets"] == 1
    assert tree["points"] == 5 and tree["ascendancy_points"] == 1 and tree["unknown_nodes"] == 1
    assert tree["weapon_set_notables"] == {"set1": ["Void"]}
    old = XML.replace('<SkillSet id="1" title="Campanha">', "").replace("</SkillSet>", "").replace(
        '<SkillSet id="2" title="Mapas &amp; fim de jogo">', "")
    assert len(plan(old)["skill_sets"]) == 1 and plan(old)["skill_sets"][0]["active"]


def test_progress():
    got = run(plan(), *played("G2_2", 20))
    pob = got["pob"]
    assert pob["origin"] == "imported" and "Não comprova" in pob["note"]
    value = pob["value"]
    assert value["ascendancy"] == "Lich" and value["skill_set"]["title"] == "Mapas & fim de jogo"
    assert value["tree"]["title"] == "Final" and value["other_skill_sets"] == ["Campanha"]
    assert value["other_trees"] == ["Nível 30"]
    assert {"passive_tree", "equipped_gems"} <= set(got["unavailable"])
    assert got["current_stage"]["value"]["title"] == "Nível 20"  # As etapas continuam iguais.


def test_progress_without_pob():
    assert run(None, *played("G2_2", 20))["pob"]["value"] is None
    assert "inválido" in run(b"{\"name\": \"x\"}", *played("G2_2", 20))["pob"]["note"]
    other = run(plan(), *played("G2_2", 20), build={**BUILD, "character": "Outro"})
    assert other["pob"]["value"] is None and "outro personagem" in other["pob"]["note"]


def test_import_cli():
    with BuildFile(BUILD) as path:
        source = path.with_name("codigo.txt")
        source.write_text(code(XML), encoding="utf-8")
        cmd = [sys.executable, "-m", "exileintegration.builds.import_pob", str(source), "--nome", "Lich de teste"]
        env = {**os.environ, "EXILE_BUILD_FILE": str(path), "PYTHONIOENCODING": "utf-8"}
        first = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", env=env)
        assert first.returncode == 0, first.stderr
        saved = json.loads(path.with_name(pob_plan.FILE).read_text(encoding="utf-8"))
        assert saved["name"] == "Lich de teste" and saved["meta"]["ascendancy"] == "Lich"
        again = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", env=env)
        assert again.returncode != 0 and "--substituir" in again.stderr
        source.write_text("lixo", encoding="utf-8")
        bad = subprocess.run(cmd + ["--substituir"], capture_output=True, text=True, encoding="utf-8", env=env)
        assert bad.returncode != 0 and "não importada" in bad.stderr
        assert json.loads(path.with_name(pob_plan.FILE).read_text(encoding="utf-8")) == saved


async def test_gateway():
    with Log(*played("G2_2", 20)), BuildFile(BUILD) as path:
        path.with_name(pob_plan.FILE).write_text(json.dumps(plan()), encoding="utf-8")
        listed, answers = await ask({"EXILE_BUILD_FILE": str(path)}, [("get_build_progress", {})])
        assert {t.name for t in listed} == BASE | NEW and all(t.annotations.readOnlyHint for t in listed)
        got = json.loads(answers[0].content[0].text)
        assert got["pob"]["value"]["tree"]["keystones"] == ["Resolute Technique"]


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            result = test()
            if asyncio.iscoroutine(result):
                asyncio.run(result)
            print(name, "pass", flush=True)
    if "--real" in sys.argv:
        sys.stdout.reconfigure(encoding="utf-8")
        print(json.dumps(game_log.build_progress()["pob"], ensure_ascii=False, indent=2))
