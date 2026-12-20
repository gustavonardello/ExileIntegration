"""Rota da campanha: reduz e confere os dados MIT do Guia do Exilado.

Só entram a rota e os bônus escritos para o Guia. Os campos rewards e optionals ficam
de fora: parte deles vem do poe2db (CC BY-NC-SA).
"""
import json
from pathlib import Path

from exileintegration.campaign.progress import ENDGAME_TOWN, GUIDE as OUT, act_of
from exileintegration.data_sources import DataError

FOLDER = "renderer/public/data"
FILES = ("LICENSE", f"{FOLDER}/guide.json", f"{FOLDER}/campaign-bonuses.json")
MAX_TEXT = 600


def build(root: Path) -> dict:
    data = root / FOLDER
    try:
        guide = json.loads((data / "guide.json").read_text(encoding="utf-8"))
        bonuses = json.loads((data / "campaign-bonuses.json").read_text(encoding="utf-8"))["bonuses"]
        meta = guide["meta"]
        if meta["license"] != "MIT" or not (root / "LICENSE").read_text(encoding="utf-8").lstrip().startswith("MIT License"):
            raise DataError("a licença declarada pelo Guia mudou; reveja antes de importar")
        steps = [{"id": s["id"], "act": act["act"], "area": s["area"], "target": s.get("target"),
                  "title": s["title"], "notes": s.get("notes") or []}
                 for act in guide["acts"] for s in act["steps"]]
        rewards = [{"act": b["act"], "kind": b["cat"], "title": b["title"], "area": b["area"], "where": b["where"],
                    "how": b["how"], "options": b.get("options") or [], "warning": b.get("warn")} for b in bonuses]
        return {"name": meta["name"], "version": meta["version"], "license": "MIT",
                "copyright": "Copyright (c) 2026 Guia do Exilado contributors", "steps": steps, "rewards": rewards}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise DataError(f"os dados do Guia não estão no formato esperado ({type(exc).__name__}: {exc})") from exc


def _texts(node):
    if isinstance(node, dict):
        node = list(node.values())
    if isinstance(node, list):
        for item in node:
            yield from _texts(item)
    elif isinstance(node, str):
        yield node


def validate(new: dict, old: dict | None):
    """Recusa rota incoerente ou que perdeu conteúdo em relação à atual."""
    steps, rewards = new["steps"], new["rewards"]
    for item, texts in [(s, ("id", "area", "title")) for s in steps] + [(r, ("title", "area", "where", "how")) for r in rewards]:
        if not all(isinstance(item[key], str) and item[key] for key in texts) or not isinstance(item["act"], int):
            raise DataError("passo ou recompensa com campo ausente ou de outro tipo")
    for item, key in [(s, "notes") for s in steps] + [(r, "options") for r in rewards]:
        if not isinstance(item[key], list) or not all(isinstance(text, str) for text in item[key]):
            raise DataError(f"{key} precisa ser uma lista de textos")
    if any(len(text) > MAX_TEXT or any(ord(c) < 32 for c in text) for text in _texts([steps, rewards])):
        raise DataError("texto longo demais ou com caracteres de controle")
    ids = [s["id"] for s in steps]
    areas = {s["area"] for s in steps}
    if not ids or len(set(ids)) != len(ids):
        raise DataError("passos ausentes ou repetidos")
    if any(act_of(item["area"]) != item["act"] for item in [*steps, *rewards]):
        raise DataError("há passo ou recompensa com ato diferente do da área")
    if any(s["target"] and s["target"] not in areas and s["target"] != ENDGAME_TOWN for s in steps):
        raise DataError("há passo que leva a uma área fora da rota")
    if old:
        if {s["act"] for s in old["steps"]} - {s["act"] for s in steps}:
            raise DataError("a rota nova cobre menos atos que a atual")
        for key in ("steps", "rewards"):
            if len(new[key]) < 0.8 * len(old[key]):
                raise DataError(f"a rota nova perdeu mais de 20% dos itens de {key}")


def _by_key(items: list[dict]) -> dict:
    return {item.get("id") or (item["act"], item["area"], item["title"]): item for item in items}


def changes(new: dict, old: dict | None) -> list[str]:
    out = []
    for key, label in (("steps", "Passo"), ("rewards", "Recompensa")):
        after, before = _by_key(new[key]), _by_key((old or {}).get(key, []))
        for k, item in after.items():
            where = f"{label} {item['id']}" if "id" in item else f"{label} do ato {item['act']}"
            if k not in before:
                texts = [item["how"]] if "how" in item else item["notes"]
                out.append(f"{where}, novo: {item['title']}" + "".join(f"\n      {text}" for text in texts))
            elif item != before[k]:
                out += [f"{where}, {field}: {before[k].get(field)} -> {value}"
                        for field, value in item.items() if before[k].get(field) != value]
        out += [f"{label} removido: {item['title']}" for k, item in before.items() if k not in after]
    return out
