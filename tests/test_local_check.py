"""Local connectors, downloaded and checked, never run."""
import base64
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import local_check
from tests.lang_fixture import in_arabic

setUpModule = in_arabic

TARBALL = b"the package bytes"
GOOD = "sha512-" + base64.b64encode(hashlib.sha512(TARBALL).digest()).decode()


def entry(package):
    return {"server": {"name": "com.example/local", "repository": {"url": "https://github.com/ex/local"},
                       "packages": [package]}}


def fake_open(meta, vulns=()):
    def opener(url, body=None, limit=0):
        if url.startswith("https://registry.npmjs.org/") and url.endswith(".tgz"):
            return TARBALL
        if url.startswith("https://registry.npmjs.org/"):
            return json.dumps(meta).encode()
        if url.startswith("https://api.osv.dev/"):
            return json.dumps({"vulns": list(vulns)}).encode()
        raise AssertionError(url)
    return opener


NPM = {"registryType": "npm", "identifier": "@ex/local", "version": "1.2.3",
       "environmentVariables": [{"name": "API_TOKEN", "isSecret": True}]}
META = {"dist": {"tarball": "https://registry.npmjs.org/@ex/local/-/local-1.2.3.tgz", "integrity": GOOD},
        "scripts": {"postinstall": "node x.js", "build": "tsc"}, "license": "MIT",
        "repository": {"url": "git+https://github.com/ex/local.git"}, "dependencies": {"a": "1"}}


class CheckTest(unittest.TestCase):
    def setUp(self) -> None:
        self.store = Path(tempfile.mkdtemp())
        self.patch = mock.patch.object(local_check, "STORE", self.store)
        self.patch.start()

    def tearDown(self) -> None:
        self.patch.stop()
        shutil.rmtree(self.store, ignore_errors=True)

    def run_check(self, meta=META, package=NPM, vulns=()):
        with mock.patch.object(local_check.connectors, "raw_entry", lambda name: entry(package)), \
             mock.patch.object(local_check, "_open", fake_open(meta, vulns)):
            return local_check.check("com.example/local")

    def test_a_good_package_is_kept_with_its_report_and_never_runs(self) -> None:
        r = self.run_check()
        self.assertFalse(r["runs"])
        texts = " | ".join(f["text"] for f in r["findings"])
        self.assertIn("postinstall", texts)
        self.assertIn("API_TOKEN", texts)
        self.assertIn("المستودع نفسه", texts)
        folder = self.store / "com_example_local"
        self.assertEqual((folder / "local-1.2.3.tgz").read_bytes(), TARBALL)
        self.assertEqual(local_check.reports()["com.example/local"]["version"], "1.2.3")

    def test_bytes_that_do_not_match_are_refused_and_not_kept(self) -> None:
        bad = {**META, "dist": {**META["dist"], "integrity": "sha512-" + base64.b64encode(b"x" * 64).decode()}}
        with self.assertRaises(local_check.CheckError):
            self.run_check(meta=bad)
        self.assertEqual(list(self.store.iterdir()), [])

    def test_known_vulnerabilities_are_reported(self) -> None:
        r = self.run_check(vulns=[{"id": "GHSA-1", "summary": "bad"}])
        self.assertEqual(r["vulns"], [{"id": "GHSA-1", "summary": "bad"}])
        self.assertEqual(r["findings"][1]["level"], "bad")

    def test_an_unpinned_version_is_refused(self) -> None:
        with self.assertRaises(local_check.CheckError):
            self.run_check(package={**NPM, "version": "latest"})

    def test_docker_images_are_not_supported(self) -> None:
        with self.assertRaises(local_check.CheckError):
            self.run_check(package={"registryType": "oci", "identifier": "x", "version": "1"})


class HelpersTest(unittest.TestCase):
    def test_same_repository_whatever_the_spelling(self) -> None:
        self.assertTrue(local_check._same_repo("https://github.com/Ex/Local", "git+https://github.com/ex/local.git"))
        self.assertFalse(local_check._same_repo("https://github.com/ex/local", "https://github.com/other/local"))

    def test_only_the_package_hosts(self) -> None:
        for url in ("https://evil.example/x", "http://registry.npmjs.org/x"):
            with self.subTest(url=url), self.assertRaises(local_check.CheckError):
                local_check._open(url)


if __name__ == "__main__":
    unittest.main()
