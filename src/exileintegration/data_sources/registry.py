"""De onde vem cada base, de quando é e se corresponde ao jogo instalado. Só leitura e sem rede.

Situações: current (conferida com o jogo instalado), outdated (o jogo ou a base de que depende mudou)
e unverified (não há como dizer). O jogo é identificado pelo buildid da Steam: nenhum arquivo local
conferido informa o número do patch.
"""
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from exileintegration.builds import config as build_config
from exileintegration.campaign.progress import GUIDE
from exileintegration.catalog.names import NAMES
from exileintegration.configuration import paths
from exileintegration.integrations.game_logs.client_log import steam_roots

APP_ID = "2694490"
INSTALLED = 4  # StateFlags da Steam: instalado, sem atualização pendente.


def read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def parse_time(text) -> datetime | None:
    try:
        found = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    return found if found.tzinfo else found.replace(tzinfo=timezone.utc)


def game_manifest() -> tuple[Path, dict] | None:
    """Pasta do jogo e campos do appmanifest da Steam; None se o jogo não estiver instalado por ela."""
    for root in steam_roots():
        try:
            text = (root / f"steamapps/appmanifest_{APP_ID}.acf").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        fields = {k.lower(): v for k, v in re.findall(r'^\s*"(\w+)"\s+"([^"]*)"', text, re.MULTILINE)}
        if fields.get("buildid") and fields.get("installdir"):
            return root / "steamapps/common" / fields["installdir"], fields
    return None


def installed_game() -> dict:
    found = game_manifest()
    if not found:
        return {"status": "unavailable", "origin": "unavailable",
                "note": "Instalação do jogo pela Steam não encontrada."}
    fields = found[1]
    stamp = fields.get("lastupdated", "")
    updated = datetime.fromtimestamp(int(stamp), timezone.utc).isoformat() if stamp.isdigit() and int(stamp) else None
    return {"status": "ok", "origin": "observed", "steam_build_id": fields["buildid"], "updated_at": updated,
            "update_pending": fields.get("stateflags") != str(INSTALLED),
            "note": "Versão instalada segundo a Steam. O número do patch não foi encontrado nos arquivos do jogo."}


def guide_digest() -> str | None:
    """Identifica a rota usada para escolher os termos de game_names.json."""
    try:
        return hashlib.sha256(GUIDE.read_bytes()).hexdigest()
    except OSError:
        return None


def _source(id_: str, name: str, state: str, detail: str, **extra) -> dict:
    return {"id": id_, "name": name, "origin": "imported", "state": state, "detail": detail, **extra}


def catalog(game: dict) -> dict:
    name = "Catálogo de habilidades, itens e passivas"
    data = read_json(paths.POE2_VERSION)
    if data is None:
        return _source("catalog", name, "unverified", "Base ausente ou ilegível.")
    extra = {"source": "POE2-MCP", "version": data.get("released_as"), "declared_patch": data.get("patch_version"),
             "extracted_at": data.get("extracted_at")}
    check = read_json(paths.BASE_CHECK) or {}
    if (game.get("steam_build_id") and check.get("steam_build_id") == game["steam_build_id"]
            and check.get("revision") == data.get("released_as") and isinstance(check.get("changed"), list)):
        extra["checked_at"] = check.get("checked_at")
        if check["changed"]:
            return _source("catalog", name, "outdated", f"{len(check['changed'])} de {check['tables']} tabelas do jogo "
                           "ligadas ao catálogo mudaram desde a extração. Isso não diz quais registros mudaram.", **extra)
        return _source("catalog", name, "current",
                       f"As {check['tables']} tabelas do jogo ligadas ao catálogo são as mesmas da extração.", **extra)
    updated, extracted = parse_time(game.get("updated_at")), parse_time(data.get("extracted_at"))
    detail = ("O jogo foi atualizado depois da extração; falta conferir as tabelas."
              if updated and extracted and updated > extracted else "Ainda não conferido com o jogo instalado.")
    return _source("catalog", name, "unverified", detail, **extra)


def names(game: dict) -> dict:
    name = "Nomes do jogo em português e inglês"
    data = read_json(NAMES)
    if data is None and not NAMES.exists():
        return _source("names", name, "unverified", "Não vem com o projeto: áreas visitadas usam o nome do log, e a rota "
                       "fica com os nomes em inglês.")
    if data is None:
        return _source("names", name, "unverified", "Base ausente ou ilegível.")
    build = data.get("steam_build_id")
    extra = {"source": "Arquivos do jogo instalado", "version": f"build {build}", "extracted_at": data.get("extracted_at")}
    installed = game.get("steam_build_id")
    if not installed:
        return _source("names", name, "unverified", "Versão instalada do jogo desconhecida.", **extra)
    if build != installed:
        return _source("names", name, "outdated", f"Extraídos do build {build}; o instalado é o {installed}.", **extra)
    if data.get("guide_sha256") != guide_digest():
        return _source("names", name, "outdated", "A rota mudou depois da extração; faltam os nomes citados nela.", **extra)
    return _source("names", name, "current", "Extraídos do build instalado.", **extra)


def route() -> dict:
    name = "Rota da campanha"
    data = read_json(GUIDE)
    if data is None:
        return _source("guide", name, "unverified", "Base ausente ou ilegível.")
    origin = data.get("source") or {}
    acts = sorted({step["act"] for step in data.get("steps", [])})
    return _source("guide", name, "unverified",
                   f"Atos {acts[0]} a {acts[-1]}. Escrita à mão; não há como comparar com os arquivos do jogo."
                   if acts else "Sem passos.",
                   source="Guia do Exilado", version=data.get("version"), license=data.get("license"),
                   commit=origin.get("commit"), published_at=origin.get("published_at"),
                   updated_at=origin.get("updated_at"))


def builds() -> list[dict]:
    out = []
    for id_, file, name, source in (("build_stages", "build_stages.json", "Etapas da build", "Guia do Exilado"),
                                    ("build_pob", "build_pob.json", "Build do Path of Building", "Path of Building 2")):
        data = read_json(build_config.build_path().with_name(file))
        if data is not None:
            imported = data.get("imported") if isinstance(data.get("imported"), dict) else {}
            out.append(_source(id_, name, "unverified", "Retrato da data da importação; para atualizar, importe de novo.",
                               source=source, imported_at=imported.get("at")))
    return out


def sources(game: dict | None = None) -> list[dict]:
    game = game or installed_game()
    return [catalog(game), names(game), route(), *builds()]


def report() -> dict:
    game = installed_game()
    return {"installed_game": game, "sources": sources(game)}
