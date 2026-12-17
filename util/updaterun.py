"""PiHome's updater: installs a version and goes back if it doesn't start.

Run by the ``pihome-update`` systemd unit (``util/updates.py`` installs it and
starts it), as root, outside the app, so a version that can't start can still
be replaced. Standard library only, and it never imports PiHome's own modules:
a broken version of the app can't break the updater.

The app asks for an update by writing ``cache/update_request.json``
(``{"target": <sha>, "label", "reason", "at"}``), then starting the unit. This:

1. refuses if the checkout has local edits to tracked files;
2. remembers the running commit as the last good one;
3. fast-forwards to the target (fetching it first if needed);
4. installs requirements.txt when it changed;
5. restarts PiHome and waits for it to say it's healthy
   (``cache/update_health.json``, written a minute into a normal start);
6. if it doesn't (it crashed, kept crashing into Safe start, or never got
   there), goes back to the last good commit, skips that version from then on,
   and restarts PiHome again.

Every outcome is written to ``cache/update_result.json`` for the app to show.
"""

import json
import os
import subprocess
import sys
import time

REQUEST = "cache/update_request.json"
RESULT = "cache/update_result.json"
STATE = "cache/update_state.json"      # {"last_good", "skip": [...]}
HEALTH = "cache/update_health.json"    # written by the app: {"version", "safe", "at"}
GUARD = "cache/startup_guard.json"     # util/startup.py's crash marker
SAFE_NEXT = "cache/startup_safe_next"
LOG = "cache/update.log"

WATCH_S = 420       # a Pi 3 takes ~30 s to start and reports healthy a minute later;
                    # two crashes and a Safe start fit in this too
POLL_S = 5


def _read(path):
    try:
        with open(path) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return None
    except Exception:
        return {}


def _write(path, data):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def _remove(path):
    try:
        os.remove(path)
    except Exception:
        pass


def _run(cmd, timeout=120):
    """(ok, output) for a command."""
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
        return p.returncode == 0, p.stdout.decode("utf-8", "replace").strip()
    except Exception as e:
        return False, str(e)


class Updater:
    """One run. Every outside effect goes through a method a test can replace."""

    def __init__(self, repo, clock=time.time, sleep=time.sleep, watch_s=WATCH_S, poll_s=POLL_S):
        self.repo = repo
        self.clock, self.sleep = clock, sleep
        self.watch_s, self.poll_s = watch_s, poll_s

    # ── outside effects ──
    def path(self, rel):
        return os.path.join(self.repo, rel)

    def git(self, *args, timeout=120):
        return _run(["git", "-c", "safe.directory=*", "-C", self.repo] + list(args), timeout=timeout)

    def pip(self):
        cmd = [sys.executable, "-m", "pip", "install", "-r", self.path("requirements.txt")]
        if sys.platform.startswith("linux"):
            cmd.append("--break-system-packages")
        return _run(cmd, timeout=1800)

    def restart_pihome(self):
        return _run(["systemctl", "restart", "pihome"], timeout=60)

    def log(self, text):
        line = "%s %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), text)
        print(line, flush=True)
        try:
            os.makedirs(os.path.dirname(self.path(LOG)), exist_ok=True)
            with open(self.path(LOG), "a") as f:
                f.write(line + "\n")
        except Exception:
            pass

    # ── helpers ──
    def head(self):
        ok, out = self.git("rev-parse", "HEAD")
        return out if ok else ""

    def dirty(self):
        ok, out = self.git("status", "--porcelain", "--untracked-files=no")
        return (not ok) or bool(out.strip())

    def has_commit(self, sha):
        return self.git("cat-file", "-e", sha + "^{commit}")[0]

    def state(self):
        st = _read(self.path(STATE)) or {}
        st.setdefault("skip", [])
        return st

    def result(self, **data):
        data.setdefault("ok", False)
        data["at"] = self.clock()
        data["seen"] = False
        _write(self.path(RESULT), data)
        self.log("result: %s" % json.dumps(data))
        return data

    def healthy(self, target):
        """True when the new version reported a normal start, False when it
        reported a Safe start (it crashed twice), None while nothing yet."""
        h = _read(self.path(HEALTH))
        if not h or h.get("version") != target:
            return None
        return not h.get("safe")

    # ── the run ──
    def run(self):
        """Handle requests until none is left (one may arrive while it works)."""
        out = None
        for _ in range(5):
            req = _read(self.path(REQUEST))
            if req is None:
                break
            _remove(self.path(REQUEST))
            out = self.install(req)
        return out

    def install(self, req):
        target = str(req.get("target") or "").strip()
        label = str(req.get("label") or target[:7])
        head = self.head()
        base = {"from": head[:7], "to": label, "target": target, "reason": req.get("reason", "")}
        self.log("update to %s (%s) from %s" % (label, target, head[:7]))
        if not target or not head:
            return self._then_restart(req, self.result(error="Nothing to install", **base))
        if self.dirty():
            return self._then_restart(req, self.result(
                error="This PiHome has changes of its own, so it wasn't updated", **base))
        if not self.has_commit(target):
            self.git("fetch", "--tags", "origin", timeout=300)
            if not self.has_commit(target):
                return self._then_restart(req, self.result(error="Couldn't download the update", **base))
        if target == head:
            return self._then_restart(req, self.result(ok=True, current=True, **base))
        ok, out = self.git("merge", "--ff-only", target, timeout=300)
        if not ok:
            self.log(out)
            return self._then_restart(req, self.result(error="The update couldn't be applied", **base))
        st = self.state()
        st["last_good"] = head
        _write(self.path(STATE), st)
        changed = self.git("diff", "--name-only", head, target, "--", "requirements.txt")[1]
        if changed.strip():
            self.log("requirements.txt changed: installing")
            ok, out = self.pip()
            if not ok:
                self.log(out[-2000:])
                self.git("reset", "--keep", head)
                return self._then_restart(req, self.result(
                    error="The packages it needs didn't install, so it stayed on this version", **base))
        _remove(self.path(HEALTH))
        self.restart_pihome()
        verdict = self.watch(target)
        if verdict:
            return self.result(ok=True, **base)
        self.log("%s didn't start (%s): going back to %s" % (
            label, "Safe start" if verdict is False else "no word in %d s" % self.watch_s, head[:7]))
        self.git("reset", "--keep", head)
        st = self.state()
        if target not in st["skip"]:
            st["skip"] = (st["skip"] + [target])[-20:]
        _write(self.path(STATE), st)
        # The crash streak belongs to the version that crashed: start clean.
        _remove(self.path(GUARD))
        _remove(self.path(SAFE_NEXT))
        _remove(self.path(HEALTH))
        self.restart_pihome()
        return self.result(rolled_back=True, error="The new version didn't start", **base)

    def watch(self, target):
        end = self.clock() + self.watch_s
        while self.clock() < end:
            verdict = self.healthy(target)
            if verdict is not None:
                return verdict
            self.sleep(self.poll_s)
        return None

    def _then_restart(self, req, result):
        """Nothing was installed: restart anyway if the restart was wanted for
        its own sake (new apps to load), else leave PiHome running."""
        if req.get("restart"):
            self.restart_pihome()
        return result


def main():
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        Updater(repo).run()
    except Exception as e:
        import traceback
        Updater(repo).log("updater failed: %s\n%s" % (e, traceback.format_exc()))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
