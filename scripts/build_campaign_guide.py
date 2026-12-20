"""Gera campaign_guide.json de uma cópia local do Guia do Exilado.

Uso: python scripts/build_campaign_guide.py PASTA_DO_GUIA
O caminho normal é "python -m exileintegration.data_sources atualizar guia", que confere e guarda cópia.
"""
import json
import sys
from pathlib import Path

from exileintegration.data_sources.guide import OUT, build  # noqa: F401  (usados também pelos testes)

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    OUT.write_text(json.dumps(build(Path(sys.argv[1])), ensure_ascii=False, indent=1) + "\n",
                   encoding="utf-8", newline="\n")
