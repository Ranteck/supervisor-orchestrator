"""Paused runs with other, unrelated worktree terminals."""
import json
import unittest

import test_estado as fixtures


class SuspendedTest(unittest.TestCase):
    setUp = fixtures.EstadoTest.setUp
    estado = fixtures.EstadoTest.estado
    local_fixtures = fixtures.EstadoTest.local_fixtures

    def test_paused_run_without_its_tab_remains_visible_with_an_unrelated_shell(self):
        fake = self.local_fixtures() / "orca"
        # Keep the second live terminal in the worktree, but make it an ordinary shell.
        fake.write_text(fake.read_text()
                        .replace('"Supervisar · vigía"', '"Shell"')
                        .replace('row["liveTerminalCount"] = 2', 'row.update(liveTerminalCount=2, status="active")'))
        self.env["FIXTURE_INBOX"] = "caidos_temporary"
        (self.repo / ".git/supervisar/pausas").write_text("export\n", encoding="utf-8")
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        self.assertEqual([row["run"] for row in report["caidos"]], ["run_legacy"])
        self.assertEqual([row["run"] for row in report["suspendidos"]], ["run_export"])


if __name__ == "__main__":
    unittest.main()
