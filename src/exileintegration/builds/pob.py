"""Plano de build exportado do Path of Building 2: gemas e árvore de passivas planejadas.

É o plano do autor, não o estado do personagem. A leitura do XML segue o parser do Guia do
Exilado (MIT, main/src/pob/pob-build-data.cjs), portado para Python.
"""
import base64
import binascii
import json
import re
import xml.etree.ElementTree as ET
import zlib

from exileintegration.builds.config import BuildInvalid, build_path, read_json
from exileintegration.configuration import paths

FILE = "build_pob.json"
TREE = paths.PASSIVE_TREE
MAX_CODE = 2 * 1024 * 1024
MAX_XML = 20 * 1024 * 1024
MAX_PLAN = 512 * 1024
RE_CODE = re.compile(r"^[A-Za-z0-9+/=_-]+$")
# Entidades e DOCTYPE não aparecem em exportações do PoB e abririam espaço para expansão de entidades.
RE_UNSAFE = re.compile(r"<!(?:DOCTYPE|ENTITY)", re.I)


class PobInvalid(Exception):
    """Código ou XML que não é uma build do Path of Building; a mensagem é segura para mostrar."""


def decode(text: str) -> str:
    """XML da build a partir do código de exportação (base64 com zlib) ou do próprio XML."""
    text = text.strip().lstrip("\ufeff")
    if text.startswith("<"):
        return text
    compact = re.sub(r"\s+", "", text)
    if not compact or len(compact) > MAX_CODE or not RE_CODE.match(compact):
        raise PobInvalid("não parece um código de exportação do Path of Building")
    compact = compact.replace("-", "+").replace("_", "/")
    try:
        raw = base64.b64decode(compact + "=" * (-len(compact) % 4))
        inflater = zlib.decompressobj()
        xml = inflater.decompress(raw, MAX_XML)
    except (binascii.Error, zlib.error, ValueError) as exc:
        raise PobInvalid("código de exportação corrompido ou incompleto") from exc
    if inflater.unconsumed_tail:
        raise PobInvalid("build grande demais")
    return xml.decode("utf-8", errors="replace")


def _number(value, default=None):
    try:
        return int(value) if value not in (None, "", "nil") else default
    except ValueError:
        try:
            return int(float(value))
        except ValueError:
            return default


def _nodes(text: str | None) -> list[int]:
    out = []
    for part in (text or "").split(","):
        n = _number(part.strip())
        if n and n > 0:
            out.append(n)
    return out


def parse(xml: str) -> dict:
    """Metadados, conjuntos de gemas e árvores, ainda com as passivas em números."""
    if len(xml) > MAX_XML or RE_UNSAFE.search(xml):
        raise PobInvalid("XML não aceito")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise PobInvalid("XML malformado") from exc
    if root.tag not in ("PathOfBuilding", "PathOfBuilding2"):
        raise PobInvalid(f"elemento raiz {root.tag!r} não é do Path of Building")

    build = root.find("Build")
    attrs = build.attrib if build is not None else {}
    ascendancy = attrs.get("ascendClassName", "")
    meta = {"class": attrs.get("className") or None,
            "ascendancy": None if ascendancy.lower() in ("", "none") else ascendancy,
            "level": _number(attrs.get("level")), "target_version": attrs.get("targetVersion") or None}

    skills = root.find("Skills")
    sets = []
    if skills is not None:
        active = _number(skills.get("activeSkillSet"), 1)
        # Builds antigas, sem conjuntos, guardam <Skill> direto em <Skills>: viram o conjunto 1.
        raw = skills.findall("SkillSet") or [skills]
        for i, block in enumerate(raw, 1):
            legacy = block is skills
            groups = []
            for skill in block.findall("Skill"):
                gems = []
                for gem in skill.findall("Gem"):
                    gem_id, skill_id = gem.get("gemId", ""), gem.get("skillId", "")
                    gems.append({"name": gem.get("nameSpec", ""),
                                 "support": "supportgem" in gem_id.lower() or skill_id.startswith("Support"),
                                 "enabled": gem.get("enabled", "true") == "true",
                                 "level": _number(gem.get("level")), "quality": _number(gem.get("quality"), 0)})
                groups.append({"label": skill.get("label") or None, "slot": skill.get("slot") or None,
                               "enabled": skill.get("enabled") == "true" or skill.get("active") == "true",
                               # Habilidade dada por item ou passiva, não engastada pelo jogador.
                               "source": skill.get("source") or None, "gems": gems})
            sets.append({"title": block.get("title") or None, "active": legacy or _number(block.get("id"), i) == active,
                         "groups": groups})

    tree = root.find("Tree")
    trees = []
    if tree is not None:
        active = _number(tree.get("activeSpec"), 1)
        for i, spec in enumerate(tree.findall("Spec"), 1):
            weapon = {}
            for n in (1, 2):
                ws = spec.find(f"WeaponSet{n}")
                if ws is not None and _nodes(ws.get("nodes")):
                    weapon[f"set{n}"] = _nodes(ws.get("nodes"))
            trees.append({"title": spec.get("title") or None, "active": i == active,
                          "tree_version": spec.get("treeVersion") or None,
                          "nodes": _nodes(spec.get("nodes")), "weapon_sets": weapon})
    if not sets and not trees:
        raise PobInvalid("a build não tem gemas nem árvore de passivas")
    return {"meta": meta, "skill_sets": sets, "trees": trees}


def tree_index(tree: dict) -> dict[int, dict]:
    return {node["node_id"]: node for node in tree["nodes"].values()}


def resolve(parsed: dict, index: dict[int, dict]) -> dict:
    """Troca os números das passivas por nomes. Pequenos nós ficam só na contagem."""
    trees = []
    for spec in parsed["trees"]:
        known = [index[n] for n in spec["nodes"] if n in index]
        main = [n for n in known if not n["ascendancy_id"] and not n["class_start"]]
        asc = [n for n in known if n["ascendancy_id"] and not n["is_ascendancy_start"]]

        def named(nodes, test):
            return list(dict.fromkeys(n["name"] for n in nodes if test(n) and n["name"]))

        weapon = {key: named([index[n] for n in ids if n in index], lambda n: n["is_notable"] or n["is_keystone"])
                  for key, ids in spec["weapon_sets"].items()}
        trees.append({"title": spec["title"], "active": spec["active"], "tree_version": spec["tree_version"],
                      "points": len(main), "ascendancy_points": len(asc),
                      "keystones": named(main, lambda n: n["is_keystone"]),
                      "notables": named(main, lambda n: n["is_notable"]),
                      "ascendancy": named(asc, lambda n: True),
                      "jewel_sockets": sum(1 for n in main if n["is_jewel_socket"]),
                      "weapon_set_notables": weapon or None,
                      "unknown_nodes": len(spec["nodes"]) - len(known)})
    return {**parsed, "trees": trees}


def summary(sets: list[dict]) -> list[dict]:
    """Grupos de gemas no formato da resposta: habilidades, suportes e o que está desligado."""
    out = []
    for s in sets:
        groups = []
        for g in s["groups"]:
            skills = [x["name"] for x in g["gems"] if not x["support"] and x["name"]]
            supports = [x["name"] for x in g["gems"] if x["support"] and x["name"]]
            if skills or supports:
                groups.append({"skills": skills, "supports": supports, "slot": g["slot"], "label": g["label"],
                               "enabled": g["enabled"], "from_item_or_passive": bool(g["source"]),
                               "disabled_gems": [x["name"] for x in g["gems"] if not x["enabled"]] or None})
        out.append({"title": s["title"], "active": s["active"], "groups": groups})
    return out


def convert(text: str, index: dict[int, dict], imported: dict) -> dict:
    plan = resolve(parse(decode(text)), index)
    return {"name": imported.get("name") or "Build do Path of Building", "imported": imported,
            "meta": plan["meta"], "skill_sets": summary(plan["skill_sets"]), "trees": plan["trees"]}


def load_pob() -> dict | None:
    """Plano gravado por import_pob.py, ao lado de build.json. None se não houver."""
    try:
        data = read_json(build_path().with_name(FILE), MAX_PLAN)
    except FileNotFoundError:
        return None
    if not isinstance(data.get("skill_sets"), list) or not isinstance(data.get("trees"), list) \
            or not isinstance(data.get("imported"), dict):
        raise BuildInvalid(f"{FILE} não foi gerado por import_pob.py")
    return data


def load_tree() -> dict[int, dict]:
    return tree_index(json.loads(TREE.read_text(encoding="utf-8")))
