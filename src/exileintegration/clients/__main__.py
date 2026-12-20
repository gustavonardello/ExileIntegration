"""python -m exileintegration.clients status|configurar|testar|remover [claude-desktop|claude|codex] [--aplicar]

Sem --aplicar, configurar e remover só mostram o que fariam. "extensao" grava o pacote .mcpb do Claude Desktop, e
"desinstalar" (usado pelo desinstalador) remove os cadastros que apontam para esta instalação.
Código de saída: 0 se deu certo, 1 com erro, 3 se falta fechar o Claude Desktop.
"""
import argparse
import sys

from exileintegration.clients import desktop_app, extension, setup
from exileintegration.configuration import paths

STATES = {"not_installed": "não instalado", "not_registered": "não cadastrado", "outdated": "cadastro a atualizar",
          "ready": "pronto", "error": "erro"}


def show_plan(plan: dict):
    for title, key in (("Sai", "removes"), ("Entra", "adds"), ("Observação", "notes")):
        for line in plan[key]:
            print(f"  {title}: {line}")


def run(action: str, client: str, write: bool) -> bool:
    """Executa uma ação num cliente, mostra o resultado e devolve se deu certo."""
    if action == "status":
        got = setup.status(client)
        print(f"  {STATES[got['state']]}" + (f": {got['detail']}" if got.get("detail") else ""))
        for line in got["entries"]:
            print(f"  Cadastro: {line}")
        return got["state"] != "error"
    if action == "testar":
        got = setup.test(client)
    else:
        operation = "configure" if action == "configurar" else "remove"
        got = setup.plan(client, operation)
        if got["status"] == "ok":
            show_plan(got)
            if not got["changes"]:
                return True
            got = (setup.apply(client, operation) if write
                   else {"status": "ok", "message": "Nada foi gravado. Repita com --aplicar para gravar."})
    if got["status"] != "ok":
        print(f"  Erro: {got['error']}")
        return False
    print(f"  {got['message']}")
    if got.get("backup"):
        print(f"  Cópia do anterior: {got['backup']}")
    return True


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m exileintegration.clients",
                                     description="Cadastra, testa e remove o Gateway nos clientes de IA.")
    parser.add_argument("acao", choices=("status", "configurar", "testar", "remover", "extensao", "desinstalar"))
    parser.add_argument("cliente", nargs="?", choices=tuple(setup.CLIENTS), help="padrão: todos")
    parser.add_argument("--aplicar", action="store_true", help="grava de verdade (configurar e remover)")
    args = parser.parse_args(argv)
    if args.acao == "extensao":
        print(f"Pacote gravado em {extension.build(paths.ROOT / extension.FILE)}")
        return 0
    blocked = args.cliente in (None, "claude-desktop") and desktop_app.running()
    if args.acao == "desinstalar":
        results = setup.remove_own()
        for got in results:
            print(f"{setup.CLIENTS[got['client']]}: {got.get('message') or got['error']}")
        failed = [got["client"] for got in results if got["status"] != "ok"]
        return 0 if not failed else 3 if blocked and "claude-desktop" in failed else 1
    ok = True
    for client in [args.cliente] if args.cliente else list(setup.CLIENTS):
        print(setup.CLIENTS[client])
        ok = run(args.acao, client, args.aplicar) and ok
    return 0 if ok else 3 if blocked and args.aplicar else 1


if __name__ == "__main__":
    sys.exit(main())
