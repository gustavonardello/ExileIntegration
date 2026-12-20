"""Check closed child stderr logs, retention, byte cap and basic redaction."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import support  # noqa: E402  (src/, scripts/ e pastas de testes no sys.path)

import tempfile

from exileintegration.diagnostics import child_logs as gateway

with tempfile.TemporaryDirectory(dir=support.ROOT / "evidence") as directory:
    gateway.child_log_dir = lambda: Path(directory)
    for _ in range(10):
        with gateway.child_stderr_log() as output:
            output.write(b"x" * (gateway.CHILD_LOG_LIMIT + 1000))
            output.write(b"\nBearer abcdef123456\npassword=example-secret\n")
        assert output.closed
    files = list(Path(directory).glob("child-*.log"))
    assert len(files) == gateway.CHILD_LOG_KEEP
    assert max(path.stat().st_size for path in files) <= gateway.CHILD_LOG_LIMIT
    assert all(b"abcdef123456" not in path.read_bytes() and b"example-secret" not in path.read_bytes()
               for path in files)
    print({"files": len(files), "max_bytes": max(path.stat().st_size for path in files),
           "handles_closed": True, "secrets_redacted": True})
