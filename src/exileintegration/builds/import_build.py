"""Gera build_stages.json a partir de uma build já importada no Guia do Exilado.

Uso: python -m exileintegration.builds.import_build ARQUIVO_DO_GUIA [--substituir]
A janela faz o mesmo, na tela Build. O Guia guarda suas builds em %APPDATA%/guia-do-exilado/follow. Só lê esse arquivo: não acessa
nenhum site. Anotações e itens do autor ficam de fora.
"""
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from exileintegration.builds.config import BuildInvalid, build_path, read_json
from exileintegration.builds.plan import FILE, parse_plan
from exileintegration.configuration import paths

TREE = paths.PASSIVE_TREE
MAX_BYTES = 5_000_000
RE_ENDGAME = re.compile(r"end\s*game|atlas|\bmaps?\b|mapping", re.I)


def saved() -> dict[str, dict]:
    """Builds que o usuário importou no Guia, por nome de arquivo; a salva por último vem primeiro.

    O Guia pode atualizar a build sem mudar importedAt; por isso a data usada é a do arquivo.
    """
    out = {}
    for path in (Path(os.environ.get("APPDATA") or "nao-existe") / "guia-do-exilado" / "follow").glob("*.json"):
        try:
            build, at = read_json(path, MAX_BYTES), path.stat().st_mtime
        except (BuildInvalid, OSError):
            continue  # Outro tipo de arquivo, ou apagado agora: não é uma build que dê para oferecer.
        if build.get("format") == 1 and isinstance(build.get("stages"), list):
            out[path.stem] = {**build, "importedAt": int(at * 1000)}
    return dict(sorted(out.items(), key=lambda pair: pair[1]["importedAt"], reverse=True))


def passive_names(tree: dict) -> dict[int, tuple[str, str]]:
    """Só notáveis, keystones e nós de ascendência: os demais não ajudam a orientar."""
    out = {}
    for node in tree["nodes"].values():
        kind = "ascendancy" if node["ascendancy_id"] else "notables"
        if node["name"] and (node["is_notable"] or node["is_keystone"]):
            out[node["node_id"]] = (kind, node["name"])
    return out


def convert(build: dict, names: dict[int, tuple[str, str]]) -> dict:
    if build.get("format") != 1:
        raise BuildInvalid("formato de build do Guia desconhecido")
    stages, endgame = [], False
    for source in build["stages"]:
        if source.get("skipped"):
            continue
        stage = {"title": source["title"] or f"Etapa {len(stages) + 1}"}
        if level := source.get("userLevel") or source.get("level"):
            stage["level"] = level
        elif source.get("act"):
            stage["act"] = source["act"]
        elif not endgame and RE_ENDGAME.search(stage["title"]):
            stage["endgame"] = endgame = True
        stage["skills"] = []
        for group in source["groups"]:
            if group.get("enabled") is False:
                continue  # Alternativa desligada no PoB.
            supports = [gem["name"] for gem in group["gems"] if gem["support"]]
            # Um grupo pode ter duas habilidades ligadas, como Blasphemy e a maldição que ela aplica.
            linked = " + ".join(gem["name"] for gem in group["gems"] if not gem["support"])
            if linked:
                stage["skills"].append({"name": linked, "supports": supports})
        for kind in ("notables", "ascendancy"):
            found = [names[n][1] for n in (source.get("tree") or {}).get("nodes", []) if names.get(n, ("",))[0] == kind]
            stage[kind] = list(dict.fromkeys(found))
        stages.append(stage)
    imported = {"source": build["source"]["kind"] + ", pelo Guia do Exilado"}
    if build["source"]["url"]:
        imported["url"] = build["source"]["url"]
    if build.get("importedAt"):
        imported["at"] = datetime.fromtimestamp(build["importedAt"] / 1000, timezone.utc).isoformat(timespec="seconds")
    return {"name": build["name"], "imported": imported, "stages": stages}


def load(build: dict) -> tuple[dict, int]:
    """O plano pronto para gravar e quantas passivas não estão na base local. BuildInvalid se não servir."""
    try:
        tree = json.loads(TREE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BuildInvalid("o catálogo (POE2-MCP) não está disponível; baixe-o em Configurações, Bases de dados") from exc
    try:
        data = convert(build, passive_names(tree))
        used = {n for s in build["stages"] for n in (s.get("tree") or {}).get("nodes", [])}
    except (KeyError, TypeError, AttributeError, ValueError, OverflowError, OSError) as exc:
        raise BuildInvalid("formato de build do Guia desconhecido") from exc
    parse_plan(data)  # O mesmo controle da leitura, antes de gravar.
    return data, len(used - {node["node_id"] for node in tree["nodes"].values()})


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    args = [a for a in sys.argv[1:] if a != "--substituir"]
    if len(args) != 1:
        raise SystemExit(__doc__)
    out = build_path().with_name(FILE)
    if out.exists() and "--substituir" not in sys.argv:
        raise SystemExit(f"{FILE} já existe; use --substituir para trocá-lo")
    try:
        data, unknown = load(read_json(Path(args[0]), MAX_BYTES))
    except FileNotFoundError:
        raise SystemExit("arquivo não encontrado") from None
    except BuildInvalid as exc:
        raise SystemExit(str(exc)) from None
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if unknown:
        print(f"Aviso: {unknown} passivas não estão na base local e ficaram de fora")
    print(f"{data['name']}: {len(data['stages'])} etapas gravadas em {FILE}")


if __name__ == "__main__":
    main()
