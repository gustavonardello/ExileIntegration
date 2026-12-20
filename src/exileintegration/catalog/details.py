"""Catálogo local de suportes, itens, passivas e ascendências.

Lê os JSON que já estão na cópia do POE2-MCP; só a compatibilidade entre suporte e habilidade
passa pelo servidor interno. Nada aqui diz o que o personagem tem.
"""
import difflib
import json
import re
import unicodedata
from functools import lru_cache

from exileintegration.events.model import Origin
from exileintegration.configuration import paths

DATA = paths.POE2_GAME_DATA
INTERNAL = "validate_support_combination"
MAX_NAME = 80
MAX_SUGGESTIONS = 5
# Gemas têm ferramentas próprias; o resto são registros internos do jogo, não itens.
SKIPPED_CLASSES = {"Support Skill Gem", "Active Skill Gem", "Meta Skill Gem", "HiddenItem", "Microtransaction"}
ENGLISH = "Os nomes do catálogo estão em inglês."


def key(name: str) -> str:
    """Compara nomes sem diferenciar maiúsculas, acentos e pontuação."""
    plain = unicodedata.normalize("NFKD", name).casefold()
    return " ".join(re.sub(r"[^a-z0-9 ]", "", plain.replace("-", " ")).split())


def read(path: str):
    return json.loads((DATA / path).read_text(encoding="utf-8"))


def index(entries) -> dict[str, list]:
    out = {}
    for entry in entries:
        if key(entry["name"]):
            same = out.setdefault(key(entry["name"]), [])
            if entry not in same:  # A base repete registros internos idênticos para o jogador.
                same.append(entry)
    return out


@lru_cache(maxsize=1)
def revision() -> dict:
    manifest = read("version.json")
    return {"origin": Origin.IMPORTED.value, "source": "Base local do POE2-MCP",
            "revision": manifest.get("released_as"), "declared_patch": manifest.get("patch_version"),
            "current_patch_compatibility": "unverified"}


@lru_cache(maxsize=1)
def supports() -> dict[str, list]:
    return index({
        "name": gem["gem_name"], "tier": gem["tier"], "tags": gem["tags"],
        "attribute_weights": {k: v for k, v in gem["requirements"].items() if k != "level" and v},
        "cost_multiplier_percent": gem["cost_multiplier"] or 100, "spirit_cost": gem["spirit_cost"],
        "family": gem["gem_family"], "requires_skill_types": gem["require_skill_types"],
        "excludes_skill_types": gem["exclude_skill_types"], "raw_effects": gem["effects"],
        "grants_skills": [skill["name"] for skill in gem["grants_skills"]],
    } for gem in read("support_gems/support_gems.json")["support_gems"].values())


@lru_cache(maxsize=1)
def items() -> dict[str, list]:
    bases = [b for b in read("base_items/base_items.json")["base_items"]
             if b["name"] and b["item_class"] not in SKIPPED_CLASSES]
    wanted = {mod for base in bases for mod in base["implicit_mods"]}
    mods = {m["mod_id"]: [{"stat": s["stat_id"], "min": s["min_value"], "max": s["max_value"]}
                          for s in m["stats"] if not s["is_empty"] and "stat_id" in s]
            for m in read("mods/mods.json")["mods"] if m["mod_id"] in wanted}
    out = [{"name": b["name"], "kind": "base", "item_class": b["item_class_name"] or b["item_class"],
            "drop_level": b["drop_level"], "tags": b["tags"],
            "requirements": {k: v for k, v in (b.get("requirements") or {}).items() if v},
            "raw_implicits": [{"mod": m, "stats": mods.get(m, [])} for m in b["implicit_mods"]],
            # Valores internos, sem conversão: movement_penalty -500, por exemplo.
            **{"raw_" + part: b[part] for part in ("armour", "weapon", "shield") if b.get(part)}} for b in bases]
    for u in read("uniques/uniques.json")["uniques"]:
        out.append({"name": u["name"], "kind": "unique", "base": u["base"], "slot": u["slot"],
                    "league": u["league"], "grants_skill": u["grants_skill"],
                    "implicit_mods": u.get("implicit_mods") or [], "explicit_mods": u.get("explicit_mods") or [],
                    **({} if u.get("mods") else {"note": "A base não traz os modificadores deste único."})})
    return index(out)


def node(number, data: dict, ascendancy: str | None = None) -> dict:
    out = {"name": data["name"], "node_id": int(number), "kind": data["kind"], "stats": data["stats"]}
    if ascendancy:
        out["ascendancy"] = ascendancy
    for extra in ("granted_skill", "options"):
        if data.get(extra):
            out[extra] = data[extra]
    return out


@lru_cache(maxsize=1)
def ascendancies() -> dict[str, list]:
    data = read("ascendancies/nodes.json")
    variants, nodes = data["ascendancy_variants"], data["ascendancy_nodes"]
    out = []
    for info in read("ascendancies/ascendancies.json")["ascendancies"]:
        name = info["display_name"]
        if info["is_unused"] or name not in nodes:
            continue
        base = variants.get(name, {}).get("base_ascendancy")
        own = []
        for number, value in nodes[base or name].items():
            swap = (value.get("ascendancy_overrides") or {}).get(name) if base else None
            own.append(node(swap["node_id"], {"kind": value["kind"], **swap}) if swap else node(number, value))
        out.append({"name": name, "class": info["base_class"], "variant_of": base,
                    "nodes": sorted(own, key=lambda n: (n["kind"] != "notable", n["name"], n["node_id"]))})
    return index(out)


@lru_cache(maxsize=1)
def passives() -> dict[str, list]:
    """Notáveis e keystones da árvore e nós de ascendência. Os nós pequenos repetem nomes e ficam de fora."""
    out = []
    for n in read("passive_tree/tree.json")["nodes"].values():
        if n["in_tree_graph"] and not n["ascendancy_id"] and (n["is_notable"] or n["is_keystone"]):
            out.append(node(n["node_id"], {**n, "kind": "keystone" if n["is_keystone"] else "notable"}))
    data = read("ascendancies/nodes.json")
    for group in ("ascendancy_nodes", "ascendancy_off_graph_nodes"):
        for name, nodes in data[group].items():
            out += [node(number, value, name) for number, value in nodes.items() if not value.get("cut_content")]
    return index(out)


@lru_cache(maxsize=1)
def parts() -> dict[str, list]:
    """Habilidades que a própria gema concede. O totem Dark Effigy, por exemplo, só causa dano pela Vile Effusion."""
    out = {}
    for skill in read("skill_gems/granted_skills.json")["granted_skills"]:
        for source in skill["granted_by"]:
            if source["type"] == "gem":
                out.setdefault(key(source["name"]), []).append(skill["effect_id"])
    return out


def lookup(load, name: str) -> dict:
    """Só responde por nome exato; um nome parecido vira sugestão, nunca resposta."""
    if not isinstance(name, str) or len(name) > MAX_NAME or not key(name) or not name.isprintable():
        return {"status": "invalid_input", "error": "nome inválido"}
    try:
        found, about = load(), revision()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return {"status": "unavailable", "error": type(exc).__name__}
    wanted = key(name)
    if wanted in found:
        return {"status": "ok", "query": name, **about, "matches": found[wanted]}
    near = sorted((k for k in found if wanted in k), key=lambda k: (not k.startswith(wanted), len(k)))[:MAX_SUGGESTIONS]
    near += [k for k in difflib.get_close_matches(wanted, found, MAX_SUGGESTIONS, 0.7) if k not in near]
    return {"status": "not_found", "query": name, **about, "note": ENGLISH,
            "suggestions": [found[k][0]["name"] for k in near[:MAX_SUGGESTIONS]]}


def verdict(text: str) -> dict:
    """Traduz a resposta em texto do validador interno."""
    problems = re.findall(r"^  - (.+)$", text.split("\n\nActive skill")[0], re.MULTILINE)
    if any(p.startswith("Unknown active skill") for p in problems):
        return {"value": None, "origin": Origin.UNAVAILABLE.value, "note": "Habilidade não encontrada. " + ENGLISH}
    applies = re.findall(r"^Active skill (.+) \([^()]+\)\n(?:  .+\n)*?  Supported by: (?!none$)", text, re.MULTILINE)
    if text.startswith("Valid combination") and not applies:
        # O validador também diz "Valid" quando só falta conhecer os tipos de habilidade dos lacaios.
        return {"value": None, "origin": Origin.UNAVAILABLE.value,
                "note": "Não confirmado: pode depender das habilidades dos lacaios, que a base não traz."}
    if text.startswith("Valid combination"):
        value = True
    elif text.startswith("Invalid combination") and problems:
        value = False
    else:
        return {"value": None, "origin": Origin.UNAVAILABLE.value, "note": "Resposta interna não reconhecida."}
    return {"value": value, "origin": Origin.INFERRED.value, "applies_to": applies, "reasons": problems,
            "note": "Calculado pelas regras de tipo da base local, não testado no jogo."}
