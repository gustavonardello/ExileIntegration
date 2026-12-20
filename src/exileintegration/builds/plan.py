"""Etapas da build e a comparação com o nível e o ato do personagem.

O plano fica em build_stages.json, ao lado de build.json, escrito à mão ou gerado por
import_build.py. Nada aqui comprova o que o personagem usa.
"""
from dataclasses import dataclass

from exileintegration.builds.config import BuildInvalid, _text, build_path, read_json
from exileintegration.campaign.progress import ENDGAME_TOWN, act_of, own_entries
from exileintegration.events.model import GameEvent

FILE = "build_stages.json"
MAX_BYTES = 64 * 1024
MAX_STAGES = 20
MAX_ITEMS = 100
MAX_LEVEL = 100
STAGE_KEYS = {"title", "level", "act", "endgame", "skills", "notables", "ascendancy"}
IMPORT_KEYS = ("source", "url", "at")


@dataclass(frozen=True, slots=True)
class Skill:
    name: str
    supports: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Stage:
    """A etapa começa quando todas as condições informadas valem; sem nenhuma, é escolha do jogador."""
    title: str
    level: int | None = None
    act: int | None = None
    endgame: bool = False
    skills: tuple[Skill, ...] = ()
    notables: tuple[str, ...] = ()
    ascendancy: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Plan:
    name: str
    stages: tuple[Stage, ...]
    imported: dict | None = None  # Sem isto, o plano foi escrito pelo usuário.


@dataclass(frozen=True, slots=True)
class Reached:
    """Até onde o personagem já foi na campanha, e se há confirmação de que era ele."""
    act: int | None = None
    act_confirmed: bool = False
    endgame: bool = False
    endgame_confirmed: bool = False


def _number(value, key: str, top: int) -> int | None:
    if value is not None and (type(value) is not int or not 1 <= value <= top):
        raise BuildInvalid(f"campo {key} precisa ser um número de 1 a {top}")
    return value


def _list(value, key: str, limit: int = MAX_ITEMS) -> list:
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > limit:
        raise BuildInvalid(f"campo {key} precisa ser uma lista de até {limit} itens")
    return value


def _keys(value, allowed, where: str) -> dict:
    if not isinstance(value, dict) or set(value) - set(allowed):
        raise BuildInvalid(f"{where} precisa ser um objeto só com " + ", ".join(sorted(allowed)))
    return value


def _texts(value, key: str) -> tuple[str, ...]:
    return tuple(_text(item, key) for item in _list(value, key))


def _stage(data) -> Stage:
    _keys(data, STAGE_KEYS, "cada etapa")
    if type(data.get("endgame", False)) is not bool:
        raise BuildInvalid("campo endgame precisa ser true ou false")
    skills = [_keys(item, ("name", "supports"), "cada habilidade") for item in _list(data.get("skills"), "skills")]
    return Stage(_text(data.get("title"), "title"), _number(data.get("level"), "level", MAX_LEVEL),
                 _number(data.get("act"), "act", 10), data.get("endgame", False),
                 tuple(Skill(_text(s.get("name"), "skills.name"), _texts(s.get("supports"), "supports"))
                       for s in skills),
                 _texts(data.get("notables"), "notables"), _texts(data.get("ascendancy"), "ascendancy"))


def parse_plan(data: dict) -> Plan:
    _keys(data, ("name", "stages", "imported"), "o arquivo")
    stages = tuple(_stage(item) for item in _list(data.get("stages"), "stages", MAX_STAGES))
    if not stages:
        raise BuildInvalid("campo stages precisa ter ao menos uma etapa")
    imported = data.get("imported")
    if imported is not None:
        imported = {key: _text(_keys(imported, IMPORT_KEYS, "imported").get(key), f"imported.{key}")
                    for key in IMPORT_KEYS if key == "source" or imported.get(key) is not None}
    return Plan(_text(data["name"], "name"), stages, imported)


def load_plan() -> Plan | None:
    try:
        return parse_plan(read_json(build_path().with_name(FILE), MAX_BYTES))
    except FileNotFoundError:
        return None


def find_reached(events: list[GameEvent], name: str | None, name_configured: bool = False) -> Reached:
    acts, ends = {}, []
    for event, confirmed in own_entries(events, name, name_configured):
        number = act_of(event.area.id)
        if number is not None:
            acts[number] = acts.get(number, False) or confirmed
        elif event.area.id == ENDGAME_TOWN or event.area.id.startswith("map"):
            ends.append(confirmed)
    act = max(acts, default=None)
    return Reached(act, acts.get(act, False), bool(ends), any(ends))


def current_index(stages: tuple[Stage, ...], level: int | None, reached: Reached) -> int | None:
    """A última etapa, na ordem do plano, cujo início já foi alcançado. O fim de jogo vem depois de todos os atos."""
    def started(stage: Stage) -> bool:
        if stage.level is None and stage.act is None and not stage.endgame:
            return False
        return ((stage.level is None or level is not None and level >= stage.level)
                and (stage.act is None or reached.endgame or reached.act is not None and reached.act >= stage.act)
                and (not stage.endgame or reached.endgame))
    return max((i for i, stage in enumerate(stages) if started(stage)), default=None)


def changes(old: Stage, new: Stage) -> dict:
    """O que muda de uma etapa para a outra. Uma habilidade pode aparecer em mais de um grupo."""
    def supports(stage):
        out = {}
        for skill in stage.skills:
            out.setdefault(skill.name, []).extend(s for s in skill.supports if s not in out[skill.name])
        return out
    before, after = supports(old), supports(new)
    swaps = []
    for name in after:
        if name in before:
            add = [s for s in after[name] if s not in before[name]]
            drop = [s for s in before[name] if s not in after[name]]
            if add or drop:
                swaps.append({"skill": name, "add": add, "remove": drop})
    return {"add_skills": [{"name": n, "supports": s} for n, s in after.items() if n not in before],
            "remove_skills": [n for n in before if n not in after],
            "change_supports": swaps,
            "add_notables": [n for n in new.notables if n not in old.notables],
            "remove_notables": [n for n in old.notables if n not in new.notables],
            "add_ascendancy": [n for n in new.ascendancy if n not in old.ascendancy]}
