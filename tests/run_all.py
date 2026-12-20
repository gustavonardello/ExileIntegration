r"""Roda as suítes de regressão, uma por processo, e resume o resultado.

Uso, da raiz do projeto:  .\.venv\Scripts\python.exe tests\run_all.py [--rapido] [nome ...]
--rapido pula test_persistent_047.py, que leva mais de 5 minutos. Nomes filtram as suítes por trecho.
Saída de cada suíte que falhar vai para o terminal; a duração de todas fica no resumo.
"""
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SLOW = {"test_persistent_047.py"}


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    suites = sorted([*HERE.glob("unit/test_*.py"), *HERE.glob("integration/test_*.py")], key=lambda p: p.name)
    if "--rapido" in sys.argv:
        suites = [s for s in suites if s.name not in SLOW]
    if args:
        suites = [s for s in suites if any(a in s.name for a in args)]
    failed = []
    for suite in suites:
        begun = time.monotonic()
        done = subprocess.run([sys.executable, str(suite)], cwd=str(suite.parent), capture_output=True,
                              text=True, encoding="utf-8", errors="replace",
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        status = "ok" if done.returncode == 0 else f"FALHOU ({done.returncode})"
        print(f"{suite.parent.name}/{suite.name:<28} {status:<12} {time.monotonic() - begun:6.1f} s", flush=True)
        if done.returncode:
            failed.append(suite.name)
            print((done.stdout + done.stderr)[-3000:], flush=True)
    print(f"\n{len(suites) - len(failed)} de {len(suites)} suítes passaram." + (f" Falhas: {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
