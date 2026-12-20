r"""Confere o que iria para um repositório público. Só leitura; não cria repositório nem publica.

Uso, da raiz do projeto:  .\.venv\Scripts\python.exe scripts\check_publication.py [--lista]
Usa o .gitignore para saber quais arquivos sairiam e falha se achar segredo, caminho de usuário, e-mail, nome
de personagem (do histórico e das builds locais), arquivo proibido ou link quebrado. Outros nomes a procurar,
um por linha, podem ficar em config/private_names.txt, que não é publicado. Os nomes achados não são mostrados.
"""
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = ("LICENSE", "THIRD_PARTY_NOTICES.md", "README.md", "docs/PRIVACIDADE.md")
# Conferido à parte do .gitignore: uma regra apagada por engano, ou um git add -f, também é barrado.
FORBIDDEN = re.compile(r"^(?:config|data|evidence|poc|tools|\.venv[^/]*)/|(?:^|/)(?:game_names\.json|extractor\.py|build_pob\.json|"
                       r"build_stages\.json|Client\.txt|\.env)$|\.(?:db|sqlite|jsonl|log|stackdump|pem|key)$|\.bak-", re.I)
PATTERNS = {
    "segredo": re.compile(r"sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{20,}|AKIA[0-9A-Z]{16}|"
                          r"-----BEGIN [A-Z ]*PRIVATE KEY|\beyJ[\w-]{20,}\.[\w-]{10,}|POESESSID\W{1,4}[0-9a-f]{32}", re.I),
    "caminho de usuário": re.compile(r"(?i)\b[a-z]:[\\/]+users[\\/]+(?!public\b|default\b)[\w.-]+"),
    "e-mail": re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}\b", re.I),
}
EXAMPLES = re.compile(r"(?i)[\\/]users[\\/]+(?:ana|exemplo|usuario)\b|@(?:exemplo|example)\.")
LINK = re.compile(r"\]\((?!https?://|#|mailto:)([^)#\s]+)")


def published(root: Path) -> list[str]:
    """Arquivos rastreados ou que "git add ." incluiria. Sem repositório, usa um índice temporário fora do projeto."""
    with tempfile.TemporaryDirectory() as folder:
        command = ["git", "-C", str(root)]
        if not (root / ".git").exists():
            git_dir = str(Path(folder) / "git")
            subprocess.run(["git", "init", "-q", "--bare", git_dir], check=True, capture_output=True)
            command = ["git", f"--git-dir={git_dir}", f"--work-tree={root}"]
        done = subprocess.run([*command, "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=root,
                              check=True, capture_output=True)
    return sorted({name for name in done.stdout.decode("utf-8").split("\0") if name and (root / name).is_file()})


def private_names(root: Path) -> set[str]:
    found = {os.environ.get("EXILE_CHARACTER", "")}
    history = root / "data/history.db"
    if history.is_file():
        with closing(sqlite3.connect(history.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            found |= {row[0] for row in db.execute("SELECT DISTINCT character FROM events WHERE character IS NOT NULL")}
    for path in (root / "config").glob("build.json*"):
        try:
            found.add(str(json.loads(path.read_text(encoding="utf-8")).get("character") or ""))
        except (OSError, ValueError, AttributeError):
            pass
    extra = root / "config/private_names.txt"
    if extra.is_file():
        found |= set(extra.read_text(encoding="utf-8-sig").splitlines())
    return {name.strip() for name in found if len(name.strip()) > 2}


def problems(root: Path, files: list[str], names: set[str]) -> list[str]:
    out = [f"{name}: falta este arquivo" for name in REQUIRED if name not in files]
    patterns = dict(PATTERNS)
    if names:
        patterns["nome privado"] = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(names))) + r")(?!\w)", re.I)
    for name in files:
        if FORBIDDEN.search(name):
            out.append(f"{name}: não deve ser publicado")
        if names and patterns["nome privado"].search(name):
            out.append("um nome de arquivo contém um nome privado")
        text = (root / name).read_bytes().decode("utf-8", errors="replace")
        for number, line in enumerate(text.splitlines(), 1):
            for label, pattern in patterns.items():
                if any(label in ("segredo", "nome privado") or not EXAMPLES.search(m.group()) for m in pattern.finditer(line)):
                    out.append(f"{name}:{number}: {label}")
        if name.endswith(".md"):
            for target in LINK.findall(text):
                path = os.path.normpath(os.path.join(os.path.dirname(name), target)).replace("\\", "/")
                if path not in files:
                    out.append(f"{name}: link para {target}, que não é publicado")
    return out


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    try:
        files = published(ROOT)
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"Não foi possível listar os arquivos com o git ({type(exc).__name__}).", file=sys.stderr)
        return 2
    if "--lista" in sys.argv:
        print("\n".join(files) + "\n")
    names = private_names(ROOT)
    found = problems(ROOT, files, names)
    print("\n".join(found) if found else "Nenhum problema encontrado.")
    print(f"{len(files)} arquivos, {sum((ROOT / f).stat().st_size for f in files) / 1e6:.1f} MB; "
          f"{len(names)} nome(s) privado(s) procurado(s); {len(found)} problema(s).")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
