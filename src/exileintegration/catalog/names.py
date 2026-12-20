"""Nomes em português e inglês tirados dos arquivos do jogo (game_names.json).

Dá o nome das áreas da campanha ainda não visitadas e troca, nos textos da rota, os nomes em
inglês de áreas, chefes, itens e NPCs pelo nome em português.
"""
import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

NAMES = Path(__file__).parent / "data" / "game_names.json"
# Preposição antes de um nome com artigo: a contração passa a seguir o gênero do nome em português.
# "entre no Tomb of the Consort" vira "entre na Tumba da Consorte", e "cair em The Lost City", "cair na Cidade Perdida".
PREPOSITIONS = {"no": "em", "na": "em", "nos": "em", "nas": "em", "em": "em",
                "do": "de", "da": "de", "dos": "de", "das": "de", "de": "de",
                "ao": "a", "à": "a", "aos": "a", "às": "a",
                "pelo": "por", "pela": "por", "pelos": "por", "pelas": "por", "por": "por"}
CONTRACT = {"em": ("no", "na", "nos", "nas"), "de": ("do", "da", "dos", "das"),
            "a": ("ao", "à", "aos", "às"), "por": ("pelo", "pela", "pelos", "pelas")}
ARTICLES = ("o", "a", "os", "as")
ARTICLE = re.compile(r"^(O|A|Os|As) ")
SENTENCE_START = re.compile(r"(^|[.!?:]\s+)$")


@dataclass(frozen=True, slots=True)
class Names:
    source: str
    steam_build_id: str
    extracted_at: str
    areas: dict[str, dict]
    terms: dict[str, str]


def pattern(terms: dict[str, str]) -> re.Pattern:
    """Mais longo primeiro, e só palavra inteira: "Lost City" não troca dentro de "The Lost City"."""
    alternatives = sorted(terms, key=len, reverse=True)
    return re.compile(r"(?<![\w'])(?:(The) )?(" + "|".join(map(re.escape, alternatives)) + r")(?![\w'])")


@cache
def load() -> Names | None:
    """None sem o arquivo: a campanha segue funcionando só com os nomes do log."""
    try:
        data = json.loads(NAMES.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    return Names(data["source"], data["steam_build_id"], data["extracted_at"], data["areas"], data["terms"])


@cache
def _compiled() -> re.Pattern | None:
    names = load()
    return pattern(names.terms) if names and names.terms else None


def area(area_id: str) -> dict | None:
    names = load()
    return names.areas.get(area_id.lower()) if names else None


def translate(text: str) -> str:
    """Troca os nomes em inglês conhecidos pelo nome em português do jogo."""
    rx, names = _compiled(), load()
    if not rx or not text:
        return text
    out, last = [], 0
    for m in rx.finditer(text):
        pt = names.terms[m.group(2)]
        before = "".join(out) + text[last:m.start()]
        article = ARTICLE.match(pt)
        if article:
            previous = before.split()[-1] if before.split() else ""
            base = PREPOSITIONS.get(previous.lower())
            if base:
                contracted = CONTRACT[base][ARTICLES.index(article.group(1).lower())]
                if previous[:1].isupper():
                    contracted = contracted.capitalize()
                before = before[:len(before.rstrip()) - len(previous)] + contracted + before[len(before.rstrip()):]
                pt = pt[article.end():]
            elif not SENTENCE_START.search(before):
                pt = pt[0].lower() + pt[1:]
        out, last = [before, pt], m.end()
    return "".join(out) + text[last:]


def info() -> dict | None:
    names = load()
    return names and {"source": names.source, "steam_build_id": names.steam_build_id,
                      "extracted_at": names.extracted_at, "current_patch_compatibility": "unverified"}
