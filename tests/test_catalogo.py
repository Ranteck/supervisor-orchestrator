"""Validate the coordinated release using local Git objects."""
import json
import os
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]


def manifest_at(repo, commit, path):
    return json.loads(subprocess.check_output(
        ["git", "-C", str(repo), "show", f"{commit}:{path}"], text=True,
    ))


def repo_for(env_var):
    """Return the configured repository path or the enclosing Git top-level."""
    configured = os.environ.get(env_var)
    if configured:
        return Path(configured).expanduser()
    top = subprocess.check_output(
        ["git", "-C", str(ROOT), "rev-parse", "--show-toplevel"], text=True,
    ).strip()
    return Path(top)


def is_monorepo(repo):
    """Return True when repo holds the supervisar-orca subtree directory."""
    return (repo / "supervisar-orca" / "orca-plugin.json").is_file()


def orca_main_commit(repo):
    """Resolve supervisar-orca main HEAD from subtree split or refs/heads/main."""
    cmd = (
        ["git", "-C", str(repo), "subtree", "split", "--quiet", "--prefix=supervisar-orca", "HEAD"]
        if is_monorepo(repo)
        else ["git", "-C", str(repo), "rev-parse", "refs/heads/main"]
    )
    return subprocess.check_output(cmd, text=True).strip()


class CatalogTests(unittest.TestCase):
    def test_orca_release_pins_main_with_fallen_orchestrator_support(self):
        catalog = json.loads((ROOT / "orca-catalog.json").read_text())
        plugin, = catalog["plugins"]
        release = plugin["releases"][-1]
        repo = repo_for("SUPERVISAR_ORCA_REPO")
        main = orca_main_commit(repo)
        with self.subTest(requirement="main HEAD"):
            self.assertEqual(release["commit"], main)
        with self.subTest(requirement="caidos protocol"):
            protocol = subprocess.check_output(
                ["git", "-C", str(repo), "show", f"{release['commit']}:src/protocol.ts"], text=True,
            )
            self.assertRegex(protocol, r"\bcaidos\b")

    def test_catalogs_pin_matching_plugin_versions(self):
        manifest_path = ".claude-plugin/plugin.json"
        marketplace = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
        catalog = json.loads((ROOT / "orca-catalog.json").read_text())
        self.assertEqual(catalog["catalogVersion"], 2)
        self.assertCountEqual(
            [plugin["name"] for plugin in marketplace["plugins"]],
            ["supervisar", "handoff-clear"],
        )

        entries = {plugin["name"]: plugin for plugin in marketplace["plugins"]}
        supervisor = json.loads((ROOT / manifest_path).read_text())
        self.assertEqual(entries["supervisar"]["source"], "./")
        self.assertEqual(supervisor["name"], "supervisar")
        version = supervisor["version"]
        self.assertEqual(entries["supervisar"]["version"], version)

        handoff = entries["handoff-clear"]
        source = handoff["source"]
        self.assertEqual(source["source"], "github")
        self.assertEqual(source["repo"], "Ranteck/handoff-clear")
        self.assertRegex(source["sha"], r"^[0-9a-f]{40}$")
        handoff_repo = repo_for("HANDOFF_CLEAR_REPO")
        handoff_manifest = manifest_at(handoff_repo, source["sha"], manifest_path)
        self.assertEqual(handoff_manifest["name"], "handoff-clear")
        self.assertEqual(handoff_manifest["version"], handoff["version"])
        self.assertEqual(handoff["version"], version)

        plugin, = catalog["plugins"]
        self.assertEqual(plugin["id"], "ranteck.supervisar-orca")
        self.assertEqual(plugin["source"]["url"], "https://github.com/Ranteck/supervisar-orca.git")
        orca_repo = repo_for("SUPERVISAR_ORCA_REPO")
        if is_monorepo(orca_repo):
            # Materialize subtree split commits in fresh monorepo clones before reading objects.
            orca_main_commit(orca_repo)
        self.assertTrue(plugin["releases"])
        for release in plugin["releases"]:
            with self.subTest(commit=release["commit"]):
                self.assertRegex(release["commit"], r"^[0-9a-f]{40}$")
                self.assertRegex(release["contentHash"], r"^[0-9a-f]{64}$")
                orca_manifest = manifest_at(orca_repo, release["commit"], "orca-plugin.json")
                self.assertEqual(orca_manifest["id"], "supervisar-orca")
                self.assertEqual(orca_manifest["version"], release["version"])
                self.assertEqual(release["version"], version)
