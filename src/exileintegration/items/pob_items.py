"""Itens equipados, lidos do código ou XML que o Path of Building 2 exporta.

Quem coloca os itens do personagem no PoB2 é a importação dele, com login na GGG. O ExileIntegration
não acessa a GGG: lê só o que o usuário colou. É uma foto do momento daquela importação.
"""
import re
import xml.etree.ElementTree as ET

from exileintegration.builds.pob import MAX_XML, RE_UNSAFE, PobInvalid, _number, decode

MAX_LINE = 300
MAX_LINES = 80
MAX_ITEMS = 60
RE_SPEC = re.compile(r"^([A-Z][A-Za-z ]+): ?(.*)$")
RE_TAGS = re.compile(r"^\{([a-z_]+)(?::([^}]*))?\}", re.I)
# Marcas do PoB que dizem algo sobre o modificador; as demais (tags, range, custom...) são internas dele.
KEPT_TAGS = ("rune", "enchant", "fractured", "desecrated", "crafted", "mutated", "disabled")
FLAGS = {"Corrupted": "corrupted", "Twice Corrupted": "corrupted", "Mirrored": "mirrored", "Sanctified": "sanctified"}
PROPERTIES = {"Item Level": "item_level", "LevelReq": "level_required", "Quality": "quality", "Armour": "armour",
              "Evasion": "evasion", "Energy Shield": "energy_shield", "Runic Ward": "runic_ward", "Spirit": "spirit",
              "Charm Slots": "charm_slots"}


def _mod(line: str, variant: int | None) -> str | None:
    """Texto do modificador com as marcas úteis no fim, como o jogo mostra. None se for de outra variante."""
    kept = []
    while match := RE_TAGS.match(line):
        tag, argument = match.group(1).lower(), match.group(2)
        if tag == "variant" and variant and str(variant) not in (argument or "").split(","):
            return None
        if tag in KEPT_TAGS:
            kept.append(tag)
        line = line[match.end():]
    return line.strip() + "".join(f" ({tag})" for tag in kept)


def parse_item(text: str) -> dict:
    """Item no formato de texto do PoB (Item.lua, BuildRaw)."""
    lines = [line.strip()[:MAX_LINE] for line in text.splitlines() if line.strip()][:MAX_LINES]
    if not lines or not lines[0].startswith("Rarity: "):
        raise PobInvalid("há um item em formato desconhecido")
    item = {"rarity": lines[0][8:].strip().lower(), "name": None, "base": None}
    header, i = [], 1
    while i < len(lines) and len(header) < 2 and not RE_SPEC.match(lines[i]):
        header.append(lines[i])
        i += 1
    # Itens mágicos e normais têm uma linha só, com a base no meio do nome.
    item["name"] = header[0] if header else None
    item["base"] = header[1] if len(header) > 1 else None
    runes, sockets, implicits, variant, unique_id = [], 0, None, None, False
    while i < len(lines) and implicits is None:
        match = RE_SPEC.match(lines[i])
        i += 1
        if not match:
            continue
        key, value = match.group(1), match.group(2).strip()
        if key in PROPERTIES and (number := _number(value)) is not None:
            if number or key not in ("Quality", "LevelReq"):
                item[PROPERTIES[key]] = number
        elif key == "Sockets":
            sockets += len(value.split())
        elif key == "Rune" and value != "None":
            runes.append(value)
        elif key == "Selected Variant":
            variant = _number(value)
        elif key == "Unique ID":
            unique_id = True
        elif key == "Implicits":
            implicits = _number(value, 0)
    mods, flags = [], []
    for position, line in enumerate(lines[i:]):
        if line in FLAGS:
            flags.append(FLAGS[line])
        elif mod := _mod(line, variant):
            mods.append((position < (implicits or 0), mod))
    item["implicits"] = [mod for implicit, mod in mods if implicit]
    item["modifiers"] = [mod for implicit, mod in mods if not implicit]
    if sockets:
        item["sockets"], item["runes"] = sockets, runes
    if flags:
        item["flags"] = list(dict.fromkeys(flags))
    item["from_game"] = unique_id  # Só itens trazidos da conta têm identificador; ele não é guardado.
    return item


def parse_equipment(text: str) -> dict:
    """Itens nos encaixes do conjunto ativo e joias da árvore ativa."""
    xml = decode(text)
    if len(xml) > MAX_XML or RE_UNSAFE.search(xml):
        raise PobInvalid("XML não aceito")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise PobInvalid("XML malformado") from exc
    if root.tag not in ("PathOfBuilding", "PathOfBuilding2"):
        raise PobInvalid(f"elemento raiz {root.tag!r} não é do Path of Building")
    block = root.find("Items")
    if block is None:
        raise PobInvalid("a build não tem itens")
    texts = {node.get("id"): "".join(node.itertext()) for node in block.findall("Item")}
    sets = block.findall("ItemSet")
    active = block.get("activeItemSet")
    chosen = next((s for s in sets if s.get("id") == active), sets[0] if sets else block)  # Sem conjuntos: build antiga.
    slots = [(slot.get("name") or "?", slot.get("itemId")) for slot in chosen.findall("Slot")]

    tree = root.find("Tree")
    if tree is not None:
        specs = tree.findall("Spec")
        index = (_number(tree.get("activeSpec"), 1) or 1) - 1
        if 0 <= index < len(specs):
            slots += [("Jewel", socket.get("itemId")) for socket in specs[index].iter("Socket")]
    items = [{"slot": name, **parse_item(texts[item_id])} for name, item_id in slots if item_id in texts][:MAX_ITEMS]
    if not items:
        raise PobInvalid("nenhum item equipado na build; no Path of Building, importe também Items and Skills")
    build = root.find("Build")
    attrs = build.attrib if build is not None else {}
    ascendancy = attrs.get("ascendClassName", "")
    from_game = [item.pop("from_game") for item in items]
    return {"character": {"class": attrs.get("className") or None, "level": _number(attrs.get("level")),
                          "ascendancy": None if ascendancy.lower() in ("", "none") else ascendancy},
            "imported_from_account": any(from_game), "items": items}
