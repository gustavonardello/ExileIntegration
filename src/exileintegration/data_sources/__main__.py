"""python -m exileintegration.data_sources status|atualizar|restaurar [guia] [--aplicar]

Sem --aplicar, atualizar e restaurar só mostram o que fariam.
"""
import argparse
import sys

from exileintegration.data_sources import DataError, registry, update

try:
    from exileintegration.data_sources import extractor  # Só nesta máquina; não é publicado.
except ImportError:
    extractor = None

STATES = {"current": "atual", "outdated": "DESATUALIZADA", "unverified": "não verificada"}
GAME_FILES = ("este comando lê os arquivos do jogo. A documentação da GGG proíbe aplicativos que interagem com eles e prevê "
              "encerramento da conta. Para rodar mesmo assim, acrescente --ler-arquivos-do-jogo")
RESTART = "Reinicie os clientes de IA e a interface para usarem a base nova."


def show_status():
    got = registry.report()
    game = got["installed_game"]
    if game["status"] == "ok":
        pending = "; atualização pendente na Steam" if game["update_pending"] else ""
        print(f"Jogo instalado: build {game['steam_build_id']}, de {game['updated_at']}{pending}")
    else:
        print(game["note"])
    for item in got["sources"]:
        print(f"\n{item['name']}: {STATES[item['state']]}\n  {item['detail']}")
        origin = [item.get("source"), item.get("version"), item.get("license"),
                  item.get("commit") and f"commit {item['commit'][:9]}"]
        if any(origin):
            print("  Origem: " + ", ".join(str(part) for part in origin if part))
        when = item.get("extracted_at") or item.get("updated_at") or item.get("imported_at")
        if when:
            print(f"  Data: {when}")


def check():
    got = extractor.check_catalog()
    print(f"Catálogo comparado com o build {got['steam_build_id']}: {len(got['changed'])} de {got['tables']} tabelas mudaram.")
    if got["changed"]:
        print("  " + ", ".join(got["changed"]))
        print("  Isso não diz quais habilidades, itens ou passivas mudaram.")


def run_update(base: str, commit: str | None, write: bool):
    new = update.fetch_guide(commit) if base == "guia" else extractor.extract_names()
    if base == "guia":
        print(f"Commit do Guia: {new['source']['commit']}, de {new['source']['published_at']}")
    lines = update.prepare(base, new)
    print("\n".join(lines) if lines else "Nenhuma mudança no conteúdo.")
    if not write:
        pinned = f" --commit {new['source']['commit']}" if base == "guia" else ""
        print(f"\nNada foi gravado. Para gravar: atualizar {base}{pinned} --aplicar")
        return
    copy = update.save(base, new)
    print(f"\nBase gravada: {update.BASES[base].path}" + (f"\nCópia da anterior: {copy}" if copy else ""))
    if base == "guia" and "nomes" in update.BASES:
        print("Os nomes em português continuam os escolhidos para a rota anterior.")
    print(RESTART)


def run_restore(base: str, write: bool):
    if not write:
        found = update.backups(base)
        print(f"Voltaria para {found[-1]}\nNada foi gravado. Repita com --aplicar." if found else "Não há cópia anterior.")
        return
    used, copy = update.restore(base)
    print(f"Base restaurada de {used}\nCópia da que estava em uso: {copy}\n{RESTART}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m exileintegration.data_sources",
                                     description="Mostra, confere e atualiza as bases de dados do ExileIntegration.")
    parser.add_argument("acao", choices=("status", "atualizar", "restaurar", *(("conferir",) if extractor else ())))
    parser.add_argument("base", nargs="?", choices=tuple(update.BASES))
    parser.add_argument("--aplicar", action="store_true", help="grava de verdade (atualizar e restaurar)")
    parser.add_argument("--commit", help="commit do Guia do Exilado (atualizar guia); padrão: o mais recente")
    parser.add_argument("--ler-arquivos-do-jogo", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.acao in ("atualizar", "restaurar") and not args.base:
        parser.error(f"informe a base: {' ou '.join(update.BASES)}")
    if args.commit and (args.acao, args.base) != ("atualizar", "guia"):
        parser.error("--commit só vale para atualizar guia")
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        if (args.acao == "conferir" or (args.acao, args.base) == ("atualizar", "nomes")) and not args.ler_arquivos_do_jogo:
            raise DataError(GAME_FILES)
        if args.acao == "status":
            show_status()
        elif args.acao == "conferir":
            check()
        elif args.acao == "atualizar":
            run_update(args.base, args.commit, args.aplicar)
        else:
            run_restore(args.base, args.aplicar)
    except DataError as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
