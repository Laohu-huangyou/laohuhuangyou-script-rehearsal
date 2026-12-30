"""Black-box tests start fresh Python processes with a disposable home."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
NAME = "laohuhuangyou-script-rehearsal"
SCRIPT = ROOT / NAME / "scripts/memory.py"
spec = importlib.util.spec_from_file_location("memory", SCRIPT)
memory = importlib.util.module_from_spec(spec)
spec.loader.exec_module(memory)


def obs(signal="help", scope="幽默", strategy="问反差", key="起手"):
    return dict(scope=scope, key=key, signal=signal, strategy=strategy,
                media="text", evidence="回应中出现具体动作")


class Rehearsal(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.home = Path(t.name)
        self.script = SCRIPT

    def call(self, op, profile="default", fail=None, **fields):
        env = dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home))
        p = subprocess.run([sys.executable, "-B", str(self.script), "--profile", profile],
                           input=json.dumps(dict(fields, op=op)), text=True,
                           capture_output=True, env=env, timeout=8)
        self.assertEqual(p.returncode, int(bool(fail)), p.stderr + p.stdout)
        data = json.loads(p.stdout)
        self.assertEqual(data.get("error"), fail)
        return data

    def start(self, scene="幽默"):
        self.call("consent", mode="on")
        self.sid = self.call("begin", doc="测试甲", scene=scene)["current"]["sid"]

    def record(self, signal="help"):
        self.call("save", sid=self.sid, observations=[obs(signal)],
                  progress=dict(phase="waiting", rounds=3, target=3, start=1, end=5))

    def finish(self):
        self.call("finish", sid=self.sid, advance="confirmed")

    def guide(self, scene="幽默"):
        return self.call("plan", scene=scene)["guidance"]

    def test_first_use_and_decline(self):
        self.assertEqual(self.call("status"), {"mode":"ask"})
        self.call("begin", scene="幽默", doc="甲", fail="disabled")
        self.call("consent", mode="off")
        self.assertEqual(self.call("status"), {"mode":"off"})
        self.assertEqual(self.call("view")["profile"], [])

    def test_second_session_and_isolation(self):
        self.start()
        self.call("correct", observations=[obs("confirm")])
        self.record()
        self.finish()
        result = self.call("begin", doc="测试乙", scene="幽默")
        self.assertEqual(result["guidance"][0]["level"], "confirmed")
        self.assertEqual(len(result["recent"]), 1)
        self.assertEqual(self.call("status", profile="other"), {"mode":"ask"})

    def test_single_session_no_overfit(self):
        self.start()
        for _ in range(4):
            self.record()
        self.finish()
        self.assertEqual(self.guide()[0]["level"], "tentative")
        self.assertEqual(self.guide()[0]["sessions"], 1)

    def test_stability_then_counterevidence(self):
        for _ in range(3):
            self.start()
            self.record()
            self.finish()
        self.assertEqual(self.guide()[0]["level"], "stable")
        self.start()
        self.record("hurt")
        self.assertEqual(self.guide()[0]["level"], "tentative")
        self.assertEqual(self.guide()[0]["signal"], "hurt")

    def test_correction_and_forget(self):
        self.start()
        self.record()
        self.call("correct", observations=[obs("avoid")])
        self.record()
        self.assertEqual(self.guide()[0]["signal"], "avoid")
        self.call("correct", observations=[obs("confirm", strategy="解释因果")])
        self.assertEqual(self.guide()[0]["strategy"], "解释因果")
        self.call("forget", last=True)
        self.assertEqual(self.guide(), [])
        self.assertEqual(self.call("view")["history"], [])

    def test_scene(self):
        self.start()
        self.call("correct", observations=[obs("confirm"), obs("confirm","严肃","核对事实")])
        self.assertEqual(self.guide("严肃")[0]["strategy"], "核对事实")
        self.assertEqual(self.guide()[0]["strategy"], "问反差")
        self.assertEqual(self.guide("教程"), [])

    def test_checkpoint_and_confirmation(self):
        self.start()
        self.call("save", sid=self.sid, progress=dict(phase="prepare", target=3, rounds=1, end=5))
        self.assertEqual(self.call("status")["current"]["rounds"], 1)
        self.call("finish", sid=self.sid, advance="confirmed", fail="need_confirmation")
        self.record()
        self.call("begin", scene="教程", doc="乙", fail="unfinished")
        self.call("save", sid=self.sid, progress={"take":2}, fail="need_confirmation")
        self.assertEqual(self.call("status")["current"]["phase"], "waiting")
        self.call("save", sid=self.sid, advance="confirmed",
                  progress=dict(phase="prepare", take=2, start=6, end=9, rounds=0, target=2))
        self.assertEqual(self.call("status")["current"]["start"], 6)

    def test_pause_view_clear(self):
        self.start()
        self.record()
        self.call("consent", mode="paused")
        self.assertEqual(self.call("plan", scene="幽默"), {"mode":"paused"})
        self.call("save", sid=self.sid, fail="disabled")
        self.assertEqual(len(self.call("view")["profile"]), 1)
        self.call("consent", mode="on")
        self.assertEqual(len(self.guide()), 1)
        self.call("clear")
        self.assertEqual(self.call("view"), dict(mode="off", current=None, profile=[], history=[]))

    def test_drop_and_old_session(self):
        self.start()
        self.record()
        self.finish()
        old = self.sid
        self.start()
        self.record("hurt")
        self.call("save", sid=old, fail="session_mismatch")
        self.call("drop", sid=self.sid)
        self.assertEqual(self.guide()[0]["signal"], "help")
        self.assertIsNone(self.call("status")["current"])

    def test_export_restore_and_invalid_input(self):
        self.start()
        self.record()
        f = self.call("export")["file"]
        self.call("clear")
        self.call("restore", file=f, fail="confirm_replace")
        self.assertEqual(self.call("restore", file=f, replace=True)["mode"], "paused")
        self.call("consent", mode="on")
        Path(f).write_text('{"version":2}')
        self.call("restore", file=f, replace=True, fail="invalid")
        self.assertEqual(self.guide()[0]["signal"], "help")
        self.call("save", sid=self.sid, observations=[dict(obs(), script="隐私原文")], fail="invalid")
        self.assertNotIn("隐私原文", Path(self.call("export")["file"]).read_text())
        self.call("status", profile="../bad", fail="invalid")

    def test_upgrade_and_package(self):
        self.start()
        self.record()
        install = self.home / "install"
        shutil.copytree(ROOT / NAME, install / NAME)
        shutil.rmtree(install)
        with zipfile.ZipFile(ROOT / "口播陪练.zip") as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(set(z.namelist()), {NAME + "/" + x for x in
                             ("SKILL.md","learning-rules.md","agents/openai.yaml","scripts/memory.py")})
            for f in z.namelist():
                self.assertEqual(z.read(f), (ROOT/f).read_bytes())
                for marker in ("/Users/","隐私原文","测试讲述者","测试甲","口播陪练评测报告","coach-synthetic-"):
                    self.assertNotIn(marker.encode(), z.read(f))
                self.assertNotIn(self.sid.encode(), z.read(f))
            z.extractall(install)
        self.script = install/NAME/"scripts/memory.py"
        self.assertEqual(self.call("status")["current"]["sid"], self.sid)
        self.assertEqual(self.guide()[0]["strategy"], "问反差")

    @unittest.skipIf(os.name != "posix" or os.geteuid() == 0, "POSIX non-root")
    def test_readonly(self):
        self.home.chmod(0o500)
        try:
            self.assertEqual(self.call("status", fail="storage_unavailable")["fallback"], "session_only")
        finally:
            self.home.chmod(0o700)

    def test_age_capacity_and_history(self):
        # Controlled clock to exercise aging, with real SQLite transactions.
        store = self.home/NAME/"tester"
        def op(cmd, day=1000, **kwargs):
            return memory.execute(store, dict(op=cmd, **kwargs), day)
        op("consent",mode="on")
        for i in range(35):
            sid=op("begin",doc="甲",scene="幽默")["current"]["sid"]
            op("save",sid=sid,progress={"phase":"waiting"},
               observations=[obs(key=str(i*8+j)) for j in range(8)])
            op("finish",sid=sid,advance="confirmed")
        view=op("view")
        self.assertEqual((len(view["profile"]),len(view["history"])),(240,30))
        self.assertEqual(op("plan",1091,scene="幽默")["guidance"],[])
        self.assertEqual(op("view",1181)["profile"],[])
        self.assertEqual(op("view",1366)["history"],[])

    def test_temporary_and_blank_review(self):
        self.start()
        self.call("save", sid=self.sid, progress={"temporary":"这一遍想轻松点","phase":"waiting"})
        self.finish()
        self.assertEqual(self.guide(), [])
        view=self.call("view")
        self.assertFalse(view["current"]["temporary"])
        self.assertEqual(view["history"][0]["lessons"], [])

    def test_skip_retake_and_review(self):
        self.start()
        self.record()
        self.call("save", sid=self.sid, progress={"phase":"prepare","rounds":0})
        self.assertEqual(self.call("status")["current"]["take"], 1)
        self.call("save", sid=self.sid, advance="skip", progress={"take":2}, fail="record_skip")
        self.call("save", sid=self.sid, advance="skip",
                  progress=dict(take=2, start=6, end=8, skipped=[[1,5]], phase="waiting"))
        self.call("save", sid=self.sid, progress={"take":1}, fail="stale_take")
        self.finish()
        self.assertEqual(self.call("view")["current"]["skipped"], [[1,5]])
        self.call("forget",key="起手")
        self.assertEqual(self.call("view")["history"][0]["lessons"], [])

    def test_revoked_and_malformed(self):
        self.start()
        self.call("save",sid=self.sid,observations=[obs("confirm")],fail="use_correct_for_explicit")
        self.assertEqual(self.guide(), [])
        self.call("consent",mode="off")
        self.call("correct",observations=[obs("confirm")],fail="disabled")
        self.assertNotIn("current",self.call("status"))

    def test_import_review(self):
        r=dict(approved=True,source="ab1234567890eeff",observations=[obs()])
        self.call("import_review",fail="disabled",**r)
        self.call("consent",mode="on")
        for _ in range(3):
            self.call("import_review",**r)
        self.assertEqual(self.guide()[0]["sessions"],1)
        self.assertIsNone(self.call("status")["current"])
        self.assertEqual(self.guide()[0]["level"],"tentative")

    @unittest.skipIf(os.name != "posix" or os.getuid()==0, "POSIX non-root")
    def test_existing_readonly_database(self):
        self.start()
        self.record()
        db=self.home/".local"/"share"/NAME/"default"/"private.sqlite3"
        db.chmod(0o400)
        try:
            self.assertEqual(self.call("status",fail="storage_unavailable")["retry"],"request_storage_permission")
            self.assertEqual(self.guide()[0]["signal"],"help")
        finally:
            db.chmod(0o600)
        self.assertEqual(self.call("status")["current"]["sid"],self.sid)

    def test_portable(self):
        text=(ROOT/"口播陪练-直接上传版.txt").read_text()
        self.assertNotIn("scripts/memory.py",text)
        self.assertIn("口播陪练便携档案",text)
        self.assertIn("现在开拍",text)
        self.assertNotIn("测试甲",text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
