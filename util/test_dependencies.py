"""Headless unit tests for util.dependencies (pure-logic helpers).

Run:  python3 -m unittest util.test_dependencies
"""

import unittest

from util import dependencies


class DistNameTests(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(dependencies._dist_name("requests"), "requests")

    def test_version_pin(self):
        self.assertEqual(dependencies._dist_name("paho-mqtt==1.6.1"), "paho-mqtt")

    def test_range_specifier(self):
        self.assertEqual(dependencies._dist_name("numpy>=1.26,<2"), "numpy")

    def test_extras(self):
        self.assertEqual(dependencies._dist_name("requests[socks]>=2"), "requests")

    def test_environment_marker(self):
        self.assertEqual(
            dependencies._dist_name("zeroconf; python_version >= '3.9'"), "zeroconf"
        )

    def test_whitespace(self):
        self.assertEqual(dependencies._dist_name("  pillow == 10.2.0 "), "pillow")


class MissingTests(unittest.TestCase):
    def test_installed_package_not_missing(self):
        # 'pip' is a real distribution and is present in any env that can run
        # these tests (the module shells out to `python -m pip`).
        self.assertNotIn("pip", dependencies._missing(["pip"]))

    def test_absent_package_reported(self):
        self.assertEqual(
            dependencies._missing(["this-package-does-not-exist-xyz123"]),
            ["this-package-does-not-exist-xyz123"],
        )

    def test_option_injection_rejected(self):
        self.assertEqual(dependencies._missing(["--upgrade-strategy=eager"]), [])
        self.assertEqual(dependencies._missing(["-rrequirements.txt"]), [])

    def test_blank_entries_ignored(self):
        self.assertEqual(dependencies._missing(["", "  ", None]), [])


class InstallFlowTest(unittest.TestCase):
    """The installer reports through one toast, updated in place."""

    def run_flow(self, results):
        from unittest import mock
        calls = []
        manifests = [("A", {"label": "Alpha", "dependencies": ["a"]}),
                     ("B", {"label": "Beta", "dependencies": ["b"]})]
        with mock.patch.object(dependencies, "_iter_screen_manifests", return_value=manifests), \
             mock.patch.object(dependencies, "_missing", side_effect=lambda deps: deps), \
             mock.patch.object(dependencies, "_pip_install", side_effect=[(ok, "") for ok in results]), \
             mock.patch.object(dependencies, "_auto_restart_enabled", return_value=False), \
             mock.patch.object(dependencies, "_notify", side_effect=lambda *a, **k: calls.append(("notify", a[1]))), \
             mock.patch.object(dependencies, "_toast", side_effect=lambda msg, level="info", **k: calls.append(("toast", msg, level, k))):
            dependencies._check_and_install()
        return calls

    def test_progress_then_restart(self):
        calls = self.run_flow([True, True])
        self.assertEqual(calls[0][3]["title"], "1 of 2 - Alpha")
        self.assertEqual(calls[1][3]["title"], "2 of 2 - Beta")
        self.assertEqual(calls[1][3]["progress"], 50)
        last = calls[-1]
        self.assertEqual(last[3]["action"], "Restart")
        self.assertTrue(last[3]["keep"])

    def test_all_failed_settles_the_toast(self):
        calls = self.run_flow([False, False])
        self.assertEqual([c[1] for c in calls if c[0] == "notify"],
                         ["Dependency install failed", "Dependency install failed"])
        self.assertEqual(calls[-1][2], "error")


if __name__ == "__main__":
    unittest.main()
