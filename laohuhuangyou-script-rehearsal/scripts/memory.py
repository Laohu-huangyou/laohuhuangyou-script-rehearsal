"""Private rehearsal memory. Python 3.9+, stdin JSON, no network dependencies."""
import argparse
import json
import os
import re
import secrets
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path.home() / ".local" / "share" / "laohuhuangyou-script-rehearsal"
VERSION = 1
DAY = 86400
MODES = ("ask", "on", "off", "paused")
PHASES = ("overview", "prepare", "waiting", "done")
SIGNALS = ("confirm", "avoid", "help", "hurt")
MEDIA = ("text", "transcript", "audio", "video")


def require(ok, reason="invalid"):
    if not ok:
        raise ValueError(reason)


def label(x, size=24):
    require(isinstance(x, str) and 0 < len(x) <= size and x.isprintable() and x.strip() == x)
    return x


def num(x, high=1000000):
    require(type(x) is int and 0 <= x <= high)
    return x


def exact(x, fields):
    require(isinstance(x, dict) and set(x) == set(fields.split()))


def fresh():
    return dict(version=VERSION, mode="ask", current=None, events=[], history=[])


def check_event(e, now):
    exact(e, "scope key strategy signal evidence media sid day")
    label(e["key"])
    label(e["scope"])
    label(e["strategy"], 56)
    label(e["evidence"], 48)
    require(e["signal"] in SIGNALS and e["media"] in MEDIA)
    require(re.fullmatch("[a-f0-9]{16}", label(e["sid"])))
    num(e["day"], now)


def check_session(c):
    exact(c, "sid scene doc phase take start end rounds target skipped temporary")
    require(re.fullmatch("[a-f0-9]{16}", label(c["sid"])))
    label(c["scene"])
    label(c["doc"], 40)
    require(c["phase"] in PHASES and num(c["take"]) >= 1)
    require(1 <= num(c["start"]) <= num(c["end"]))
    require(num(c["rounds"], 3) <= num(c["target"], 3))
    require(type(c["skipped"]) is list and len(c["skipped"]) <= 100)
    for pair in c["skipped"]:
        require(type(pair) is list and len(pair) == 2 and 1 <= num(pair[0]) <= num(pair[1]))
    if c["temporary"]:
        label(c["temporary"], 64)
    else:
        require(c["temporary"] == "")


def validate(s, now):
    exact(s, "version mode current events history")
    require(type(s["version"]) is int and s["version"] == VERSION and s["mode"] in MODES)
    if s["current"] is not None:
        check_session(s["current"])
    require(type(s["events"]) is list and len(s["events"]) <= 240)
    for e in s["events"]:
        check_event(e, now)
    require(type(s["history"]) is list and len(s["history"]) <= 30)
    for h in s["history"]:
        exact(h, "day scene takes sid")
        label(h["scene"])
        num(h["day"], now)
        num(h["takes"])
        require(re.fullmatch("[a-f0-9]{16}", label(h["sid"])))


def compact(s, now):
    # Keep a bounded number of independent observations per preference.
    keep, counts = [], {}
    for e in reversed(s["events"]):
        k = (e["scope"], e["key"])
        explicit = e["signal"] in ("confirm", "avoid")
        if not explicit and (now - e["day"] > 180 or counts.get(k, 0) >= 8):
            continue
        counts[k] = counts.get(k, 0) + 1
        keep.append(e)
    # Observations age out first. Keep explicit instructions ahead of hypotheses.
    keep.sort(key=lambda e: e["signal"] in ("confirm", "avoid"), reverse=True)
    retained = {id(e) for e in keep[:240]}
    s["events"] = [e for e in s["events"] if id(e) in retained]
    s["history"] = [h for h in s["history"] if now - h["day"] <= 365][-30:]


def plan(s, scene, now, inspect=False):
    groups = {}
    for e in s["events"]:
        if inspect or e["scope"] in ("*", scene):
            groups.setdefault((e["scope"], e["key"]), []).append(e)
    result = []
    for (scope, key), group in groups.items():
        last = group[-1]
        direct = last["signal"] in ("confirm", "avoid")
        # Recent conflicting results break a streak. One vote per session.
        streak = []
        for e in reversed(group):
            if (e["signal"], e["strategy"]) != (last["signal"], last["strategy"]):
                break
            if not direct and now - e["day"] > 90:
                break
            streak.append(e["sid"])
        hits = len(set(streak))
        if direct:
            level = "confirmed"
        elif not hits:
            if not inspect:
                continue
            level = "stale"
        elif hits >= 3:
            level = "stable"
        else:
            level = "tentative"
        result.append(dict(scope=scope, key=key, strategy=last["strategy"],
                           signal=last["signal"], evidence=last["evidence"], media=last["media"],
                           day=last["day"], level=level, sessions=hits))
    result.sort(key=lambda x: ({"confirmed":3, "stable":2, "tentative":1, "stale":0}[x["level"]],
                               x["scope"] != "*", x["day"]), reverse=True)
    if inspect:
        return result
    # A general explicit veto must not disappear behind a more specific suggestion.
    vetoes = [x for x in result if x["signal"] == "avoid"]
    chosen = {}
    for row in result:
        chosen.setdefault(row["key"], row)
    return vetoes + [x for x in list(chosen.values()) if x["signal"] != "avoid"][:12]


def apply(s, r, now):
    op = r["op"]
    if op == "consent":
        require(r["mode"] in ("on", "off", "paused"))
        if r["mode"] == "paused":
            require(s["mode"] in ("on","paused"), "disabled")
        s["mode"] = r["mode"]
    elif op == "clear":
        s = fresh()
        s["mode"] = "off"
    elif op == "forget":
        events = s["events"]
        if r.get("last") is True:
            require(bool(events), "empty")
            key, scope = events[-1]["key"], events[-1]["scope"]
        else:
            key, scope = label(r["key"]), r.get("scope")
        s["events"] = [e for e in events if not
                       (e["key"] == key and scope in (None, e["scope"]))]
        if s["current"]:
            s["current"]["temporary"] = ""
    elif op == "drop":
        c = s["current"]
        require(c and c["sid"] == r["sid"], "session_mismatch")
        for k in ("events", "history"):
            s[k] = [e for e in s[k] if e["sid"] != c["sid"]]
        s["current"] = None
    elif op == "begin":
        require(s["mode"] == "on", "disabled")
        old = s["current"]
        if old and old["phase"] != "done":
            require(r.get("replace") == old["sid"], "unfinished")
        s["current"] = dict(sid=secrets.token_hex(8), scene=label(r["scene"]),
                            doc=label(r["doc"], 40), phase="overview", take=1,
                            start=1, end=1, rounds=0, target=0, skipped=[], temporary="")
    elif op in ("save", "finish", "correct", "import_review"):
        c = s["current"]
        if op == "import_review":
            require(s["mode"] == "on", "disabled")
            require(r.get("approved") is True and r.get("observations"), "approval_required")
            # Preserve the source session ID on retries, without changing live progress.
            source = label(r["source"])
            require(re.fullmatch("[a-f0-9]{16}", source))
            require(not c or source != c["sid"], "session_mismatch")
            if any(e["sid"] == source for e in s["events"]):
                return s
            c = {"sid":source}
        elif op == "correct":
            require(s["mode"] in ("on", "paused"), "disabled")
        else:
            require(s["mode"] == "on", "disabled")
            require(c and c["sid"] == r["sid"] and c["phase"] != "done", "session_mismatch")
            changes = r.get("progress", {})
            require(type(changes) is dict and set(changes) <=
                    set("phase take start end rounds target skipped temporary".split()))
            require(changes.get("phase") != "done")
            require(num(changes.get("take", c["take"])) >= c["take"], "stale_take")
            if changes.get("take", c["take"]) > c["take"]:
                require(r.get("advance") in ("confirmed", "skip"), "need_confirmation")
                require(changes["take"] == c["take"] + 1)
                if r["advance"] == "confirmed":
                    require(c["phase"] == "waiting", "not_waiting")
                else:
                    require([c["start"],c["end"]] in changes.get("skipped", []), "record_skip")
            if op == "finish":
                require(c["phase"] == "waiting" and r.get("advance") == "confirmed"
                        and "take" not in changes, "need_confirmation")
            c.update(changes)
            check_session(c)
        observations = r.get("observations", [])
        require(type(observations) is list and len(observations) <= 12)
        for obs in observations:
            exact(obs, "scope key strategy signal evidence media")
            e = dict(obs, sid=c["sid"] if op != "correct" else secrets.token_hex(8), day=now)
            check_event(e, now)
            direct = e["signal"] in ("confirm", "avoid")
            require(direct == (op == "correct"), "use_correct_for_explicit")
            if direct and c:
                c["temporary"] = ""
            # Scope may vary inside a mixed-genre script.
            def matches(old):
                return old["key"] == e["key"] and old["scope"] == e["scope"]
            if not direct and any(matches(x) and x["signal"] in ("confirm", "avoid")
                                  for x in s["events"]):
                continue
            s["events"] = [x for x in s["events"] if not
                           (matches(x) and (direct or x["sid"] == e["sid"]))]
            s["events"].append(e)
        if op == "finish":
            c.update(phase="done", temporary="")
            s["history"].append(dict(sid=c["sid"], scene=c["scene"], day=now, takes=c["take"]))
    else:
        require(op in ("status", "view", "plan", "export"), "unknown_op")
    compact(s, now)
    validate(s, now)
    return s


def execute(root, r, now):
    op = r["op"]
    require(op in "status view plan begin save finish correct import_review forget drop clear consent export restore".split())
    require(not root.parent.is_symlink(), "unsafe_path")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(not root.is_symlink(), "unsafe_path")
    if os.name == "posix":
        require(root.parent.stat().st_uid == os.getuid() and not root.parent.stat().st_mode & 0o022, "permissions")
        require(root.stat().st_uid == os.getuid() and not root.stat().st_mode & 0o077, "permissions")
    db = root / "private.sqlite3"
    require(not db.is_symlink(), "unsafe_path")
    if not db.exists():
        try:
            db.touch(mode=0o600, exist_ok=False)
        except FileExistsError:
            require(not db.is_symlink(), "unsafe_path")
    if os.name == "posix":
        require(db.stat().st_uid == os.getuid() and not db.stat().st_mode & 0o077, "permissions")
    conn = sqlite3.connect(str(db), timeout=3)
    try:
        with conn:
            conn.execute("PRAGMA secure_delete=ON")
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY, payload TEXT)")
            row = conn.execute("SELECT payload FROM state WHERE id=1").fetchone()
            s = json.loads(row[0]) if row else fresh()
            validate(s, now)
            if op == "status" and row and s["mode"] in ("ask", "on"):
                # Read access can succeed inside a sandbox even if the SQLite
                # journal cannot be written. Test the actual database and roll back.
                conn.execute("SAVEPOINT probe")
                conn.execute("UPDATE state SET payload = ? WHERE id=1", ("{}",))
                conn.execute("ROLLBACK TO probe")
                conn.execute("RELEASE probe")
            if op == "restore":
                require(r.get("replace") is True, "confirm_replace")
                path = Path(r["file"]).expanduser()
                require(path.is_absolute() and path.stat().st_size <= 512000)
                s = json.loads(path.read_text(encoding="utf8"))
                validate(s, now)
                s["mode"] = "paused"
                compact(s, now)
            else:
                s = apply(s, r, now)
            if op == "export":
                file = root / ("backup-" + secrets.token_hex(6) + ".json")
                fd = os.open(file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                with os.fdopen(fd, "w", encoding="utf8") as out:
                    json.dump(s, out, ensure_ascii=False, indent=2)
                return {"file": str(file)}
            new = json.dumps(s, ensure_ascii=False)
            if not row or row[0] != new:
                conn.execute("INSERT OR REPLACE INTO state VALUES (1,?)", (new,))
            result = {"mode":s["mode"]}
            if op == "view":
                history = [dict(h, lessons=[e for e in s["events"] if e["sid"] == h["sid"]])
                           for h in s["history"]]
                result.update(profile=plan(s, "*", now, True), history=history, current=s["current"])
            elif s["mode"] == "on":
                if op in ("status","begin","plan","save","finish"):
                    result["current"] = s["current"]
                if op in ("begin","plan"):
                    scene = label(r["scene"])
                    result["guidance"] = plan(s, scene, now)
                    result["recent"] = [h for h in s["history"] if h["scene"] == scene][-3:]
            return result
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", default="default")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        require(re.fullmatch("[a-z0-9_-]{1,32}", args.profile))
        raw = sys.stdin.buffer.read(32769)
        require(len(raw) <= 32768)
        req = json.loads(raw.decode("utf8"))
        require(type(req) is dict and len(json.dumps(req, ensure_ascii=False)) <= 32000)
        result = execute(ROOT / args.profile, req, int(time.time() // DAY))
    except (sqlite3.Error, OSError):
        result = {"error":"storage_unavailable", "retry":"request_storage_permission", "fallback":"session_only"}
    except (KeyError, ValueError, TypeError, AttributeError, RecursionError) as exc:
        code = str(exc) if type(exc) is ValueError and re.fullmatch("[a-z_]+", str(exc)) else "invalid"
        result = {"error":code}
        if code in ("permissions", "unsafe_path"):
            result["fallback"] = "session_only"
    print(json.dumps(result, ensure_ascii=False))
    return int("error" in result)


if __name__ == "__main__":
    sys.exit(main())
