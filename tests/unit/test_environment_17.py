"""Etapa 17: verificador do ambiente, lista de versões fixadas e integridade da cópia do POE2-MCP."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import support  # noqa: E402  (src/ no sys.path)

import contextlib
import io
import json
import re
import tempfile
import tomllib
from importlib import metadata

from exileintegration.diagnostics import environment as env


def test_lock():
    text = env.REQUIREMENTS.read_text(encoding="utf-8")
    wanted = env.pinned(env.REQUIREMENTS)
    assert len(wanted) == len(re.findall(r"--hash=sha256:[0-9a-f]{64}$", text, re.MULTILINE)) > 50
    project = tomllib.loads((support.ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    for line in [*project["dependencies"], *project["optional-dependencies"]["desktop"]]:
        name, version = line.split("==")
        assert wanted[name] == version, line


def test_notices():
    notices = (support.ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    for name, version in env.pinned(env.REQUIREMENTS).items():
        assert f"| {name} | {version} |" in notices, name


def test_packages(folder: Path):
    lock = folder / "lista.txt"
    assert env.check_packages(lock)["state"] == "error"
    current = metadata.version("mcp")
    for line, state in ((f"mcp=={current} \\", "ok"), ("mcp==0.0.1", "warning"), ("pacote-inexistente==1.0", "error")):
        lock.write_text("# comentário\n" + line + "\n", encoding="utf-8")
        assert env.check_packages(lock)["state"] == state, line


def test_poe2(folder: Path):
    runtime, manifest = folder / "runtime", folder / "manifest.json"
    assert env.check_poe2(runtime, manifest)["state"] == "error"
    (runtime / "src" / "__pycache__").mkdir(parents=True)
    (runtime / "data").mkdir()
    code = runtime / "src" / "a.py"
    code.write_text("1", encoding="utf-8")
    assert env.check_poe2(runtime, manifest)["state"] == "error"
    files = {n: env.digest(p) for n, p in env.runtime_files(runtime).items()}
    manifest.write_text(json.dumps({"data_release": "x", "files": files}), encoding="utf-8")
    # O que o servidor cria ao rodar não conta como alteração.
    (runtime / "src" / "__pycache__" / "a.pyc").write_text("x", encoding="utf-8")
    (runtime / "data" / "poe2_optimizer.db").write_text("x", encoding="utf-8")
    assert env.check_poe2(runtime, manifest)["state"] == "ok"
    (runtime / "src" / "b.py").write_text("1", encoding="utf-8")
    assert env.check_poe2(runtime, manifest)["state"] == "warning"
    code.write_text("2", encoding="utf-8")
    assert "alterados 1" in env.check_poe2(runtime, manifest)["detail"]
    code.unlink()
    assert "faltam 1" in env.check_poe2(runtime, manifest)["detail"]


def test_real():
    assert {"LICENSE", "NOTICE"} <= set(json.loads(env.MANIFEST.read_text(encoding="utf-8"))["files"])
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = env.main(["--json"])
    got = json.loads(out.getvalue())
    assert code == 0 and got["status"] == "ok", got
    assert [c["name"] for c in got["checks"]] == ["Python", "Pacotes", "WebView2", "POE2-MCP"]


if __name__ == "__main__":
    test_lock()
    test_notices()
    for case in (test_packages, test_poe2):
        with tempfile.TemporaryDirectory(prefix="exile17-") as temp:
            case(Path(temp))
    test_real()
    print("ok")
