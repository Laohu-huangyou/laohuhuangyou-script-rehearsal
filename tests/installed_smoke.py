"""Validate an installed Skill with disposable test data, never the user's default profile."""
from pathlib import Path
import json
import sys
import subprocess
import os
import tempfile

name = "laohuhuangyou-script-rehearsal"
script = Path.home()/".codex"/"skills"/name/"scripts"/"memory.py"
root = Path.home()/".local"/"share"/name
if root.is_symlink():
    raise RuntimeError("unsafe data directory")
root.mkdir(mode=0o700, parents=True, exist_ok=True)
with tempfile.TemporaryDirectory(prefix="smoke-", dir=root) as folder:
    def call(op, **fields):
        out = subprocess.run([sys.executable, "-B", str(script),"--profile",Path(folder).name],
                             input=json.dumps(dict(op=op, **fields)),capture_output=True,text=True,check=True)
        return json.loads(out.stdout)
    assert call("status") == {"mode":"ask"}
    assert call("consent", mode="on")["mode"]=="on"
    call("correct",observations=[dict(scope="*",key="起手",strategy="先问原因",signal="confirm",media="text",evidence="测试")])
    assert call("plan",scene="教程")["guidance"][0]["strategy"]=="先问原因"
    f=Path(folder)/"private.sqlite3"
    if os.name=="posix":
        assert f.stat().st_mode & 0o777 == 0o600
    call("clear")
    assert not call("view")["profile"]
print("Installed Skill OK: separate processes, consent, preference, clear, cleanup",not Path(folder).exists())
