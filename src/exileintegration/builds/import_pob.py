"""Grava build_pob.json a partir de uma build exportada do Path of Building 2.

Uso: python -m exileintegration.builds.import_pob ARQUIVO [--nome "Nome da build"] [--substituir]
ARQUIVO tem o código de exportação (Exportar > Gerar) ou o XML da build; "-" lê da entrada padrão.
Não acessa nenhum site: links do pobb.in precisam ser abertos e copiados à mão.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from exileintegration.builds.config import build_path
from exileintegration.builds.pob import FILE, PobInvalid, convert, load_tree


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    args, name = sys.argv[1:], None
    if "--nome" in args:
        i = args.index("--nome")
        name = args[i + 1] if i + 1 < len(args) else None
        del args[i:i + 2]
    replace = "--substituir" in args
    args = [a for a in args if a != "--substituir"]
    if len(args) != 1 or (name is not None and not name.strip()):
        raise SystemExit(__doc__)
    out = build_path().with_name(FILE)
    if out.exists() and not replace:
        raise SystemExit(f"{FILE} já existe; use --substituir para trocá-lo")
    text = sys.stdin.read() if args[0] == "-" else Path(args[0]).read_text(encoding="utf-8-sig")
    imported = {"source": "Path of Building 2", "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if name:
        imported["name"] = name.strip()
    try:
        plan = convert(text, load_tree(), imported)
    except PobInvalid as exc:
        raise SystemExit(f"Build não importada: {exc}.")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(plan, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    unknown = sum(t["unknown_nodes"] for t in plan["trees"])
    if unknown:
        print(f"Aviso: {unknown} passivas não estão na base local e ficaram só fora dos nomes")
    meta = plan["meta"]
    print(f"{plan['name']}: {meta['class'] or '?'} / {meta['ascendancy'] or 'sem ascendência'}, "
          f"{len(plan['skill_sets'])} conjunto(s) de gemas e {len(plan['trees'])} árvore(s) gravados em {FILE}")


if __name__ == "__main__":
    main()
