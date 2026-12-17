"""The updater and the update check, against real throwaway git repos.

    venv/bin/python -m unittest util.test_updaterun
"""

import json
import os
import shutil
import subprocess
import tempfile
import unittest

from util import updaterun as ur
from util import updates as up


def sh(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "init.defaultBranch=master"]
                          + list(args), cwd=cwd, check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE).stdout.decode().strip()


class Repos:
    """An origin and a clone of it (the "Pi")."""

    def __init__(self):
        self.root = tempfile.mkdtemp()
        self.origin = os.path.join(self.root, "origin")
        self.pi = os.path.join(self.root, "pi")
        os.makedirs(self.origin)
        sh(self.origin, "init", "-q")
        self.commit("Start", {"main.py": "print(1)\n", "requirements.txt": "kivy\n", ".gitignore": "cache/\n"})
        subprocess.run(["git", "clone", "-q", self.origin, self.pi], check=True)

    def commit(self, msg, files, tag=None):
        for name, text in files.items():
            with open(os.path.join(self.origin, name), "w") as f:
                f.write(text)
        sh(self.origin, "add", "-A")
        sh(self.origin, "commit", "-q", "-m", msg)
        if tag:
            sh(self.origin, "tag", tag)
        return sh(self.origin, "rev-parse", "HEAD")

    def head(self):
        return sh(self.pi, "rev-parse", "HEAD")

    def close(self):
        shutil.rmtree(self.root, ignore_errors=True)


class FakeUpdater(ur.Updater):
    """Restarts are recorded; ``on_restart`` plays the new version's start."""

    def __init__(self, repo, on_restart=None, pip_ok=True):
        self.t = 1000.0
        super().__init__(repo, clock=lambda: self.t, sleep=self._sleep, watch_s=60, poll_s=5)
        self.restarts, self.pips = [], 0
        self.on_restart, self.pip_ok = on_restart, pip_ok

    def _sleep(self, s):
        self.t += s

    def restart_pihome(self):
        self.restarts.append(self.head())
        if self.on_restart:
            self.on_restart(self)
        return True, ""

    def pip(self):
        self.pips += 1
        return self.pip_ok, ""

    def log(self, text):
        pass

    def health(self, safe=False):
        ur._write(self.path(ur.HEALTH), {"version": self.head(), "safe": safe})

    def request(self, target, **kw):
        req = {"target": target, "label": target[:7]}
        req.update(kw)
        ur._write(self.path(ur.REQUEST), req)


class UpdaterTest(unittest.TestCase):

    def setUp(self):
        self.r = Repos()

    def tearDown(self):
        self.r.close()

    def test_installs_and_waits_for_health(self):
        old = self.r.head()
        new = self.r.commit("Hex: faster", {"main.py": "print(2)\n"})
        u = FakeUpdater(self.r.pi, on_restart=lambda u: u.health())
        u.request(new)
        res = u.run()
        self.assertTrue(res["ok"])
        self.assertEqual(self.r.head(), new)
        self.assertEqual(u.restarts, [new])
        self.assertEqual(u.pips, 0)
        self.assertEqual(u.state()["last_good"], old)
        self.assertFalse(os.path.exists(u.path(ur.REQUEST)))

    def test_rolls_back_when_it_never_reports(self):
        old = self.r.head()
        new = self.r.commit("Broken", {"main.py": "boom(\n"})
        u = FakeUpdater(self.r.pi)                      # never healthy
        ur._write(u.path(ur.GUARD), {"streak": 2})
        u.request(new)
        res = u.run()
        self.assertTrue(res["rolled_back"])
        self.assertEqual(self.r.head(), old)
        self.assertEqual(u.restarts, [new, old])
        self.assertIn(new, u.state()["skip"])
        self.assertFalse(os.path.exists(u.path(ur.GUARD)))   # the old version starts normally

    def test_rolls_back_from_safe_start(self):
        old = self.r.head()
        new = self.r.commit("Crashes", {"main.py": "x\n"})
        u = FakeUpdater(self.r.pi, on_restart=lambda u: u.health(safe=True) if u.head() == new else None)
        u.request(new)
        res = u.run()
        self.assertTrue(res["rolled_back"])
        self.assertEqual(self.r.head(), old)

    def test_requirements_change_installs_packages(self):
        new = self.r.commit("Needs numpy", {"requirements.txt": "kivy\nnumpy\n"})
        u = FakeUpdater(self.r.pi, on_restart=lambda u: u.health())
        u.request(new)
        self.assertTrue(u.run()["ok"])
        self.assertEqual(u.pips, 1)

    def test_failed_packages_stay_on_this_version(self):
        old = self.r.head()
        new = self.r.commit("Needs numpy", {"requirements.txt": "kivy\nnumpy\n"})
        u = FakeUpdater(self.r.pi, pip_ok=False)
        u.request(new)
        res = u.run()
        self.assertFalse(res["ok"])
        self.assertEqual(self.r.head(), old)
        self.assertEqual(u.restarts, [])

    def test_local_edits_refuse(self):
        new = self.r.commit("Next", {"main.py": "print(3)\n"})
        with open(os.path.join(self.r.pi, "main.py"), "w") as f:
            f.write("print('mine')\n")
        u = FakeUpdater(self.r.pi)
        u.request(new, restart=True)
        res = u.run()
        self.assertIn("changes of its own", res["error"])
        self.assertEqual(u.restarts, [self.r.head()])    # restarted anyway: it was asked for

    def test_untracked_files_are_fine(self):
        new = self.r.commit("Next", {"main.py": "print(3)\n"})
        os.makedirs(os.path.join(self.r.pi, "screens", "Speakers"))
        with open(os.path.join(self.r.pi, "screens", "Speakers", "x.py"), "w") as f:
            f.write("private\n")
        u = FakeUpdater(self.r.pi, on_restart=lambda u: u.health())
        u.request(new)
        self.assertTrue(u.run()["ok"])

    def test_unknown_commit(self):
        u = FakeUpdater(self.r.pi)
        u.request("0" * 40)
        res = u.run()
        self.assertEqual(res["error"], "Couldn't download the update")

    def test_no_request_does_nothing(self):
        u = FakeUpdater(self.r.pi)
        self.assertIsNone(u.run())
        self.assertEqual(u.restarts, [])


def git(repo, *args, timeout=20):
    return up._git(repo, *args, timeout=timeout)


class CheckTest(unittest.TestCase):

    def setUp(self):
        self.r = Repos()

    def tearDown(self):
        self.r.close()

    def test_latest(self):
        info = up.check(self.r.pi, "latest")
        self.assertEqual(info["state"], up.CURRENT)
        new = self.r.commit("Hex: faster", {"a": "1"})
        self.r.commit("Power: bars", {"b": "1"})
        info = up.check(self.r.pi, "latest")
        self.assertEqual(info["state"], up.AVAILABLE)
        self.assertEqual(info["count"], 2)
        self.assertEqual(info["titles"], ["Power: bars", "Hex: faster"])
        self.assertNotEqual(info["target"], new)

    def test_latest_skipped(self):
        new = self.r.commit("Broken", {"a": "1"})
        self.assertEqual(up.check(self.r.pi, "latest", skip=[new])["state"], up.SKIPPED)

    def test_releases(self):
        self.r.commit("One", {"a": "1"}, tag="v1.9.0")
        self.r.commit("Two", {"a": "2"}, tag="v1.10.0")
        self.r.commit("Unreleased", {"a": "3"})
        info = up.check(self.r.pi, "releases")
        self.assertEqual(info["state"], up.AVAILABLE)
        self.assertEqual(info["label"], "v1.10.0")
        self.assertEqual(info["count"], 2)

    def test_releases_none(self):
        self.r.commit("Unreleased", {"a": "3"})
        self.assertEqual(up.check(self.r.pi, "releases")["state"], up.CURRENT)

    def test_ahead_of_channel(self):
        with open(os.path.join(self.r.pi, "x"), "w") as f:
            f.write("1")
        sh(self.r.pi, "add", "-A")
        sh(self.r.pi, "commit", "-q", "-m", "Local")
        info = up.check(self.r.pi, "latest")
        self.assertEqual(info["state"], up.CURRENT)

    def test_no_connection(self):
        sh(self.r.pi, "remote", "set-url", "origin", os.path.join(self.r.root, "missing"))
        info = up.check(self.r.pi, "latest")
        self.assertEqual(info["state"], up.FAILED)
        self.assertEqual(info["error"], "Couldn't reach GitHub")

    def test_check_then_install(self):
        self.r.commit("Next", {"a": "1"})
        info = up.check(self.r.pi, "latest")
        u = FakeUpdater(self.r.pi, on_restart=lambda u: u.health())
        u.request(info["target"], label=info["label"])
        self.assertTrue(u.run()["ok"])
        self.assertEqual(up.check(self.r.pi, "latest")["state"], up.CURRENT)


if __name__ == "__main__":
    unittest.main()
